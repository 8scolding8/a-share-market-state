"""估值类三级指标（MS-27-01~04、MS-28-01、MS-32-01、MS-36-12~14）按 P0-1 公式由个股数据计算（12-08 第二批）。

数据（scripts/fetch_tushare.py 抓到 <extra>/tushare/raw，用户 12-08 提供 tushare）：
- daily_basic/<年>.parquet：个股每日总市值（万元）、股息率 TTM（%）
- fin/income_vip.parquet：合并报表归母净利润（当年累计），按报告期
- fin/balancesheet_vip.parquet：合并报表归母净资产，按报告期
- fin/cn_gdp.parquet：季度名义 GDP（当年累计，亿元）

口径（我定，写进状态表）：
- 财报从首次公告日（f_ann_date）当天起可用，非交易日顺延到下一个交易日。同一报告期有更新记录时取更新后的数，
  仍按首次公告日生效：tushare 只给合并报表的最新数，追溯调整前的原值拿不到。公告日不晚于报告期末的明显错误记录，
  改按报告期末次日。
- 归母净利润 TTM：取已公告的最新报告期 P；P 是年报就用年报，否则用 P 的累计数 + 上年年报 − 上年同期累计数。
  缺任一项就退回前一个已公告的报告期，最多看最近 4 期；都算不出就不计入（分子分母都不计）。
- 归母净资产：已公告的最新报告期。
- 名义 GDP：最近四个已公布季度之和，季度值由当年累计数相减得到；公布日保守取季度结束后次月的最后一天。
  用的是 tushare 现在的数，含后来的修订。
- 股息率：Σ(股息率 TTM × 总市值) ÷ Σ总市值，即 Σ近 12 个月分红 ÷ Σ总市值；股息率缺失按 0（不分红）计。
  tushare 的股息率 TTM 按它自己的分红计入日，与 P0-1「按除权除息日」可能差几天。
- 某天总市值缺失的股票占 U^A 的比例超过 5%（当天 tushare 数据不全）时，这一天所有估值指标都不出值。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FIN_L1 = ("801780", "801790")   # 申万一级 银行、非银金融（2021 版指数代码）
MIN_MV_COVER = 0.95


def raw_dir(extra: Path) -> Path:
    return Path(extra) / "tushare" / "raw"


def hist_dir(extra: Path) -> Path:
    """更早的 tushare 数据（scripts/fetch_hist.py：2002–2004 每日指标、2000–2003 财报、2000–2003 GDP；用户 12-09 要求补历史）。"""
    return Path(extra) / "hist-ts" / "raw"


def _p2(extra: Path) -> Path | None:
    """12-14 起：有新原始层 p2-raw/tushare 时，每日指标、财报、GDP 都从那里读（同一批接口，mstate collect 每天增量更新）。"""
    from .extra import p2
    return p2(extra)


def _read_fin(extra: Path, name: str) -> pd.DataFrame:
    q = _p2(extra)
    if q is not None:
        return pd.read_parquet(q / name.removesuffix(".parquet") / name)
    ps = [p for p in (raw_dir(extra) / "fin" / name, hist_dir(extra) / "fin" / name) if p.exists()]
    return pd.concat([pd.read_parquet(p) for p in ps], ignore_index=True)


def available(extra: Path) -> bool:
    q = _p2(extra)
    if q is not None:
        return (q / "income_vip" / "income_vip.parquet").exists() and (q / "balancesheet_vip" / "balancesheet_vip.parquet").exists() \
            and any((q / "daily_basic").glob("daily_basic_2*.parquet"))
    r = raw_dir(extra)
    return (r / "fin" / "income_vip.parquet").exists() and (r / "fin" / "balancesheet_vip.parquet").exists() \
        and any((r / "daily_basic").glob("2*.parquet"))


def _code(s: pd.Series) -> pd.Series:
    return s.astype(str).str.split(".").str[0]


def _ymd(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s.astype(str), format="%Y%m%d", errors="coerce")


# ---------------------------------------------------------------- 个股每日总市值、股息率
def daily_panel(extra: Path, dates: pd.DatetimeIndex, codes: pd.Index) -> tuple[np.ndarray | None, np.ndarray | None, dict]:
    """T×N 的总市值（元）和股息率 TTM（%）。"""
    q = _p2(extra)
    if q is not None:
        files = [q / "daily_basic" / f"daily_basic_{y}.parquet" for y in range(dates[0].year, dates[-1].year + 1)]
    else:
        ds = (raw_dir(extra) / "daily_basic", hist_dir(extra) / "daily_basic")
        files = [d / f"{y}.parquet" for y in range(dates[0].year, dates[-1].year + 1) for d in ds]
    parts = [pd.read_parquet(p, columns=["ts_code", "trade_date", "total_mv", "dv_ttm"]) for p in files if p.exists()]
    if not parts:
        return None, None, {"error": "缺 daily_basic"}
    x = pd.concat(parts, ignore_index=True)
    x["date"] = _ymd(x["trade_date"])
    x = x[(x["date"] >= dates[0]) & (x["date"] <= dates[-1])]
    x["code"] = _code(x["ts_code"])
    x = x.drop_duplicates(["date", "code"], keep="last")
    mv = x.pivot(index="date", columns="code", values="total_mv").reindex(index=dates, columns=codes) * 1e4
    dv = x.pivot(index="date", columns="code", values="dv_ttm").reindex(index=dates, columns=codes)
    miss = dates[~dates.isin(pd.DatetimeIndex(x["date"].unique()))]
    info = {"days_missing": int(len(miss)), "days_missing_sample": [str(t.date()) for t in miss[:10]]}
    return mv.to_numpy(dtype="float64"), dv.to_numpy(dtype="float64"), info


# ---------------------------------------------------------------- 财报
def clean_fin(x: pd.DataFrame, col: str) -> tuple[pd.DataFrame, dict]:
    """一行一个（股票，报告期）：code、end（yyyymmdd 整数）、eff（首次公告日）、v。"""
    x = x.dropna(subset=[col]).copy()
    x["code"] = _code(x["ts_code"])
    end = _ymd(x["end_date"])
    eff = _ymd(x["f_ann_date"]).fillna(_ymd(x["ann_date"]))
    x = x.assign(end_t=end, eff=eff).dropna(subset=["end_t", "eff"])
    early = x["eff"] <= x["end_t"]
    x.loc[early, "eff"] = x.loc[early, "end_t"] + pd.Timedelta(days=1)
    x["eff"] = x.groupby(["code", "end_t"])["eff"].transform("min")
    x["uf"] = x["update_flag"].astype(str)
    # 更新前后数值不同的报告期个数（这些期用了更新后的数，口径说明里写）
    nv = x.groupby(["code", "end_t"])[col].nunique()
    x = x.sort_values(["code", "end_t", "uf"]).drop_duplicates(["code", "end_t"], keep="last")
    out = pd.DataFrame({"code": x["code"].to_numpy(), "end": x["end_t"].dt.strftime("%Y%m%d").astype(int).to_numpy(),
                        "eff": x["eff"].to_numpy(), "v": x[col].to_numpy(dtype="float64")})
    return out, {"rows": int(len(out)), "codes": int(out["code"].nunique()), "early_ann_fixed": int(early.sum()),
                 "periods_revised": int((nv > 1).sum())}


def _ttm(known: dict[int, float]) -> float:
    for p in sorted(known, reverse=True)[:4]:
        if p % 10000 == 1231:
            return known[p]
        fy, py = (p // 10000 - 1) * 10000 + 1231, p - 10000
        if fy in known and py in known:
            return known[p] + known[fy] - known[py]
    return np.nan


def ttm_events(inc: pd.DataFrame) -> pd.DataFrame:
    """每次有新公告（含旧报告期的首次公告）后，该股的归母净利润 TTM：code、eff、v。"""
    rows = []
    for code, g in inc.sort_values(["code", "eff", "end"]).groupby("code", sort=False):
        known: dict[int, float] = {}
        effs, ends, vals = g["eff"].to_numpy(), g["end"].to_numpy(), g["v"].to_numpy()
        i, n = 0, len(g)
        while i < n:
            e = effs[i]
            while i < n and effs[i] == e:
                known[int(ends[i])] = float(vals[i])
                i += 1
            rows.append((code, e, _ttm(known)))
    return pd.DataFrame(rows, columns=["code", "eff", "v"])


def latest_events(bs: pd.DataFrame) -> pd.DataFrame:
    """最新已公告报告期的数：只保留把「最新报告期」往后推的那些公告。"""
    b = bs.sort_values(["code", "eff", "end"])
    cm = b.groupby("code")["end"].cummax()
    return b.loc[b["end"] == cm, ["code", "eff", "end", "v"]]


def asof_wide(ev: pd.DataFrame, dates: pd.DatetimeIndex, codes: pd.Index) -> np.ndarray:
    """事件按生效日对齐到交易日（当天起可用，非交易日顺延），向后沿用；早于首日的事件取最后一个作初值。"""
    ev = ev[ev["code"].isin(set(codes))]
    pos = dates.searchsorted(pd.DatetimeIndex(ev["eff"]), side="left")
    keep = pos < len(dates)
    ev = ev.loc[keep].assign(i=pos[keep])
    order = ["code", "eff", "end"] if "end" in ev else ["code", "eff"]
    ev = ev.sort_values(order).drop_duplicates(["code", "i"], keep="last")
    w = ev.pivot(index="i", columns="code", values="v").reindex(index=range(len(dates)), columns=codes)
    return w.ffill().to_numpy(dtype="float64")


# ---------------------------------------------------------------- GDP
def gdp4(extra: Path, dates: pd.DatetimeIndex) -> tuple[pd.Series, dict]:
    """t 日已公布的最近四个季度名义 GDP 之和（元）。"""
    g = _read_fin(extra, "cn_gdp.parquet")[["quarter", "gdp"]].drop_duplicates("quarter", keep="first")
    g = g.assign(y=g["quarter"].str[:4].astype(int), q=g["quarter"].str[-1].astype(int),
                 cum=pd.to_numeric(g["gdp"], errors="coerce")).sort_values(["y", "q"])
    g["qv"] = g["cum"] - g.groupby("y")["cum"].shift(1).fillna(0)
    g.loc[g["q"] == 1, "qv"] = g.loc[g["q"] == 1, "cum"]
    # 缺季度时不跨缺口相加
    seq = g["y"] * 4 + g["q"]
    ok4 = (seq - seq.shift(3)) == 3
    g["s4"] = g["qv"].rolling(4).sum().where(ok4) * 1e8
    g["rel"] = [pd.Timestamp(y, 3 * q, 1) + pd.offsets.MonthEnd(2) for y, q in zip(g["y"], g["q"])]
    pos = dates.searchsorted(pd.DatetimeIndex(g["rel"]), side="left")
    g = g.assign(i=pos)
    s = pd.Series(np.nan, index=range(len(dates)))
    for i, v in zip(g["i"], g["s4"]):
        if i < len(dates) and pd.notna(v):
            s.iloc[i] = v
    s = pd.Series(s.ffill().to_numpy(), index=dates)
    last = g.dropna(subset=["s4"]).iloc[-1]
    return s, {"last_quarter": f'{int(last["y"])}Q{int(last["q"])}', "last_release_assumed": str(last["rel"].date()),
               "first_quarter": str(g["quarter"].iloc[0])}


# ---------------------------------------------------------------- 汇总
def _ratio(mask: np.ndarray, num_x: np.ndarray, den_x: np.ndarray, den_pos: bool, good: np.ndarray, loss: bool = False) -> np.ndarray:
    """整体法 Σnum / Σden，只对 mask 内两者都有值的股票；den_pos 时只取分母 > 0 的股票（净资产）。
    分母合计 ≤ 0 记空；loss 时只有正好等于 0 才记空，合计亏损就是负值（微盘PE，用户 12-24 定）。"""
    ok = mask & ~np.isnan(num_x) & ~np.isnan(den_x)
    if den_pos:
        ok &= den_x > 0
    num = np.where(ok, num_x, 0.0).sum(axis=1)
    den = np.where(ok, den_x, 0.0).sum(axis=1)
    use = (den != 0) if loss else (den > 0)
    return np.where(good & ok.any(axis=1) & use, num / np.where(use, den, 1.0), np.nan)


def compute(extra: Path, dates: pd.DatetimeIndex, codes: pd.Index, UA: np.ndarray, M: np.ndarray,
            H: np.ndarray | None, fin: np.ndarray | None, log=print) -> tuple[dict[str, np.ndarray], dict]:
    """返回 {列名: T 长度数组}。DY_A 是全A股息率（%），MS-32-01 在外面减 10 年国债。"""
    info: dict = {}
    MV, DV, info["daily_basic"] = daily_panel(extra, dates, codes)
    if MV is None:
        return {}, info
    inc, info["income"] = clean_fin(_read_fin(extra, "income_vip.parquet"), "n_income_attr_p")
    bs, info["balance"] = clean_fin(_read_fin(extra, "balancesheet_vip.parquet"), "total_hldr_eqy_exc_min_int")
    log("归母净利润 TTM …")
    NI = asof_wide(ttm_events(inc), dates, codes)
    BV = asof_wide(latest_events(bs), dates, codes)

    nua = UA.sum(axis=1)
    has_mv = UA & ~np.isnan(MV)
    cover = has_mv.sum(axis=1) / np.maximum(nua, 1)
    good = cover >= MIN_MV_COVER
    mvs = np.where(has_mv, MV, 0.0).sum(axis=1)
    info["mv_cover_min"] = float(cover[nua > 0].min()) if (nua > 0).any() else None
    info["days_dropped_low_cover"] = int((~good & (nua > 0)).sum())
    info["ni_cover_by_mv"] = float(np.nanmean(np.where(good, np.where(has_mv & ~np.isnan(NI), MV, 0.0).sum(axis=1) / np.where(mvs > 0, mvs, np.nan), np.nan)))
    info["bv_cover_by_mv"] = float(np.nanmean(np.where(good, np.where(has_mv & ~np.isnan(BV), MV, 0.0).sum(axis=1) / np.where(mvs > 0, mvs, np.nan), np.nan)))

    out: dict[str, np.ndarray] = {}
    out["MS-27-01"] = _ratio(UA, MV, NI, False, good)
    out["MS-27-02"] = _ratio(UA, MV, BV, True, good)
    if fin is not None:
        nf = UA & ~fin
        out["MS-27-03"] = _ratio(nf, MV, NI, False, good)
        out["MS-27-04"] = _ratio(nf, MV, BV, True, good)
        info["fin_share_of_mv"] = float(np.nanmean(np.where(good, np.where(has_mv & fin, MV, 0.0).sum(axis=1) / np.where(mvs > 0, mvs, np.nan), np.nan)))
    g4, info["gdp"] = gdp4(extra, dates)
    out["MS-28-01"] = np.where(good & (mvs > 0), mvs / g4.to_numpy(), np.nan)
    out["DY_A"] = np.where(good & (mvs > 0), np.where(has_mv, np.nan_to_num(DV) * MV, 0.0).sum(axis=1) / np.where(mvs > 0, mvs, 1.0), np.nan)
    out["MS-36-12"] = _ratio(M, MV, BV, True, good)
    out["MS-36-13"] = _ratio(M, MV, NI, False, good, loss=True)
    if H is not None:
        out["PB_HS300"] = _ratio(H, MV, BV, True, good)
        out["MS-36-14"] = out["MS-36-12"] / out["PB_HS300"] - 1
    info["micro_bv_pos_share"] = float(np.nanmean(np.where(M.any(axis=1), (M & (BV > 0)).sum(axis=1) / np.maximum(M.sum(axis=1), 1), np.nan)))
    return out, info
