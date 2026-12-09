"""OS-06-01 负向泡沫置信指标（LPPLS）。

P0-1：对 ln WA 在长度 L = 60, 90, …, 750 个交易日（24 档）的窗口内拟合
    ln p(τ) = A + B(tc − τ)^m + C(tc − τ)^m cos(ω ln(tc − τ) − φ)
置信度 = 满足 B > 0、0.1 ≤ m ≤ 0.9、6 ≤ ω ≤ 13、t ≤ tc ≤ t + 0.2L 的窗口数 ÷ 窗口总数。

拟合算法表里没写，由我定（写进口径说明）：
- 时间以交易日序号计；把 C cos(ω ln(tc−τ) − φ) 展开成 C1 cos + C2 sin，给定 (tc, m, ω) 时 A、B、C1、C2 用线性最小二乘求出；
- 非线性部分先在网格上搜：tc ∈ (t, t + 0.4L]（10 点）、m ∈ [0.05, 0.95]（10 点）、ω ∈ [2, 25]（12 点），
  取残差平方和最小的一点，再用 Nelder–Mead 在同一范围内细化（最多 200 次迭代）；
- 搜索范围比筛选条件宽，筛选条件才有意义；没有随机初值，结果可复现；
- 24 个窗口都要有数据（加权全A 第 750 个交易日起才有值）；按日并行计算，结果缓存，只补算缺的日子。
"""
from __future__ import annotations

import hashlib
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

WINDOWS = list(range(60, 751, 30))
TC_N, M_GRID, W_GRID = 10, np.linspace(0.05, 0.95, 10), np.linspace(2.0, 25.0, 12)
PARAMS = {"windows": WINDOWS, "tc_n": TC_N, "m": M_GRID.round(4).tolist(), "w": W_GRID.round(4).tolist(),
          "tc_max": 0.4, "refine": "nelder-mead-200", "v": 1}
PARAM_KEY = hashlib.sha256(json.dumps(PARAMS, sort_keys=True).encode()).hexdigest()[:12]


def _ls(y: np.ndarray, tau: np.ndarray, tc: float, m: float, w: float):
    dt = tc - tau
    if (dt <= 0).any():
        return np.inf, None
    f = dt ** m
    lg = np.log(dt)
    X = np.column_stack([np.ones_like(f), f, f * np.cos(w * lg), f * np.sin(w * lg)])
    try:
        coef = np.linalg.solve(X.T @ X + 1e-12 * np.eye(4), X.T @ y)
    except np.linalg.LinAlgError:
        return np.inf, None
    res = y - X @ coef
    return float(res @ res), coef


def _grid(y: np.ndarray, tau: np.ndarray, t_end: float, L: int):
    """向量化网格：对每个 (tc, m, ω) 解 4×4 正规方程。"""
    tcs = t_end + np.linspace(1.0, 0.4 * L, TC_N)
    best = (np.inf, None)
    for tc in tcs:
        dt = tc - tau                                   # n
        lg = np.log(dt)
        fm = dt[None, :] ** M_GRID[:, None]             # m × n
        ang = W_GRID[:, None] * lg[None, :]             # w × n
        cos, sin = np.cos(ang), np.sin(ang)
        # X 的列：1, f, f cos, f sin  → 形状 (m, w, n, 4)
        f = fm[:, None, :]
        Xs = np.stack([np.ones_like(f * cos[None]), np.broadcast_to(f, (len(M_GRID), len(W_GRID), len(tau))),
                       f * cos[None], f * sin[None]], axis=-1)
        Xt = np.swapaxes(Xs, -1, -2)                    # (m, w, 4, n)
        XtX = Xt @ Xs
        Xty = Xt @ y
        try:
            coef = np.linalg.solve(XtX + 1e-12 * np.eye(4), Xty[..., None])[..., 0]
        except np.linalg.LinAlgError:
            continue
        # 残差平方和 = y'y − 2 coef'X'y + coef'X'X coef
        sse = y @ y - 2 * (coef * Xty).sum(-1) + np.einsum("abi,abij,abj->ab", coef, XtX, coef)
        k = np.unravel_index(np.nanargmin(sse), sse.shape)
        if sse[k] < best[0]:
            best = (float(sse[k]), (tc, float(M_GRID[k[0]]), float(W_GRID[k[1]])))
    return best


