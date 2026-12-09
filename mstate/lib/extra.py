"""读第 2 步补抓的数据（qe/data 下 tushare、etf-ts、etf-ms24、iv-sse、lib-extra），算 ETF 净申购、期权 PCR、期指基差等。

目录（--extra 指到 qe/data）：
  etf-ts/     shares.parquet、close.parquet、universe.csv（scripts/fetch_tushare.py，12-08 起优先用）
  tushare/    raw/fut_daily_cffex.parquet（期指逐合约日线，12-08 起优先用）、raw/opt_*（期权，见 iv.py）
  etf-ms24/   shares.parquet、close.parquet、universe.csv（scripts/fetch_etf_ms24.py，没有 etf-ts 时用）
  iv-sse/     raw/sse_risk_<年>.parquet（scripts/fetch_iv.py）
  lib-extra/  raw/opt_stats_sse_<年>.parquet、opt_stats_szse_<年>.parquet、cffex_<年>.parquet、csi_style.parquet、
              sw_style.parquet、sw_clf.parquet、sw_l1.parquet、hs300_members.parquet（scripts/fetch_lib.py）
"""
from __future__ import annotations

import calendar
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

# 指标库的截止日。`python -m mstate lib --end` 设环境变量 MSTATE_LIB_END（不给 --end 时取中证全指日线最后一天）；
# 直接导入本模块、没设环境变量时沿用第一版的 2026-12-01（用户 12-09 要求更新到最新数据后改成可设）。
END = pd.Timestamp(os.environ.get("MSTATE_LIB_END") or "2026-12-01")
NT_ETFS = ["510300", "510310", "510330", "159919", "510050", "510500", "512100", "159845", "588000", "159915"]
FUT_INDEX = {"IF": "000300", "IH": "000016", "IC": "000905", "IM": "000852"}


def _years(d: Path, prefix: str) -> pd.DataFrame:
    ps = sorted((d / "raw").glob(f"{prefix}_[0-9][0-9][0-9][0-9].parquet"))
    return pd.concat([pd.read_parquet(p) for p in ps], ignore_index=True) if ps else pd.DataFrame()


def _num(s) -> pd.Series:
    return pd.to_numeric(pd.Series(s).astype(str).str.replace(",", "", regex=False), errors="coerce")


# ---------------------------------------------------------------- 日历
def nth_weekday(y: int, m: int, weekday: int, n: int) -> date:
    """y 年 m 月第 n 个星期 weekday（0=周一）。"""
    first = date(y, m, 1)
    off = (weekday - first.weekday()) % 7
    return first + timedelta(days=off + 7 * (n - 1))


def roll_to_trading(d: date, cal: pd.DatetimeIndex) -> pd.Timestamp:
    """遇节假日顺延到下一个交易日；超出已知日历的日子原样返回。"""
    t = pd.Timestamp(d)
    if len(cal) and cal[0] <= t <= cal[-1]:
        i = cal.searchsorted(t)
        return cal[min(i, len(cal) - 1)]
    return t


