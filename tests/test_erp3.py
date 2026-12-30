"""股债性价比 3.0（mstate/lib/erp3.py、scripts/fetch_erp3.py）：公式、分红和股本的规则、取数的解析。用构造的小数据，不联网。"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.lib import erp3 as E

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fetch_erp3", ROOT / "scripts" / "fetch_erp3.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)
D = pd.Timestamp


# ---------------------------------------------------------------- 公式
def test_legs_by_hand():
    """12-11 那天的数（用户复现报告里的例子）：股票端 2.134、债券端 2.897、利差 −0.763。"""
    r = E.legs(pd.Series([2.1548706]), pd.Series([-0.0957200]), pd.Series([1.5173]), pd.Series([4.92]), pd.Series([.028])).iloc[0]
    assert r["w"] == pytest.approx(.4056) and r["eq"] == pytest.approx(2.1342442, abs=1e-6)
    assert r["bond"] == pytest.approx(2.8974351, abs=1e-6) and r["spread"] == pytest.approx(-.7631909, abs=1e-6)


def test_rank_counts_ties_as_average_and_needs_full_window():
    s = pd.Series([3.0, 1, 2, 2, 5])
    assert E.rank(s, 4).tolist()[3:] == [pytest.approx(2.5 / 4), 1.0] and E.rank(s, 4).iloc[:3].isna().all()


def test_loan_month_switches_on_the_15th():
    m = E.loan_month(pd.DatetimeIndex(["2026-12-14", "2026-12-15", "2027-01-14", "2027-01-15"]))
    assert [str(x) for x in m] == ["2026-10", "2026-11", "2026-11", "2026-12"]


def test_loan_growth_two_month_change():
    b = pd.Series(100 * 1.01 ** np.arange(30), index=pd.period_range("2024-01", periods=30, freq="M"))
    b.iloc[-1] *= 1.02
    g = E.loan_growth(b)
    y = 100 * (1.01 ** 12 - 1)
    assert g["loan_yoy"].iloc[20] == pytest.approx(y) and g["dloan"].iloc[20] == pytest.approx(0, abs=1e-9)
    assert g["dloan"].iloc[-1] == pytest.approx(100 * (1.01 ** 12 * 1.02 - 1) - y)


def test_align_uses_trading_day_quotes_only_for_rates():
    days = pd.DatetimeIndex(["2026-09-30", "2026-10-09", "2026-10-12", "2026-10-13"])      # 国庆休市
    q = pd.Series([4.0, 4.5, 4.6], index=pd.DatetimeIndex(["2026-09-30", "2026-10-08", "2026-10-12"]))
    v, src = E.align(q, days, 15)
    assert v.tolist() == [4.0, 4.0, 4.6, 4.6] and src.iloc[1] == D("2026-09-30") and src.iloc[3] == D("2026-10-12")
    v, src = E.align(q, days, 15, any_day=True)                                             # 汇率：休市那几天的报价也认
    assert v.iloc[1] == 4.5 and src.iloc[1] == D("2026-10-08")
    assert E.align(q.iloc[:1], days, 10)[0].isna().tolist() == [False, False, True, True]   # 太久没有新报价：空着


# ---------------------------------------------------------------- 股票端
def _raw(tmp: Path, div: list, basic: list, daily: list = (), names=None) -> Path:
    ts = tmp / "ts"
    for d in ("dividend", "daily_basic", "daily", "stock_basic", "trade_cal", "us_tycr"):
        (ts / d).mkdir(parents=True, exist_ok=True)
    dv = pd.DataFrame(div, columns=["ts_code", "end_date", "div_proc", "imp_ann_date", "ann_date", "ex_date", "cash_div_tax", "base_share", "stk_div"])
    for y, g in dv.groupby(dv["ex_date"].str[:4]):
        g.to_parquet(ts / "dividend" / f"dividend_{y}.parquet", index=False)
    b = pd.DataFrame(basic, columns=["ts_code", "trade_date", "total_mv", "circ_mv", "close"])
    for y, g in b.groupby(b["trade_date"].str[:4]):
        g.to_parquet(ts / "daily_basic" / f"daily_basic_{y}.parquet", index=False)
    q = pd.DataFrame(daily, columns=["ts_code", "trade_date", "close", "pre_close"])
    for y, g in q.groupby(q["trade_date"].str[:4]) if len(q) else ():
        g.to_parquet(ts / "daily" / f"daily_{y}.parquet", index=False)
    names = names or [(c, "20000101", None) for c in sorted(b["ts_code"].unique())]
    n = pd.DataFrame(names, columns=["ts_code", "list_date", "delist_date"]).astype(object)
    n[n["delist_date"].isna()].to_parquet(ts / "stock_basic" / "stock_basic_L.parquet", index=False)
    n[n["delist_date"].notna()].to_parquet(ts / "stock_basic" / "stock_basic_D.parquet", index=False)
    return ts


def _shares(rows=()) -> pd.DataFrame:
    d = pd.DataFrame(rows, columns=["ts_code", "change", "announcement", "total", "h", "b", "locked_b"])
    return d.assign(change=pd.to_datetime(d["change"]), announcement=pd.to_datetime(d["announcement"]))


CAL = pd.DatetimeIndex(pd.bdate_range("2021-01-01", "2023-12-31"), name="date")


def test_dividend_counts_from_ex_date_through_anniversary(tmp_path):
    basic = [("A.SZ", d.strftime("%Y%m%d"), 1000.0, 600.0, 10.0) for d in CAL]
    div = [("A.SZ", "20211231", "实施", "20220601", "20220401", "20220610", .5, 100.0, 0.0),
           ("A.SZ", "20211231", "预案", None, "20220401", "20220610", .5, 100.0, 0.0),            # 没实施的不算
           ("A.SZ", "20210630", "实施", "20210901", "20210801", "20210910", .2, 100.0, 0.0),       # 两行金额矛盾：都不算
           ("A.SZ", "20210630", "实施", "20210901", "20210801", "20210910", .3, 100.0, 0.0)]
    z, info = E.stock_side(_raw(tmp_path, div, basic), _shares(), CAL, 2022, D("2023-12-29"), lambda *_: None)
    assert info["conflict_rows"] == 2 and z.index[0] == D("2022-01-03")
    assert z.at[D("2022-06-09"), "cash"] == 0 and z.at[D("2022-06-10"), "cash"] == pytest.approx(50)
    assert z.at[D("2022-06-10"), "dy"] == pytest.approx(5.0)
    assert z.at[D("2023-06-09"), "cash"] == pytest.approx(50) and z.at[D("2023-06-12"), "cash"] == 0      # 周年日 06-10 是周六


def test_event_before_switch_starts_next_day(tmp_path):
    ts = _raw(tmp_path, [("A.SZ", "20191231", "实施", "20200601", "20200401", "20200610", .5, 100.0, 0.0)], [("A.SZ", "20200102", 1000.0, 600.0, 10.0)])
    ev, _ = E.events(ts, D("2020-01-01"), D("2021-12-31"))
    assert ev["start"].iloc[0] == D("2020-06-11") and ev["stop"].iloc[0] == D("2021-06-11")


def test_foreign_shares_are_taken_out_of_cap_and_dividend(tmp_path):
    basic = [("A.SH", d.strftime("%Y%m%d"), 1000.0, 500.0, 10.0) for d in CAL]                    # 总股本 100 万股、流通 A 股 50
    div = [("A.SH", "20211231", "实施", "20220601", "20220401", "20220610", 1.0, 100.0, 0.0)]
    sh = _shares([("A.SH", "2022-09-01", "2022-09-05", 100.0, 20.0, 5.0, 0.0), ("A.SH", "2023-03-01", "2023-03-01", 100.0, 60.0, 0.0, 0.0)])
    z, _ = E.stock_side(_raw(tmp_path, div, basic), sh, CAL, 2022, D("2023-12-29"), lambda *_: None)
    assert z.at[D("2022-09-02"), "cap"] == 1000 and z.at[D("2022-09-05"), "cap"] == 750            # 公告日晚于变动日：按公告日
    assert z.at[D("2022-09-05"), "cash"] == pytest.approx(75) and z.at[D("2022-09-05"), "n_foreign"] == 1
    assert z.at[D("2023-03-01"), "cap"] == 500                                                     # 不低于流通市值
    assert z.at[D("2022-09-05"), "dy"] == pytest.approx(z.at[D("2022-09-02"), "dy"])


def test_two_dividends_on_one_day(tmp_path):
    """同一除息日两笔：除权价支持哪种就用哪种；都对不上按加总算并记下来。"""
    row = lambda c, e, x: (c, e, "实施", "20220601", "20220401", "20220610", x, 100.0, 0.0)  # noqa: E731
    div = [row("ONE.SZ", "20211231", .5), row("ONE.SZ", "20211230", .3), row("SUM.SZ", "20211231", .5), row("SUM.SZ", "20211230", .3),
           row("ODD.SZ", "20211231", .5), row("ODD.SZ", "20211230", .3)]
    px = {"ONE.SZ": 9.5, "SUM.SZ": 9.2, "ODD.SZ": 8.0}
    daily = [r for c, p in px.items() for r in ((c, "20220609", 10.0, 10.0), (c, "20220610", p, p))]
    ts = _raw(tmp_path, div, [("ONE.SZ", "20220609", 1.0, 1.0, 1.0)], daily)
    ev, info = E.events(ts, D("2022-01-01"), D("2022-12-31"))
    got = ev.groupby("ts_code")["cash"].sum()
    assert got["ONE.SZ"] == pytest.approx(50) and got["SUM.SZ"] == pytest.approx(80) and got["ODD.SZ"] == pytest.approx(80)
    assert info["same_day"] == {"除权价支持单笔": 1, "除权价支持加总": 1, "待核实": 1} and info["unsure"][0][0] == "ODD.SZ"


def test_listing_wait_suspension_and_delisting(tmp_path):
    days = CAL[CAL >= "2022-01-01"]
    basic = [("OLD.SZ", d.strftime("%Y%m%d"), 1000.0, 1000.0, 10.0) for d in CAL]
    basic += [("NEW.SZ", d.strftime("%Y%m%d"), 100.0, 100.0, 10.0) for d in days[5:]]                 # 第 6 天上市
    basic += [("STOP.SZ", days[0].strftime("%Y%m%d"), 10.0, 10.0, 10.0)]                             # 之后一直停牌
    basic += [("GONE.SZ", d.strftime("%Y%m%d"), 1.0, 1.0, 10.0) for d in days[:30]]
    names = [("OLD.SZ", "20000101", None), ("NEW.SZ", days[5].strftime("%Y%m%d"), None), ("STOP.SZ", "20000101", None),
             ("GONE.SZ", "20000101", days[20].strftime("%Y%m%d"))]
    z, _ = E.stock_side(_raw(tmp_path, [("OLD.SZ", "20211231", "实施", "20220601", "20220401", "20220610", .5, 100.0, 0.0)], basic, names=names),
                        _shares(), CAL, 2022, D("2023-12-29"), lambda *_: None)
    cap = z["cap"] - 1000
    assert cap.iloc[14] == 11 and cap.iloc[15] == 111                     # 上市满 10 个交易日才算
    assert cap.iloc[19] == 111 and cap.iloc[20] == 110                    # 退市当天退出
    assert cap.iloc[120] == 110 and cap.iloc[121] == 100                  # 停牌沿用 120 个交易日


# ---------------------------------------------------------------- 整条流程
@pytest.fixture()
def world(tmp_path, monkeypatch):
    """2009–2014 的小市场：两只股票，价格慢慢变。"""
    monkeypatch.setattr(E, "START", D("2010-01-01"))
    monkeypatch.setattr(E, "SHOW", D("2010-01-01"))
    monkeypatch.setattr(E, "N_FX", 40)
    monkeypatch.setattr(E, "N_SPREAD", 60)
    monkeypatch.setattr(E, "REDO", 30)
    cal, rng = pd.bdate_range("2009-01-01", "2014-12-31"), np.random.default_rng(3)
    px = 10 * np.exp(np.cumsum(rng.normal(0, .01, len(cal))))
    basic = [(c, d.strftime("%Y%m%d"), 100 * p * k, 100 * p * k, p) for d, p in zip(cal, px) for c, k in (("A.SZ", 1), ("B.SH", 2))]
    div = [("A.SZ", f"{y}1231", "实施", f"{y + 1}0601", f"{y + 1}0401", f"{y + 1}0610", .3 + .01 * (y - 2008), 100.0, 0.0) for y in range(2008, 2014)]
    ts = _raw(tmp_path, div, basic)
    pd.DataFrame({"cal_date": cal.strftime("%Y%m%d"), "is_open": 1}).to_parquet(ts / "trade_cal" / "trade_cal_SSE.parquet")
    pd.DataFrame({"date": cal.strftime("%Y%m%d"), "y10": 4 + rng.normal(0, .1, len(cal))}).to_parquet(ts / "us_tycr" / "us_tycr.parquet")
    root, supp = tmp_path / "x" / "erp3", tmp_path / "s"
    root.mkdir(parents=True)
    (supp / "series").mkdir(parents=True)
    cn = pd.DataFrame({"period_end": cal, "release_date": cal, "value": 3 + rng.normal(0, .05, len(cal))})
    cn[cn["period_end"] >= "2012"].to_parquet(supp / "series" / "cn_bond_10y.parquet")
    cn.rename(columns={"period_end": "date"})[["date", "value"]].to_parquet(root / "cn10_early.parquet")
    pd.DataFrame({"date": cal, "value": 6.5 + np.cumsum(rng.normal(0, .003, len(cal)))}).to_parquet(root / "fx.parquet")
    m = pd.period_range("2008-01", "2014-12", freq="M")
    pd.DataFrame({"month": m.astype(str), "balance": 15 * 1.01 ** np.arange(len(m)) * (1 + rng.normal(0, .002, len(m)))}).to_parquet(root / "credit.parquet")
    _shares([("B.SH", "2009-05-01", "2009-05-01", 200.0, 50.0, 0.0, 0.0)]).to_parquet(root / "shares.parquet")
    return tmp_path / "x", supp, ts


def test_daily_step_equals_full_run(world):
    """每天只重算最近一段，和整段重算逐值相同；算到哪天就是哪天。"""
    ex, supp, ts = world
    quiet = lambda *_: None  # noqa: E731
    E.build(ex, supp, ts, "2014-12-10", log=quiet)
    a = E.build(ex, supp, ts, "2014-12-31", log=quiet)
    step = pd.read_parquet(ex / "erp3" / "daily.parquet")
    b = E.build(ex, supp, ts, "2014-12-31", full=True, log=quiet)
    whole = pd.read_parquet(ex / "erp3" / "daily.parquet")
    assert a["redo_from"] == 2014 and b["redo_from"] == 2010
    pd.testing.assert_frame_equal(step, whole)
    q = E.series(ex)
    assert q.name == "MS-30-01" and q.index[-1] == D("2014-12-31") and q.dropna().between(0, 1).all() and q.notna().sum() > 900


def test_changed_rules_redo_everything(world, monkeypatch):
    ex, supp, ts = world
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    monkeypatch.setattr(E, "RULES", "别的版本")
    assert E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)["redo_from"] == 2010


def test_latest_day_borrows_us_quote_and_says_so(world):
    """最新一天的美国国债还没有：用上一个，us_date 写明；补上以后再算就变成当天的。"""
    ex, supp, ts = world
    p = ts / "us_tycr" / "us_tycr.parquet"
    us = pd.read_parquet(p)
    us[us["date"] < "20141231"].to_parquet(p)
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    r = pd.read_parquet(ex / "erp3" / "daily.parquet").iloc[-1]
    assert r["us_date"] == D("2014-12-30") and r["us10"] == us["y10"].iloc[-2] and pd.notna(r["q"])
    us.to_parquet(p)
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    assert pd.read_parquet(ex / "erp3" / "daily.parquet").iloc[-1]["us_date"] == D("2014-12-31")


def test_late_loan_report_uses_previous_month(world):
    ex, supp, ts = world
    p = ex / "erp3" / "credit.parquet"
    c = pd.read_parquet(p)
    c[c["month"] <= "2014-10"].to_parquet(p)
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    z = pd.read_parquet(ex / "erp3" / "daily.parquet")
    assert z.at[D("2014-12-31"), "loan_month"] == "2014-10" and pd.notna(z.at[D("2014-12-31"), "q"])
    c[c["month"] <= "2014-09"].to_parquet(p)
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    assert pd.isna(E.series(ex).iloc[-1])                                                          # 再久没有就不出读数


def test_compare_with_published():
    d = pd.bdate_range("2025-01-01", periods=4)
    c = E.compare(pd.Series([.1, .2, .3, .4], index=d), pd.Series([.1, .21, .35], index=d[:3]))
    assert c == {"n": 3, "first": "2025-01-01", "last": "2025-01-03", "mean": 2.0, "max": 5.0, "max_day": "2025-01-03"}
    assert E.compare(None, None) is None


# ---------------------------------------------------------------- 取数
NOV = ("三、前十一个月人民币贷款增加15.36万亿元11月末，本外币贷款余额275万亿元，同比增长6.3%。前十一个月人民币贷款增加15.36万亿元。分部门看，住户贷款增加5333亿元，其中，"
       "短期贷款减少7328亿元，中长期贷款增加1.27万亿元；企（事）业单位贷款增加14.4万亿元，其中，短期贷款增加4.44万亿元，中长期贷款增加8.49万亿元，票据融资增加1.31万亿元；"
       "非银行业金融机构贷款减少332亿元。")


def test_loan_flows_from_report_text():
    m = pd.Period("2025-11", freq="M")
    assert F.loan_flows(NOV, m) == {"household": pytest.approx(1.27), "corporate": pytest.approx(8.49)}
    down = NOV.replace("住户贷款增加5333亿元", "住户贷款减少2.0028万亿元").replace("中长期贷款增加1.27万亿元", "中长期贷款减少1.27万亿元")
    assert F.loan_flows(down, m)["household"] == pytest.approx(-1.27)


@pytest.mark.parametrize("a, b", [("前十一个月人民币贷款", "11月份人民币贷款"), ("中长期贷款增加8.49万亿元，", ""), ("短期贷款减少7328亿元", "短期贷款减少1328亿元")])
def test_loan_flows_refuses_to_guess(a, b):
    with pytest.raises(ValueError):
        F.loan_flows(NOV.replace(a, b), pd.Period("2025-11", freq="M"))


def test_credit_adds_missing_months_once(tmp_path, monkeypatch):
    m = pd.period_range("2024-12", "2025-10", freq="M").astype(str)
    pd.DataFrame({"month": m, "balance": np.linspace(171.0, 180.0, len(m)), "kind": "央行信贷收支表", "household": np.nan, "corporate": np.nan, "url": "u",
                  "fetched": "2025-12-01"}).to_parquet(tmp_path / "credit.parquet")
    asked = []
    monkeypatch.setattr(F, "find_report", lambda p: (asked.append(str(p)), ("https://x", NOV))[1])
    assert F.credit(tmp_path, tmp_path, D("2025-12-08"))["added"] == [] and asked == []             # 9 日以前不找
    assert F.credit(tmp_path, tmp_path, D("2025-12-15"))["added"] == ["2025-11"] and asked == ["2025-11"]
    r = pd.read_parquet(tmp_path / "credit.parquet").iloc[-1]
    assert r["balance"] == pytest.approx(171.0 + 1.27 + 8.49) and r["kind"] == "月报推算"
    F.credit(tmp_path, tmp_path, D("2025-12-31"))
    assert asked == ["2025-11"]                                                                   # 有了就不再取
    monkeypatch.setattr(F, "find_report", lambda p: ("", ""))
    assert F.credit(tmp_path, tmp_path, D("2026-01-12"))["waiting"] == ["2025-12"]
    with pytest.raises(ValueError, match="还没找到 2025-12"):
        F.credit(tmp_path, tmp_path, D("2026-01-20"))


def _page(cols: list[tuple]) -> bytes:
    lab = ["变动日期", "公告日期", "总股本", "流通H股", "流通B股", "限售B股"]
    tr = "".join(f"<tr><td>·{n}</td>" + "".join(f"<td>{c[i]}</td>" for c in cols) + "</tr>" for i, n in enumerate(lab))
    return f'<html><table id="other"><tr><td>x</td></tr></table><table id="StockStructureNewTable0"><thead><tr><th>股本结构</th></tr></thead>{tr}</table></html>'.encode("gb18030")


def test_parse_shares_page():
    d = F.parse_shares(_page([("20240601", "20240530", "1,000.5万股", "200 万股", "--", "--"), ("20200101", "20200102", "800万股", "--", "30万股", "5万股")]), "600000.SH")
    assert d["change"].tolist() == [D("2020-01-01"), D("2024-06-01")] and d["total"].tolist() == [800, 1000.5]
    assert d["h"].tolist() == [0, 200] and d["b"].tolist() == [30, 0] and d["locked_b"].tolist() == [5, 0]
    with pytest.raises(ValueError, match="单位"):
        F.parse_shares(_page([("20240601", "20240530", "1000股", "--", "--", "--")]), "600000.SH")
    with pytest.raises(ValueError, match="没有股本表"):
        F.parse_shares(b"<html></html>", "600000.SH")


def test_which_companies_to_refetch():
    have = _shares([("OLD.SH", "2020-01-01", "2020-01-01", 100.0, 1.0, 0.0, 0.0), ("MOVED.SH", "2020-01-01", "2020-01-01", 100.0, 1.0, 0.0, 0.0),
                    ("FINE.SH", "2020-01-01", "2020-01-01", 100.0, 1.0, 0.0, 0.0), ("DEAD.SH", "2020-01-01", "2020-01-01", 100.0, 1.0, 0.0, 0.0)])
    state = {"OLD.SH": "2026-10-01", "MOVED.SH": "2026-12-10", "FINE.SH": "2026-12-10"}
    now = pd.Series({"OLD.SH": 100.0, "MOVED.SH": 103.0, "FINE.SH": 100.2, "NEW.SH": 50.0})
    assert F.want_shares(have, state, {"NEW.SH", "FINE.SH"}, now, D("2026-12-22")) == ["NEW.SH", "MOVED.SH", "OLD.SH"]
    assert "FINE.SH" in F.want_shares(have, state, set(), now, D("2026-12-10") + (F.KEEP_DAYS + 1) * pd.Timedelta(days=1)) and F.KEEP_DAYS <= 30   # 没变动的也一个月轮一遍


def test_find_report_searches_titles_only(monkeypatch):
    """全文搜索按新旧排，隔两周就搜不到（2026-12-30 实测：7–10 月都找不到）。只搜标题；没有标准标题时认次月的转载，各省的、去年的、别的网站的不认。"""
    a = lambda t, u, d: {"title": t, "url": f"http://{u}", "date": d + " 10:00:00"}  # noqa: E731
    rows = [a("2025年11月金融统计数据报告", "forex.eastmoney.com/a/1.html", "2025-12-12"), a("江苏：前七个月人民币贷款增加2万亿元", "bank.eastmoney.com/a/js.html", "2025-08-20"),
            a("M2同比增长8.8％！央行发布7月金融统计数据报告", "finance.eastmoney.com/a/7.html", "2025-08-14"), a("央行发布7月金融统计数据报告", "finance.eastmoney.com/a/old.html", "2024-08-13"),
            a("2025年8月金融统计数据报告", "eastmoney.com.example.com/a.html", "2025-09-12"), a("2025年9月金融统计数据报告", "finance.eastmoney.com/a/9.html", "2025-10-15")]
    jul = NOV.replace("前十一个月", "前七个月")
    page = {"1": NOV, "js": jul, "7": "广义货币（M2）余额330万亿元。" + jul, "old": jul, "9": "中长期贷款的写法变了"}
    scope, opened = set(), []

    def fake(url, tries=3, **k):
        if url == F.SEARCH:
            q = json.loads(k["params"]["param"])["param"]["cmsArticleWebOld"]
            scope.add(q["searchScope"])
            return ("x(" + json.dumps({"result": {"cmsArticleWebOld": rows}}, ensure_ascii=False) + ")").encode()
        opened.append(url)
        return f"<p>{page[url.split('/')[-1][:-5]]}</p>".encode()
    monkeypatch.setattr(F, "get", fake)
    P = lambda x: pd.Period(x, freq="M")  # noqa: E731
    assert F.find_report(P("2025-11")) == ("https://forex.eastmoney.com/a/1.html", NOV)
    assert F.find_report(P("2025-07"))[0] == "https://finance.eastmoney.com/a/7.html"
    assert F.find_report(P("2025-08")) == ("", "") and scope == {"title"} and not any("example" in u or "old" in u for u in opened)
    assert F.find_report(P("2025-09"))[1] == "中长期贷款的写法变了"                       # 标准报告认不出来：交回去，让解析报错，不当没找到


def test_credit_catches_up_after_a_gap(tmp_path, monkeypatch):
    """断了几个月：一次补齐；中间有一个月找不到就停在它前面，不跳过去。"""
    m = pd.period_range("2024-12", "2025-08", freq="M").astype(str)
    pd.DataFrame({"month": m, "balance": np.linspace(171.0, 179.0, len(m)), "kind": "央行信贷收支表", "household": np.nan, "corporate": np.nan, "url": "u",
                  "fetched": "2025-09-15"}).to_parquet(tmp_path / "credit.parquet")
    text = {"2025-09": NOV.replace("前十一个月", "前三季度"), "2025-10": NOV.replace("前十一个月", "前十个月"), "2025-11": NOV}
    monkeypatch.setattr(F, "find_report", lambda p: ("https://x", text[str(p)]))
    assert F.credit(tmp_path, tmp_path, D("2025-12-29"))["added"] == ["2025-09", "2025-10", "2025-11"]


# ---------------------------------------------------------------- 每日汇率
def _sina(days, v):
    return ('/*x*/\nvar _x=("' + "|".join(f"{d.date()},{x:.4f},{x - .01:.4f},{x + .01:.4f},{x:.4f}," for d, x in zip(days, v)) + '");').encode()


def test_daily_fx_is_checked_against_the_fed(tmp_path, monkeypatch):
    days = pd.bdate_range("2026-01-01", "2026-12-29")
    v = np.linspace(7.0, 6.7, len(days))
    pd.DataFrame({"date": days[:-3], "value": v[:-3]}).to_parquet(tmp_path / "fx.parquet")
    monkeypatch.setattr(F, "get", lambda *a, **k: _sina(days, v + .001))
    r = F.fx_daily(tmp_path, tmp_path, D("2026-12-28"))
    d = pd.read_parquet(tmp_path / "fx_daily.parquet")
    assert r["last"] == "2026-12-28" and d["date"].iloc[-1] == D("2026-12-28") and d["value"].iloc[-1] == pytest.approx(v[-2] + .001, abs=1e-4)   # 截止日以后的不要；取收盘
    monkeypatch.setattr(F, "get", lambda *a, **k: _sina(days, v * 1.02))                     # 换了口径（例如中间价）：不收，留着旧的
    with pytest.raises(ValueError, match="对不上"):
        F.fx_daily(tmp_path, tmp_path, D("2026-12-29"))
    assert pd.read_parquet(tmp_path / "fx_daily.parquet")["date"].iloc[-1] == D("2026-12-28")


def test_daily_fx_only_fills_after_the_fed_stops(world):
    """每日汇率只补美联储还没公布的那几天，公布以后换回美联储的；历史一格不动。"""
    ex, supp, ts = world
    p = ex / "erp3" / "fx.parquet"
    fed = pd.read_parquet(p)
    fed[fed["date"] <= "2014-12-24"].to_parquet(p)
    fed.assign(value=fed["value"] + .5).to_parquet(ex / "erp3" / "fx_daily.parquet")
    E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    z = pd.read_parquet(ex / "erp3" / "daily.parquet")
    old, new = z.loc[:"2014-12-24"], z.loc["2014-12-25":]
    f = fed.set_index("date")["value"]
    assert np.allclose(old["fx"], f.reindex(old.index)) and np.allclose(new["fx"], f.reindex(new.index) + .5)
    assert not old["fx_tmp"].any() and new["fx_tmp"].all() and new["fx_date"].iloc[-1] == D("2014-12-31")
    fed.to_parquet(p)
    i = E.build(ex, supp, ts, "2014-12-31", log=lambda *_: None)
    z = pd.read_parquet(ex / "erp3" / "daily.parquet")
    assert z["fx"].iloc[-1] == pytest.approx(f.iloc[-1]) and not z["fx_tmp"].any() and i["fx_last"] == "2014-12-31"


# ---------------------------------------------------------------- 每项用的是哪天的数
def test_used_tells_borrowed_from_stopped():
    days = pd.bdate_range("2026-11-02", "2026-12-29")
    r = {"cn_date": D("2026-12-29"), "us_date": D("2026-12-28"), "fx_date": D("2026-12-29"), "loan_month": "2026-11", "fx_tmp": True}
    of = lambda **k: {x["k"]: (x["d"], x["st"]) for x in E.used({**r, **k}, D("2026-12-29"), days)}  # noqa: E731
    assert of() == {"cn10": ("12-29", 0), "us10": ("12-28", 1), "fx": ("12-29", 0), "loan": ("11 月", 0)}
    assert of(us_date=D("2026-12-25"))["us10"] == ("12-25", 1)              # 美国放一天假：还算正常
    assert of(us_date=D("2026-12-24"))["us10"] == ("12-24", 2)              # 再久就是停了
    assert of(fx_date=D("2026-12-24"))["fx"] == ("12-24", 2) and of(cn_date=D("2026-12-28"))["cn10"] == ("12-28", 1)
    assert of(loan_month="2026-10")["loan"] == ("10 月", 2)                 # 过了 20 日还在用再上一个月的
    assert of(us_date=pd.NaT)["us10"] == ("", 2)
    early = E.used({**r, "loan_month": "2026-10"}, D("2026-12-16"), days)    # 15 日刚过，月报晚几天是常事
    assert next(x for x in early if x["k"] == "loan")["st"] == 1


def test_seed_and_status_table_agree():
    """详情页写的公式和程序里的常数一致。"""
    from mstate.lib import catalog as C
    it = next(x for x in C.items() if x["code"] == E.CODE)
    f = it["formula"]
    assert f"Q{E.N_SPREAD}(" in f and f"Q{E.N_FX}(EMA{E.EMA}(" in f and f"{E.K_LOAN:.2f} × Δg" in f and f"w = {E.W0:.2f} + {E.W1:.2f}" in f
    assert it["formula_p01"].startswith("(ERP_t") and json.dumps(it, ensure_ascii=False)
