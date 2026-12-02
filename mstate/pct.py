"""滚动分位 Pct(X,W)，口径见 P0-1 符号说明：

Pct(X,W)_t = (1/n_t) × Σ 1(X_{t−k} ≤ X_t)，求和只算窗口 k = 0…W−1 内有值的日子，n_t 为有效值个数；
n_t < 0.4 × W 时不出分位；只用当日及以前的数据。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def min_valid(window: int) -> int:
    return math.ceil(0.4 * window)


def rolling_pct(x: pd.Series, window: int) -> pd.Series:
    """“≤ 当日值”的占比（含当日），等价于 rank(method='max') ÷ 有效值个数。"""
    x = pd.Series(x, dtype="float64")
    r = x.rolling(window, min_periods=min_valid(window)).rank(method="max", pct=True)
    return r.where(x.notna())


def rolling_pct_slow(x: pd.Series, window: int) -> pd.Series:
    """逐日按定义计算，只用于测试核对。"""
    v = pd.Series(x, dtype="float64").to_numpy()
    out = np.full(len(v), np.nan)
    for t in range(len(v)):
        if np.isnan(v[t]):
            continue
        w = v[max(0, t - window + 1): t + 1]
        w = w[~np.isnan(w)]
        if len(w) >= min_valid(window):
            out[t] = (w <= v[t]).mean()
    return pd.Series(out, index=getattr(x, "index", None))
