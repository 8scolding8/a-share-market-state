import numpy as np
import pandas as pd
import pytest

from mstate.config import load_params
from mstate.inputs import _avg_corr, _listed_days, add_trend, limit_pct, round_cents


def test_importing_mstate_turns_off_numexpr():
    """pandas 把超过 100 万个元素的运算交给 numexpr 多线程算，12-09 实测偶尔算错（见 mstate/__init__.py），
    导入 mstate 就应关掉。"""
    assert pd.get_option("compute.use_numexpr") is False


class _FakeData:
    def __init__(self, wa):
        self.wa = wa

    def bars(self, code):
        assert code == "000985"
        return pd.DataFrame({"close": self.wa})


def _trend_inputs(T=120, pre=40, seed=5):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2020-01-01", periods=T + pre)
    wa = pd.Series(3000 * np.exp(np.cumsum(rng.normal(0, 0.01, T + pre))), index=idx)
    ind = pd.DataFrame(index=idx[pre:])               # 指标表从 pre 天之后开始，加权全A 有更早的历史
    ind["EW"] = 1000 * np.exp(np.cumsum(rng.normal(0, 0.012, T)))
    ind["MS-05-01"] = 0.5
    ind["MS-01-02"] = 123.0                           # 已有的列不动
    return wa, ind


def test_add_trend_formulas_20d():
    """趋势分 20 日线（经理 12-09 通知，用户 12-09 定 20 / 5 / [20]）要用的列，公式同 P0-1：
    偏离 = X ÷ MA20 − 1；斜率 = MA20_t ÷ MA20_{t−5} − 1；涨跌幅 = X_t ÷ X_{t−20} − 1。加权全A 用指标表起点前的历史。"""
    p = load_params()
    wa, ind = _trend_inputs()
    out = add_trend(ind.copy(), _FakeData(wa), p)
    ew = ind["EW"]
    for side, x, dev, sl, ret in (("WA", wa, "MS-01-01", "TS-WA-20-5", "OS-01-05"), ("EW", ew, "MS-01-05", "TS-EW-20-5", "OS-01-06")):
        ma = x.rolling(20).mean()
        exp = {dev: x / ma - 1, sl: ma / ma.shift(5) - 1, ret: x / x.shift(20) - 1}
        for c, e in exp.items():
            got, want = out[c], e.reindex(ind.index)
            assert np.allclose(got.to_numpy(), want.to_numpy(), equal_nan=True, rtol=0, atol=1e-12), c
    assert out["MS-01-01"].notna().all()               # 加权全A 有前 40 天历史：第一天就有 20 日线
    assert out["MS-01-05"].iloc[:19].isna().all() and out["MS-01-05"].iloc[19:].notna().all()
    assert (out["MS-01-02"] == 123.0).all()
    # 截掉后面的日子不改变前面的值（不带未来信息）
    cut = add_trend(ind.iloc[:80].copy(), _FakeData(wa.iloc[:120]), p)
    for c in ("MS-01-01", "MS-01-05", "TS-WA-20-5", "TS-EW-20-5", "OS-01-05", "OS-01-06"):
        assert np.allclose(cut[c].to_numpy(), out[c].iloc[:80].to_numpy(), equal_nan=True, rtol=0, atol=0), c


def test_add_trend_needs_breadth():
    p = load_params()
    wa, ind = _trend_inputs()
    with pytest.raises(ValueError):
        add_trend(ind.drop(columns=["MS-05-01"]), _FakeData(wa), p)


def test_avg_corr_equals_pairwise_mean():
    rng = np.random.default_rng(3)
    T, N = 25, 60
    common = rng.normal(0, 0.02, (T, 1))
    r = common + rng.normal(0, 0.02, (T, N))
    r[3, 5] = np.nan                      # 窗口内收益不齐全的个股不参与
    member = np.ones((T, N), dtype=bool)
    member[:, 7] = False                  # 不在 U_t 的个股不参与
    got = _avg_corr(r, member, n=20)
    t = T - 1
    w = r[t - 19: t + 1]
    ok = member[t] & ~np.isnan(w).any(axis=0)
    c = np.corrcoef(w[:, ok].T)
    iu = np.triu_indices(c.shape[0], 1)
    assert np.isclose(got[t], c[iu].mean())
    assert np.isnan(got[:19]).all()


