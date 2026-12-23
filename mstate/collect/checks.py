"""完整性校验（任务书 P2-4）：每条结果 {dataset, level: OK/WARN/FAIL, what, detail}。

- 逐日数据：截止日往前 10 个交易日，每天都有数；行数不比前 20 天中位数少太多（个股日线、每日指标、复权因子 3%，ST 名单 50%，其余 10%）；
- 个股日线：同一只股票与前一天开高低收量额完全相同的比例（整天照抄，如 2025-07-08 深交所 ETF 份额那种）；
- 数值范围：收盘价 > 0、成交额 ≥ 0、换手率 0～100；
- 按代码 / 按区间：最后一天是否到截止日（按发布滞后 lag 放宽）；
核心数据（core）缺了记 FAIL（看板算不出来），其余记 WARN。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .specs import Spec


# 当天行数低于前 20 天中位数的这个比例，就当作只出了一部分。全市场每天都有的三张最严（2025–26 年 457 天里最低也有 99.4%）；
# ST 名单会成批摘帽，放宽；其余 0.9，只提醒（期权合约每月到期后自然少一两成）
LOW = {"daily": 0.97, "daily_basic": 0.97, "adj_factor": 0.97, "stock_st": 0.5}


def _r(ds, level, what, **detail):
    return {"dataset": ds, "level": level, "what": what, "detail": detail}


def _year_files(root: Path, spec: Spec, years: set[str]) -> pd.DataFrame:
    stem = f"{spec.api}_{spec.variant}" if spec.variant else spec.api
    parts = [pd.read_parquet(f) for y in sorted(years) if (f := root / spec.api / f"{stem}_{y}.parquet").is_file()]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def check_by_day(root: Path, cal: list[str], end: str, spec: Spec) -> list[dict]:
    i = cal.index(end)
    look = cal[max(0, i - 30): i + 1]
    df = _year_files(root, spec, {d[:4] for d in look})
    if df.empty:
        return [_r(spec.name, "FAIL" if spec.core else "WARN", "没有数据")]
    df[spec.dkey] = df[spec.dkey].astype(str)
    df = df[df[spec.dkey].isin(look)]
    n = df.groupby(spec.dkey).size().reindex(look, fill_value=0)
    out = []
    if spec.daily:
        due = look[: len(look) - spec.lag] if spec.lag else look
        miss = [d for d in due[-10:] if n[d] == 0]
        late = [d for d in look[-spec.lag:] if spec.lag and n[d] == 0]
        if miss:
            out.append(_r(spec.name, "FAIL" if spec.core else "WARN", "有交易日没有数据", days=miss))
        if late:
            out.append(_r(spec.name, "OK", "发布滞后以内尚未发布", days=late, lag=spec.lag))
        med = float(n.iloc[-21:-1].median()) if len(n) > 5 else 0
        thr = LOW.get(spec.api, 0.9)
        low = [d for d in look[-10:] if med and 0 < n[d] < thr * med]
        if low:
            out.append(_r(spec.name, "FAIL" if spec.core and min(n[d] for d in low) < min(0.8, thr) * med else "WARN",
                          f"行数比前 20 天中位数少 {1 - thr:.0%} 以上", days={d: int(n[d]) for d in low}, median=med))
    if spec.api == "daily":
        cols = ["open", "high", "low", "close", "vol", "amount"]
        w = df.sort_values(["ts_code", spec.dkey])
        prev = w.groupby("ts_code")[cols].shift(1)
        same = (w[cols] == prev).all(axis=1)
        share = same.groupby(w[spec.dkey]).mean()
        bad = {d: round(float(share[d]), 3) for d in look[-10:] if d in share.index and share[d] > 0.5}
        if bad:
            out.append(_r(spec.name, "FAIL", "整天照抄前一天（开高低收量额全同的比例 > 50%）", days=bad))
        new = df[df[spec.dkey].isin(look[-10:])]
        badv = int(((new["close"] <= 0) | (new["amount"] < 0)).sum())
        if badv:
            out.append(_r(spec.name, "FAIL", "收盘价 ≤ 0 或成交额 < 0", rows=badv))
    if spec.api == "daily_basic":
        new = df[df[spec.dkey].isin(look[-10:])]
        tr = pd.to_numeric(new["turnover_rate"], errors="coerce")
        badv = int(((tr < 0) | (tr > 100)).sum())
        if badv:
            out.append(_r(spec.name, "WARN", "换手率不在 0～100", rows=badv))
    if not out:
        out.append(_r(spec.name, "OK", "最近 10 个交易日行数正常", last=int(n.iloc[-1]), median=float(n.iloc[-21:-1].median()) if len(n) > 5 else None))
    return out


def check_last(root: Path, cal: list[str], end: str, spec: Spec) -> list[dict]:
    i = cal.index(end)
    need = cal[max(0, i - spec.lag)]
    stale_cut = cal[max(0, i - 250)]
    folder = root / spec.api
    files = [folder / f"{n}.parquet" for n in spec.files] if spec.files else sorted(folder.glob("*.parquet"))
    behind = {}
    for f in files:
        if not f.is_file():
            continue
        last = pd.read_parquet(f, columns=[spec.dkey])[spec.dkey].dropna().astype(str).max()
        if last and stale_cut <= last < need:
            behind[f.stem] = last
    if not spec.daily:
        return [_r(spec.name, "OK", "不定期数据，只看有没有取到", files=len(files))]
    if behind:
        core_bad = spec.core and any(k.startswith("000985") for k in behind)
        return [_r(spec.name, "FAIL" if core_bad else "WARN", f"最后一天早于 {need}", files=dict(list(behind.items())[:20]), n=len(behind), total=len(files))]
    return [_r(spec.name, "OK", f"都到 {need} 或以后", files=len(files))]


def check_fund_share(root: Path, cal: list[str], end: str) -> list[dict]:
    """深交所 ETF 份额整天照抄前一天（tushare 2025-07-08 出过）：最近 10 天里份额全同的比例。"""
    i = cal.index(end)
    look = cal[max(0, i - 11): i + 1]
    parts = []
    for f in sorted((root / "fund_share").glob("*_SZ.parquet")):
        d = pd.read_parquet(f, columns=["ts_code", "trade_date", "fd_share"])
        parts.append(d[d["trade_date"].astype(str).isin(look)])
    if not parts:
        return []
    df = pd.concat(parts).sort_values(["ts_code", "trade_date"])
    df["prev"] = df.groupby("ts_code")["fd_share"].shift(1)
    s = (df["fd_share"] == df["prev"]).groupby(df["trade_date"].astype(str)).mean()
    bad = {d: round(float(v), 3) for d, v in s.items() if d in look[-10:] and v > 0.95}
    if bad:
        return [_r("fund_share", "WARN", "深交所 ETF 份额与前一天全同的比例 > 95%（疑似照抄）", days=bad)]
    return [_r("fund_share", "OK", "深交所 ETF 份额没有整天照抄")]


def check_all(root: Path, cal: list[str], end: str, specs: list[Spec]) -> list[dict]:
    out = []
    for s in specs:
        try:
            if s.mode == "by_day":
                out += check_by_day(root, cal, end, s)
            elif s.mode in ("by_code", "by_code_day", "by_range", "by_year"):
                out += check_last(root, cal, end, s)
            if s.name == "fund_share":
                out += check_fund_share(root, cal, end)
        except Exception as e:  # noqa: BLE001
            out.append(_r(s.name, "FAIL" if s.core else "WARN", "校验本身出错", err=f"{type(e).__name__}: {e}"[:200]))
    return out
