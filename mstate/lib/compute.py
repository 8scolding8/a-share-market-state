"""三级指标库：按 P0-1 最终版公式逐日计算全部能算的指标（编号与 P0-1 一致）。

- 个股预处理（复权、涨跌停、股票池 U / U^L）与方案 v3.1 的 `inputs.stock_block` 逐行相同，所以两边都有的编号数值一致；
  这里不改 `inputs.py`，只引用它的辅助函数。
- 指数类指标在各指数自己的日线上算，再对齐到交易日历（与 `inputs.index_block` 相同）。
- 序列按公布日取数：水平值用 `series_pit`；两融这类「t 日判定用 t−1 日数据」的，先按数据所属日期算，再整体后移 1 个交易日。
- 截止 2026-12-01。
"""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from ..data import Data, coverage_start, trading_calendar
from ..inputs import TOL, _avg_corr, _delisting_mask, _listed_days, index_block, limit_pct, round_cents
from ..pct import rolling_pct
from . import erp3 as E3
from . import extra as X
from . import valuation as V
from .iv import iv30, load_risk, load_ts_contracts, load_user, load_user_contracts

END = X.END
MICRO_N = 400
# MS-35-02/11 的 6 个板块（P0-1 12-15 版符号 Y_{j,t}，用户 12-15 定）：申万一级行业指数（2021 版）按前一日流通市值加权拼成。
# 申万大类风格指数 801271～801276 tushare 没有行情、官网 2022-12 起且缺 116 天，改用这个；行业归属按成分股多数所在板块，
# 与官网对照（2022-12～2026-12 的 856 天）日收益相关 0.999 以上（qe/_jobs/20261215-04-sw-style-l1-proxy）。
SW_BOARDS = {
    "周期": ["801030", "801040", "801050", "801160", "801170", "801710", "801720", "801950", "801960"],
    "金融地产": ["801180", "801780", "801790"],
    "先进制造": ["801730", "801740", "801880", "801890", "801970", "801230"],
    "科技TMT": ["801080", "801750", "801760", "801770"],
    "消费": ["801010", "801110", "801120", "801130", "801140", "801200", "801210"],
    "医药医疗": ["801150", "801980"],
}
F8_BARS = {"399370": "sz399370", "399371": "sz399371"}                            # 国证成长、国证价值
F8_CSI = ["932430", "932833", "000922", "932365", "H30260"]                       # 质量、低波、红利、自由现金流、300动量
IV_UNDER = {"MS-15-01": "510300", "MS-15-02": "510050", "MS-15-04": "510500"}
SW_MIN_IND = 24      # 申万一级 31 个里至少这么多个有行情才算行业类指标（MS-09-02、MS-35-03/04/06/07/08；75%，我定 12-14）


# ---------------------------------------------------------------- 小工具
def _ma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def _R(s: pd.Series, n: int) -> pd.Series:
    return s / s.shift(n) - 1


def _sum(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).sum()


def release_sum(df: pd.DataFrame, cal: pd.DatetimeIndex, n: int) -> pd.Series:
    """按公布日的近 n 日累计（股东增减持 MS-23-01，P0-1「20日累计」；新发基金 MS-20-01 12-15 删除前也用它），按时点：
    t 日 = 首次公布日落在近 n 个交易日内的各期之和，每期取 t 日已公布的最新值。
    - 首次公布日归到当日或之后的第一个交易日，计入 n 日；
    - 这 n 日内又有修订（补报、更正）的，从修订日起按修订后的值计；
    - 这一期出了 n 日窗口以后才来的修订不计（那是对旧日子的更正，不是近 n 日的新数）。
    数据覆盖期（第一次公布）以前为空。12-14 查明并修正（我定）：原先修订行按修订日把整期再计一次，旧采集任务每次重抓
    都会把变了的旧期按抓取日记成修订（新发基金 43 期，中位数是期末 99 天以后），12-08 的新发基金 20 日累计因此从 45 亿跳到 1,313 亿；
    只计差额也不行——旧期的更正会挤进当天（12-11 读成 221 亿）。
    df：period_end、release_date、value（Data.series_raw）。"""
    df = df.dropna(subset=["period_end", "release_date", "value"]).sort_values(["period_end", "release_date"], kind="stable")
    m = len(cal)
    pos = cal.searchsorted(pd.DatetimeIndex(pd.to_datetime(df["release_date"])))
    val = df["value"].to_numpy(dtype="float64")
    grp = df.groupby("period_end", sort=False)
    k = grp.cumcount().to_numpy()
    i0 = pd.Series(pos, index=df.index).groupby(df["period_end"], sort=False).transform("first").to_numpy()
    prev = grp["value"].shift(1).to_numpy(dtype="float64")
    flow = np.zeros(m)
    adj = np.zeros(m + 1)
    for p, a, j, x, xp in zip(pos, i0, k, val, prev):
        if a >= m:                        # 首次公布在截止日以后
            continue
        if j == 0:
            flow[a] += x
        elif p < min(a + n, m):           # 窗口内的修订：从修订日起换成新值，到这一期出窗口为止
            adj[p] += x - xp
            adj[a + n if a + n < m else m] -= x - xp
    if not (pos < m).any():
        return pd.Series(np.nan, index=cal)
    first = int(i0[k == 0].min())
    s = pd.Series(flow, index=cal).rolling(n, min_periods=n).sum() + np.cumsum(adj[:m])
    return s.where(np.arange(m) >= first + n - 1)     # 同以前：覆盖期开始后满 n 天才出数


def _label(cond: pd.Series | np.ndarray, *inputs: pd.Series) -> pd.Series:
    """0/1 信号；任一输入为空的日子记为空。"""
    v = pd.Series(np.asarray(cond, dtype=float), index=inputs[0].index)
    for s in inputs:
        v = v.where(s.notna())
    return v


def _bar_close(data: Data, code: str) -> pd.Series:
    b = data.bars(code)
    return b.loc[b.index <= END, "close"].astype("float64")