def test_round_cents_and_limits():
    # 前收 10.15 以 float32 存储（读出 10.1499996）：先把前收四舍五入到分，再算跌停价 10.15 × 0.9 = 9.135 → 9.14
    prev = round_cents(np.float64(np.float32(10.15)))
    assert prev == 10.15
    assert round_cents(prev * 0.9) == 9.14
    dates = pd.DatetimeIndex(["2020-08-21", "2020-08-24"])
    lp = limit_pct(np.array(["main", "gem", "star"]), dates)
    assert lp.tolist() == [[0.10, 0.10, 0.20], [0.10, 0.20, 0.20]]


def test_listed_days():
    dates = pd.bdate_range("2021-01-04", periods=70)
    ld = pd.Series(pd.to_datetime(["2020-01-01", "2021-01-04", "2021-02-01", None]))
    d = _listed_days(dates, ld)
    assert d[0, 0] > 10**5                     # 面板开始前已上市
    assert d[0, 1] == 1 and d[59, 1] == 60     # 上市当日记 1
    assert d[0, 2] < 1                         # 尚未上市
    assert (d[:, 3] < 1).all()                 # 没有上市日期的不纳入


def test_flat_stocks_count_neither_up_nor_down(tmp_path):
    """收盘价等于前收盘价的股票不算涨也不算跌（12-24 修：价格存成 float32，以前平盘股的收益是 ±3e-8，被算成涨或跌）；
    价格一直不变的股票不算站上均线。价格取各种小数，两处算法（方案指标、指标库）都查。"""
    from mstate import inputs
    from mstate.lib import compute as lib

    T, N = 130, 600
    idx = pd.bdate_range("2021-01-04", periods=T)
    codes = [f"60{j:04d}" for j in range(N)]
    px = np.tile(np.round(3.01 + 0.07 * np.arange(N), 2), (T, 1))
    px[-1, :5] += 0.01                                  # 最后一天 5 只涨一分、3 只跌一分，其余平
    px[-1, 5:8] -= 0.01
    pre = np.vstack([px[:1], px[:-1]])
    wide = lambda a: pd.DataFrame(a, index=idx, columns=codes).astype("float32")
    meta = pd.DataFrame({"board": "main", "list_date": pd.Timestamp("2010-01-04"), "delist_date": pd.NaT, "is_st_now": False, "name": "某"}, index=pd.Index(codes, name="code"))
    meta["delist_date"] = pd.to_datetime(meta["delist_date"])

    class D:
        hist, ts, root, start = None, False, tmp_path, None

        def panel(self):
            return {"close": wide(px), "preclose": wide(pre), "amount": wide(np.full((T, N), 1e8)), "turnover": wide(np.full((T, N), 1.0))}

        def meta(self):
            return meta

        def stock_wide(self, fields):
            return {f: wide(px) for f in fields}

        def fundamentals(self):
            return None

        def st_desc(self):
            return ""
    out, _ = inputs.stock_block(D(), log=lambda *a: None, use_fund=False)
    last = out.iloc[-1]
    assert last["N_U"] == N
    assert np.isclose(out["AD"].diff().iloc[-1], (5 - 3) / N, atol=1e-12) and np.allclose(out["AD"].iloc[:-1].diff().iloc[1:], 0, atol=1e-12)
    assert np.allclose(out["MS-05-01"].iloc[20:-1], 0) and np.isclose(last["MS-05-01"], 5 / N)
    o = lib.stock_core(D(), tmp_path, lambda *a: None)[0] if hasattr(lib, "stock_core") else None
    if o is not None:
        assert np.isclose(o["MS-07-01"].iloc[-1], 5 / N) and np.isclose(o["OS-02-03"].iloc[-1], 3 / N)
        assert (o["MS-07-01"].iloc[1:-1] == 0).all() and (o["OS-02-03"].iloc[1:-1] == 0).all()
        assert np.isclose(o["MS-06-02"].iloc[-1], (N - 3) / N) and np.isclose(o["MS-06-05"].iloc[-1], (N - 5) / N)   # 和之前最高、最低一样高也算新高、新低（P0-1 的 ≥、≤）
