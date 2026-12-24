"""按 P0-1 三级指标公式计算方案 v3.1 用到的指标（编号与 P0-1 一致）。

股票池（P0-1 符号说明）：
  U_t    全A个股剔除当日停牌、上市不足 60 个交易日的个股
  U^L_t  U_t 再剔除 ST 及退市整理期个股（涨跌停类指标用）
  U^A_t  当日沪深两市全部上市交易的 A 股（含新股，不含北交所；换手率等全市场合计用）

个股收益 r_{i,t} = c_{i,t} / c_{i,t−1} − 1，c 为后复权收盘价。复权按交易所除权参考价
（前收 − 每股派现）÷（1 + 送转比例）计算，价格四舍五入到分。没有除权信息却超出涨跌幅限制 1.5 个百分点的
日子（漏记的送转、长期停牌复牌等）当天收益不可信，记为空。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import Data, coverage_start, trading_calendar
from .pct import rolling_pct

GEM_REFORM = pd.Timestamp("2020-08-24")   # 创业板注册制，涨跌幅改为 20%
NT_ETFS = ["510300", "510310", "510330", "159919", "510050", "510500", "512100", "159845", "588000", "159915"]  # OS-07/08 E_NT
DELISTING_DAYS = 15                       # 退市整理期按摘牌前最后 15 个交易日近似

# 方案用到、需要滚动分位的指标与窗口（P0-1“分位窗口”列）
PCT_WINDOWS = {
    "MS-03-01": 1260, "MS-03-02": 1260, "MS-03-03": 1260, "MS-03-04": 1260,
    "MS-04-01": 1260, "MS-10-01": 1260, "MS-11-01": 1260,
    "MS-18-01": 756, "MS-27-01": 2520,
    "OS-04-02": 1260, "OS-04-03": 1260, "OS-13-02": 1260,
    "MS-15-01": 1260, "MS-15-02": 1260, "MS-15-04": 1260,   # 期权 IV（用户 12-09 要求接进温度分；数据来自指标库，见 bridge.py）
    # 趋势分动量改 20 日涨跌幅时用（经理 12-09 通知改 20 日线；P0-1 分位窗口 1260）；表里没有的列不出分位
    "OS-01-05": 1260, "OS-01-06": 1260, "OS-01-16": 1260, "OS-01-19": 1260,
}


TOL = 1e-9   # 复权价是逐日连乘出来的，价格相同也会差 1e-16 左右；比均线、比新高新低时差在十亿分之一以内算相等


def round_cents(x):
    """四舍五入到分。价格以 float32 存储（10.15 读出来是 10.1499996），先加一个极小量再取整。"""
    return np.floor(x * 100 + 0.5 + 1e-6) / 100


def limit_pct(board: np.ndarray, dates: pd.DatetimeIndex) -> np.ndarray:
    """非 ST 个股的涨跌幅限制（T×N）：主板 10%；创业板 2020-08-24 前 10%、之后 20%；科创板 20%。"""
    d = dates.to_numpy()[:, None]
    gem = np.where(d >= np.datetime64(GEM_REFORM), 0.20, 0.10)
    return np.select([board[None, :] == "gem", board[None, :] == "star"], [gem, np.full_like(gem, 0.20)], default=0.10)


def _listed_days(dates: pd.DatetimeIndex, list_date: pd.Series) -> np.ndarray:
    """t 日已上市的交易日数（上市当日记 1）。上市早于面板起点的记为很大。"""
    ld = pd.DatetimeIndex(list_date)
    missing = ld.isna()
    pos = dates.searchsorted(ld.where(~missing, dates[-1])).astype(np.int64)
    pos = np.where(missing, 10**9, pos)                                  # 没有上市日期：不纳入
    pos = np.where(~missing & (ld < dates[0]), -10**6, pos)              # 面板开始前已上市
    return np.arange(len(dates))[:, None] - pos[None, :] + 1


def _delisting_mask(close: pd.DataFrame, meta: pd.DataFrame) -> np.ndarray:
    """退市整理期近似：已摘牌个股摘牌前最后 15 个有行情的交易日；名称含“退”尚未摘牌的，最近 15 个交易日。"""
    m = np.zeros(close.shape, dtype=bool)
    has = close.notna().to_numpy()
    name_tui = meta["name"].astype(str).str.contains("退").to_numpy()
    delisted = meta["delist_date"].notna().to_numpy()
    for j in np.flatnonzero(delisted | name_tui):
        rows = np.flatnonzero(has[:, j])
        if len(rows):
            m[rows[-DELISTING_DAYS:], j] = True
    return m


def _avg_corr(ret: np.ndarray, member: np.ndarray, n: int = 20) -> np.ndarray:
    """MS-11-01 个股平均相关性：等价算法 ρ̄ = [Var(Σ z_i) − N] / [N(N−1)]，z 为 20 日收益标准化值（样本标准差）。"""
    T = ret.shape[0]
    out = np.full(T, np.nan)
    for t in range(n - 1, T):
        w = ret[t - n + 1: t + 1]
        ok = member[t] & ~np.isnan(w).any(axis=0)
        x = w[:, ok]
        if x.shape[1] < 30:
            continue
        sd = x.std(axis=0, ddof=1)
        keep = sd > 0
        x, sd = x[:, keep], sd[keep]
        N = x.shape[1]
        z = (x - x.mean(axis=0)) / sd
        out[t] = (z.sum(axis=1).var(ddof=1) - N) / (N * (N - 1))
    return out


def stock_block(data: Data, log=print, use_fund: bool = True) -> tuple[pd.DataFrame, dict]:
    """个股面板类指标。返回（日度指标表, 说明信息）。"""
    P = data.panel()
    meta_all = data.meta()
    close = P["close"]
    start = coverage_start(close, meta_all.reindex(close.columns).dropna(subset=["list_date"]))
    cal = trading_calendar(close)
    cal = cal[cal >= start]
    # 复权与涨跌停要用前一日收盘价，从起点前一天开始取
    i0 = max(0, close.index.get_loc(cal[0]) - 1)
    idx = close.index[i0:]
    idx = idx[idx.isin(cal) | (idx == close.index[i0])]
    codes = close.columns
    meta = meta_all.reindex(codes)
    info = {"panel_start": cal[0], "panel_end": cal[-1], "n_codes": len(codes)}
    if data.hist is not None:
        info["hist"] = data.hist
    if data.ts:   # 新目录（tushare 整段）：网站和报告的来源说明用它
        info["data_source"] = {k: data.source.get(k) for k in ("panel", "st", "pb", "meta", "end", "built_utc")}
    log(f"个股面板 {cal[0].date()} ~ {cal[-1].date()}，{len(codes)} 只")

    c = round_cents(close.loc[idx].astype("float64"))   # 存成 float32，先取整到分：不然平盘股的收益是 ±3e-8，会被算成涨或跌
    # 新目录（tushare 整段）没有派现送转，整段用交易所前收盘价；只有前收盘缺的格子才按前一日收盘算
    cash = P["cash"].loc[idx].astype("float64").fillna(0.0) if "cash" in P else 0.0
    ratio = P["ratio"].loc[idx].astype("float64").fillna(0.0) if "ratio" in P else 0.0
    prev = round_cents(c.ffill().shift(1)).where(c.notna())
    exref = round_cents((prev - cash) / (1 + ratio))
    # 接缝以前（hist 段，tushare）直接用交易所公布的前收盘价，已含除权除息和股权分置对价
    pre = P["preclose"].loc[idx].astype("float64") if "preclose" in P else None
    if pre is not None:   # 存成 float32 后 10.15 读出来是 10.1499996，先取整到分，涨跌停价的半分进位才不会错
        exref = exref.where(pre.isna(), round_cents(pre))
    del prev, cash, ratio, pre
    ret = c / exref - 1
    board = meta["board"].fillna("main").to_numpy()
    lp = limit_pct(board, idx)
    bad = (ret.abs() > lp + 0.015).to_numpy()
    ret = ret.mask(bad)
    ex = exref.to_numpy()
    cv = c.to_numpy()
    hit_up = (cv >= round_cents(ex * (1 + lp)) - 0.001) & ~bad & ~np.isnan(cv) & ~np.isnan(ex)
    hit_dn = (cv <= round_cents(ex * (1 - lp)) + 0.001) & ~bad & ~np.isnan(cv) & ~np.isnan(ex)
    del ex, exref, lp
    amount = P["amount"].loc[idx].astype("float64")
    turn = P["turnover"].loc[idx].astype("float64") / 100
    del P, close  # 省内存：原始宽表不再需要

    # 去掉起点前一天
    keep = idx >= cal[0]
    c, ret, amount, turn = c.loc[keep], ret.loc[keep], amount.loc[keep], turn.loc[keep]
    hit_up, hit_dn, bad = hit_up[keep], hit_dn[keep], bad[keep]
    dates = c.index

    trading = (c.notna() & (amount > 0)).to_numpy()
    U = trading & (_listed_days(dates, meta["list_date"]) >= 60)
    # ST：优先用日度 ST 标记（tushare 模式取 stock_st 当日名单、名单为空的日子用 namechange 还原；旧数据来自 baostock isST）；没有时用当前名称近似（历史 ST 未知）
    fund = data.fundamentals() if use_fund else None
    if fund is not None:
        st_f = fund["is_st"].reindex(index=dates, columns=codes).ffill(limit=5)
        cover = st_f.notna().to_numpy()
        st = (st_f.to_numpy() == 1) | (~cover & meta["is_st_now"].fillna(False).to_numpy().astype(bool)[None, :])
        info["st_source"] = data.st_desc()
        info["st_cover"] = float(cover[U].mean())
    else:
        st = np.broadcast_to(meta["is_st_now"].fillna(False).to_numpy().astype(bool), c.shape)
        info["st_source"] = "当前名称近似（无 ST 历史）"
    UL = U & ~st & ~_delisting_mask(c, meta)

    out = pd.DataFrame(index=dates)
    r = ret.to_numpy()
    ru = np.where(U, r, np.nan)
    # EW_t = EW_{t−1} × (1 + 当日 U_t 平均收益)
    n_ret = (~np.isnan(ru)).sum(axis=1)
    ew_ret = np.where(n_ret > 0, np.nansum(ru, axis=1) / np.maximum(n_ret, 1), 0.0)
    out["EW"] = 1000 * np.cumprod(1 + ew_ret)
    out["N_U"] = U.sum(axis=1)
    out["N_UL"] = UL.sum(axis=1)
    out["ret_cover"] = n_ret / np.maximum(out["N_U"].to_numpy(), 1)
    # MS-08-01 涨跌家数线：AD_t = AD_{t−1} + (UP − DN) / N
    up = (ru > 0).sum(axis=1)
    dn = (ru < 0).sum(axis=1)
    out["AD"] = np.cumsum((up - dn) / np.maximum(out["N_U"].to_numpy(), 1))

    # 后复权价（只用于均线比较）
    adj = pd.DataFrame(np.where(np.isnan(cv[keep]), np.nan, 1 + np.nan_to_num(r)), index=dates, columns=codes)
    adj = adj.fillna(1.0).cumprod().where(c.notna())
    a = adj.to_numpy()
    for n, col in ((20, "MS-05-01"), (60, "MS-05-02")):
        ma = adj.rolling(n, min_periods=int(n * 0.75)).mean().to_numpy()
        valid = U & ~np.isnan(ma)
        out[col] = ((a > ma * (1 + TOL)) & valid).sum(axis=1) / np.maximum(valid.sum(axis=1), 1)
        out.loc[valid.sum(axis=1) == 0, col] = np.nan
        del ma
    del adj, a

    log("平均相关性（逐日）…")
    out["MS-11-01"] = _avg_corr(r, U)

    # OS-13-02 / OS-04-02 涨停、跌停家数占比（U^L）
    nUL = np.maximum(UL.sum(axis=1), 1)
    out["OS-13-01"] = (hit_up & UL).sum(axis=1)
    out["OS-04-01"] = (hit_dn & UL).sum(axis=1)
    out["OS-13-02"] = out["OS-13-01"] / nUL
    out["OS-04-02"] = out["OS-04-01"] / nUL

    # MS-18-01 全市场换手率（当日）：U^A 的 Σ成交额 ÷ Σ流通市值；流通市值 = 成交额 ÷ 换手率
    av = amount.to_numpy()
    tv = turn.to_numpy()
    fmv = np.where((tv > 0) & (av > 0), av / np.where(tv > 0, tv, 1), np.nan)
    ok = trading & ~np.isnan(fmv)
    out["MS-18-01"] = np.where(ok, av, 0).sum(axis=1) / np.where(ok, fmv, 0).sum(axis=1)

    # OS-04-03 破净率（U_t，PB 来自 baostock 市净率 MRQ）
    if fund is not None:
        pb = fund["pb_mrq"].reindex(index=dates, columns=codes).to_numpy()
        pos = U & (pb > 0)
        out["OS-04-03"] = (pos & (pb < 1)).sum(axis=1) / np.maximum(pos.sum(axis=1), 1)
        out["pb_cover"] = pos.sum(axis=1) / np.maximum(U.sum(axis=1), 1)
        out.loc[out["pb_cover"] < 0.5, "OS-04-03"] = np.nan
        info["pb_source"] = data.pb_desc()
    info["bad_ret_share"] = float(bad[U].mean())
    return out, info


def index_block(data: Data, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """加权全A（中证全指 000985）类指标。"""
    wa = data.bars("000985")["close"].astype("float64")
    wa = wa[wa.index >= cal[0] - pd.Timedelta(days=400)]
    o = pd.DataFrame(index=wa.index)
    o["WA"] = wa
    ma60 = wa.rolling(60, min_periods=60).mean()
    o["MS-01-02"] = wa / ma60 - 1
    o["MS-02-05"] = ma60 / ma60.shift(20) - 1
    o["MS-03-01"] = wa / wa.shift(60) - 1
    o["MS-03-02"] = wa / wa.shift(120) - 1
    o["MS-10-01"] = np.sqrt(252) * np.log(wa / wa.shift(1)).rolling(20, min_periods=20).std(ddof=1)
    o["OS-01-09"] = wa / wa.rolling(250, min_periods=250).max() - 1
    o["R20_WA"] = wa / wa.shift(20) - 1
    o["WA_MIN10"] = wa.rolling(10, min_periods=10).min()
    o["WA_MIN50_L10"] = wa.rolling(50, min_periods=50).min().shift(10)
    o["WA_MAX10"] = wa.rolling(10, min_periods=10).max()
    o["WA_MAX50_L10"] = wa.rolling(50, min_periods=50).max().shift(10)
    return o.reindex(cal)


def etf_flows(data: Data, cal: pd.DatetimeIndex) -> tuple[pd.DataFrame, list[str]]:
    """OS-07-01 / OS-08-01 国家队 ETF 净申赎：Σ(份额_t − 份额_{t−1}) × 收盘价_t，按份额公布日对齐到交易日。
    只用份额历史超过 250 个交易日的 ETF（深交所 3 只只有当日快照，没有历史）。"""
    flows, used = [], []
    for code in NT_ETFS:
        try:
            sh = data.series_raw(f"etf_shares_{code}").dropna()
        except FileNotFoundError:
            continue
        if len(sh) < 250:
            continue
        sh = sh.sort_values(["period_end", "release_date"]).drop_duplicates("period_end", keep="first").set_index("period_end")
        px = data.bars(("sh" if code.startswith("5") else "sz") + code)["close"]
        f = (sh["value"].diff() * px.reindex(sh.index)).dropna()
        rel = sh["release_date"].reindex(f.index)
        flows.append(pd.DataFrame({"release": rel.to_numpy(), "flow": f.to_numpy(), "code": code}))
        used.append(code)
    if not flows:
        return pd.DataFrame(index=cal, columns=["OS-07-01", "OS-08-01"], dtype=float), used
    fl = pd.concat(flows)
    # 公布日落到当日或之后的第一个交易日
    pos = cal.searchsorted(pd.DatetimeIndex(fl["release"]))
    fl = fl[pos < len(cal)]
    fl["t"] = cal[pos[pos < len(cal)]]
    daily = fl.groupby("t")["flow"].sum().reindex(cal)
    o = pd.DataFrame(index=cal)
    o["OS-07-01"] = daily
    o["OS-08-01"] = daily.rolling(20, min_periods=15).sum()
    return o, used


def compute(data: Data, log=print, use_fund: bool = True) -> tuple[pd.DataFrame, dict]:
    """全部指标（日度）。返回（指标表, 说明信息）。"""
    sb, info = stock_block(data, log, use_fund)
    cal = sb.index
    ib = index_block(data, cal)
    ind = pd.concat([sb, ib], axis=1)
    ew = ind["EW"]
    ma60 = ew.rolling(60, min_periods=60).mean()
    ind["MS-01-06"] = ew / ma60 - 1
    ind["MS-02-06"] = ma60 / ma60.shift(20) - 1
    ind["MS-03-03"] = ew / ew.shift(60) - 1
    ind["MS-03-04"] = ew / ew.shift(120) - 1
    ind["MS-04-01"] = ind["R20_WA"] - (ew / ew.shift(20) - 1)
    ind["EW_MIN5"] = ew.rolling(5, min_periods=5).min()
    ind["EW_MA60"] = ma60
    # MS-08-03 A/D 线与指数背离
    ad = ind["AD"]
    bottom = (ind["WA_MIN10"] < ind["WA_MIN50_L10"]) & (ad.rolling(10).min() > ad.rolling(50).min().shift(10))
    top = (ind["WA_MAX10"] > ind["WA_MAX50_L10"]) & (ad.rolling(10).max() < ad.rolling(50).max().shift(10))
    div = pd.Series(np.select([bottom, top], [1.0, -1.0], default=0.0), index=cal)
    ind["MS-08-03"] = div.where(ind["WA_MIN50_L10"].notna() & ad.shift(59).notna())
    # MS-27-01 全A PE（TTM）：先用 tushare 指数每日指标里的中证全指滚动市盈率（整体法）；
    # 有三级指标库结果时，__main__ 再用 bridge.from_lib 换成 tushare 个股数据按 P0-1 算的值（用户 12-09）
    ind["MS-27-01"] = data.series_pit("pe_ttm_000985", cal)
    info["pe_source"] = "中证全指（000985）滚动市盈率，tushare 指数每日指标"
    if "OS-04-03" not in ind:
        ind["OS-04-03"] = data.series_pit("pb_below_one_ratio", cal)
        info["pb_source"] = "乐咕乐股全部A股破净率（第三方）"
    fl, used = etf_flows(data, cal)
    ind = pd.concat([ind, fl], axis=1)
    info["etf_used"] = used
    info["wa_last"] = ib["WA"].last_valid_index()
    return ind, info


def add_trend(ind: pd.DataFrame, data: Data, p: dict) -> pd.DataFrame:
    """趋势分按 params.yaml 的均线长度、斜率回看、动量期限要用、指标表里还没有的列（经理 12-09 通知改 20 日线）。
    已有的列不动（原文的 60 日各列照旧，底部修复、基准和对照要用）。公式与 P0-1 及 index_block 相同：
    加权全A 带起点前 400 天的历史算均线（与 index_block 一致），等权全A 从个股面板起点算（与 MS-01-06 一致）。"""
    from .model import BREADTH, MA_DEV, RET, slope_code, trend_spec
    n, k, mom = trend_spec(p)
    if BREADTH[n] not in ind:
        raise ValueError(f"站上{n}日线占比没有算（个股面板只算 20、60 日）")
    wa = data.bars("000985")["close"].astype("float64")
    wa = wa[wa.index >= ind.index[0] - pd.Timedelta(days=400)]
    new = {}
    for side, x in (("WA", wa), ("EW", ind["EW"])):
        ma = x.rolling(n, min_periods=n).mean()
        new[MA_DEV[side][n]] = x / ma - 1
        new[slope_code(side, n, k)] = ma / ma.shift(k) - 1
        for h in mom:
            new[RET[side][h]] = x / x.shift(h) - 1
    for c, v in new.items():
        if c not in ind:
            ind[c] = v.reindex(ind.index)
    return ind


def percentiles(ind: pd.DataFrame) -> pd.DataFrame:
    """指标表里没有的列（例如没有指标库结果时的期权 IV）不出分位。"""
    return pd.DataFrame({k: rolling_pct(ind[k], w) for k, w in PCT_WINDOWS.items() if k in ind}, index=ind.index)
