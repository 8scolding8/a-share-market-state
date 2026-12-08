"""MS-15 期权 30 日平值隐含波动率（P0-1 公式）。

σ30 = √{ [ w·σ1²·T1 + (1 − w)·σ2²·T2 ] / 30 }，w = (T2 − 30) / (T2 − T1)
- σ1、σ2：近月、次月的平值隐含波动率 = 行权价最接近标的当日收盘价的那一档认购、认沽合约隐含波动率的平均值；
  两档与收盘价等距时取两档的平均；某一侧没有有效 IV（交易所对深度实值合约公布 0）时用另一侧。
- T：距到期自然日；到期日 = 合约月份第四个星期三，遇节假日顺延。
- 近月剩余不足 7 天改用次月与第三个月；近月剩余不少于 30 天直接用近月，不插值。
- 只用标准合约（合约代码第 12 位为 M），分红调整后的非标准合约（A）不用。
- 合约 IV 取上交所「期权风险指标」公布值，不由期权价格反算（P0-1 写的是 Black-Scholes 反解；口径差别写进说明，请经理定）。
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .extra import nth_weekday, roll_to_trading

CODE_RE = re.compile(r"^(\d{6})([CP])(\d{2})(\d{2})([MA])(\d+)$")


def load_risk(extra: Path, unders=("510050", "510300", "510500")) -> pd.DataFrame:
    ps = sorted((extra / "iv-sse" / "raw").glob("sse_risk_[0-9][0-9][0-9][0-9].parquet"))
    if not ps:
        return pd.DataFrame()
    x = pd.concat([pd.read_parquet(p, columns=["date", "合约交易代码", "隐含波动率"]) for p in ps], ignore_index=True)
    m = x["合约交易代码"].astype(str).str.extract(CODE_RE.pattern)
    m.columns = ["under", "cp", "yy", "mm", "std", "k"]
    x = pd.concat([x[["date"]], m, pd.to_numeric(x["隐含波动率"], errors="coerce").rename("iv")], axis=1)
    x = x[x["under"].isin(unders) & (x["std"] == "M") & (x["iv"] > 0)].copy()
    x["date"] = pd.to_datetime(x["date"])
    x["strike"] = x["k"].astype(int) / 1000.0
    x["ym"] = (2000 + x["yy"].astype(int)) * 100 + x["mm"].astype(int)
    return x[["date", "under", "cp", "ym", "strike", "iv"]]


def load_user(extra: Path) -> dict[str, pd.Series] | None:
    """用户 12-08 提供的《A股期权日频IV数据.xlsx》，规整成 iv-user/user_iv.parquet（date, under, iv 小数）后读入。"""
    p = extra / "iv-user" / "user_iv.parquet"
    if not p.exists():
        return None
    x = pd.read_parquet(p)
    x["date"] = pd.to_datetime(x["date"])
    return {str(u): g.set_index("date")["iv"].astype("float64").sort_index() for u, g in x.groupby("under")}


def _atm(g: pd.DataFrame, s: float) -> float:
    piv = g.pivot_table(index="strike", columns="cp", values="iv", aggfunc="mean")
    sig = piv.mean(axis=1, skipna=True).dropna()
    if sig.empty:
        return np.nan
    d = (sig.index.to_numpy() - s)
    dist = np.abs(d)
    best = dist.min()
    pick = sig.to_numpy()[np.isclose(dist, best, atol=1e-9)]
    return float(pick.mean())


def iv30(risk: pd.DataFrame, under: str, spot: pd.Series, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """逐日计算一个标的的 30 日平值 IV（小数）。返回列：iv30, T1, T2, s1, s2。"""
    x = risk[risk["under"] == under]
    exp_cache: dict[int, pd.Timestamp] = {}

    def expiry(ym: int) -> pd.Timestamp:
        if ym not in exp_cache:
            exp_cache[ym] = roll_to_trading(nth_weekday(ym // 100, ym % 100, 2, 4), cal)
        return exp_cache[ym]

    rows = []
    for t, g in x.groupby("date"):
        s = spot.get(t, np.nan)
        if not np.isfinite(s):
            continue
        yms = sorted(g["ym"].unique(), key=expiry)
        Ts = [(expiry(ym) - t).days for ym in yms]
        pairs = [(ym, T) for ym, T in zip(yms, Ts) if T > 0]
        if not pairs:
            continue
        if pairs[0][1] < 7:
            pairs = pairs[1:]
        if not pairs:
            continue
        (ym1, T1) = pairs[0]
        s1 = _atm(g[g["ym"] == ym1], s)
        if T1 >= 30 or len(pairs) < 2:
            v = s1 if T1 >= 30 else np.nan
            rows.append((t, v, T1, np.nan, s1, np.nan))
            continue
        (ym2, T2) = pairs[1]
        s2 = _atm(g[g["ym"] == ym2], s)
        w = (T2 - 30) / (T2 - T1)
        var = (w * s1 * s1 * T1 + (1 - w) * s2 * s2 * T2) / 30
        v = math.sqrt(var) if np.isfinite(var) and var > 0 else np.nan
        rows.append((t, v, T1, T2, s1, s2))
    o = pd.DataFrame(rows, columns=["date", "iv30", "T1", "T2", "s1", "s2"]).set_index("date")
    return o.reindex(cal)
