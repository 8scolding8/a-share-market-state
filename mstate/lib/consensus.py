"""未来 12 个月一致预期归母净利润（MS-31-01 动态EP−十年国债 用），由 tushare 券商盈利预测（report_rc）自己汇总。

P0-1 给了公式：E^{F12} = (m/12) × FY1 + (1 − m/12) × FY2，m 为当年剩余月数，只用 t 日已有的预期；没写怎么从各家券商的单篇预测得到一致预期。
下面几条是我定的（12-23），改了口径要整段重算（mstate lib 不加 --incremental）：
- 只取全年预测（quarter 为某年 Q4），FY1 = 当年，FY2 = 下一年。
- 每家券商对同一只股票、同一年度只算最近一篇，180 天（自然日）没有更新就作废；同一天有几篇取平均。
- 一致预期 = 仍有效的各家预测的中位数（一家也算）。FY1、FY2 缺一个，这只股票当天不计入。
- m = 12 − 当月月份：1 月 11、12 月 0（12 月全用下一年）。这样跨年那天是连续的。
- 研报日期后第 3 天（自然日）起才算「已有」：tushare 收录研报多数在 2 天内、99% 在 3 天内（2023 年以来的 create_time）。
  固定这个滞后，当晚算的数以后不会因为补收录而变，历史各段也用同一把尺。2022 年以前的收录时间拿不到，按同样的滞后处理。
- 有预测的股票占全 A 总市值不到 60%，或最近 30 天没有收到任何预测（取数断了）时，当天不出值。
每个数只取决于当天往前约半年的研报，所以增量只重算最近一段和整段重算结果相同。
"""
from __future__ import annotations

from bisect import bisect_left, insort
from pathlib import Path

import numpy as np
import pandas as pd

VALID_DAYS = 180     # 一篇预测管多少天
LAG_DAYS = 3         # 研报日期后第几天起可用
MIN_COVER = 0.6      # 有预测的股票至少占全 A 总市值的比例
STALE_DAYS = 30      # 这么久没有新预测就不出值
COLS = ["ts_code", "report_date", "org_name", "quarter", "np"]


def folder(p2: Path | None) -> Path | None:
    d = Path(p2) / "report_rc" if p2 is not None else None
    return d if d is not None and any(d.glob("report_rc_[0-9][0-9][0-9][0-9].parquet")) else None


