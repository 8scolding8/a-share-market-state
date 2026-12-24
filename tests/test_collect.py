"""采集模块（mstate/collect）离线测试：不联网，用假的 tushare 客户端。"""
import json

import pandas as pd
import pytest

from mstate.collect.runner import Collector
from mstate.collect.specs import SPECS
from mstate.collect.store import RawStore

CAL = ["20261207", "20261208", "20261209", "20261210", "20261211", "20261214"]


def _cal(root):
    p = root / "tushare" / "trade_cal"
    p.mkdir(parents=True)
    pd.DataFrame({"exchange": "SSE", "cal_date": CAL + ["20261212", "20261213"], "is_open": [1] * 6 + [0, 0],
                  "pretrade_date": ""}).to_parquet(p / "trade_cal_SSE.parquet")


def _daily(days, codes=("000001.SZ", "600000.SH"), bump=None):
    rows = []
    for d in days:
        for i, c in enumerate(codes):
            px = 10.0 + i + int(d[-2:]) / 100
            if bump and (c, d) == bump:
                px += 1
            rows.append({"ts_code": c, "trade_date": d, "open": px, "high": px, "low": px, "close": px, "pre_close": px,
                         "change": 0.0, "pct_chg": 0.0, "vol": 100.0 + int(d[-2:]), "amount": 1000.0 + int(d[-2:])})
    df = pd.DataFrame(rows)
    df["_src"] = "tushare/daily"
    df["_fetched_utc"] = "2026-12-12T00:00:00Z"
    return df


class FakeTS:
    """按交易日返回 _daily；bump 用来模拟数据源回改某一格。"""
    n = 0
    dead = {}

    def __init__(self, bump=None):
        self.bump = bump

    def call(self, api, params, fields=""):
        self.n += 1
        return 0, "", _daily([params["trade_date"]])[["ts_code"]], None, "t"

    def fetch(self, api, params, fields="", max_pages=400):
        self.n += 1
        df = _daily([params["trade_date"]], bump=self.bump)
        df["_fetched_utc"] = "2026-12-14T10:00:00Z"
        return df, {"code": 0}


def test_upsert_keeps_same_rows_and_logs_revisions(tmp_path):
    s = RawStore(tmp_path / "raw", tmp_path / "log")
    old = _daily(CAL[:3])
    s.upsert("daily/daily_2026.parquet", old, ["ts_code", "trade_date"], "daily")
    new = _daily(CAL[1:4], bump=("600000.SH", "20261208"))
    new["_fetched_utc"] = "2026-12-14T10:00:00Z"
    st = s.upsert("daily/daily_2026.parquet", new, ["ts_code", "trade_date"], "daily")
    assert st["added"] == 2 and st["revised_rows"] == 1 and st["same"] == 3
    out = s.read("daily/daily_2026.parquet")
    assert len(out) == 8
    r = out[(out.ts_code == "600000.SH") & (out.trade_date == "20261208")].iloc[0]
    assert r["close"] == old[(old.ts_code == "600000.SH") & (old.trade_date == "20261208")]["close"].iloc[0] + 1
    assert r["_fetched_utc"] == "2026-12-14T10:00:00Z"                     # 改过的行带新的采集时间
    k = out[(out.ts_code == "000001.SZ") & (out.trade_date == "20261208")].iloc[0]
    assert k["_fetched_utc"] == "2026-12-12T00:00:00Z"                     # 没变的行保留第一次的采集时间
    assert (tmp_path / "log" / "backup" / "daily" / "daily_2026.parquet").is_file()   # 改之前备份
    assert s.flush_revisions() == 5                                         # open/high/low/close/pre_close 5 格
    assert (tmp_path / "raw" / "_log" / "revisions.parquet").is_file()


def test_by_day_refetches_window_and_appends_new_days(tmp_path):
    raw = tmp_path / "raw"
    _cal(raw)
    (raw / "tushare" / "daily").mkdir(parents=True)
    _daily(CAL[:5]).to_parquet(raw / "tushare" / "daily" / "daily_2026.parquet", index=False)
    c = Collector(raw, tmp_path / "log", FakeTS(bump=("000001.SZ", "20261210")), refetch=2)
    c.load_cal()
    spec = next(s for s in SPECS if s.name == "daily")
    c.by_day(spec, "20261214")
    st = c.stats[-1]
    assert st["start"] == "20261209" and st["days"] == 4                    # 已存到 12-11，回取 2 个交易日：12-09 起
    assert st["added"] == 2 and st["revised_rows"] == 1 and st["same"] == 5
    out = pd.read_parquet(raw / "tushare" / "daily" / "daily_2026.parquet")
    assert sorted(out.trade_date.unique())[-1] == "20261214" and len(out) == 12
    assert c.state["daily"] == "20261214"


