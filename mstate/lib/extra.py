"""读第 2 步补抓的数据（qe/data 下 tushare、etf-ts、etf-ms24、iv-sse、lib-extra），算 ETF 净申购、期权 PCR、期指基差等。

目录（--extra 指到 qe/data）：
  p2-raw/tushare/  新原始层（mstate collect 每天增量更新；用户 12-14 要求采集换成 tushare）。有它时下面几项都从这里读：
              fund_share、fund_daily（ETF 份额、收盘）、opt_daily + opt_basic（期权成交量、持仓量 PCR；持仓量 12-16 起也用 tushare）、fut_daily（期指）、
              index_weight（沪深300 成分）、index_member_all（申万 2021 版行业归属，12-16 起）；估值的每日指标和财报见 valuation.py。
              设 MSTATE_OLD_EXTRA=1 时退回旧目录（对账用）。用户 12-16 定「全部用 tushare」。
  etf-ts/     shares.parquet、close.parquet、universe.csv（scripts/fetch_tushare.py，12-08 起优先用；12-14 起只用它的 universe.csv）
  tushare/    raw/fut_daily_cffex.parquet（期指逐合约日线，12-08 起优先用）、raw/opt_*（期权，见 iv.py）
  etf-ms24/   shares.parquet、close.parquet、universe.csv（scripts/fetch_etf_ms24.py，没有 etf-ts 时用）；raw/szse_jjgm.parquet（深交所逐只规模，12-16 起不再用于订正）
  iv-sse/     raw/sse_risk_<年>.parquet（scripts/fetch_iv.py）
  lib-extra/  raw/opt_stats_sse_<年>.parquet、opt_stats_szse_<年>.parquet、cffex_<年>.parquet、csi_style.parquet、
              sw_clf.parquet、sw_l1.parquet、hs300_members.parquet（scripts/fetch_lib.py）。有 p2-raw 时只读 csi_style（中证风格指数，
              官网没给到的日子用 tushare 补）；其余只在没有 p2-raw 或对账时用。
              sw_style.parquet（申万大类风格）12-15 起不再读：MS-35-02/11 改由申万一级行业拼板块（compute.py 的 SW_BOARDS）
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


def p2(extra: Path) -> Path | None:
    """新原始层 <extra>/p2-raw/tushare；没有，或设了 MSTATE_OLD_EXTRA=1（用旧目录对账）时返回 None。"""
    p = Path(extra) / "p2-raw" / "tushare"
    return None if os.environ.get("MSTATE_OLD_EXTRA") or not (p / "trade_cal").is_dir() else p


def _p2_wide(folder: Path, col: str, scale: float = 1.0) -> pd.DataFrame:
    """p2-raw 一个代码一个文件的目录 → 日期 × 6 位代码的宽表。"""
    ps = sorted(folder.glob("*.parquet"))
    if not ps:
        return pd.DataFrame()
    x = pd.concat([pd.read_parquet(p, columns=["ts_code", "trade_date", col]) for p in ps], ignore_index=True)
    x = x.assign(date=pd.to_datetime(x["trade_date"].astype(str), format="%Y%m%d"), code=x["ts_code"].astype(str).str[:6],
                 v=pd.to_numeric(x[col], errors="coerce") * scale).dropna(subset=["v"])
    return x.drop_duplicates(["date", "code"], keep="last").pivot(index="date", columns="code", values="v").sort_index()


def sw_l1_float_mv(extra: Path) -> pd.DataFrame:
    """tushare 申万一级行业日线（sw_daily）里指数自身的流通市值 float_mv（万元），日期 × 6 位指数代码。
    MS-35-02/11 拼 6 个板块的权重（P0-1 12-15 版）。12-15 实测：按它加权拼出的板块与申万官网大类风格指数日收益相关
    0.999 以上；改用个股流通市值按行业加总（MS-35-06 的口径）时周期、金融地产只有约 0.985——国有大股东持股多的行业，
    个股流通股本里含大股东持股，加总后接近总市值（_jobs/20261215-06-p01-dashboard/check-changes*.json）。"""
    r = p2(extra)
    return _p2_wide(r / "sw_daily", "float_mv") if r is not None else pd.DataFrame()


def _szse_ref(extra: Path) -> pd.DataFrame | None:
    """深交所逐只规模（etf-ms24/raw/szse_jjgm，万份，两位小数）→ 日期 × 代码的份额宽表（份）。同 scripts/fetch_tushare.py。"""
    zp = Path(extra) / "etf-ms24" / "raw" / "szse_jjgm.parquet"
    if not zp.exists():
        return None
    z = pd.read_parquet(zp).dropna(subset=["size_date"])
    r = pd.DataFrame({"date": pd.to_datetime(z["size_date"]), "code": z["code"].astype(str),
                      "shares": pd.to_numeric(z["current_size"].astype(str).str.replace(",", ""), errors="coerce") * 1e4}).dropna()
    return r.drop_duplicates(["date", "code"], keep="last").pivot(index="date", columns="code", values="shares").sort_index()


def szse_fix(shares: pd.DataFrame, extra: Path) -> tuple[pd.DataFrame, list]:
    """按深交所逐只规模订正 tushare 份额里的日期错位（12-08 查明：2025-07-08 tushare 深交所 ETF 份额全部沿用了 07-07 的值）。
    同 scripts/fetch_tushare.py 的 szse_fix：每只 ETF 两边差一个固定零头（深交所只到 100 份）；某天偏离这个零头超过 1000 份，
    就以深交所为准（深交所当天份额 + 固定零头）。没有深交所逐只数据的代码保持原样。"""
    ref = _szse_ref(extra)
    if ref is None:
        return shares, []
    out, fixes = shares.copy(), []
    for c in ref.columns.intersection(out.columns):
        j = pd.concat([out[c].rename("ts"), ref[c].rename("ref")], axis=1, join="inner").dropna()
        if j.empty:
            continue
        gap = j["ts"] - j["ref"]
        g0 = float(gap.median())
        for d in gap.index[(gap - g0).abs() > 1000]:
            new = float(round(j.at[d, "ref"] + g0))
            fixes.append({"code": c, "date": str(d.date()), "tushare": float(j.at[d, "ts"]), "szse": round(float(j.at[d, "ref"])), "fixed": new})
            out.at[d, c] = new
    return out, fixes


def etf_frames(extra: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, str, list]:
    """ETF 份额（份）、收盘价宽表、名单、来源、订正记录。有 p2-raw 时份额和收盘从 p2-raw 读，名单仍用 etf-ts/universe.csv
    （scripts/fetch_tushare.py 选的，12-08 逐条核过）；否则同 12-08 起的 etf-ts / etf-ms24。
    12-16 起不再按深交所逐只规模订正（用户 12-16 定「全部用 tushare」）：tushare 2025-07-08 深交所 ETF 份额全部沿用 07-07 的值，
    这一天的份额变化并入下一个交易日。"""
    d = etf_dir(extra)
    u = pd.read_csv(d / "universe.csv", dtype={"code": str})
    q = p2(extra)
    if q is not None and (q / "fund_share").is_dir() and (q / "fund_daily").is_dir():
        sh = _p2_wide(q / "fund_share", "fd_share", 1e4)
        px = _p2_wide(q / "fund_daily", "close")
        end = END
        return sh[sh.index <= end], px[px.index <= end], u, "p2-raw（tushare fund_share / fund_daily）", []
    return pd.read_parquet(d / "shares.parquet"), pd.read_parquet(d / "close.parquet"), u, d.name, []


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
    sh, px, u, src, fixes = etf_frames(extra)
    sh = sh[pd.DatetimeIndex(sh.index).isin(pd.DatetimeIndex(px.index))]   # 有收盘价的日子 = 交易日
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
    info = {"source": src, "etfs": len(F.columns), "splits_excluded": splits, "szse_fixes": len(fixes),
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
    """510050、510300（上交所）和 159919（深交所）的认沽 / 认购成交量与持仓量合计。
    有 p2-raw 时两个 PCR 都由 tushare 逐合约日线（opt_daily 的 vol、oi）按合约表（opt_basic 的标的、认购认沽、到期日）汇总
    （用户 12-16 定「全部用 tushare」）；否则用交易所每日统计（lib-extra，旧目录对账用）。
    - 成交量 PCR（MS-14-01）：与交易所每日统计逐日全同（12-14 对账）。
    - 持仓量 PCR（MS-14-04）：P0-1 写「t 日收盘后未平仓合约张数」，当天到期的合约收盘后已行权了结，不计入（我定 12-16）；
      这样上交所与交易所公布的未平仓数 4,567 天里 4,021 天全同。深交所 159919 的 tushare 持仓量比深交所公布的多，
      中位数约 7.6%（成交量逐日全同），原因不明，照 tushare 原值用。"""
    q = p2(extra)
    if q is not None and (q / "opt_daily").is_dir():
        x = _opt_stats_p2(q)
        if len(x):
            return _pcr(x, cal)
    ex = _opt_stats_ex(extra)
    if not len(ex):
        return pd.DataFrame(index=cal, columns=["MS-14-01", "MS-14-04", "n_under"], dtype=float)
    return _pcr(ex, cal)


def _opt_stats_ex(extra: Path) -> pd.DataFrame:
    """交易所期权分品种每日统计（lib-extra，scripts/fetch_lib.py 的 opt_sse、opt_szse）：date、code、cv、pv、co、po。"""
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
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


PCR_UNDERS = {"SSE": ["510050", "510300"], "SZSE": ["159919"]}


def _opt_stats_p2(q: Path) -> pd.DataFrame:
    """tushare 逐合约日线按标的、认购认沽汇总：date、code（标的）、cv、pv（成交量，张）、co、po（持仓量，张）。
    持仓量不计当天到期的合约（收盘后已了结，见 option_pcr）；成交量照计。"""
    rows = []
    for ex, unders in PCR_UNDERS.items():
        bp = q / "opt_basic" / f"opt_basic_{ex}.parquet"
        ps = sorted((q / "opt_daily").glob(f"opt_daily_{ex}_[0-9][0-9][0-9][0-9].parquet"))
        if not bp.exists() or not ps:
            continue
        b = pd.read_parquet(bp, columns=["ts_code", "opt_code", "call_put", "maturity_date"])
        b["under"] = b["opt_code"].astype(str).str.extract(r"(\d{6})")[0]
        b = b[b["under"].isin(unders)]
        d = pd.concat([pd.read_parquet(p, columns=["ts_code", "trade_date", "vol", "oi"]) for p in ps], ignore_index=True)
        d = d.merge(b[["ts_code", "under", "call_put", "maturity_date"]], on="ts_code", how="inner")
        d["oi"] = d["oi"].where(d["maturity_date"].astype(str) != d["trade_date"].astype(str), 0.0)
        g = d.groupby(["trade_date", "under", "call_put"])[["vol", "oi"]].sum(min_count=1).unstack("call_put")
        if g.empty:
            continue
        rows.append(pd.DataFrame({"date": pd.to_datetime(g.index.get_level_values(0).astype(str), format="%Y%m%d"),
                                  "code": g.index.get_level_values(1), "cv": g[("vol", "C")].to_numpy(), "pv": g[("vol", "P")].to_numpy(),
                                  "co": g[("oi", "C")].to_numpy(), "po": g[("oi", "P")].to_numpy()}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def _pcr(x: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DataFrame:
    x = x.drop_duplicates(["date", "code"], keep="last")
    g = x.groupby("date")[["cv", "pv", "co", "po"]].sum(min_count=1)
    n = x.groupby("date")["code"].nunique()
    o = pd.DataFrame(index=cal)
    o["MS-14-01"] = (g["pv"] / g["cv"]).reindex(cal)
    o["MS-14-04"] = (g["po"] / g["co"]).reindex(cal)
    o["n_under"] = n.reindex(cal)
    return o


# ---------------------------------------------------------------- 期指基差（MS-16）
def cffex_daily(extra: Path) -> tuple[pd.DataFrame, str]:
    """股指期货逐合约日线（symbol, date, close）。12-08 起用 tushare fut_daily（ts_code 如 IF2212.CFX）；没有时退回 akshare 抓的 lib-extra/cffex。
    12-14 起有 p2-raw 时读 p2-raw/tushare/fut_daily/fut_daily_CFFEX.parquet（同一接口，每天增量）。"""
    q = p2(extra)
    p = q / "fut_daily" / "fut_daily_CFFEX.parquet" if q is not None else extra / "tushare" / "raw" / "fut_daily_cffex.parquet"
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
    """中证风格指数收盘，日期 × 代码。以中证指数公司官网为准；官网当晚还没给到的日子用 tushare 同一只指数的收盘补，
    官网给了以后自动换回。12-22 晚 18:30 官网的中证红利只到 12-18，8 只风格缺一只，MS-35-09/10 当天就没有读数。
    12-22 实测：五只指数两边重合的日子最多差 0.01（tushare 四位小数，取两位时的进位），补上再换回，读数基本不变。"""
    p = extra / "lib-extra" / "raw" / "csi_style.parquet"
    if not p.exists():
        return pd.DataFrame()
    x = pd.read_parquet(p)
    x = x.assign(date=pd.to_datetime(x["日期"]), close=_num(x["收盘"]).to_numpy())
    w = x.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    r = p2(extra)
    for c in w.columns if r is not None else []:
        q = r / "index_daily" / f"{c}_CSI.parquet"
        if not q.exists():
            continue
        t = pd.read_parquet(q, columns=["trade_date", "close"])
        t = pd.Series(_num(t["close"]).round(2).to_numpy(), index=pd.to_datetime(t["trade_date"].astype(str), format="%Y%m%d")).dropna()
        t = t[~t.index.duplicated(keep="last")]
        w = w.reindex(w.index.union(t.index[t.index > w[c].first_valid_index()]))
        w[c] = w[c].fillna(t)
    return w


def sw_l1_close(extra: Path) -> pd.DataFrame:
    """申万一级行业日报（index_analysis_daily_sw「一级行业」）的收盘指数，日期 × 指数代码；用来补 bars/SW* 的缺口。
    有 p2-raw 时不用（返回空表）：12-14 换 tushare 申万日线后它一格都没补过，用户 12-16 定「全部用 tushare」。"""
    p = extra / "lib-extra" / "raw" / "sw_l1.parquet"
    if p2(extra) is not None or not p.exists():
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

    有 p2-raw 时用 tushare index_member_all（申万 2021 版成分，含已调出的历史记录和纳入、剔除日期；用户 12-16 定「全部用 tushare」）：
    - 某天的行业 = 纳入日不晚于这天的最后一条记录的一级行业（申万按 2021 版回溯了 2021 年以前的归属，直接用）；
    - 早于个股第一条记录的日子，沿用第一条记录的行业（我定 12-16，同旧做法「向前沿用」）。
    没有 p2-raw 时用旧的申万官网行业归属历史（lib-extra/raw/sw_clf.parquet，对账用）：
    - 2021-07-30 起用当时的 2021 版归属；
    - 之前：有 2021 版归属的个股向前沿用它最早的 2021 版行业；2021 年前已退市的，按旧代码前两位，
      再按「旧版一级 → 2021 版一级」在两版都有归属的个股中的多数对应关系归入（我定，写进口径说明）。
    """
    q = p2(extra)
    mp = q / "index_member_all" / "index_member_all_SW2021.parquet" if q is not None else None
    if mp is not None and mp.exists():
        return _sw_membership_ts(mp, codes, dates)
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
        pp = g["p2"].to_numpy()
        k = np.searchsorted(st, dv, side="right") - 1
        lab = np.where(k >= 0, pp[np.clip(k, 0, None)], "")
        pre = dv < np.datetime64(SW21_START)
        lab = np.where(pre & (k >= 0), back, lab)
        out[:, j] = [SW21.get(v, "") for v in lab]
    info = {"major_old_to_new": {k: v for k, v in major.items()}, "n_codes_mapped": int((out != "").any(axis=0).sum())}
    return out, info