def load(d: Path, first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    """用得到的单篇预测：code、fy、org、eff（可用日）、v（万元）。同一家同一天的几篇已取平均。"""
    a = first - pd.Timedelta(days=VALID_DAYS + LAG_DAYS + 1)
    parts = [pd.read_parquet(p, columns=COLS) for y in range(a.year, last.year + 1) if (p := d / f"report_rc_{y}.parquet").is_file()]
    if not parts:
        return pd.DataFrame(columns=["code", "fy", "org", "eff", "v"])
    return clean(pd.concat(parts, ignore_index=True), a, last)


def clean(x: pd.DataFrame, first: pd.Timestamp, last: pd.Timestamp) -> pd.DataFrame:
    q = x["quarter"].astype(str)
    x = x.assign(v=pd.to_numeric(x["np"], errors="coerce"), day=pd.to_datetime(x["report_date"].astype(str), format="%Y%m%d", errors="coerce"))
    x = x[q.str.fullmatch(r"20\d\dQ4") & np.isfinite(x["v"]) & x["day"].notna()]
    x = x.assign(fy=x["quarter"].astype(str).str[:4].astype(int), code=x["ts_code"].astype(str).str.split(".").str[0], org=x["org_name"].astype(str),
                 eff=x["day"] + pd.Timedelta(days=LAG_DAYS))
    x = x[(x["fy"] >= x["day"].dt.year) & (x["fy"] <= x["day"].dt.year + 2) & (x["eff"] >= first) & (x["eff"] <= last)]
    return x.groupby(["code", "fy", "org", "eff"], as_index=False, sort=True)["v"].mean()


def medians(start: np.ndarray, stop: np.ndarray, v: np.ndarray):
    """一批 [start, stop) 区间内有效的数，逐段给出（起、止、中位数）。没有任何数有效的段不给。"""
    n = len(v)
    pos, val = np.concatenate([start, stop]), np.concatenate([v, v])
    add = np.concatenate([np.ones(n, bool), np.zeros(n, bool)])
    live: list[float] = []
    prev = None
    for i in np.lexsort((add, pos)):
        p = pos[i]
        if prev is not None and p != prev and live:
            k = len(live)
            yield prev, p, live[k // 2] if k % 2 else (live[k // 2 - 1] + live[k // 2]) / 2
        if add[i]:
            insort(live, val[i])
        else:
            live.pop(bisect_left(live, val[i]))
        prev = p


def forward_profit(x: pd.DataFrame, dates: pd.DatetimeIndex, codes: pd.Index) -> np.ndarray:
    """T×N 的未来 12 个月一致预期归母净利润（元）；FY1 或 FY2 缺的记空。x 是 clean() 的结果。"""
    T, N = len(dates), len(codes)
    f1, f2 = np.full((T, N), np.nan, dtype="float64"), np.full((T, N), np.nan, dtype="float64")
    x = x[x["code"].isin(set(codes))].sort_values(["code", "fy", "org", "eff"], kind="stable")
    if len(x):
        nxt = x["eff"].shift(-1)
        same = (x["code"].shift(-1) == x["code"]) & (x["fy"].shift(-1) == x["fy"]) & (x["org"].shift(-1) == x["org"])
        end = x["eff"] + pd.Timedelta(days=VALID_DAYS)
        end = end.where(~(same & (nxt < end)), nxt)
        a, b = dates.searchsorted(pd.DatetimeIndex(x["eff"])), dates.searchsorted(pd.DatetimeIndex(end))
        ok = b > a
        col = pd.Series(range(N), index=codes).reindex(x["code"]).to_numpy(dtype="int64")[ok]
        fy, v, a, b = x["fy"].to_numpy()[ok], x["v"].to_numpy(dtype="float64")[ok], a[ok], b[ok]
        year = np.asarray(dates.year)
        first = {y: int(np.searchsorted(year, y)) for y in range(int(fy.min()) - 1, int(fy.max()) + 2)} if len(fy) else {}
        key = col * 10000 + fy
        cut = np.r_[0, np.flatnonzero(np.diff(key)) + 1, len(key)] if len(key) else np.array([0])
        for s, e in zip(cut[:-1], cut[1:]):
            c, y = int(col[s]), int(fy[s])
            for p, q, m in medians(a[s:e], b[s:e], v[s:e]):
                lo, hi = max(p, first[y]), min(q, first[y + 1])        # 当年：这一年的预测是 FY1
                if lo < hi:
                    f1[lo:hi, c] = m
                lo, hi = max(p, first[y - 1]), min(q, first[y])        # 上一年：这一年的预测是 FY2
                if lo < hi:
                    f2[lo:hi, c] = m
    w = ((12 - np.asarray(dates.month)) / 12.0)[:, None]
    return (w * f1 + (1 - w) * f2) * 1e4


def last_seen(x: pd.DataFrame, dates: pd.DatetimeIndex) -> np.ndarray:
    """每个交易日距最近一篇可用预测过了几天；还没有的记很大的数。"""
    e = pd.DatetimeIndex(np.sort(x["eff"].unique()))
    if not len(e):
        return np.full(len(dates), 10 ** 6)
    i = e.searchsorted(dates, side="right") - 1
    return np.where(i >= 0, (dates - e[np.maximum(i, 0)]).days, 10 ** 6)


# ---------------------------------------------------------------- 全A 动态市盈率（按年分块算，存 derived/lib_forecast.parquet）
RULES = "2026-12-23"           # 改了上面的口径就改这里：下一次会自动整段重算
FIRST = pd.Timestamp("2010-01-01")   # 预测从 2009 年起有，留出半年多让各家的预测攒齐
CODE, PE = "MS-31-01", "PE_F12"
FILE = "lib_forecast.parquet"


def pe_block(x: pd.DataFrame, dates: pd.DatetimeIndex, codes: pd.Index, mv: np.ndarray, ua: np.ndarray) -> pd.DataFrame:
    """整体法：Σ总市值 ÷ Σ预期净利润，只算有一致预期的全 A 股票。mv 元；ua 当天在交易的非北交所股票。"""
    e = forward_profit(x, dates, codes)
    has_mv = ua & ~np.isnan(mv)
    ok = has_mv & ~np.isnan(e)
    tot, m, p = np.where(has_mv, mv, 0.0).sum(axis=1), np.where(ok, mv, 0.0).sum(axis=1), np.where(ok, e, 0.0).sum(axis=1)
    cover = np.where(tot > 0, m / np.where(tot > 0, tot, 1.0), 0.0)
    full = has_mv.sum(axis=1) >= 0.95 * np.maximum(ua.sum(axis=1), 1)           # 当天市值缺太多（数据没出齐）不出值，同 valuation.MIN_MV_COVER
    good = full & (cover >= MIN_COVER) & (last_seen(x, dates) <= STALE_DAYS) & (p > 0)
    return pd.DataFrame({"pe": np.where(good, m / np.where(p > 0, p, 1.0), np.nan), "n": ok.sum(axis=1), "cover": cover}, index=dates)


def update(data, extra: Path, der: Path, cal: pd.DatetimeIndex, full: bool = False, log=print) -> pd.DataFrame | None:
    """全A 动态市盈率整列（pe、n 有预测的只数、cover 占总市值）。增量只重算今年和去年；没有存过、换了 RULES 时从 2010 年算起。"""
    from ..data import Data
    from . import valuation as V
    d = folder(V._p2(extra))
    if d is None:
        return None
    f, old = der / FILE, None
    if not full and f.is_file():
        old = pd.read_parquet(f)
        if old.attrs.get("rules") != RULES or not len(old):
            old = None
    cal = cal[cal >= FIRST]
    y0 = cal[-1].year - 1 if old is not None else cal[0].year
    if old is not None and old.index[-1].year < y0 - 1:      # 停了一年以上
        old, y0 = None, cal[0].year
    log(f"一致预期净利润（券商盈利预测）：从 {y0} 年算起 …")
    w = (Data(data.root, start=pd.Timestamp(y0, 1, 1)) if data.ts else data).stock_wide(("close", "amount"))
    parts = [] if old is None else [old[old.index < pd.Timestamp(y0, 1, 1)]]
    for y in range(y0, cal[-1].year + 1):
        dates = cal[cal.year == y]
        c = w["close"].reindex(dates)
        codes = c.columns[c.notna().any().to_numpy()]
        bse = np.array([str(k).startswith(("4", "8", "92")) for k in codes])
        ua = c[codes].notna().to_numpy() & (w["amount"].reindex(index=dates, columns=codes).to_numpy() > 0) & ~bse[None, :]
        mv, _, _ = V.daily_panel(extra, dates, codes)
        if mv is None:
            continue
        parts.append(pe_block(load(d, dates[0], dates[-1]), dates, codes, mv, ua))
    out = pd.concat(parts)
    out = out[~out.index.duplicated(keep="last")].sort_index()
    out.index.name = "date"
    out.attrs["rules"] = RULES
    tmp = f.with_name(f.name + ".tmp")
    out.to_parquet(tmp)
    tmp.replace(f)
    r = out.iloc[-1]
    log(f"  全A 动态市盈率 {r['pe']:.2f}（{out.index[-1].date()}，{int(r['n'])} 只有预测，占总市值 {r['cover']:.0%}）")
    return out