def test_checks_flag_copied_day(tmp_path):
    from mstate.collect.checks import check_by_day
    raw = tmp_path / "raw" / "tushare"
    (raw / "daily").mkdir(parents=True)
    df = _daily(CAL)
    last = df[df.trade_date == "20261211"].copy()
    df = df[df.trade_date != "20261214"]
    last["trade_date"] = "20261214"                                         # 12-14 整天照抄 12-11
    pd.concat([df, last]).to_parquet(raw / "daily" / "daily_2026.parquet", index=False)
    spec = next(s for s in SPECS if s.name == "daily")
    res = check_by_day(raw, CAL, "20261214", spec)
    assert any(r["level"] == "FAIL" and "照抄" in r["what"] for r in res), json.dumps(res, ensure_ascii=False)


def test_specs_names_unique_and_modules_known():
    from mstate.collect.specs import MODULES
    names = [s.name for s in SPECS]
    assert len(names) == len(set(names))
    assert {s.module for s in SPECS} <= set(MODULES)


def test_half_written_state_file_does_not_stop_collection(tmp_path):
    """_log/state.json 写到一半断电：当没有这份记录，照常采集。"""
    from mstate.collect.runner import Collector
    (tmp_path / "raw" / "_log").mkdir(parents=True)
    (tmp_path / "raw" / "_log" / "state.json").write_text('{"daily": "2026', "utf-8")
    assert Collector(tmp_path / "raw", tmp_path / "log", None).state == {}


def test_core_check_that_crashes_is_a_failure(tmp_path):
    """核心数据的校验自己出错（例如缺了一列），按不通过算，不能只提醒。"""
    from mstate.collect.checks import check_all
    from mstate.collect.specs import SPECS
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-11-02", "2026-12-21")]
    (tmp_path / "daily").mkdir()
    pd.DataFrame({"ts_code": "1", "trade_date": days, "close": 1.0}).to_parquet(tmp_path / "daily" / "daily_2026.parquet")
    assert [c["level"] for c in check_all(tmp_path, days, days[-1], [x for x in SPECS if x.name == "daily"])] == ["FAIL"]


@pytest.mark.parametrize("n, level", [(1000, "OK"), (980, "OK"), (960, "WARN"), (700, "FAIL")])
def test_partly_published_day_is_noticed(tmp_path, n, level):
    """个股日线当天只出了一部分：少 3% 以上就要看得出来。"""
    from mstate.collect.checks import check_by_day
    from mstate.collect.specs import SPECS
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-11-02", "2026-12-21")]
    rows = pd.concat([pd.DataFrame({"ts_code": [f"{i:06d}.SZ" for i in range(k)], "trade_date": d}) for d, k in zip(days, [1000] * (len(days) - 1) + [n])])
    for i, c in enumerate(("open", "high", "low", "close", "vol", "amount")):
        rows[c] = [j % 97 + i + 1.0 for j in range(len(rows))]
    (tmp_path / "daily").mkdir()
    rows.to_parquet(tmp_path / "daily" / "daily_2026.parquet")
    got = check_by_day(tmp_path, days, days[-1], next(x for x in SPECS if x.name == "daily"))
    assert [c["level"] for c in got] == [level] and (level == "OK" or days[-1] in got[0]["detail"]["days"])


def test_st_list_may_shrink_without_blocking(tmp_path):
    """ST 名单成批摘帽，一次少一成多是正常的；少一半以上才算不对。"""
    from mstate.collect.checks import check_by_day
    from mstate.collect.specs import SPECS
    days = [d.strftime("%Y%m%d") for d in pd.bdate_range("2026-11-02", "2026-12-21")]
    (tmp_path / "stock_st").mkdir()
    spec = next(x for x in SPECS if x.name == "stock_st")
    for n, level in ((176, "OK"), (90, "FAIL")):
        pd.concat([pd.DataFrame({"ts_code": range(k), "trade_date": d}) for d, k in zip(days, [200] * (len(days) - 1) + [n])]).to_parquet(
            tmp_path / "stock_st" / "stock_st_2026.parquet")
        assert [c["level"] for c in check_by_day(tmp_path, days, days[-1], spec)] == [level]


class RcTS:
    """券商盈利预测：按 start_date～end_date 返回；down=True 模拟接口取不到。"""
    n, dead = 0, {}

    def __init__(self, rows, down=False):
        self.rows, self.down, self.asked = rows, down, []

    def fetch(self, api, params, fields="", max_pages=400):
        self.asked.append(params)
        if self.down:
            return None, {"code": 40203, "msg": "每天最多访问该接口 10 次"}
        d = self.rows
        return d[d["report_date"].between(params["start_date"], params["end_date"])].copy(), {"code": 0}


def _rc(rows):
    d = pd.DataFrame(rows, columns=["ts_code", "report_date", "org_name", "np"])
    return d.assign(author_name="甲", report_title="题", quarter="2026Q4", _src="tushare/report_rc", _fetched_utc="t")


