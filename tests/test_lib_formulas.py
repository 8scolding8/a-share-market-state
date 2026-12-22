"""三级指标库的公式单测：用构造的小数据，结果与手算对照（计划验收「每类公式用构造数据单测」的不依赖个股面板的部分）。"""
import math

import numpy as np
import pandas as pd
import pytest

from mstate.lib import compute as CP
from mstate.lib import evidence as EV
from mstate.lib import extra as X
from mstate.lib.iv import iv30


# ---------------------------------------------------------------------- 日历
def test_nth_weekday_and_roll():
    assert str(X.nth_weekday(2024, 1, 2, 4)) == "2024-01-24"      # 期权到期：第四个星期三
    assert str(X.nth_weekday(2024, 2, 2, 4)) == "2024-02-28"
    assert str(X.nth_weekday(2024, 1, 4, 3)) == "2024-01-19"      # 期指到期：第三个星期五
    cal = pd.DatetimeIndex(["2024-02-08", "2024-02-19", "2024-02-20"])   # 春节休市
    assert X.roll_to_trading(X.nth_weekday(2024, 2, 4, 2), cal) == pd.Timestamp("2024-02-19")


# ---------------------------------------------------------------------- MS-15 30 日平值 IV
def _risk(rows):
    x = pd.DataFrame(rows, columns=["date", "ym", "strike", "cp", "iv"])
    x["date"] = pd.to_datetime(x["date"])
    x["under"] = "510050"
    return x


@pytest.fixture(scope="module")
def ivcase():
    cal = pd.bdate_range("2024-01-02", "2024-03-29")
    spot = pd.Series(2.5, index=cal)
    spot[pd.Timestamp("2024-01-11")] = 2.475
    rows = [
        # 01-10：近月 T1 = 14、次月 T2 = 49，插值
        ("2024-01-10", 202401, 2.45, "C", .30), ("2024-01-10", 202401, 2.50, "C", .20), ("2024-01-10", 202401, 2.50, "P", .22),
        ("2024-01-10", 202401, 2.55, "P", .40), ("2024-01-10", 202402, 2.50, "C", .24), ("2024-01-10", 202402, 2.50, "P", .26),
        ("2024-01-10", 202402, 2.60, "C", .50),
        # 01-11：收盘 2.475 与 2.45、2.50 等距，取两档平均
        ("2024-01-11", 202401, 2.45, "C", .20), ("2024-01-11", 202401, 2.45, "P", .20), ("2024-01-11", 202401, 2.50, "C", .22),
        ("2024-01-11", 202401, 2.50, "P", .24), ("2024-01-11", 202402, 2.45, "C", .26), ("2024-01-11", 202402, 2.50, "P", .28),
        # 01-19：近月只剩 5 天，改用次月（T = 40 ≥ 30，不插值）
        ("2024-01-19", 202401, 2.50, "C", .90), ("2024-01-19", 202402, 2.50, "C", .23), ("2024-01-19", 202402, 2.50, "P", .25),
        ("2024-01-19", 202403, 2.50, "C", .30),
    ]
    return iv30(_risk(rows), "510050", spot, cal)


def test_iv30_interpolates_near_and_next(ivcase):
    r = ivcase.loc["2024-01-10"]
    assert (r["T1"], r["T2"]) == (14, 49)
    assert r["s1"] == pytest.approx(.21) and r["s2"] == pytest.approx(.25)
    w = (49 - 30) / (49 - 14)
    assert r["iv30"] == pytest.approx(math.sqrt((w * .21 ** 2 * 14 + (1 - w) * .25 ** 2 * 49) / 30))


def test_iv30_equidistant_strikes_average(ivcase):
    r = ivcase.loc["2024-01-11"]
    assert r["s1"] == pytest.approx((.20 + .23) / 2) and r["s2"] == pytest.approx(.27)
    w = (48 - 30) / (48 - 13)
    assert r["iv30"] == pytest.approx(math.sqrt((w * r["s1"] ** 2 * 13 + (1 - w) * r["s2"] ** 2 * 48) / 30))