# ---------------------------------------------------------------- ETF（MS-24、OS-07/08）
def etf_daily_flow(extra: Path, cal: pd.DatetimeIndex, codes: list[str] | None = None) -> tuple[pd.Series, dict]:
    """每日净申购金额 F_t = Σ_e (Sh_{e,t} − Sh_{e,t−1}) × P_{e,t}（元），按份额公布日（下一个交易日）对齐到交易日。

    - 新 ETF 从有份额的第二天起计入（上市前的首发募集不算申购）。
    - 份额折算（拆分、合并）当天不计入：份额变动 ≥ 50% 且收盘价反向变动、两者乘积与 1 相差不到 10%。
    - 同一 ETF 份额中间缺几天时，按相邻两次份额之差计入有份额的那天。
    - 只用交易日的份额：tushare 份额表里有 35 个非交易日（多为季末，来自定期报告），这些天没有收盘价，
      留着会让「前一交易日 → 非交易日」那段份额变化没有价格、被漏算。去掉后，变化并入下一个交易日。
    """
    d = etf_dir(extra)
    sh = pd.read_parquet(d / "shares.parquet")
    px = pd.read_parquet(d / "close.parquet")
    sh = sh[pd.DatetimeIndex(sh.index).isin(pd.DatetimeIndex(px.index))]   # 有收盘价的日子 = 交易日
    u = pd.read_csv(d / "universe.csv", dtype={"code": str})
    use = codes if codes is not None else list(u["code"])
    use = [c for c in use if c in sh.columns]
    sh = sh[use].sort_index()
    px = px.reindex(columns=use).sort_index()
    flows, splits = {}, []
    for c in use:
        s = sh[c].dropna()
        s = s[s > 0]
        if len(s) < 2:
            continue
        p = px[c].reindex(s.index)
        if p.isna().all():
            p = px[c].dropna().reindex(s.index, method="ffill")
        ds = s.diff()
        r_sh = s / s.shift(1)
        p_full = px[c].dropna()
        p_prev = p_full.shift(1).reindex(s.index)
        r_px = p / p_prev
        split = (np.abs(np.log(r_sh)) > np.log(1.5)) & (np.abs(np.log(r_sh * r_px)) < 0.1)
        for t in s.index[split.fillna(False).to_numpy()]:
            splits.append((c, str(t.date())))
        f = (ds * p).where(~split.fillna(False))
        flows[c] = f.iloc[1:]
    F = pd.DataFrame(flows)
    daily = F.sum(axis=1, min_count=1)
    # 公布日 = 份额日期之后的下一个交易日
    pos = cal.searchsorted(daily.index, side="right")
    ok = pos < len(cal)
    rel = pd.Series(daily.to_numpy()[ok], index=cal[pos[ok]])
    out = rel.groupby(level=0).sum(min_count=1).reindex(cal)
    have = F.notna().sum(axis=1)
    info = {"source": d.name, "etfs": len(F.columns), "splits_excluded": splits,
            "first": str(F.index.min().date()) if len(F) else None,
            "n_by_year_end": {int(y): int(g.iloc[-1]) for y, g in have.groupby(have.index.year)}}
    return out, info


def etf_dir(extra: Path) -> Path:
    """12-08 起 ETF 名单、份额、收盘价用 tushare（etf-ts，scripts/fetch_tushare.py）；没有时退回交易所抓取的 etf-ms24。"""
    t = extra / "etf-ts"
    return t if (t / "shares.parquet").exists() and (t / "close.parquet").exists() else extra / "etf-ms24"


def etf_universe(extra: Path) -> pd.DataFrame:
    return pd.read_csv(etf_dir(extra) / "universe.csv", dtype={"code": str})


# ---------------------------------------------------------------- 期权 PCR（MS-14）
def option_pcr(extra: Path, cal: pd.DatetimeIndex) -> pd.DataFrame:
    """510050、510300（上交所）和 159919（深交所）的认沽 / 认购成交量与持仓量合计。"""
    d = extra / "lib-extra"
    a = _years(d, "opt_stats_sse")
    rows = []
    if len(a):
        a = a[a["合约标的代码"].astype(str).isin(["510050", "510300"])]
        rows.append(pd.DataFrame({"date": pd.to_datetime(a["date"]), "code": a["合约标的代码"].astype(str),
                                  "cv": _num(a["认购成交量"]).to_numpy(), "pv": _num(a["认沽成交量"]).to_numpy(),
                                  "co": _num(a["未平仓认购合约数"]).to_numpy(), "po": _num(a["未平仓认沽合约数"]).to_numpy()}))
    b = _years(d, "opt_stats_szse")
    if len(b):
        b = b[b["合约标的代码"].astype(str) == "159919"]
        rows.append(pd.DataFrame({"date": pd.to_datetime(b["date"]), "code": "159919",
                                  "cv": _num(b["认购成交量"]).to_numpy(), "pv": _num(b["认沽成交量"]).to_numpy(),
                                  "co": _num(b["未平仓认购合约数"]).to_numpy(), "po": _num(b["未平仓认沽合约数"]).to_numpy()}))
    if not rows:
        return pd.DataFrame(index=cal, columns=["MS-14-01", "MS-14-04", "n_under"], dtype=float)
    x = pd.concat(rows).drop_duplicates(["date", "code"], keep="last")
    g = x.groupby("date")[["cv", "pv", "co", "po"]].sum(min_count=1)
    n = x.groupby("date")["code"].nunique()
    o = pd.DataFrame(index=cal)
    o["MS-14-01"] = (g["pv"] / g["cv"]).reindex(cal)
    o["MS-14-04"] = (g["po"] / g["co"]).reindex(cal)
    o["n_under"] = n.reindex(cal)
    return o