def _xs_std(r: np.ndarray, member: np.ndarray) -> np.ndarray:
    """横截面总体标准差（先截尾到 1%、99% 分位）。"""
    x = np.where(member, r, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        lo = np.nanpercentile(x, 1, axis=1)
        hi = np.nanpercentile(x, 99, axis=1)
        x = np.clip(x, lo[:, None], hi[:, None])
        out = np.nanstd(x, axis=1)
    out[(~np.isnan(x)).sum(axis=1) < 3] = np.nan
    return out


def _fill_gaps(main: pd.DataFrame, alt: pd.DataFrame, tol: float = 1e-5) -> tuple[pd.DataFrame, dict]:
    """用另一份同源数据补 main 的缺格（只补缺的，不改已有的）。两份在重叠格上的最大相对差超过 tol
    （1e-5 约为两位小数的舍入）就整份不补，说明口径不同。返回（补后的表，核对信息）。"""
    alt = alt.reindex(index=main.index, columns=main.columns)
    if not alt.notna().to_numpy().any():
        return main, {"applied": False, "reason": "no alt data"}
    both = main.notna() & alt.notna()
    rel = ((alt - main).abs() / main.abs()).where(both)
    mx = float(np.nanmax(rel.to_numpy())) if both.to_numpy().any() else float("nan")
    gap = main.isna() & alt.notna()
    ok = bool(both.to_numpy().any()) and mx <= tol
    info = {"applied": ok, "overlap_cells": int(both.to_numpy().sum()), "max_rel_diff": mx,
            "filled": {str(c): int(n) for c, n in gap.sum().items() if n} if ok else {}}
    return (main.where(~gap, alt) if ok else main), info


def _style_corr_breadth(close_on_cal: pd.DataFrame, n: int = 20) -> tuple[pd.Series, pd.Series]:
    """MS-35-11 / MS-35-02（及同类写法）：收盘价须已对齐交易日历（缺的日子为空）。
    日收益、n 日涨跌都按交易日算，跨缺口的记空；返回（两两 n 日收益相关的均值，n 日上涨的板块占比）。"""
    corr = _avg_pair_corr(close_on_cal / close_on_cal.shift(1) - 1, n)
    rn = _R(close_on_cal, n)
    k = close_on_cal.shape[1]
    return corr, ((rn > 0).sum(axis=1) / k).where(rn.notna().all(axis=1))


def _avg_pair_corr(ret: pd.DataFrame, n: int = 20) -> pd.Series:
    """各列两两 n 日收益相关系数的平均值；窗口内任一列缺值记空。"""
    cols = list(ret.columns)
    pairs = [(a, b) for i, a in enumerate(cols) for b in cols[i + 1:]]
    acc = [ret[a].rolling(n, min_periods=n).corr(ret[b]) for a, b in pairs]
    m = pd.concat(acc, axis=1)
    return m.mean(axis=1).where(m.notna().all(axis=1))


def _corr_with(ret: np.ndarray, member: np.ndarray, ref: np.ndarray, n: int = 20) -> np.ndarray:
    """MS-36-09：成员个股与参考收益 n 日相关系数的平均值（窗口内收益须齐全）。"""
    T = ret.shape[0]
    out = np.full(T, np.nan)
    for t in range(n - 1, T):
        rr = ref[t - n + 1: t + 1]
        if np.isnan(rr).any() or rr.std() == 0:
            continue
        w = ret[t - n + 1: t + 1][:, member[t]]
        w = w[:, ~np.isnan(w).any(axis=0)]
        if w.shape[1] < 30:
            continue
        sd = w.std(axis=0, ddof=1)
        w = w[:, sd > 0]
        zr = (rr - rr.mean()) / rr.std(ddof=1)
        zw = (w - w.mean(axis=0)) / w.std(axis=0, ddof=1)
        out[t] = float((zw * zr[:, None]).sum(axis=0).mean() / (n - 1))
    return out


def os14_01(v) -> pd.Series:
    """OS-14-01 IV 见顶回落确认：IV 分位（1260 日）10 日内到过 90% 以上、已回落 10 个百分点，且个股平均相关性 5 日下降。
    回看 1260 日比增量窗口长，增量时在拼接后的整段上重算（run.POST_SPLICE）。"""
    piv = rolling_pct(v["MS-15-02"], 1260)
    mx10 = piv.rolling(10, min_periods=10).max()
    rho = v["MS-11-01"]
    cnd = (mx10 > 0.9) & (piv < mx10 - 0.1) & (rho - rho.shift(5) < 0)
    return _label(cnd, piv, mx10, rho.shift(5))


# 回看比增量窗口（incr.WINDOW − incr.REPLACE 行）长、要在拼接后的整段上重算的指标：编号 → (函数, 依赖的列)
POST_SPLICE = {"OS-14-01": (os14_01, ("MS-15-02", "MS-11-01"))}


# ---------------------------------------------------------------- 个股面板
def stock_core(data: Data, extra: Path, log=print) -> tuple[pd.DataFrame, dict]:
    """个股面板类指标。预处理与 inputs.stock_block 逐行相同。"""
    P = data.panel()
    meta_all = data.meta()
    close = P["close"]
    start = coverage_start(close, meta_all.reindex(close.columns).dropna(subset=["list_date"]))
    cal = trading_calendar(close)
    cal = cal[(cal >= start) & (cal <= END)]
    i0 = max(0, close.index.get_loc(cal[0]) - 1)
    idx = close.index[i0:]
    idx = idx[idx.isin(cal) | (idx == close.index[i0])]
    codes = close.columns
    meta = meta_all.reindex(codes)
    info = {"panel_start": str(cal[0].date()), "panel_end": str(cal[-1].date()), "n_codes": len(codes)}
    log(f"个股面板 {cal[0].date()} ~ {cal[-1].date()}，{len(codes)} 只")

    c = round_cents(close.loc[idx].astype("float64"))   # 先取整到分，平盘股收益才是 0（同 inputs.stock_block）
    cash = P["cash"].loc[idx].astype("float64").fillna(0.0) if "cash" in P else 0.0      # 新目录没有派现送转（同 inputs.stock_block）
    ratio = P["ratio"].loc[idx].astype("float64").fillna(0.0) if "ratio" in P else 0.0
    prev = round_cents(c.ffill().shift(1)).where(c.notna())
    exref = round_cents((prev - cash) / (1 + ratio))
    pre = P["preclose"].loc[idx].astype("float64") if "preclose" in P else None   # hist 段：交易所前收盘（同 inputs.stock_block）
    if pre is not None:   # 先取整到分（float32 存储误差，同 inputs.stock_block）
        exref = exref.where(pre.isna(), round_cents(pre))
    del prev, cash, ratio, pre
    ret = c / exref - 1
    board = meta["board"].fillna("main").to_numpy()
    lp = limit_pct(board, idx)
    bad = (ret.abs() > lp + 0.015).to_numpy()
    ret = ret.mask(bad)
    ex = exref.to_numpy()
    cv = c.to_numpy()
    lim_up = round_cents(ex * (1 + lp))
    hit_up = (cv >= lim_up - 0.001) & ~bad & ~np.isnan(cv) & ~np.isnan(ex)
    hit_dn = (cv <= round_cents(ex * (1 - lp)) + 0.001) & ~bad & ~np.isnan(cv) & ~np.isnan(ex)
    log("读个股最高价（炸板率用）…")
    high = data.stock_wide(("high",))["high"]
    hv = high.reindex(index=idx, columns=codes).to_numpy(dtype="float64")
    touch = (hv >= lim_up - 0.001) & ~bad & ~np.isnan(hv) & ~np.isnan(ex)
    del ex, exref, lp, lim_up, hv, high
    amount = P["amount"].loc[idx].astype("float64")
    turn = P["turnover"].loc[idx].astype("float64") / 100
    del P, close

    keep = idx >= cal[0]
    c, ret, amount, turn = c.loc[keep], ret.loc[keep], amount.loc[keep], turn.loc[keep]
    hit_up, hit_dn, bad, touch = hit_up[keep], hit_dn[keep], bad[keep], touch[keep]
    cv = cv[keep]
    dates = c.index

    trading = (c.notna() & (amount > 0)).to_numpy()
    U = trading & (_listed_days(dates, meta["list_date"]) >= 60)
    fund = data.fundamentals()
    if fund is not None:
        st_f = fund["is_st"].reindex(index=dates, columns=codes).ffill(limit=5)
        cover = st_f.notna().to_numpy()
        st = (st_f.to_numpy() == 1) | (~cover & meta["is_st_now"].fillna(False).to_numpy().astype(bool)[None, :])
        info["st_source"] = data.st_desc()
    else:
        st = np.broadcast_to(meta["is_st_now"].fillna(False).to_numpy().astype(bool), c.shape)
        info["st_source"] = "当前名称近似（无 ST 历史）"
    UL = U & ~st & ~_delisting_mask(c, meta)
    bse = np.array([str(k).startswith(("4", "8", "92")) for k in codes])
    UA = trading & ~bse[None, :]
    info["n_bse_codes"] = int(bse.sum())

    out = pd.DataFrame(index=dates)
    r = ret.to_numpy()
    ru = np.where(U, r, np.nan)
    n_ret = (~np.isnan(ru)).sum(axis=1)
    ew_ret = np.where(n_ret > 0, np.nansum(ru, axis=1) / np.maximum(n_ret, 1), 0.0)
    out["EW"] = 1000 * np.cumprod(1 + ew_ret)
    NU = U.sum(axis=1)
    out["N_U"] = NU
    out["N_UL"] = UL.sum(axis=1)
    up = (ru > 0).sum(axis=1)
    dn = (ru < 0).sum(axis=1)
    out["AD"] = np.cumsum((up - dn) / np.maximum(NU, 1))
    out["MS-07-01"] = np.where(NU > 0, up / np.maximum(NU, 1), np.nan)
    out["OS-02-03"] = np.where(NU > 0, dn / np.maximum(NU, 1), np.nan)

    # 后复权价（与 v3.1 相同的构造），用于均线与新高新低
    adj = pd.DataFrame(np.where(np.isnan(cv), np.nan, 1 + np.nan_to_num(r)), index=dates, columns=codes)
    adj = adj.fillna(1.0).cumprod().where(c.notna())
    a = adj.to_numpy()
    for n, col in ((5, "OS-12-01"), (20, "MS-05-01"), (60, "MS-05-02"), (120, "MS-05-03")):
        ma = adj.rolling(n, min_periods=int(n * 0.75)).mean().to_numpy()
        valid = U & ~np.isnan(ma)
        out[col] = ((a > ma * (1 + TOL)) & valid).sum(axis=1) / np.maximum(valid.sum(axis=1), 1)
        out.loc[valid.sum(axis=1) == 0, col] = np.nan
        del ma
    for n, hi_col, lo_col in ((20, "MS-06-01", "MS-06-04"), (60, "MS-06-02", "MS-06-05"), (250, "MS-06-03", "MS-06-06")):
        roll = adj.rolling(n, min_periods=int(n * 0.75))
        mx = roll.max().to_numpy()
        valid = U & ~np.isnan(mx) & ~np.isnan(a)
        nv = valid.sum(axis=1)
        out[hi_col] = np.where(nv > 0, ((a >= mx * (1 - TOL)) & valid).sum(axis=1) / np.maximum(nv, 1), np.nan)
        del mx
        mn = roll.min().to_numpy()
        out[lo_col] = np.where(nv > 0, ((a <= mn * (1 + TOL)) & valid).sum(axis=1) / np.maximum(nv, 1), np.nan)
        del mn
    del adj, a

    log("个股平均相关性、分化度…")
    out["MS-11-01"] = _avg_corr(r, U)
    out["D"] = _xs_std(r, U)

    # 涨跌停、炸板（U^L）
    nUL = np.maximum(UL.sum(axis=1), 1)
    out["OS-13-01"] = (hit_up & UL).sum(axis=1)
    out["OS-04-01"] = (hit_dn & UL).sum(axis=1)
    out["OS-13-02"] = out["OS-13-01"] / nUL
    out["OS-04-02"] = out["OS-04-01"] / nUL
    out["touch_n"] = (touch & UL).sum(axis=1)
    out["break_n"] = (touch & ~hit_up & UL).sum(axis=1)

    # 成交额、换手率、流通市值
    av = amount.to_numpy()
    tv = turn.to_numpy()
    fmv = np.where((tv > 0) & (av > 0), av / np.where(tv > 0, tv, 1), np.nan)
    ok = trading & ~np.isnan(fmv)
    out["MS-18-01"] = np.where(ok, av, 0).sum(axis=1) / np.where(ok, fmv, 0).sum(axis=1)
    out["A"] = np.where(UA, av, 0).sum(axis=1)
    okA = UA & ~np.isnan(fmv)
    out["FMV"] = np.where(okA, fmv, 0).sum(axis=1)

    # OS-04-03 破净率（与 v3.1 相同）
    pb = pe = None
    if fund is not None:
        pb = fund["pb_mrq"].reindex(index=dates, columns=codes).to_numpy(dtype="float64")
        pe = fund["pe_ttm"].reindex(index=dates, columns=codes).to_numpy(dtype="float64")
        pos = U & (pb > 0)
        out["OS-04-03"] = (pos & (pb < 1)).sum(axis=1) / np.maximum(pos.sum(axis=1), 1)
        out["pb_cover"] = pos.sum(axis=1) / np.maximum(U.sum(axis=1), 1)
        out.loc[out["pb_cover"] < 0.5, "OS-04-03"] = np.nan

    # 上市且未摘牌（行业权重、微盘选股用最近一次有成交的流通市值）
    ld = meta["list_date"].to_numpy(dtype="datetime64[ns]")
    dd = meta["delist_date"].fillna(pd.Timestamp("2262-01-01")).to_numpy(dtype="datetime64[ns]")
    dv = dates.to_numpy()[:, None]
    listed = (ld[None, :] <= dv) & (dd[None, :] > dv)
    seed = data.fmv_seed(dates[0], codes) if getattr(data, "start", None) is not None else None
    if seed is not None:   # 增量：接上窗口起点以前最后一次有成交的流通市值（停牌可能比窗口长），与整段算逐值相同
        fmv_ff = pd.DataFrame(np.vstack([seed[None, :], fmv])).ffill().to_numpy()[1:]
    else:
        fmv_ff = pd.DataFrame(fmv).ffill().to_numpy()
    fmv_ff = np.where(listed, fmv_ff, np.nan)

    # ---- 微盘 400（P0-1 符号说明：U^L_t 中 t−1 日流通市值最小的 400 只）
    log("微盘 400 …")
    prev_f = np.vstack([np.full((1, len(codes)), np.nan), fmv_ff[:-1]])
    T, N = r.shape
    M = np.zeros((T, N), dtype=bool)
    for t in range(1, T):
        cand = np.flatnonzero(UL[t] & (prev_f[t] > 0))
        if len(cand) < MICRO_N:
            continue
        pick = cand[np.argpartition(prev_f[t, cand], MICRO_N - 1)[:MICRO_N]]
        M[t, pick] = True
    rm = np.where(M, r, np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        r_micro = np.nanmean(rm, axis=1)
    has_m = M.any(axis=1)
    r_micro = np.where(has_m, r_micro, np.nan)
    first_m = int(np.argmax(has_m)) if has_m.any() else T
    micro = np.full(T, np.nan)
    if first_m < T:
        micro[first_m - 1 if first_m > 0 else 0] = 1000.0
        lvl = 1000.0
        for t in range(first_m, T):
            if not np.isnan(r_micro[t]):
                lvl *= 1 + r_micro[t]
            micro[t] = lvl
    out["MICRO"] = micro
    out["MS-36-06_d"] = np.where(M, np.nan_to_num(av), 0).sum(axis=1) / np.where(out["A"] > 0, out["A"], np.nan)
    okM = M & ~np.isnan(fmv)
    out["MS-36-07_d"] = np.where(okM, av, 0).sum(axis=1) / np.where(okM.any(axis=1), np.where(okM, fmv, 0).sum(axis=1), np.nan)
    out["MS-36-08"] = _avg_corr(r, M)
    out["MS-36-09"] = _corr_with(r, M, r_micro)
    out["DM"] = _xs_std(r, M)
    sgn = np.sign(r_micro)
    same = (np.sign(rm) == sgn[:, None]) & M & ~np.isnan(rm)
    sm = np.where(has_m & (sgn != 0) & ~np.isnan(sgn), same.sum(axis=1) / MICRO_N, np.nan)
    out["SM"] = sm
    out.loc[~has_m, "MS-36-06_d"] = np.nan
    H = X.hs300_members(extra, codes, dates)
    if H is not None:
        info["hs300_members_mean"] = float(H.sum(axis=1)[H.any(axis=1)].mean())
    use_ts_val = V.available(extra)          # 12-08 起：有 tushare 个股总市值和财报时，估值按 P0-1 公式算（见下面行业块之后）
    if pb is not None and not use_ts_val:   # 退路：流通市值加权的替代写法（初版）
        def _harm(member, x, positive_only, loss=False):
            okx = member & ~np.isnan(fmv) & ~np.isnan(x) & ((x > 0) if positive_only else (x != 0))
            num = np.where(okx, fmv, 0).sum(axis=1)
            den = np.where(okx, fmv / np.where(okx, x, 1), 0).sum(axis=1)
            use = (den != 0) if loss else (den > 0)
            return np.where(okx.any(axis=1) & use, num / np.where(use, den, 1), np.nan)
        out["MS-36-12"] = _harm(M, pb, True)
        out["MS-36-13"] = _harm(M, pe, False, loss=True)
        if H is not None:
            out["PB_HS300"] = _harm(H & trading, pb, True)
            out["MS-36-14"] = out["MS-36-12"] / out["PB_HS300"] - 1
    info["micro_first"] = str(dates[first_m].date()) if first_m < T else None

    # ---- 申万一级行业流通市值权重（个股流通市值按 2021 版行业归属加总）
    log("行业权重 …")
    mem, minfo = X.sw_membership(extra, codes, dates)
    info["sw_membership"] = minfo
    fin = None
    if mem is not None:
        fin = (mem == V.FIN_L1[0]) | (mem == V.FIN_L1[1])   # 申万一级银行、非银金融（MS-27-03/04 剔除）
        inds = sorted(set(X.SW21.values()))
        W = {}
        fw = np.nan_to_num(fmv_ff)
        ids, uniq = pd.factorize(mem.ravel())
        ids = ids.reshape(mem.shape)
        del mem
        for j in inds:
            k = list(uniq).index(j) if j in set(uniq) else -2
            W[j] = np.where(ids == k, fw, 0.0).sum(axis=1)
        Wd = pd.DataFrame(W, index=dates)
        tot = Wd.sum(axis=1)
        out_w = Wd.div(tot.where(tot > 0), axis=0)
        info["sw_weight_unmapped_share"] = float(1 - (tot / np.nansum(fw, axis=1)).mean())
    else:
        out_w = None

    # ---- 估值（12-08 第二批：tushare 个股总市值、财报和 GDP，按 P0-1 公式；见 valuation.py 的口径说明）
    if use_ts_val:
        log("估值（tushare 个股总市值和财报）…")
        res, vinfo = V.compute(extra, dates, codes, UA, M, (H & trading) if H is not None else None, fin, log)
        for k, s in res.items():
            out[k] = s
        info["valuation"] = vinfo
    info["bad_ret_share"] = float(bad[U].mean())
    ctx = {"weights": out_w}
    return out, {**info, **{"_ctx": ctx}}


# ---------------------------------------------------------------- 全部指标
def compute_lib(data: Data, extra: Path, log=print) -> tuple[pd.DataFrame, dict]:
    sb, info = stock_core(data, extra, log)
    ctx = info.pop("_ctx")
    cal = sb.index
    ib = index_block(data, cal)
    v = pd.concat([sb, ib], axis=1)
    src: dict[str, str] = {}

    # ---- 加权全A（在指数自己的日线上算，再对齐）
    wab = data.bars("000985")
    wab = wab[wab.index <= END]
    wa = wab["close"].astype("float64")
    wo = pd.DataFrame(index=wa.index)
    ma = {n: wa.rolling(n, min_periods=n).mean() for n in (5, 10, 20, 60, 120, 250)}
    for n, code in ((20, "MS-01-01"), (120, "MS-01-03"), (250, "MS-01-04")):
        wo[code] = wa / ma[n] - 1
    arr = np.select([(ma[20] > ma[60]) & (ma[60] > ma[120]), (ma[20] < ma[60]) & (ma[60] < ma[120])], [1.0, -1.0], 0.0)
    wo["MS-02-01"] = pd.Series(arr, index=wa.index).where(ma[120].notna())
    wo["MS-02-02"] = ma[20] / ma[120] - 1
    wo["MS-10-02"] = np.sqrt(252) * np.log(wa / wa.shift(1)).rolling(60, min_periods=60).std(ddof=1)
    sd20 = wa.rolling(20, min_periods=20).std(ddof=1)
    wo["OS-01-05"] = _R(wa, 20)
    wo["OS-01-07"] = (wa - (ma[20] - 2 * sd20)) / wa
    wo["OS-01-11"] = (wa - ma[20]) / ma[20] * 100
    wo["OS-01-12"] = (wa - ma[60]) / ma[60] * 100
    wo["OS-01-15"] = _R(wa, 5)
    wo["OS-01-16"] = _R(wa, 40)
    cond = (wa > ma[5]) | ((wa > ma[10]) & (wa.shift(1) > ma[10].shift(1)))
    wo["OS-09-01"] = pd.Series(cond.astype(float), index=wa.index).where(ma[10].shift(1).notna())
    # RSI14（Wilder；第 14 日的初值取前 14 日简单平均）
    d = wa.diff()
    g, l = d.clip(lower=0).to_numpy(), (-d).clip(lower=0).to_numpy()
    rsi = np.full(len(wa), np.nan)
    if len(wa) > 14:
        ag, al = g[1:15].mean(), l[1:15].mean()
        rsi[14] = 100 - 100 / (1 + ag / al) if al > 0 else 100.0
        for t in range(15, len(wa)):
            ag = ag * 13 / 14 + g[t] / 14
            al = al * 13 / 14 + l[t] / 14
            rsi[t] = 100 - 100 / (1 + ag / al) if al > 0 else 100.0
    wo["OS-10-01"] = rsi
    wo["R1_WA"] = wa / wa.shift(1) - 1
    for k in ("open", "high", "low"):
        wo[f"WA_{k}"] = wab[k].astype("float64")
    v = pd.concat([v, wo.reindex(cal)], axis=1)

    # ---- 等权全A
    ew = v["EW"]
    mae = {n: ew.rolling(n, min_periods=n).mean() for n in (20, 60, 120, 250)}
    for n, code in ((20, "MS-01-05"), (120, "MS-01-07"), (250, "MS-01-08")):
        v[code] = ew / mae[n] - 1
    arr = np.select([(mae[20] > mae[60]) & (mae[60] > mae[120]), (mae[20] < mae[60]) & (mae[60] < mae[120])], [1.0, -1.0], 0.0)
    v["MS-02-03"] = pd.Series(arr, index=cal).where(mae[120].notna())
    v["MS-02-04"] = mae[20] / mae[120] - 1
    v["MS-01-06"] = ew / mae[60] - 1
    v["MS-02-06"] = mae[60] / mae[60].shift(20) - 1
    v["MS-03-03"] = _R(ew, 60)
    v["MS-03-04"] = _R(ew, 120)
    v["MS-04-01"] = v["R20_WA"] - _R(ew, 20)
    sde = ew.rolling(20, min_periods=20).std(ddof=1)
    v["OS-01-06"] = _R(ew, 20)
    v["OS-01-08"] = (ew - (mae[20] - 2 * sde)) / ew
    v["OS-01-10"] = ew / ew.rolling(250, min_periods=250).max() - 1
    v["OS-01-13"] = (ew - mae[20]) / mae[20] * 100
    v["OS-01-14"] = (ew - mae[60]) / mae[60] * 100
    v["OS-01-18"] = _R(ew, 5)
    v["OS-01-19"] = _R(ew, 40)

    # ---- 宽度
    ad = v["AD"]
    v["MS-08-01"] = ad
    v["MS-08-02"] = ad - ad.shift(20)
    bottom = (v["WA_MIN10"] < v["WA_MIN50_L10"]) & (ad.rolling(10).min() > ad.rolling(50).min().shift(10))
    top = (v["WA_MAX10"] > v["WA_MAX50_L10"]) & (ad.rolling(10).max() < ad.rolling(50).max().shift(10))
    div = pd.Series(np.select([bottom, top], [1.0, -1.0], default=0.0), index=cal)
    v["MS-08-03"] = div.where(v["WA_MIN50_L10"].notna() & ad.shift(59).notna())
    v["MS-07-02"] = _ma(v["MS-07-01"], 20)
    lo, hi = ad.rolling(250, min_periods=250).min(), ad.rolling(250, min_periods=250).max()
    v["OS-02-04"] = ((ad - lo) / (hi - lo)).where(hi > lo)
    v["MS-12-01"] = _ma(v["D"], 20)
    v["OS-03-04"] = v["D"] / _ma(v["D"], 20).shift(1) - 1
    br5 = v["break_n"].rolling(5, min_periods=5).sum()
    tc5 = v["touch_n"].rolling(5, min_periods=5).sum()
    v["OS-04-04"] = (br5 / tc5).where(tc5 > 0)

    # ---- 成交、换手、两融、资金
    A = v["A"].where(v["A"] > 0)
    v["MS-17-01"] = A
    v["MS-17-02"] = _ma(A, 20)
    v["MS-17-03"] = _ma(A, 5) / _ma(A, 20)
    v["MS-18-02"] = _ma(v["MS-18-01"], 20)
    pa = _ma(A, 20).shift(1)
    v["OS-04-05"] = A / pa
    v["OS-04-06"] = (v["R1_WA"] < 0).astype(float).where(v["R1_WA"].notna()) * (A / pa)

    def pe_(field: str) -> pd.Series:
        """按数据所属日期（period_end）取值，首次公布值。"""
        df = data.series_raw(field).dropna()
        df = df.sort_values(["period_end", "release_date"]).drop_duplicates("period_end", keep="first")
        return df.set_index("period_end")["value"].astype("float64").reindex(cal)


    mb = pe_("margin_balance_sh") + pe_("margin_balance_sz")
    mbuy = pe_("margin_buy_sh") + pe_("margin_buy_sz")
    v["MS-19-01"] = mb.shift(1)
    v["MS-19-02"] = (mb / mb.shift(20) - 1).shift(1)
    v["MS-19-03"] = _ma(mbuy / A, 5).shift(1)
    v["MS-19-04"] = (mb / v["FMV"].where(v["FMV"] > 0)).shift(1)
    def fill0(s: pd.Series) -> pd.Series:
        """沪深港通休市日（A 股开市、港股休市）没有记录，按 0 计；只在数据覆盖期内补。"""
        a_, b_ = s.first_valid_index(), s.last_valid_index()
        if a_ is None:
            return s
        return s.fillna(0.0).where((cal >= a_) & (cal <= b_))

    # MS-20-01 新发基金、MS-21-03 北向成交额占比：P0-1 12-15 版删除（用户 12-15 定）
    # MS-21-01 北向、MS-21-02 南向资金净买入：P0-1 12-16 版删除（用户 12-16 定）
    ins = data.series_raw("insider_net_amount")      # 12-16 起由 mstate build 从 tushare stk_holdertrade 算（剔除规则、缺均价用公告日收盘，见 build_insider）
    # 序列每个交易日一行（无公告记 0），到明细截止日为止；截止日以后不当 0 算（我定 12-15）
    v["MS-23-01"] = release_sum(ins, cal, 20).where(cal <= pd.to_datetime(ins["period_end"]).max())

    # ---- 估值（序列按公布日）
    pe_wa = data.series_pit("pe_ttm_000985", cal)      # 中证全指滚动市盈率：tushare 指数每日指标（用户 12-24 定；以前是中证官网，官网两次换口径，前后不可比）
    y10 = data.series_pit("cn_bond_10y", cal)
    if "MS-27-01" in v:                     # 12-08 起由个股数据按 P0-1 算（stock_core → valuation.py）
        v["MS-32-01"] = v["DY_A"] - y10
        src.update({k: "tushare" for k in ("MS-27-01", "MS-27-02", "MS-27-03", "MS-27-04", "MS-28-01", "MS-32-01") if k in v})
    else:                                   # 退路：初版的替代序列
        v["MS-27-01"] = pe_wa
        v["MS-27-02"] = data.series_pit("pb_csi_all", cal)
        v["MS-28-01"] = data.series_pit("mv_to_gdp", cal)
        v["MS-32-01"] = data.series_pit("dividend_yield_csi_all", cal) - y10
        src.update({"MS-27-01": "pe_ttm_000985", "MS-27-02": "pb_csi_all", "MS-28-01": "mv_to_gdp", "MS-32-01": "dividend_yield_csi_all"})
    v["PE_WA"] = pe_wa
    erp = 100 / pe_wa - y10
    v["MS-29-01"] = erp
    # MS-30-01 兴业股债性价比：12-23 起按用户复现的兴证「股债性价比 3.0」公式自己算（0–1，见 erp3.py；由 `python -m mstate erp3` 先算好）。
    # 用户 12-10 给的 xlsx（user-xlsx/xz_erp3.parquet）只留作对照。还没算过时这一项不出值。
    xz = E3.series(extra)
    v["MS-30-01"] = xz.reindex(cal) if xz is not None else pd.Series(np.nan, index=cal)
    if xz is None:
        log("没有 erp3/daily.parquet（python -m mstate erp3），MS-30-01 不出值")

    # ---- 风格与相对强弱（指数）
    idx_close = {k: _bar_close(data, b) for k, b in
                 {"000016": "000016", "000300": "000300", "000852": "000852", "000905": "000905", "399303": "sz399303",
                  "932000": "932000", "399370": "sz399370", "399371": "sz399371", "000918": "000918", "000919": "000919"}.items()}
    R20 = {k: _R(s, 20).reindex(cal) for k, s in idx_close.items()}
    v["MS-04-02"] = v["R20_WA"] - R20["399303"]
    v["MS-04-03"] = v["R20_WA"] - R20["932000"]
    v["MS-33-01"] = R20["000016"] - R20["000852"]
    v["MS-33-02"] = R20["000300"] - R20["399303"]
    v["MS-34-01"] = R20["399370"] - R20["399371"]
    v["MS-34-02"] = R20["000918"] - R20["000919"]

    # 8 个风格（成长、价值、质量、低波、红利、现金流、动量、等权）
    cs = X.csi_style(extra)
    f8 = {k: idx_close[k] for k in F8_BARS}
    for k in F8_CSI:
        if k in cs:
            f8[k] = cs[k].dropna()
    if len(f8) == 7:
        f8r = pd.DataFrame({k: (s / s.shift(1) - 1).reindex(cal) for k, s in f8.items()})
        f8r["EW"] = ew / ew.shift(1) - 1
        v["MS-35-09"] = _avg_pair_corr(f8r, 20)
        r20 = pd.DataFrame({k: _R(s, 20).reindex(cal) for k, s in f8.items()})
        r20["EW"] = _R(ew, 20)
        v["MS-35-10"] = ((r20 > 0).sum(axis=1) / 8).where(r20.notna().all(axis=1))
    info["f8"] = sorted(f8)

    # ---- 申万一级行业（2021 版 31 个）
    inds = sorted(set(X.SW21.values()))
    swc = {}
    for j in inds:
        try:
            swc[j] = _bar_close(data, f"SW{j}")
        except FileNotFoundError:
            info.setdefault("sw_missing", []).append(j)
    swc = pd.DataFrame(swc)
    # bars/SW801120（食品饮料）缺 227 个交易日：用补抓的申万一级日报（同为申万宏源公布的收盘指数）补
    swc, info["sw_l1_fill"] = _fill_gaps(swc, X.sw_l1_close(extra))
    sw_r1 = (swc / swc.shift(1) - 1).reindex(cal)
    have = sw_r1.notna()
    # 12-14 换 tushare 申万日线后，2014-02-21 以前 31 个行业只有 4～20 个有日线；行业数太少时「行业占比」「前 3 行业贡献」
    # 失去意义，有行情的行业不足 SW_MIN_IND（31 个的 75%，同个股均线的有效值门槛）时不计算（我定）
    nh = have.sum(axis=1)
    v["MS-09-02"] = _ma((((sw_r1 > 0) & have).sum(axis=1) / nh).where(nh >= SW_MIN_IND), 5)
    for n, code in ((60, "MS-35-03"), (120, "MS-35-04")):
        m_ = swc.rolling(n, min_periods=n).mean()
        above = (swc > m_).reindex(cal)
        valid = (m_.notna() & swc.notna()).reindex(cal).fillna(False).astype(bool)
        nv = valid.sum(axis=1)
        v[code] = ((above.fillna(False).astype(bool) & valid).sum(axis=1) / nv).where(nv >= SW_MIN_IND)
    w = ctx["weights"]
    if w is not None:
        sw_r20 = (swc / swc.shift(20) - 1).reindex(cal)
        w20 = w.reindex(columns=inds).shift(20)
        CS = w20 * sw_r20
        okc = CS.notna()
        CSp = CS.clip(lower=0).where(okc)
        tot = CSp.sum(axis=1, min_count=1)
        rank = sw_r20.where(okc).rank(axis=1, ascending=False, method="first")
        good = (tot > 0) & (okc.sum(axis=1) >= SW_MIN_IND)
        v["MS-35-06"] = (CSp.where(rank <= 3).sum(axis=1) / tot).where(good)
        v["MS-35-07"] = (CSp.where(rank <= 5).sum(axis=1) / tot).where(good)
        v["MS-35-08"] = ((CSp.div(tot, axis=0)) ** 2).sum(axis=1, min_count=1).where(good)
        v["SW_N_IND"] = okc.sum(axis=1)

    # 6 个板块（MS-35-02/11）：Y_{j,t} = Y_{j,t−1} × (1 + Σ ω_{s,t−1} × (S_{s,t}/S_{s,t−1} − 1))，
    # ω 为板块内各一级行业前一日流通市值占比，流通市值取 tushare 申万一级日线的 float_mv（指数自身的流通市值；
    # 不用 MS-35-06 那种个股加总的，原因见 extra.sw_l1_float_mv）。板块内任一行业当天没有日收益（含跨缺口）
    # 或前一日权重不全就记空，20 日涨跌、20 日相关的窗口内有空也记空（31 个行业 tushare 行情 2014-02-21 起才齐）。
    fl = X.sw_l1_float_mv(extra)
    if len(fl):
        wl = fl.reindex(index=cal).shift(1)
        rb = {}
        for b, js in SW_BOARDS.items():
            rj = sw_r1.reindex(columns=js)
            wj = wl.reindex(columns=js)
            ws = wj.sum(axis=1, min_count=len(js))
            wj = wj.div(ws.where(ws > 0), axis=0)
            rb[b] = (wj * rj).sum(axis=1, min_count=len(js)).where(rj.notna().all(axis=1) & wj.notna().all(axis=1))
        rb6 = pd.DataFrame(rb)
        v["MS-35-11"] = _avg_pair_corr(rb6, 20)
        r20b = np.expm1(np.log1p(rb6).rolling(20, min_periods=20).sum())
        v["MS-35-02"] = ((r20b > 0).sum(axis=1) / len(SW_BOARDS)).where(r20b.notna().all(axis=1))
        for b in SW_BOARDS:                                   # 板块日收益，留给对账（不显示）
            v[f"SWB_{b}"] = rb6[b]
        ok6 = rb6.notna().all(axis=1)
        info["sw_boards_first"] = str(ok6.idxmax().date()) if ok6.any() else None
        info["sw_boards_missing_days"] = int((~ok6.loc[ok6.idxmax():]).sum()) if ok6.any() else None

    # ---- 微盘（滚动部分）
    v["MS-36-06"] = _ma(v["MS-36-06_d"], 20)
    v["MS-36-07"] = _ma(v["MS-36-07_d"], 20)
    v["MS-36-10"] = _ma(v["DM"], 20)
    sm = v["SM"].rolling(20, min_periods=1).mean()     # r^MICRO = 0 的日子不算，均值只算有值的日子
    fm = v["MICRO"].first_valid_index()
    if fm is not None:
        v["MS-36-11"] = sm.where(np.arange(len(cal)) >= cal.get_loc(fm) + 20)
    v["MS-36-15"] = _R(v["MICRO"], 20)

    # ---- 期权、期指
    pcr = X.option_pcr(extra, cal)
    v["MS-14-01"] = pcr["MS-14-01"]
    v["MS-14-02"] = _ma(pcr["MS-14-01"], 5)
    v["MS-14-04"] = pcr["MS-14-04"]
    v["PCR_N_UNDER"] = pcr["n_under"]
    fb, finfo = X.futures_basis(extra, cal, idx_close)
    info["futures"] = finfo
    for vv, code in (("IF", "MS-16-01"), ("IH", "MS-16-02"), ("IC", "MS-16-03"), ("IM", "MS-16-04")):
        if f"B_{vv}" in fb:
            v[code] = _ma(fb[f"B_{vv}"], 20)
    iv_src = {}
    spots = {und: _bar_close(data, "sh" + und) for und in IV_UNDER.values()}
    risk, tinfo = load_ts_contracts(extra)     # 用户 12-24：2015 年起整段用 tushare 收盘价反推，不再前后两个来源拼接
    src = "ts_contracts"
    if len(risk):
        info["iv_ts_contracts"] = tinfo
    else:                                      # 没有反推结果时整段换用别的来源，同样不拼接
        risk, info["iv_user_contracts"] = load_user_contracts(extra)
        src = "user_contracts"
    if not len(risk):
        risk, src = load_risk(extra), "sse_risk"
    user = load_user(extra)
    for code, und in IV_UNDER.items():
        s = None
        if len(risk):
            s = iv30(risk, und, spots[und], cal)["iv30"]
            iv_src[code] = src
        if user is not None and und in user:
            u = user[und].reindex(cal)
            if s is None or s.notna().sum() == 0:
                s = u
                iv_src[code] = "user_file"
            else:
                v[f"{code}_user"] = u
        if s is not None:
            v[code] = s
    info["iv_source"] = iv_src

    # ---- ETF 净申购
    try:
        f_all, einfo = X.etf_daily_flow(extra, cal)
        v["ETF_FLOW"] = f_all
        v["MS-24-01"] = _sum(f_all, 5)
        v["MS-24-02"] = _sum(f_all, 20)
        info["etf_ms24"] = einfo
        f_nt, ninfo = X.etf_daily_flow(extra, cal, X.NT_ETFS)
        v["OS-07-01"] = f_nt
        v["OS-08-01"] = _sum(f_nt, 20)
        info["etf_nt"] = ninfo
    except FileNotFoundError as e:
        info["etf_error"] = str(e)

    # ---- 右侧确认
    b20 = v["MS-05-01"]
    rsi_c = v["OS-10-01"]
    newlow = v["WA_MIN10"] < v["WA_MIN50_L10"]
    nl = lambda s: s.rolling(10).min() > s.rolling(50).min().shift(10)  # noqa: E731
    conf = newlow & (nl(ad) | nl(b20) | nl(rsi_c))
    v["OS-10-02"] = _label(conf, v["WA_MIN50_L10"], ad.shift(59), b20.shift(59), rsi_c.shift(59))
    O, H, L, C = v["WA_open"], v["WA_high"], v["WA_low"], v["WA"]
    c1 = (C > O) & (v["R1_WA"] > 0.01) & (A > 1.2 * pa)
    c2 = (C.shift(1) < O.shift(1)) & (C > O) & (O <= C.shift(1)) & (C >= O.shift(1))
    rng = (H - L)
    c3 = ((np.minimum(O, C) - L) / rng.where(rng > 0) > 0.6) & (rng / C.shift(1) > 0.02)
    v["OS-11-01"] = _label(c1 | c2 | c3, O, H, L, C.shift(1), pa)
    v["OS-12-02"] = _label((v["MS-07-01"] > 0.6) & (v["OS-12-01"] - v["OS-12-01"].shift(1) > 0.10), v["MS-07-01"], v["OS-12-01"].shift(1))
    lu, ld_, brr = v["OS-13-02"], v["OS-04-02"], v["OS-04-04"]
    mlu = lu.rolling(3, min_periods=3).mean()
    mxd = ld_.rolling(5, min_periods=5).max()
    cnd = (mlu > mlu.shift(3)) & (ld_ < 0.5 * mxd) & (mxd >= 0.01) & (brr - brr.shift(3) < 0)
    v["OS-13-03"] = _label(cnd, mlu.shift(3), mxd, brr.shift(3))
    if "MS-15-02" in v:
        v["OS-14-01"] = os14_01(v)

    info["series_src"] = src
    info["cal_start"], info["cal_end"] = str(cal[0].date()), str(cal[-1].date())
    return v, info
