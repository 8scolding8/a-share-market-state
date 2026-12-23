"""一致预期净利润和 MS-31-01 动态EP−十年国债（mstate/lib/consensus.py）：手算例子、和逐日笨算法对账、真实结果按定义重算。"""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.lib import consensus as CF

D = pd.Timestamp


def _raw(rows):
    return pd.DataFrame(rows, columns=["ts_code", "report_date", "org_name", "quarter", "np"])


def _x(rows, a="2019-01-01", b="2026-12-31"):
    return CF.clean(_raw(rows), D(a), D(b))


def test_hand_example():
    """两家券商，一家后来改了数；11 月 m = 1，12 月 m = 0，1 月 m = 11。"""
    x = _x([("000001.SZ", "20251103", "A", "2025Q4", 100), ("000001.SZ", "20251103", "A", "2026Q4", 200),
            ("000001.SZ", "20251105", "B", "2025Q4", 140), ("000001.SZ", "20251105", "B", "2026Q4", 300),
            ("000001.SZ", "20251110", "A", "2026Q4", 240), ("000001.SZ", "20251110", "A", "2027Q4", 500),
            ("000001.SZ", "20251110", "A", "2026Q2", 9999)])       # 半年的预测不要
    dates = pd.DatetimeIndex(["2025-11-05", "2025-11-06", "2025-11-10", "2025-11-13", "2025-12-31", "2026-01-05", "2026-02-02"])
    e = CF.forward_profit(x, dates, pd.Index(["000001", "600000"]))
    w = lambda m, a, b: (m / 12 * a + (1 - m / 12) * b) * 1e4
    want = [np.nan,                    # 11-03 的研报第 3 天（11-06）才算已有
            w(1, 100, 200), w(1, 120, 250), w(1, 120, 270), w(0, 120, 270), w(11, 270, 500), w(10, 270, 500)]
    np.testing.assert_allclose(e[:, 0], want)
    assert np.isnan(e[:, 1]).all()


def test_forecast_expires_after_180_days():
    x = _x([("000001.SZ", "20250301", "A", f"{y}Q4", 100) for y in (2025, 2026)])
    dates = pd.DatetimeIndex(["2025-03-03", "2025-03-04", "2025-08-30", "2025-08-31"])
    e = CF.forward_profit(x, dates, pd.Index(["000001"]))[:, 0]
    assert np.isnan(e).tolist() == [True, False, False, True]


def _slow(x, dates, codes):
    """逐日逐股按定义算，不用区间技巧。"""
    out = np.full((len(dates), len(codes)), np.nan)
    for i, t in enumerate(dates):
        u = x[(x["eff"] <= t) & (x["eff"] > t - pd.Timedelta(days=CF.VALID_DAYS))].sort_values("eff").groupby(["code", "fy", "org"])["v"].last()
        md = u.groupby(level=["code", "fy"]).median()
        for j, c in enumerate(codes):
            a, b = md.get((c, t.year)), md.get((c, t.year + 1))
            if a is not None and b is not None:
                m = 12 - t.month
                out[i, j] = (m / 12 * a + (1 - m / 12) * b) * 1e4
    return out


def _random(seed=7, n=900):
    r = np.random.default_rng(seed)
    day = pd.to_datetime("2023-01-01") + pd.to_timedelta(r.integers(0, 1000, n), unit="D")
    fy = day.year + r.integers(0, 3, n)
    return _raw(list(zip(r.choice(["000001.SZ", "600000.SH", "300001.SZ"], n), day.strftime("%Y%m%d"), r.choice(list("ABCDE"), n),
                         [f"{y}Q4" for y in fy], r.normal(100, 60, n).round(1))))


def test_matches_slow_definition_and_window_start_does_not_matter():
    raw, codes = _random(), pd.Index(["000001", "300001", "600000"])
    dates = pd.bdate_range("2023-02-01", "2025-09-30")
    x = CF.clean(raw, D("2022-01-01"), dates[-1])
    e = CF.forward_profit(x, dates, codes)
    np.testing.assert_allclose(e, _slow(x, dates, codes), rtol=1e-12)
    assert np.isfinite(e).mean() > .5
    late = dates[dates >= "2024-07-01"]                              # 只算最近一段（增量）和整段逐值相同，研报顺序打乱也一样
    first = late[0] - pd.Timedelta(days=CF.VALID_DAYS + CF.LAG_DAYS + 1)
    np.testing.assert_array_equal(CF.forward_profit(CF.clean(raw.sample(frac=1, random_state=1), first, late[-1]), late, codes), e[-len(late):])