# ---------------------------------------------------------------- 期指基差（MS-16）
def cffex_daily(extra: Path) -> tuple[pd.DataFrame, str]:
    """股指期货逐合约日线（symbol, date, close）。12-08 起用 tushare fut_daily（ts_code 如 IF2212.CFX）；没有时退回 akshare 抓的 lib-extra/cffex。"""
    p = extra / "tushare" / "raw" / "fut_daily_cffex.parquet"
    if p.exists():
        x = pd.read_parquet(p, columns=["ts_code", "trade_date", "close"])
        return pd.DataFrame({"symbol": x["ts_code"].astype(str).str.split(".").str[0],
                             "date": pd.to_datetime(x["trade_date"].astype(str), format="%Y%m%d"),
                             "close": x["close"]}), "tushare fut_daily"
    return _years(extra / "lib-extra", "cffex"), "akshare cffex"


def futures_basis(extra: Path, cal: pd.DatetimeIndex, index_close: dict[str, pd.Series]) -> tuple[pd.DataFrame, dict]:
    """B_t = (F_t / S_t − 1) × 365 / D_t；F 为距到期不少于 7 个自然日的最近月份合约收盘价，到期日 = 合约月第三个星期五（遇节假日顺延）。"""
    raw, src = cffex_daily(extra)
    out = pd.DataFrame(index=cal)
    info = {"source": src}
    if raw.empty:
        return out, info
    raw = raw.assign(date=pd.to_datetime(raw["date"]), close=_num(raw["close"]).to_numpy(), symbol=raw["symbol"].astype(str).str.upper())
    raw = raw[raw["close"] > 0]
    exp_cache: dict[str, pd.Timestamp] = {}

    def expiry(sym: str) -> pd.Timestamp:
        if sym not in exp_cache:
            yy, mm = int(sym[2:4]), int(sym[4:6])
            exp_cache[sym] = roll_to_trading(nth_weekday(2000 + yy, mm, 4, 3), cal)
        return exp_cache[sym]

    for v, idx in FUT_INDEX.items():
        x = raw[raw["symbol"].str.match(rf"^{v}\d{{4}}$")].copy()
        if x.empty:
            continue
        x["exp"] = x["symbol"].map(expiry)
        x["D"] = (x["exp"] - x["date"]).dt.days
        x = x[x["D"] >= 7].sort_values(["date", "exp"]).drop_duplicates("date", keep="first").set_index("date")
        S = index_close[idx].reindex(x.index)
        B = (x["close"] / S - 1) * 365 / x["D"]
        b = B.reindex(cal)
        out[f"B_{v}"] = b
        info[v] = {"first": str(x.index.min().date()), "last": str(x.index.max().date())}
    return out, info


# ---------------------------------------------------------------- 风格、行业
def csi_style(extra: Path) -> pd.DataFrame:
    p = extra / "lib-extra" / "raw" / "csi_style.parquet"
    if not p.exists():
        return pd.DataFrame()
    x = pd.read_parquet(p)
    x = x.assign(date=pd.to_datetime(x["日期"]), close=_num(x["收盘"]).to_numpy())
    return x.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()


def sw_style(extra: Path) -> pd.DataFrame:
    p = extra / "lib-extra" / "raw" / "sw_style.parquet"
    if not p.exists():
        return pd.DataFrame()
    x = pd.read_parquet(p)
    x = x.assign(date=pd.to_datetime(x["日期"]), code=x["代码"].astype(str), close=_num(x["收盘"]).to_numpy())
    return x.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()


def sw_l1_close(extra: Path) -> pd.DataFrame:
    """申万一级行业日报（index_analysis_daily_sw「一级行业」）的收盘指数，日期 × 指数代码；用来补 bars/SW* 的缺口。"""
    p = extra / "lib-extra" / "raw" / "sw_l1.parquet"
    if not p.exists():
        return pd.DataFrame()
    x = pd.read_parquet(p, columns=["指数代码", "发布日期", "收盘指数"])
    x = x.assign(date=pd.to_datetime(x["发布日期"]), code=x["指数代码"].astype(str), close=_num(x["收盘指数"]).to_numpy())
    return x.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()


