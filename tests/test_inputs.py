import numpy as np
import pandas as pd

from mstate.inputs import _avg_corr, _listed_days, limit_pct, round_cents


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