def test_iv30_skips_expiring_month(ivcase):
    r = ivcase.loc["2024-01-19"]
    assert r["T1"] == 40 and r["iv30"] == pytest.approx(.24)
    assert ivcase["iv30"].notna().sum() == 3                      # 没有数据的日子为空，不补


# ---------------------------------------------------------------------- 历史证据
def test_wilson_interval():
    lo, hi = EV.wilson(7, 10)
    assert lo == pytest.approx(0.3968, abs=1e-4) and hi == pytest.approx(0.8922, abs=1e-4)
    assert EV.wilson(0, 0) == (None, None)


def test_episode_count_gap():
    m = np.zeros(30, bool)
    m[[0, 10]] = True
    assert EV.episode_count(m) == 1                                # 相隔 10 个交易日：同一次
    m[[21]] = True
    assert EV.episode_count(m) == 2                                # 相隔 11 个交易日：新的一次
    assert EV.episode_count(np.zeros(5, bool)) == 0


def test_bucket_edges():
    b = EV.bucketize(pd.Series([0.0, 0.049, 0.05, 0.2, 0.5, 0.9499, 0.95, 1.0, np.nan]))
    assert b.iloc[:8].tolist() == [0, 0, 1, 2, 3, 5, 6, 6] and math.isnan(b.iloc[8])


def test_forward_return_enters_next_close():
    c = pd.Series([100.0, 110, 99, 121, 130], index=pd.bdate_range("2024-01-01", periods=5))
    p = EV.target_paths(c, horizons=[2])[2]
    assert p["fwd"].iloc[0] == pytest.approx(121 / 110 - 1)      # T 日信号，T+1 收盘买，持有 2 日
    assert p["mae"].iloc[0] == pytest.approx(99 / 110 - 1)        # 持有期内最低收盘
    assert p["fwd"].iloc[2:].isna().all()                          # 未来不够 2 日的不算


def test_spec_kinds():
    idx = pd.bdate_range("2020-01-01", periods=300)
    lab = pd.Series(np.tile([-1.0, 0.0, 1.0], 100), index=idx)
    sp = EV.spec_for("MS-02-01", lab, None)
    assert sp["kind"] == "label" and sp["b"].iloc[:3].tolist() == [0, 1, 2] and sp["labels"] == ["空头排列", "其他", "多头排列"]
    z = pd.Series(np.tile([-2.0, -1.0, 0.0, 1.0, 2.0], 60), index=idx)
    q = pd.Series(np.tile([0.01, 0.1, 0.5, 0.9, 0.99], 60), index=idx)
    sq = EV.spec_for("MS-30-01", q, None)                          # 12-10 起是兴证 3.0 分位数：按取值落在 7 档
    assert sq["kind"] == "value" and sq["b"].iloc[:5].tolist() == [0, 1, 3, 5, 6] and sq["labels"] == EV.VALUE_CN
    assert EV.spec_for("MS-08-01", z, None) is None                # 累计线不做统计
    assert EV.spec_for("MS-01-01", z.iloc[:200], z.iloc[:200]) is None   # 不足 250 天
    etf = pd.Series(np.tile([-3e8, 0.0, 5e8], 100), index=idx)
    assert EV.spec_for("OS-07-01", etf, None)["b"].iloc[:3].tolist() == [0, 1, 2]   # 净申赎按正负号


def test_dir_check():
    assert EV.dir_check({"ic": 0.1, "p_adj": 0.01}, None) == "无预设方向"
    assert EV.dir_check({"ic": None, "p_adj": None}, 1) == "—"
    assert EV.dir_check({"ic": 0.1, "p_adj": 0.5}, 1) == "一致"
    assert EV.dir_check({"ic": -0.1, "p_adj": 0.05}, 1) == "相反·存疑"
    assert EV.dir_check({"ic": -0.1, "p_adj": 0.5}, 1) == "相反·不显著"