def _sw_membership_ts(mp: Path, codes: pd.Index, dates: pd.DatetimeIndex) -> tuple[np.ndarray, dict]:
    """tushare index_member_all（申万 2021 版）→ T×N 一级行业指数代码（见 sw_membership）。"""
    x = pd.read_parquet(mp, columns=["l1_code", "ts_code", "in_date", "out_date"])
    x = x.assign(code=x["ts_code"].astype(str).str[:6], l1=x["l1_code"].astype(str).str[:6],
                 start=pd.to_datetime(x["in_date"].astype(str), format="%Y%m%d", errors="coerce"))
    x = x.dropna(subset=["start"]).sort_values(["code", "start"])
    T, N = len(dates), len(codes)
    out = np.full((T, N), "", dtype=object)
    pos = {c: j for j, c in enumerate(codes)}
    dv = dates.to_numpy()
    for code, g in x.groupby("code"):
        j = pos.get(code)
        if j is None:
            continue
        st = g["start"].to_numpy()
        lab = g["l1"].to_numpy()
        k = np.searchsorted(st, dv, side="right") - 1
        out[:, j] = lab[np.clip(k, 0, None)]          # k < 0（早于第一条记录）用第一条
    info = {"source": "tushare index_member_all（申万 2021 版）", "n_records": int(len(x)),
            "n_codes_mapped": int((out != "").any(axis=0).sum())}
    return out, info


def hs300_members(extra: Path, codes: pd.Index, dates: pd.DatetimeIndex) -> np.ndarray | None:
    """T×N 是否沪深300 成分：按快照日向后沿用。有 p2-raw 时用 tushare index_weight（000300.SH 月度权重表的成分），
    否则用 lib-extra 里 baostock 每月第一个交易日的快照（12-14 前）。"""
    q = p2(extra)
    wp = q / "index_weight" / "index_weight_000300_SH.parquet" if q is not None else None
    if wp is not None and wp.exists():
        w = pd.read_parquet(wp, columns=["con_code", "trade_date"])
        x = pd.DataFrame({"code": w["con_code"].astype(str).str[:6], "date": pd.to_datetime(w["trade_date"].astype(str), format="%Y%m%d")})
    else:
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
