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


def snap(v, sig: int = 12) -> np.ndarray:
    """取到 sig 位有效数字。滚动均值等按累加计算，从不同起点算的同一个值会差 1e-16 量级；本该相等的值（家数占比这类离散值的均值）
    因此一个略大一个略小，「≤ 当日值」的并列就被拆开，分位跟着变（12-14 增量对账查明：MS-09-02 最多差 2 个百分点）。先取整再比。"""
    v = np.asarray(v, dtype="float64")
    a = np.abs(v)
    e = np.floor(np.log10(np.where((a > 0) & np.isfinite(a), a, 1.0)))
    f = 10.0 ** (sig - 1 - e)
    return np.round(v * f) / f


SIGNED_PE = ("MS-36-13",)      # 合计亏损时显示负值的市盈率（用户 12-24 定）


def pe_order(x: pd.Series) -> pd.Series:
    """会出现负值的市盈率（微盘PE）排分位用的次序：按 −1 ÷ 市盈率排。都是正数时和直接排完全一样；
    合计亏损（负值）比任何正的市盈率都贵，排在最高，亏得越多越高。直接拿负值去排，会把亏损当成最便宜。"""
    x = pd.Series(x, dtype="float64")
    return -1 / x.where(x != 0)


def fence(x, k: float = 6.0) -> tuple[float, float] | None:
    """画图用的上下界：四分位数外 k 倍四分位距。市盈率在利润接近 0 时会冲到几万再翻成负的，照全范围画别的日子就成了一条直线。
    没有超出的就返回 None，不截。docs/lib.js 的 fence 是同一个算法。"""
    v = np.asarray([y for y in x if y is not None and y == y], dtype="float64")
    if len(v) < 20:
        return None
    a, b = np.percentile(v, [25, 75])
    lo, hi = a - k * (b - a), b + k * (b - a)
    return (max(lo, v.min()), min(hi, v.max())) if v.min() < lo or v.max() > hi else None


def rolling_pct(x: pd.Series, window: int, snap_sig: int | None = None) -> pd.Series:
    """“≤ 当日值”的占比（含当日），等价于 rank(method='max') ÷ 有效值个数。
    snap_sig：先取到这么多位有效数字再比（三级指标库用 12，见 snap）；None 不取整（方案 v3.1 照旧）。"""
    x = pd.Series(x, dtype="float64")
    if snap_sig:
        x = pd.Series(snap(x.to_numpy(), snap_sig), index=x.index)
    r = x.rolling(window, min_periods=min_valid(window)).rank(method="max", pct=True)
    return r.where(x.notna())


def rolling_pct_slow(x: pd.Series, window: int, snap_sig: int | None = None) -> pd.Series:
    """逐日按定义计算，只用于测试核对。"""
    v = pd.Series(x, dtype="float64").to_numpy()
    if snap_sig:
        v = snap(v, snap_sig)
    out = np.full(len(v), np.nan)
    for t in range(len(v)):
        if np.isnan(v[t]):
            continue
        w = v[max(0, t - window + 1): t + 1]
        w = w[~np.isnan(w)]
        if len(w) >= min_valid(window):
            out[t] = (w <= v[t]).mean()
    return pd.Series(out, index=getattr(x, "index", None))