def test_now_state_drops_stale_bucket():
    idx = pd.bdate_range("2026-01-01", "2026-12-01")
    b = pd.Series(np.nan, index=idx)
    b[:"2026-07-01"] = 2.0
    o = {"spec": {"b": b}, "res": {"WA": {20: {"buckets": [{"label": str(k), "n": 5, "ep": 3, "enough": True} for k in range(7)],
                                                "base": {"win": .5, "median": 0.0}, "stars": 1}}}}
    assert EV.now_state(o, idx[-1]) == {"bucket": None}           # 最后一档早于截止日 120 天以上
    b["2026-11-20"] = 6.0
    s = EV.now_state(o, idx[-1])
    assert s["bucket"] == 6 and s["asof"] == "2026-11-20" and s["base_win"] == .5


# ---------------------------------------------------------------------- 计算用小工具
def test_label_blanks_when_input_missing():
    a = pd.Series([1.0, 2.0, np.nan])
    v = CP._label(np.array([True, False, True]), a)
    assert v.iloc[0] == 1.0 and v.iloc[1] == 0.0 and math.isnan(v.iloc[2])


def test_avg_pair_corr_matches_numpy():
    rng = np.random.default_rng(1)
    r = pd.DataFrame(rng.normal(size=(40, 3)), columns=list("abc"))
    got = CP._avg_pair_corr(r, 20).iloc[-1]
    w = r.iloc[-20:].to_numpy()
    cm = np.corrcoef(w.T)
    assert got == pytest.approx(np.mean([cm[0, 1], cm[0, 2], cm[1, 2]]))
    assert CP._avg_pair_corr(r, 20).iloc[:19].isna().all()


def test_corr_with_matches_numpy():
    rng = np.random.default_rng(2)
    ret = rng.normal(size=(25, 40))
    ref = rng.normal(size=25)
    member = np.ones((25, 40), bool)
    got = CP._corr_with(ret, member, ref, 20)
    want = np.mean([np.corrcoef(ret[5:, j], ref[5:])[0, 1] for j in range(40)])
    assert got[-1] == pytest.approx(want) and np.isnan(got[:19]).all()


def test_xs_std_trims_tails():
    r = np.array([[0.01 * i for i in range(100)] + [9.0]])
    member = np.ones_like(r, bool)
    x = r[0]
    lo, hi = np.percentile(x, 1), np.percentile(x, 99)
    assert CP._xs_std(r, member)[0] == pytest.approx(np.std(np.clip(x, lo, hi)))


# ---------------------------------------------------------------------- MS-24 ETF 净申购、MS-14 PCR、MS-16 基差
def test_etf_daily_flow(tmp_path):
    d = tmp_path / "etf-ms24"
    d.mkdir()
    cal = pd.bdate_range("2024-03-04", periods=5)
    sh = pd.DataFrame({"510300": [100.0, 110, 105], "159919": [100.0, 200, 210]}, index=cal[:3])
    px = pd.DataFrame({"510300": [1.0, 1.1, 1.2], "159919": [2.0, 1.0, 1.0]}, index=cal[:3])
    sh.to_parquet(d / "shares.parquet")
    px.to_parquet(d / "close.parquet")
    pd.DataFrame({"code": ["510300", "159919"]}).to_csv(d / "universe.csv", index=False)
    f, info = X.etf_daily_flow(tmp_path, cal)
    # 份额日 d1：510300 +10 份 × 1.1；159919 是 1 拆 2（份额翻倍、价格减半），不计。按公布日（下一个交易日）入账
    assert f[cal[2]] == pytest.approx(11.0)
    assert f[cal[3]] == pytest.approx(-5 * 1.2 + 10 * 1.0)
    assert math.isnan(f[cal[0]]) and math.isnan(f[cal[1]])
    assert info["splits_excluded"] == [("159919", str(cal[1].date()))]
    f2, _ = X.etf_daily_flow(tmp_path, cal, ["510300"])
    assert f2[cal[3]] == pytest.approx(-6.0)