def test_no_value_when_cover_is_thin_or_forecasts_stop():
    x = _x([(c, d, "A", f"{y}Q4", 10) for c in ("000001.SZ", "600000.SH") for d in ("20250303",) for y in (2025, 2026)])
    dates, codes = pd.DatetimeIndex(["2025-03-10", "2025-04-04", "2025-04-07"]), pd.Index(["000001", "000002", "600000"])
    ua = np.ones((3, 3), bool)
    mv = np.array([[3e6, 1e6, 4e6]] * 3)
    r = CF.pe_block(x, dates, codes, mv, ua)
    assert abs(r["pe"].iloc[0] - 7e6 / 2e5) < 1e-9 and r["n"].iloc[0] == 2 and abs(r["cover"].iloc[0] - 7 / 8) < 1e-12
    assert np.isfinite(r["pe"].iloc[1]) and np.isnan(r["pe"].iloc[2])               # 3-06 起可用，满 30 天还算，第 32 天不出值
    thin = CF.pe_block(x, dates, codes, np.array([[3e6, 9e6, 4e6]] * 3), ua)
    assert thin["pe"].isna().all()                                                  # 有预测的只占市值 44%
    out = CF.pe_block(x, dates, codes, mv, ua & [True, True, False])
    assert abs(out["pe"].iloc[0] - 3e6 / 1e5) < 1e-9                                # 当天不交易的不计入


DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
RC = Path(os.environ.get("MSTATE_EXTRA", "~/data")).expanduser() / "p2-raw" / "tushare"


@pytest.mark.skipif(not (DER / CF.FILE).is_file() or CF.folder(RC) is None, reason="本机没有指标库结果或券商预测数据")
def test_real_values_by_definition():
    """真实结果：最近一天按定义从原始层重算（不经过本模块的算法），和已存的一致；指标 = 100 ÷ 动态市盈率 − 10 年国债。"""
    val, pe = pd.read_parquet(DER / "lib_values.parquet"), pd.read_parquet(DER / CF.FILE)
    t = val.index[-1]
    assert pe.index[-1] == t and pe["pe"].notna().all() and pe.index[0].year == 2010
    r = pd.concat([pd.read_parquet(p) for y in (t.year - 1, t.year) if (p := RC / "report_rc" / f"report_rc_{y}.parquet").is_file()])
    r = r[r["quarter"].isin([f"{t.year}Q4", f"{t.year + 1}Q4"]) & r["np"].notna()]
    day = pd.to_datetime(r["report_date"].astype(str))
    r = r[(day <= t - pd.Timedelta(days=3)) & (day > t - pd.Timedelta(days=183))]
    v = r.groupby(["ts_code", "quarter", "org_name", "report_date"])["np"].mean().groupby(level=[0, 1, 2]).last().groupby(level=[0, 1]).median().unstack()
    m = 12 - t.month
    e = (m / 12 * v[f"{t.year}Q4"] + (1 - m / 12) * v[f"{t.year + 1}Q4"]).dropna()
    b = pd.read_parquet(RC / "daily_basic" / f"daily_basic_{t.year}.parquet", columns=["ts_code", "trade_date", "total_mv"])
    q = pd.read_parquet(RC / "daily" / f"daily_{t.year}.parquet", columns=["ts_code", "trade_date", "amount"])
    ymd = t.strftime("%Y%m%d")
    on = set(q.loc[(q["trade_date"].astype(str) == ymd) & (q["amount"] > 0), "ts_code"])
    mv = b[b["trade_date"].astype(str) == ymd].set_index("ts_code")["total_mv"]
    e = e[[c for c in e.index if c in on and c in mv.index and not c.endswith(".BJ")]]
    want = float(mv[e.index].sum() / e.sum())
    assert abs(pe["pe"].iloc[-1] / want - 1) < 1e-6 and int(pe["n"].iloc[-1]) == len(e)
    y10 = 100 / val["PE_CSI"] - val["MS-29-01"]
    got = (100 / val[CF.PE] - y10).dropna()
    np.testing.assert_allclose(val.loc[got.index, CF.CODE], got, atol=1e-9)
    ev = json.loads((DER / "lib_eval.json").read_text("utf-8"))["indicators"]
    assert CF.CODE in ev
