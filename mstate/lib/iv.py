"""MS-15 期权 30 日平值隐含波动率（P0-1 公式）。

σ30 = √{ [ w·σ1²·T1 + (1 − w)·σ2²·T2 ] / 30 }，w = (T2 − 30) / (T2 − T1)
- σ1、σ2：近月、次月的平值隐含波动率 = 行权价最接近标的当日收盘价的那一档认购、认沽合约隐含波动率的平均值；
  两档与收盘价等距时取两档的平均；某一侧没有有效 IV 时用另一侧。
- T：距到期自然日；到期日用数据里的合约到期日，没有时按合约月份第四个星期三推（遇节假日顺延）。
- 近月剩余不足 7 天改用次月与第三个月；近月剩余不少于 30 天直接用近月，不插值。
- 只用标准合约，分红调整后的非标准合约不用（调整前的日子仍按标准合约计入）。
- 合约 IV 的来源（用户 2026-12-24 定：整段用同一个来源）：2015-02-09 起全部由 tushare 上交所期权日线收盘价反推
  （scripts/build_iv_ts.py：Black-Scholes，不计分红，r 取 Shibor 3 个月，期限按自然日 / 365）。
  早段在 iv-ts/ts_hist.parquet（算一次存着），之后每天新增的在 iv-ts/ts_contracts.parquet。
  tushare 合约表只有现在的条款，历史上每天的行权价、是否标准合约（ETF 除息会改）取用户 12-08 给的 iFinD 文件里记的；只借条款，不用它的 IV。
- iFinD 文件自带的 IV（load_user_contracts）和上交所公布值（load_risk，2015-02 至 2021-06）只用来核对。
"""
from __future__ import annotations

import contextlib
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .extra import nth_weekday, roll_to_trading

CODE_RE = re.compile(r"^(\d{6})([CP])(\d{2})(\d{2})([MA])(\d+)$")
UNDERS = ("510050", "510300", "510500")
HIST_RULES = "2026-12-24"      # 早段反推的规则版本：改了反推办法就改它，下次自动整段重算


def load_risk(extra: Path, unders=UNDERS) -> pd.DataFrame:
    """上交所「期权风险指标」公布的合约 IV（scripts/fetch_iv.py 抓取）。"""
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


def load_user_contracts(extra: Path, unders=UNDERS) -> tuple[pd.DataFrame, dict]:
    """用户提供的合约级 IV（iv-user/user_contracts.parquet），列同 load_risk，另带实际到期日 exp。"""
    p = extra / "iv-user" / "user_contracts.parquet"
    if not p.exists():
        return pd.DataFrame(), {}
    x = pd.read_parquet(p, columns=["date", "under", "cp", "strike", "exp", "iv", "std"])
    x = x[x["under"].isin(unders)]
    info = {"source": "用户提供的 iFinD 合约级日频 IV（由期权收盘价反推）", "rows": int(len(x)),
            "nonstd_rows_dropped": int((~x["std"]).sum()), "iv_missing_rows": int((~(x["iv"] > 0)).sum()),
            "last": str(pd.Timestamp(x["date"].max()).date()) if len(x) else None}
    x = x[x["std"] & (x["iv"] > 0)].copy()
    x["date"] = pd.to_datetime(x["date"])
    x["exp"] = pd.to_datetime(x["exp"])
    x["ym"] = x["exp"].dt.year * 100 + x["exp"].dt.month
    return x[["date", "under", "cp", "ym", "strike", "iv", "exp"]].reset_index(drop=True), info


def load_ts_contracts(extra: Path, unders=UNDERS) -> tuple[pd.DataFrame, dict]:
    """tushare 期权收盘价反推的合约级 IV，2015-02-09 起整段：早段 iv-ts/ts_hist.parquet + 之后的 iv-ts/ts_contracts.parquet。
    列同 load_user_contracts。两份都没有时返回空表；只有后一份（早段还没算）时报错，不拿别的来源顶上。"""
    d = extra / "iv-ts"
    hist, tail = d / "ts_hist.parquet", d / "ts_contracts.parquet"
    if not hist.exists():
        if tail.exists():
            raise FileNotFoundError(f"没有 {hist}：先跑 scripts/build_iv_ts.py 把 2015 年起的早段算出来")
        return pd.DataFrame(), {}
    cols = ["date", "under", "cp", "strike", "exp", "iv", "std"]
    x = pd.read_parquet(hist, columns=cols)
    x["date"] = pd.to_datetime(x["date"])
    if tail.exists():
        t = pd.read_parquet(tail, columns=cols)
        t["date"] = pd.to_datetime(t["date"])
        x = pd.concat([x, t[t["date"] > x["date"].max()]], ignore_index=True)
    x = x[x["under"].isin(unders)]
    meta = {}
    with contextlib.suppress(OSError, ValueError):
        meta = json.loads((d / "ts_contracts_info.json").read_text("utf-8"))
    info = {"source": meta.get("source", "tushare 期权日线收盘价反推的合约级 IV"), "method": meta.get("method", ""),
            "rows": int(len(x)), "nonstd_rows_dropped": int((~x["std"]).sum()),
            "iv_missing_rows": int((~(x["iv"] > 0)).sum()), "first": str(x["date"].min().date()), "last": str(x["date"].max().date()),
            "overlap_iv30": meta.get("overlap_iv30")}
    x = x[x["std"] & (x["iv"] > 0)].copy()
    x["exp"] = pd.to_datetime(x["exp"])
    x["ym"] = x["exp"].dt.year * 100 + x["exp"].dt.month
    return x[["date", "under", "cp", "ym", "strike", "iv", "exp"]].reset_index(drop=True), info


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
    if "exp" in x:   # 数据给了实际到期日就直接用；上交所公布值没有，按第四个星期三推
        exp_cache.update({int(k): pd.Timestamp(v) for k, v in x.groupby("ym")["exp"].first().items()})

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