# 申万行业代码前两位 → 2021 版一级行业指数
SW21 = {"11": "801010", "22": "801030", "23": "801040", "24": "801050", "27": "801080", "28": "801880", "33": "801110",
        "34": "801120", "35": "801130", "36": "801140", "37": "801150", "41": "801160", "42": "801170", "43": "801180",
        "45": "801200", "46": "801210", "48": "801780", "49": "801790", "51": "801230", "61": "801710", "62": "801720",
        "63": "801730", "64": "801890", "65": "801740", "71": "801750", "72": "801760", "73": "801770", "74": "801950",
        "75": "801960", "76": "801970", "77": "801980"}
SW21_START = pd.Timestamp("2021-07-30")   # 行业归属历史里 2021 版代码的起始日


def sw_membership(extra: Path, codes: pd.Index, dates: pd.DatetimeIndex) -> tuple[np.ndarray | None, dict]:
    """个股在每个交易日所属的申万一级行业（2021 版），返回 T×N 的行业指数代码数组（无则为空字符串）。

    - 2021-07-30 起用当时的 2021 版归属；
    - 之前：有 2021 版归属的个股向前沿用它最早的 2021 版行业；2021 年前已退市的，按旧代码前两位，
      再按「旧版一级 → 2021 版一级」在两版都有归属的个股中的多数对应关系归入（我定，写进口径说明）。
    """
    p = extra / "lib-extra" / "raw" / "sw_clf.parquet"
    if not p.exists():
        return None, {"error": "缺 sw_clf"}
    x = pd.read_parquet(p)
    x["code"] = x["symbol"].astype(str).str.zfill(6)
    x["start"] = pd.to_datetime(x["start_date"])
    x["p2"] = x["industry_code"].astype(str).str[:2]
    x = x.sort_values(["code", "start"])
    new = x[x["start"] >= SW21_START]
    first21 = new.groupby("code")["p2"].first()
    old_last = x[x["start"] < SW21_START].groupby("code")["p2"].last()
    both = pd.concat([old_last.rename("old"), first21.rename("new")], axis=1, join="inner")
    major = both.groupby("old")["new"].agg(lambda s: s.value_counts().index[0])
    T, N = len(dates), len(codes)
    out = np.full((T, N), "", dtype=object)
    pos = {c: j for j, c in enumerate(codes)}
    dv = dates.to_numpy()
    for code, g in x.groupby("code"):
        j = pos.get(code)
        if j is None:
            continue
        back = first21.get(code)
        if back is None:
            o = g["p2"].iloc[-1]
            back = major.get(o, o)
        st = g["start"].to_numpy()
        p2 = g["p2"].to_numpy()
        k = np.searchsorted(st, dv, side="right") - 1
        lab = np.where(k >= 0, p2[np.clip(k, 0, None)], "")
        pre = dv < np.datetime64(SW21_START)
        lab = np.where(pre & (k >= 0), back, lab)
        out[:, j] = [SW21.get(v, "") for v in lab]
    info = {"major_old_to_new": {k: v for k, v in major.items()}, "n_codes_mapped": int((out != "").any(axis=0).sum())}
    return out, info


def hs300_members(extra: Path, codes: pd.Index, dates: pd.DatetimeIndex) -> np.ndarray | None:
    p = extra / "lib-extra" / "raw" / "hs300_members.parquet"
    if not p.exists():
        return None
    x = pd.read_parquet(p)
    x["code"] = x["code"].astype(str).str.split(".").str[-1]
    x["date"] = pd.to_datetime(x["date"])
    snaps = sorted(x["date"].unique())
    pos = {c: j for j, c in enumerate(codes)}
    m = np.zeros((len(dates), len(codes)), dtype=bool)
    k = np.searchsorted(np.array(snaps, dtype="datetime64[ns]"), dates.to_numpy(), side="right") - 1
    cols = {s: [pos[c] for c in x.loc[x["date"] == s, "code"] if c in pos] for s in snaps}
    for i, kk in enumerate(k):
        if kk >= 0:
            m[i, cols[snaps[kk]]] = True
    return m
