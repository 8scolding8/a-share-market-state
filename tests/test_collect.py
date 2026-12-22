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