def test_by_year_refetches_window_and_splits_years(tmp_path):
    """按年分文件、往回多取 20 天：跨年、晚收录、改数都并得进去，窗口以外的旧行不动。"""
    spec = next(s for s in SPECS if s.name == "report_rc")
    f = tmp_path / "tushare" / "report_rc"
    f.mkdir(parents=True)
    _rc([("000001.SZ", "20251201", "A", 1.0), ("000001.SZ", "20251230", "A", 2.0)]).to_parquet(f / "report_rc_2025.parquet")
    _rc([("000001.SZ", "20260103", "A", 3.0)]).to_parquet(f / "report_rc_2026.parquet")
    _rc([("000001.SZ", "20260109", "旧抓的", 9.0)]).to_parquet(f / "report_rc_202601.parquet")      # 早先按月存的，不当年文件用
    ts = RcTS(_rc([("000001.SZ", "20251201", "A", 99.0), ("000001.SZ", "20251230", "A", 2.5), ("000001.SZ", "20251231", "B", 4.0),
                   ("000001.SZ", "20260103", "A", 3.0), ("600000.SH", "20260110", "C", 5.0)]))
    c = Collector(tmp_path, tmp_path / "log", ts)
    c.by_year(spec, "20260112")
    assert ts.asked == [{"start_date": "20251214", "end_date": "20260112"}]
    a, b = (pd.read_parquet(f / f"report_rc_{y}.parquet") for y in (2025, 2026))
    assert dict(zip(a["report_date"], a["np"])) == {"20251201": 1.0, "20251230": 2.5, "20251231": 4.0} and len(b) == 2
    assert {k: c.stats[-1][k] for k in ("added", "revised_rows", "same")} == {"added": 2, "revised_rows": 1, "same": 1} and not c.fails


def test_optional_dataset_down_is_a_reminder_not_a_failure(tmp_path):
    """券商预测当晚取不到：不算失败、不动已存的文件，只记一条提醒（每日流程先等后面几档，最后一档照旧数算）。"""
    from ops.gates import not_ready
    spec = next(s for s in SPECS if s.name == "report_rc")
    assert spec.optional and not spec.core
    f = tmp_path / "tushare" / "report_rc"
    f.mkdir(parents=True)
    _rc([("000001.SZ", "20260103", "A", 3.0)]).to_parquet(f / "report_rc_2026.parquet")
    c = Collector(tmp_path, tmp_path / "log", RcTS(None, down=True))
    c.by_year(spec, "20260112")
    assert not c.fails and c.soft[0]["dataset"] == "report_rc" and len(pd.read_parquet(f / "report_rc_2026.parquet")) == 1
    chk = [{"dataset": x["dataset"], "level": "WARN", "what": "没有数据", "detail": {}} for x in c.soft]
    assert not_ready({"checks": chk}, "20260112") == ([], ["report_rc"])


def test_all_a_pe_has_one_source(tmp_path):
    """中证全指滚动市盈率整段只用 tushare 指数每日指标，当日可用，不写截止日以后的（用户 12-24 定）。"""
    from mstate import build as B
    raw, out = tmp_path / "raw", tmp_path / "out"
    for d in ("trade_cal", "margin", "index_dailybasic"):
        (raw / d).mkdir(parents=True)
    pd.DataFrame({"cal_date": CAL, "is_open": 1}).to_parquet(raw / "trade_cal" / "trade_cal_SSE.parquet")
    for ex in ("SSE", "SZSE"):
        pd.DataFrame({"trade_date": CAL, "rzye": 1.0, "rzmre": 1.0, "_fetched_utc": "2026-12-14T10:00:00Z"}).to_parquet(raw / "margin" / f"margin_{ex}.parquet")
    pd.DataFrame({"ts_code": "000985.CSI", "trade_date": CAL, "pe_ttm": [19.0, 19.1, 19.2, 19.3, 19.4, 19.5],
                  "_fetched_utc": "2026-12-14T10:00:00Z"}).to_parquet(raw / "index_dailybasic" / "index_dailybasic_000985_CSI.parquet")
    made = B.build_series(raw, out, "20261211")
    s = pd.read_parquet(out / "series" / "pe_ttm_000985.parquet")
    assert made["pe_ttm_000985"][1:] == ["2026-12-11", 5]
    assert (s["release_date"] == s["period_end"]).all() and set(s["source"]) == {"tushare/index_dailybasic.pe_ttm"}
    spec = next(x for x in SPECS if x.name == "index_dailybasic")
    assert spec.files == ["index_dailybasic_000985_CSI"] and spec.daily and not spec.core
    from mstate.data import Data
    d = Data.__new__(Data)                                     # 只试取序列，不用整套工作数据
    d.root = out
    for unit in ("us", "ns"):                                  # 文件和日历的日期精度不同也能对上（不同版本 pandas 写的文件）
        s.assign(release_date=s["release_date"].dt.as_unit(unit)).to_parquet(out / "series" / "pe_ttm_000985.parquet", index=False)
        for u2 in ("us", "ns"):
            assert d.series_pit("pe_ttm_000985", pd.to_datetime(CAL[:5]).as_unit(u2)).tolist() == [19.0, 19.1, 19.2, 19.3, 19.4]