def fit_window(y: np.ndarray, t_end: float, L: int):
    """返回 (tc, m, ω, B)。"""
    from scipy.optimize import minimize
    tau = np.arange(len(y), dtype=float) + (t_end - len(y) + 1)
    _, p0 = _grid(y, tau, t_end, L)
    if p0 is None:
        return None
    lo = np.array([t_end + 1e-3, 0.01, 1.0])
    hi = np.array([t_end + 0.4 * L, 0.99, 30.0])

    def obj(p):
        q = np.clip(p, lo, hi)
        s, _ = _ls(y, tau, *q)
        return s + 1e3 * float(((p - q) ** 2).sum())

    r = minimize(obj, np.array(p0), method="Nelder-Mead", options={"maxiter": 200, "xatol": 1e-4, "fatol": 1e-10})
    p = np.clip(r.x, lo, hi)
    s, coef = _ls(y, tau, *p)
    if coef is None:
        return None
    return float(p[0]), float(p[1]), float(p[2]), float(coef[1])


def confidence_day(args) -> tuple[int, float, int]:
    i, lnp = args
    hits = n = 0
    for L in WINDOWS:
        if i + 1 < L:
            return i, np.nan, 0
        y = lnp[i + 1 - L: i + 1]
        fit = fit_window(y, float(i), L)
        n += 1
        if fit is None:
            continue
        tc, m, w, B = fit
        if B > 0 and 0.1 <= m <= 0.9 and 6 <= w <= 13 and i <= tc <= i + 0.2 * L:
            hits += 1
    return i, hits / n, n


def os_06_01(wa: pd.Series, cache: Path | None = None, workers: int | None = None, log=print) -> pd.Series:
    """逐日置信度（index = wa 的日期）。cache 存 {date, value, key}，参数改了会重算。"""
    wa = wa.dropna()
    lnp = np.log(wa.to_numpy(dtype=float))
    old = None
    if cache is not None and cache.exists():
        old = pd.read_parquet(cache)
        old = old[old["key"] == PARAM_KEY].set_index("date")["value"]
    todo = [i for i in range(max(WINDOWS) - 1, len(wa)) if old is None or wa.index[i] not in old.index]
    log(f"LPPLS：{len(todo)} 天待算，{len(WINDOWS)} 个窗口")
    res = {}

    def merged() -> pd.Series:
        new = pd.Series(res, dtype=float)
        out = pd.concat([old, new]) if old is not None and len(old) else new
        return out[~out.index.duplicated(keep="last")].sort_index()

    def save():
        # 每 200 天存一次：进程被中断（12-08 算到 2000/2146 天时作业被终止过）也不用从头算
        if cache is not None:
            out = merged()
            tmp = cache.with_suffix(".tmp")
            pd.DataFrame({"date": out.index, "value": out.to_numpy(), "key": PARAM_KEY}).to_parquet(tmp, index=False)
            os.replace(tmp, cache)

    if todo:
        workers = workers or max(1, (os.cpu_count() or 2) - 2)
        for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):   # 子进程各用 1 个线程，避免抢核
            os.environ[k] = "1"
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for k, (i, val, _) in enumerate(ex.map(confidence_day, [(i, lnp) for i in todo], chunksize=8)):
                res[wa.index[i]] = val
                if (k + 1) % 200 == 0:
                    log(f"LPPLS {k + 1}/{len(todo)}")
                    save()
    save()
    return merged().reindex(wa.index)