def test_option_pcr(tmp_path):
    d = tmp_path / "lib-extra" / "raw"
    d.mkdir(parents=True)
    cols = ["date", "合约标的代码", "认购成交量", "认沽成交量", "未平仓认购合约数", "未平仓认沽合约数"]
    pd.DataFrame([["2024-03-04", "510050", "1,000", "800", "5,000", "4,000"], ["2024-03-04", "510300", "2,000", "1,400", "6,000", "6,600"],
                  ["2024-03-04", "510500", "9,999", "1", "1", "1"]], columns=cols).to_parquet(d / "opt_stats_sse_2024.parquet")
    pd.DataFrame([["2024-03-04", "159919", "1,000", "1,000", "2,000", "2,400"]], columns=cols).to_parquet(d / "opt_stats_szse_2024.parquet")
    cal = pd.bdate_range("2024-03-04", periods=2)
    o = X.option_pcr(tmp_path, cal)
    assert o.loc[cal[0], "MS-14-01"] == pytest.approx((800 + 1400 + 1000) / (1000 + 2000 + 1000))   # 510500 不在 P0-1 的范围
    assert o.loc[cal[0], "MS-14-04"] == pytest.approx((4000 + 6600 + 2400) / (5000 + 6000 + 2000))
    assert o.loc[cal[0], "n_under"] == 3 and math.isnan(o.loc[cal[1], "MS-14-01"])


def test_futures_basis(tmp_path):
    d = tmp_path / "lib-extra" / "raw"
    d.mkdir(parents=True)
    pd.DataFrame({"date": ["2024-01-10", "2024-01-10", "2024-01-15", "2024-01-15"], "symbol": ["IF2401", "IF2402", "if2401", "IF2402"],
                  "close": [3290.0, 3300.0, 3295.0, 3280.0]}).to_parquet(d / "cffex_2024.parquet")
    cal = pd.bdate_range("2024-01-02", "2024-02-29")
    S = pd.Series(3300.0, index=cal)
    b, info = X.futures_basis(tmp_path, cal, {"000300": S, "000016": S, "000905": S, "000852": S})
    # 01-10：IF2401 距到期 9 天 ≥ 7，用近月；01-15：近月只剩 4 天，换 IF2402（到期 02-16，32 天）
    assert b.loc["2024-01-10", "B_IF"] == pytest.approx((3290 / 3300 - 1) * 365 / 9)
    assert b.loc["2024-01-15", "B_IF"] == pytest.approx((3280 / 3300 - 1) * 365 / 32)
    assert "B_IH" not in b and info["IF"]["first"] == "2024-01-10"


def test_fill_gaps_only_when_sources_agree():
    idx = pd.bdate_range("2024-01-01", periods=6)
    main = pd.DataFrame({"A": [1.0, 2.0, np.nan, np.nan, 5.0, 6.0], "B": [1.0, 1.0, 1.0, 1.0, 1.0, 1.0]}, index=idx)
    alt = pd.DataFrame({"A": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]}, index=idx)
    out, info = CP._fill_gaps(main, alt)
    assert info["applied"] and info["filled"] == {"A": 2} and info["max_rel_diff"] == 0
    assert out["A"].tolist() == [1, 2, 3, 4, 5, 6] and out["B"].tolist() == [1] * 6
    # 重叠日对不上（差 1%）：整份不补，原表不动
    out2, info2 = CP._fill_gaps(main, alt * 1.01)
    assert not info2["applied"] and out2["A"].isna().sum() == 2
    # 没有另一份数据
    out3, info3 = CP._fill_gaps(main, pd.DataFrame())
    assert not info3["applied"] and out3 is main


