"""MS-30-01 兴业股债性价比：按兴证金工「股债性价比 3.0」的公式每天自己算（用户 2026-12-23 给的复现公式，代替原来的 xlsx）。

    股息率 D  = 100 × 近一年境内现金分红 ÷ 境内 A 股市值
    信贷变化 Δg = g(m) − g(m−2)，g = 人民币中长期贷款余额同比（%）；次月 15 日起用上个月的数
    股票端 E  = D × (1 + 0.10 × Δg)
    美债权重 w = 0.40 + 0.20 × Q250(EMA30(美元兑人民币))
    债券端 B  = (1 − w) × 中国 10 年国债 + w × 美国 10 年国债
    读数 I    = Q1000(E − B)            （0–1，越高股票越划算）
    Qn(x) = x 在含当日的最近 n 个交易日里从小到大的平均名次 ÷ n

股票端的取数规则（与用户复现程序的「复现主线」相同）：
- 境内市值 = max(流通市值, 总市值 − 收盘价 × (H 股 + B 股))；没有 H 股、B 股记录的就是总市值。股本按公告日和变动日里晚的那天生效。
- 分红 = 每股税前派息 × 基准股本 × 境内市值 ÷ 总市值；只取「实施」；同一事件金额互相矛盾的行不用。
- 同一除息日有两笔的：公告写明合计的用公告（NOTICES），否则看除权价支持单笔还是加总。
- 除息日起计到满一年那天（含）；不早于公告日。2020-06-30 以前除息次日起算、上市当天纳入，以后除息当日起算、上市满 10 个交易日纳入。
- 停牌最多沿用 120 个交易日；退市当天退出。

中美国债只认 A 股交易日当天的报价，没有就沿用上一个交易日的；汇率用当天或之前最近一天的。最新一天的美国国债当晚还没有，先用上一个，
第二天自动改成当天的（us_date 记着用的是哪天的报价，早于当天就是暂用）；美联储每周一晚上才公布上一周的汇率，没公布的几天用新浪财经的每日收盘
（fx_tmp 标着），公布以后换成美联储的。每项用的是哪天的数、是不是停了，由 used() 判断，页面照它写。从 2009 年起算，2015 年起有读数前的预热足够。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

DIR = "erp3"
CODE = "MS-30-01"
RULES = "2026-12-23"                   # 规则版本：改了股票端的算法就改它，下次自动整段重算
START = pd.Timestamp("2009-01-01")
SHOW = pd.Timestamp("2015-01-05")      # 这天起有读数（与兴证的序列相同）
SWITCH = pd.Timestamp("2020-06-30")
DAY = pd.Timedelta(days=1)
STOP_FILL = 120                        # 停牌最多沿用几个交易日
REDO = 250                             # 平时股票端只重算最近这么多个交易日（从那一年的年初起）
N_FX, N_SPREAD, EMA = 250, 1000, 30
K_LOAN, W0, W1 = .10, .40, .20
STALE = {"cn10": 10, "us10": 15, "fx": 30}    # 最后一个报价过了这么多自然日还没有新的，就不再沿用（我定）
LAG = {"cn10": (0, 1), "us10": (0, 2), "fx": (0, 2)}      # 晚几个交易日：不超过前一个是当天的，不超过后一个是正常的暂用，再多就是停了（我定）
STOCK_COLS = ["n_stock", "n_foreign", "cash", "cap", "dy"]

# 同一除息日有多条记录时，公告写明的每股合计（元，税前）
NOTICES = {
    ("601088.SH", "2017-07-10"): (2.97, "https://static.cninfo.com.cn/finalpage/2017-07-03/1203675941.PDF"),
    ("000756.SZ", "2018-01-26"): (.03, "https://static.cninfo.com.cn/finalpage/2018-01-20/1204347117.PDF"),
    ("601318.SH", "2018-06-07"): (1.20, "https://static.cninfo.com.cn/finalpage/2018-05-31/1205017466.PDF"),
    ("601601.SH", "2021-06-30"): (1.30, "https://epaper.cs.com.cn/zgzqb/images/2021-06/22/B068/zqB06822.pdf"),
    ("600188.SH", "2022-07-14"): (2., "https://static.cninfo.com.cn/finalpage/2022-07-08/1213984600.PDF"),
    ("600938.SH", "2022-07-15"): (1.00699, "https://static.cninfo.com.cn/finalpage/2022-07-08/1213984602.PDF"),
    ("600188.SH", "2023-07-17"): (4.30, "https://static.cninfo.com.cn/finalpage/2023-07-10/1217254673.PDF"),
    ("601966.SH", "2024-06-14"): (.377, "https://epaper.oss.zqrb.cn/images/2024-06/07/D29/zqrb20240607D29.pdf"),
    ("300750.SZ", "2025-01-24"): (1.23, "https://disc.static.szse.cn/disc/disk03/finalpage/2025-01-17/9d039b93-fbaf-4777-b017-05a28821c285.PDF"),
}


# ---------------------------------------------------------------- 公式
def rank(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).rank(method="average", pct=True)


def loan_growth(balance: pd.Series) -> pd.DataFrame:
    """月度余额（索引是月份）→ 同比（%）、同比两个月的变化（百分点）。"""
    g = 100 * (balance / balance.shift(12) - 1)
    return pd.DataFrame({"loan": balance, "loan_yoy": g, "dloan": g.diff(2)})


def loan_month(days: pd.DatetimeIndex) -> pd.PeriodIndex:
    """每个交易日用哪个月的贷款：次月 15 日起用上个月的。"""
    return (days - 14 * DAY).to_period("M") - 1


def legs(dy, dloan, cn, us, fx_rank) -> pd.DataFrame:
    eq = dy * (1 + K_LOAN * dloan)
    w = W0 + W1 * fx_rank
    bond = cn + w * (us - cn)
    return pd.DataFrame({"eq": eq, "w": w, "bond": bond, "spread": eq - bond})


def align(s: pd.Series, days: pd.DatetimeIndex, stale: int, any_day: bool = False) -> tuple[pd.Series, pd.Series]:
    """报价对到 A 股交易日。返回（值, 用的是哪天的报价）。
    利率只认交易日当天的报价，没有就沿用上一个交易日的；any_day（汇率）：当天没有就用之前最近一天的，不管那天 A 股开不开市。"""
    x = s.dropna().sort_index().astype("float64")
    if x.index.has_duplicates or not np.isfinite(x).all():
        raise ValueError("报价有重复日期或不是有限值")
    if not any_day:
        x = x[x.index.isin(days)]
    src = pd.Series(x.index, index=x.index).reindex(days, method="ffill")
    ok = (pd.Series(days, index=days) - src).dt.days <= stale
    return x.reindex(days, method="ffill").where(ok), src.where(ok)


# ---------------------------------------------------------------- 股票端
def _read_years(root: Path, api: str, years, columns, **kw) -> pd.DataFrame:
    fs = [root / api / f"{api}_{y}.parquet" for y in years]
    return pd.concat([pd.read_parquet(f, columns=columns, **kw) for f in fs if f.is_file()], ignore_index=True)


def _dates(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, format="%Y%m%d", errors="coerce").astype("datetime64[ns]")     # 新旧 pandas 默认精度不同，统一成 ns


def events(ts: Path, since: pd.Timestamp, end: pd.Timestamp) -> tuple[pd.DataFrame, dict]:
    """[since, end] 用得到的现金分红：每行一笔，start（含）～ stop（不含）之间计入。"""
    y0 = max(1999, since.year - 2)
    raw = _read_years(ts, "dividend", range(1999, end.year + 1),
                      ["ts_code", "end_date", "div_proc", "imp_ann_date", "ann_date", "ex_date", "cash_div_tax", "base_share", "stk_div"])
    for k in ("imp_ann_date", "ann_date", "ex_date"):
        raw[k] = _dates(raw[k])
    raw["known"] = raw["imp_ann_date"].fillna(raw["ann_date"])
    e = raw[raw["div_proc"].isin(["实施", "特别分红实施"]) & raw["cash_div_tax"].gt(0) & raw["ex_date"].le(end) & raw["known"].le(end)
            & raw["ex_date"].ge(pd.Timestamp(y0, 1, 1))].copy()
    key = ["ts_code", "end_date", "ex_date", "div_proc"]
    bad = e.groupby(key)[["cash_div_tax", "base_share"]].transform("nunique").gt(1).any(axis=1)
    info = {"conflict_rows": int(bad.sum()), "same_day": {}, "unsure": []}
    e = e[~bad].copy()
    e["effective"] = e[["known", "ex_date"]].max(axis=1)
    e = e[e["effective"] < e["ex_date"] + 365 * DAY].sort_values("effective", kind="stable").drop_duplicates(key)
    e["cash"] = e["cash_div_tax"] * e["base_share"].where(e["base_share"] > 0)
    info["no_amount"] = int(e["cash"].isna().sum())
    e = e[e["cash"].notna()].copy()

    ev = ["ts_code", "ex_date"]
    multi = e.duplicated(ev, keep=False) & e["ex_date"].ge("2008")
    parts = [e[~multi]]
    if multi.any():
        m = e[multi]
        q = _read_years(ts, "daily", range(max(2007, m["ex_date"].min().year - 1), m["ex_date"].max().year + 1),
                        ["trade_date", "ts_code", "close", "pre_close"], filters=[("ts_code", "in", sorted(m["ts_code"].unique()))])
        q = q.sort_values(["ts_code", "trade_date"], kind="stable")
        q["ex_date"] = _dates(q["trade_date"])
        q["last"] = q.groupby("ts_code")["close"].shift()
        q = q.set_index(ev)[["last", "pre_close"]]
        for (code, day), sub in m.groupby(ev):
            both, one = sub["cash_div_tax"].sum(), sub["cash_div_tax"].max()
            h = 1 + sub["stk_div"].max()
            fell = q.at[(code, day), "last"] - q.at[(code, day), "pre_close"] * h if (code, day) in q.index else np.nan
            note = NOTICES.get((code, str(day.date())))
            if note:
                value, rule = note[0], "公告合计"
            elif abs(fell - one) <= .0051 * h and abs(fell - one) < abs(fell - both):
                value, rule = one, "除权价支持单笔"
            else:
                value, rule = both, "除权价支持加总" if abs(fell - both) <= .006 * h else "待核实"
            if rule == "待核实":
                info["unsure"].append([code, str(day.date()), round(float(both), 4), None if fell != fell else round(float(fell), 4)])
            info["same_day"][rule] = info["same_day"].get(rule, 0) + 1
            if abs(value - both) >= 1e-8:
                sub = sub.nlargest(1, "cash_div_tax").assign(effective=sub["effective"].max(), cash_div_tax=value)
                sub["cash"] = value * sub["base_share"]
            parts.append(sub)
    x = pd.concat(parts, ignore_index=True).sort_values(ev, kind="stable")
    st = x["ex_date"] + pd.to_timedelta((x["ex_date"] < SWITCH).astype(int), unit="D")
    x["start"] = st.where(st >= x["effective"], x["effective"])
    x["stop"] = x["ex_date"] + pd.DateOffset(years=1) + DAY
    x = x[(x["stop"] > since) & (x["start"] <= end) & (x["start"] < x["stop"])]
    info["events"] = len(x)
    return x[["ts_code", "ex_date", "start", "stop", "cash"]].reset_index(drop=True), info


def annual_cash(ev: pd.DataFrame, days: pd.DatetimeIndex, codes: pd.Index) -> np.ndarray:
    """days × codes：当天处在计入期内的现金分红合计（万元）。"""
    sub = ev[(ev["start"] <= days[-1]) & (ev["stop"] > days[0]) & ev["ts_code"].isin(codes)]
    col = codes.get_indexer(sub["ts_code"])
    d = np.zeros((len(days) + 1, len(codes)))
    np.add.at(d, (days.searchsorted(sub["start"]), col), sub["cash"].to_numpy())
    np.add.at(d, (days.searchsorted(sub["stop"]), col), -sub["cash"].to_numpy())
    out = d.cumsum(axis=0)[:-1]
    if (out < -1e-6).any():
        raise ValueError("分红合计出现负数")
    return out


def listed(cal: pd.DatetimeIndex, days: pd.DatetimeIndex, on, off) -> np.ndarray:
    a, b, t = cal.searchsorted(on), cal.searchsorted(off), cal.get_indexer(days)[:, None]
    wait = np.where(days < SWITCH, 0, 10)[:, None]
    return (t >= a + wait) & (t < b)


def foreign_table(shares: pd.DataFrame, end: pd.Timestamp) -> pd.DataFrame:
    """股本变动记录 → 每个生效日的境外股本（万股：H 股 + 流通 B 股 + 限售 B 股），日期 × 代码，向后沿用。"""
    a = shares[(shares["change"] <= end) & (shares["announcement"] <= end)].copy()
    for k in ("change", "announcement"):
        a[k] = a[k].astype("datetime64[ns]")
    a["available"] = a[["announcement", "change"]].max(axis=1)
    a["foreign"] = a["h"] + a["b"] + a["locked_b"]
    if (a["foreign"] > a["total"] + .001).any() or a.groupby(["ts_code", "change", "announcement"])["foreign"].nunique().gt(1).any():
        raise ValueError("股本记录互相矛盾")
    a = a[a["total"] > 0].sort_values(["available", "change", "announcement"], kind="stable")
    a = a[a["change"] == a.groupby("ts_code")["change"].cummax()].drop_duplicates(["available", "ts_code"], keep="last")
    return a.pivot(index="available", columns="ts_code", values="foreign").sort_index().ffill()


def stock_side(ts: Path, shares: pd.DataFrame, cal: pd.DatetimeIndex, first_year: int, end: pd.Timestamp, log=print) -> tuple[pd.DataFrame, dict]:
    """first_year 年初到 end 每天的股票数、近一年分红、境内市值、股息率。"""
    ev, info = events(ts, pd.Timestamp(first_year, 1, 1), end)
    fgn = foreign_table(shares, end)
    names = pd.concat([pd.read_parquet(ts / "stock_basic" / f"stock_basic_{k}.parquet", columns=["ts_code", "list_date", "delist_date"]) for k in ("L", "D")])
    for k in ("list_date", "delist_date"):
        names[k] = _dates(names[k])
    names = names.groupby("ts_code")[["list_date", "delist_date"]].min()
    f = ["total_mv", "circ_mv", "close"]
    out, last = [], None
    for y in range(first_year - 1, end.year + 1):
        q = pd.read_parquet(ts / "daily_basic" / f"daily_basic_{y}.parquet", columns=["ts_code", "trade_date", *f])
        q = q[q["trade_date"].astype(str).le(end.strftime("%Y%m%d")) & q["total_mv"].gt(0)]
        q = q.assign(trade_date=_dates(q["trade_date"]))
        days = cal[(cal.year == y) & (cal <= end)]
        if not days.equals(pd.DatetimeIndex(sorted(q["trade_date"].unique()))):
            miss = days.difference(q["trade_date"].unique())
            raise ValueError(f"{y} 年每日指标和交易日历对不上（缺 {[str(d.date()) for d in miss[:3]]}）")
        if last is not None:
            wide = pd.concat([last, q], ignore_index=True).pivot(index="trade_date", columns="ts_code", values=f).sort_index().ffill(limit=STOP_FILL).loc[days]
            codes = wide["total_mv"].columns
            cap, circ, px = (wide[k].to_numpy("float64") for k in f)
            d = names.reindex(codes)
            ok = listed(cal, days, pd.DatetimeIndex(d["list_date"]), pd.DatetimeIndex(d["delist_date"]))
            non_a = fgn.reindex(days, method="ffill").reindex(columns=codes).fillna(0).to_numpy()
            dom = np.maximum(circ, cap - px * non_a)
            ok &= dom > 0
            cash = np.nansum(np.where(ok, annual_cash(ev, days, codes) * (dom / cap), np.nan), axis=1)
            tot = np.nansum(np.where(ok, dom, np.nan), axis=1)
            out.append(pd.DataFrame({"n_stock": ok.sum(axis=1), "n_foreign": (ok & (dom + 1e-8 < cap)).sum(axis=1), "cash": cash, "cap": tot,
                                     "dy": 100 * cash / tot}, index=days))
            log(f"  股票端 {y}：{len(days)} 天，{int(ok[-1].sum())} 只")
        last = q[q["trade_date"].isin(days[-STOP_FILL:])]
    return pd.concat(out), info


# ---------------------------------------------------------------- 合起来
def combine(stock: pd.DataFrame, credit: pd.Series, cn10: pd.Series, us10: pd.Series, fx: pd.Series) -> pd.DataFrame:
    """股票端逐日表 + 月度贷款余额（索引月份）+ 三条报价 → 全部分项和读数 q（0–1）。"""
    days = stock.index
    z = stock.copy()
    g = loan_growth(credit.sort_index())
    want = loan_month(days)
    # 当月 15 日还没公布的（遇上假期会晚几天），先用再上一个月的；再久没有就空着
    use = pd.Series(want, index=days).where(want.isin(g.index), pd.Series(want - 1, index=days))
    m = pd.PeriodIndex(use, freq="M")
    z["loan_month"] = m.astype(str)
    for k in g.columns:
        z[k] = g[k].reindex(m).to_numpy()
    z["cn10"], z["cn_date"] = align(cn10, days, STALE["cn10"])
    z["us10"], z["us_date"] = align(us10, days, STALE["us10"])
    z["fx"], z["fx_date"] = align(fx, days, STALE["fx"], any_day=True)
    z["fx_ema"] = z["fx"].ewm(span=EMA, adjust=False).mean().where(z["fx"].notna())
    z["fx_rank"] = rank(z["fx_ema"], N_FX)
    z = z.join(legs(z["dy"], z["dloan"], z["cn10"], z["us10"], z["fx_rank"]))
    z["q"] = rank(z["spread"], N_SPREAD)
    return z


def used(r, t: pd.Timestamp, days: pd.DatetimeIndex) -> list[dict]:
    """t 那天的读数里，每项外部数据用的是哪天的。r 是逐日表的一行。
    d 日期（贷款是月份；没有数是空）、st：0 当天的 / 1 正常的暂用，公布以后会改 / 2 停了，过了该有新数的时候还没有。"""
    out, i = [], int(days.searchsorted(t, side="right")) - 1
    for k, c in (("cn10", "cn_date"), ("us10", "us_date"), ("fx", "fx_date")):
        if pd.isna(r[c]):
            out.append({"k": k, "d": "", "st": 2})
            continue
        q = pd.Timestamp(r[c])
        lag = i - (int(days.searchsorted(q, side="right")) - 1)
        out.append({"k": k, "d": q.strftime("%m-%d"), "st": 0 if lag <= LAG[k][0] else 1 if lag <= LAG[k][1] else 2})
    m = pd.Period(r["loan_month"], freq="M")
    ok = m >= loan_month(pd.DatetimeIndex([t]))[0]
    return out + [{"k": "loan", "d": f"{m.month} 月", "st": 0 if ok else 1 if 15 <= t.day < 20 else 2}]


def _quotes(p: Path) -> pd.Series:
    d = pd.read_parquet(p)
    return d.set_index(pd.to_datetime(d["date"]).astype("datetime64[ns]"))["value"].astype("float64").sort_index()


def inputs(extra: Path, supp: Path, ts: Path) -> dict:
    """公式要用的非个股数据。中国 10 年：2014 年底以前用存好的早段（erp3/cn10_early），之后用每天在更新的序列。"""
    root = Path(extra) / DIR
    cn = pd.read_parquet(Path(supp) / "series" / "cn_bond_10y.parquet").sort_values(["period_end", "release_date"], kind="stable")
    cn = cn.assign(period_end=cn["period_end"].astype("datetime64[ns]")).groupby("period_end")["value"].last()
    early = _quotes(root / "cn10_early.parquet")
    fed, p = _quotes(root / "fx.parquet"), root / "fx_daily.parquet"
    day = _quotes(p) if p.is_file() else fed.iloc[:0]
    us = pd.read_parquet(ts / "us_tycr" / "us_tycr.parquet", columns=["date", "y10"])
    cr = pd.read_parquet(root / "credit.parquet")
    return {"shares": pd.read_parquet(root / "shares.parquet"), "fx": pd.concat([fed, day[day.index > fed.index.max()]]), "fed_last": fed.index.max(),
            "credit": pd.Series(cr["balance"].to_numpy("float64"), index=pd.PeriodIndex(cr["month"], freq="M")),
            "cn10": pd.concat([early[early.index < cn.index.min()], cn]),
            "us10": pd.Series(us["y10"].to_numpy("float64"), index=_dates(us["date"].astype(str)))}


def build(extra: Path, supp: Path, ts: Path, end: str | pd.Timestamp | None = None, full: bool = False, log=print) -> dict:
    """算到 end，写 <extra>/erp3/daily.parquet 和 info.json。平时股票端只重算最近一段，其余每次整段算（很快）。"""
    root, ts = Path(extra) / DIR, Path(ts)
    c = pd.read_parquet(ts / "trade_cal" / "trade_cal_SSE.parquet", columns=["cal_date", "is_open"])
    cal = pd.DatetimeIndex(_dates(c.loc[c["is_open"].astype(int) == 1, "cal_date"].astype(str)).sort_values(), name="date")
    if end is None:
        f = sorted((ts / "daily_basic").glob("daily_basic_[0-9]*.parquet"))[-1]
        end = _dates(pd.read_parquet(f, columns=["trade_date"])["trade_date"].astype(str)).max()
    end = pd.Timestamp(end)
    days = cal[(cal >= START) & (cal <= end)]
    x = inputs(extra, supp, ts)
    dp, ip = root / "daily.parquet", root / "info.json"
    try:
        old = pd.read_parquet(dp)[STOCK_COLS]
        rules = json.loads(ip.read_text("utf-8")).get("rules")
    except (OSError, ValueError, KeyError):
        old, rules = None, None
    first = START.year
    if not full and old is not None and rules == RULES and old.index[0] == days[0]:
        k = days.get_indexer([min(old.index[-1], end)], method="ffill")[0]
        first = days[max(0, k - REDO)].year
    new, info = stock_side(ts, x["shares"], cal, first, end, log)
    stock = new if first == START.year else pd.concat([old[old.index < new.index[0]], new])
    if not stock.index.equals(days):
        raise ValueError("股票端的日子和交易日历对不上，要整段重算（--full）")
    z = combine(stock, x["credit"], x["cn10"], x["us10"], x["fx"])
    z["fx_tmp"] = z["fx_date"] > x["fed_last"]
    sp = root / "shares_state.json"
    seen = sorted(json.loads(sp.read_text("utf-8")).values()) if sp.is_file() else []
    info = {"rules": RULES, "end": str(end.date()), "redo_from": int(first), **info, "loan_last": str(x["credit"].dropna().index.max()),
            "us_last": str(x["us10"].dropna().index.max().date()), "cn_last": str(x["cn10"].dropna().index.max().date()),
            "fx_last": str(x["fed_last"].date()), "fx_daily_last": str(x["fx"].dropna().index.max().date()), "shares_seen": [seen[0], seen[-1]] if seen else None, "share_codes": int(x["shares"]["ts_code"].nunique())}
    tmp = dp.with_name(dp.name + ".tmp")
    z.rename_axis("date").to_parquet(tmp)
    tmp.replace(dp)
    ip.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    r = z.iloc[-1]
    log(f"股债性价比：{len(z)} 天到 {end.date()}，读数 {r['q']:.1%}；股息率 {r['dy']:.3f}，股票端 {r['eq']:.3f}，债券端 {r['bond']:.3f}；"
        f"贷款用到 {r['loan_month']}，"
        + "，".join(f"{n}用 {u['d'] or '—'} 的{'（停了）' if u['st'] == 2 else ''}" for n, u in zip(("中债", "美债", "汇率"), used(r, end, days))))
    if info["unsure"]:
        log(f"提醒：同一除息日有两笔分红、除权价对不上，按加总算：{info['unsure'][-5:]}")
    return info


def load(extra: Path) -> pd.DataFrame | None:
    """算好的逐日表（SHOW 起）；还没有时返回 None。"""
    p = Path(extra).expanduser() / DIR / "daily.parquet"
    return pd.read_parquet(p).loc[SHOW:] if p.is_file() else None


def series(extra: Path) -> pd.Series | None:
    d = load(extra)
    return None if d is None else d["q"].astype("float64").rename(CODE)


def compare(mine: pd.Series | None, given: pd.Series | None) -> dict | None:
    """和兴证金工公布的原值（用户 12-10 给的 xlsx）比：两边都有的日子，差几个百分点。"""
    if mine is None or given is None:
        return None
    e = (100 * (mine - given)).dropna()
    if e.empty:
        return None
    return {"n": len(e), "first": str(e.index[0].date()), "last": str(e.index[-1].date()), "mean": round(float(e.abs().mean()), 2),
            "max": round(float(e.abs().max()), 1), "max_day": str(e.abs().idxmax().date())}