def test_style_block_does_not_bridge_gaps():
    cal = pd.bdate_range("2024-01-01", periods=60)
    rng = np.random.default_rng(1)
    c = pd.DataFrame(100 * np.exp(np.cumsum(rng.normal(0, 0.01, (60, 3)), axis=0)), index=cal, columns=list("abc"))
    g = c.copy()
    g.iloc[30:33] = np.nan            # 数据源缺 3 天
    corr, frac = CP._style_corr_breadth(g, 20)
    # 缺口后第一天的日收益记空，不拿跨 4 天的涨跌冒充一天：含缺口的窗口一律为空
    assert corr.iloc[30:53].isna().all() and corr.iloc[53:].notna().all()
    full, _ = CP._style_corr_breadth(c, 20)
    assert np.allclose(corr.iloc[53:], full.iloc[53:])
    assert np.allclose(corr.iloc[20:30], full.iloc[20:30])
    # 20 日涨跌：两端任一天缺就记空
    assert frac.iloc[30:33].isna().all() and frac.iloc[50:53].isna().all() and frac.iloc[33:50].notna().all()


def _fetch_lib_module():
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "scripts" / "fetch_lib.py"
    spec = importlib.util.spec_from_file_location("fetch_lib_t", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_day_loop_keeps_source_date_column_and_records_failures(tmp_path):
    """中金所的表自带 date 列：12-08 之前插列报错让主循环退出、空等全部请求做完（两次「卡住」的原因）。"""
    m = _fetch_lib_module()
    days = list(pd.bdate_range("2024-01-02", periods=5))

    def fetch(t):
        if t.day == 4:
            raise RuntimeError("boom")
        return pd.DataFrame({"symbol": ["IF2401"], "date": [t.strftime("%Y%m%d")], "close": ["3300"]})

    m.retry.__kwdefaults__ = {"tries": 1, "wait": 0.0}   # 测试里不重试、不等待
    m.day_loop(tmp_path, "t", days, fetch, sleep=0, workers=2)
    x = pd.read_parquet(tmp_path / "raw" / "t_2024.parquet")
    assert len(x) == 4 and pd.api.types.is_datetime64_any_dtype(x["date"]) and "src_date" in x
    import json
    done = json.loads((tmp_path / "raw" / "t_done.json").read_text("utf-8"))
    assert len(done["ok"]) == 4 and done["failed"] == ["2024-01-04"]


# ---------------------------------------------------------------------- 中证风格指数：官网晚给的日子用 tushare 补
def test_csi_style_fills_days_the_official_site_has_not_given(tmp_path, monkeypatch):
    monkeypatch.delenv("MSTATE_OLD_EXTRA", raising=False)
    raw, ts = tmp_path / "lib-extra" / "raw", tmp_path / "p2-raw" / "tushare"
    for d in (raw, ts / "trade_cal", ts / "index_daily"):
        d.mkdir(parents=True)
    days = ["2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"]
    rows = [{"日期": d, "code": "932430", "收盘": f"{v}"} for d, v in zip(days, (10.0, 10.1, 10.2, 10.3))]
    rows += [{"日期": d, "code": "000922", "收盘": f"{v}"} for d, v in zip(days[:2], (20.0, 20.1))]      # 这只官网只给到 12-18
    pd.DataFrame(rows).to_parquet(raw / "csi_style.parquet", index=False)
    pd.DataFrame({"ts_code": "000922.CSI", "trade_date": ["20261216", "20261217", "20261218", "20261221", "20261222"],
                  "close": [19.9, 99.0, 99.0, 20.2049, 20.3051]}).to_parquet(ts / "index_daily" / "000922_CSI.parquet", index=False)
    w = X.csi_style(tmp_path)
    assert [str(d.date()) for d in w.index] == days                           # 官网第一天以前的不补
    assert w["000922"].tolist() == [20.0, 20.1, 20.2, 20.31]                  # 官网有的不动，没有的补上并取两位
    assert w["932430"].tolist() == [10.0, 10.1, 10.2, 10.3]                   # tushare 没有这只的文件：照旧
    monkeypatch.setenv("MSTATE_OLD_EXTRA", "1")
    assert X.csi_style(tmp_path)["000922"].isna().sum() == 2                  # 对账用的旧读法不补
