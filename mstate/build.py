"""原始层 → 计算用工作数据（任务书 P2-3 之后、P3-1 之前的一步；用户 12-14 定：个股和指数历史整段换 tushare）。

  python -m mstate build --raw <qe>/data/p2-raw/tushare --supp <补充来源目录> --out <工作数据目录> [--full]

输出（--out，mstate.data.Data 直接读）：
  panel/{close,preclose,amount,turnover,high}.parquet   日期 × 6 位代码（沪深 A 股，不含北交所、B 股），float32。
        不复权收盘价、交易所前收盘价（已含除权除息）、成交额（元，tushare 千元 ×1000）、换手率（%，流通股本）、最高价
  fund/{is_st,pb_mrq,pe_ttm}.parquet                    同上格式。ST 取 tushare stock_st 当日名单（当天名单为空的日子
        退回历次更名还原）；有行情不在名单记 0。市净率、滚动市盈率取 daily_basic 的 pb、pe_ttm
  meta/stocks.parquet                                    code, name, list_date, delist_date, board, is_st_now（stock_basic）
  bars/{code}.parquet                                    指数（index_daily）、申万一级（sw_daily）、ETF（fund_daily）日线：
        date, open, high, low, close, volume（股）, amount（元）, source, fetched_at
  series/{field}.parquet                                 两融（margin：融资余额 rzye、融资买入额 rzmre）、ETF 份额（fund_share
        fd_share 万份 ×1e4）：period_end, release_date（下一个交易日）, value, fetched_at, source
  series/pe_ttm_000985.parquet                           中证全指滚动市盈率（index_dailybasic pe_ttm，2011-08-02 起；当日盘后可用），12-24 起
        代替中证指数公司公布的那份（官网 2021-05-06、2024-05-06 两次换口径，前后不可比）
  series/insider_net_amount.parquet                      股东增减持净额（MS-23-01），12-16 起由 tushare stk_holdertrade 算（build_insider）
  其余 series/、bars/ 文件（tushare 没有的：中证全指股息率、10 年国债收益率等；南向资金、新发基金等
  指标删除后看板不再读，旧文件照样复制）从 --supp 原样复制，source.json 逐个列出。

增量：panel/ 与 fund/ 已存在且不带 --full 时，只重读最后一天往前 REBUILD_DAYS 个交易日起的年份文件，重建这一段再接到旧表上；
重叠段里和旧表不同的格子数写进 build_report.json（原始层修订会体现在这里）。其余小文件每次整份重建。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("compute.use_numexpr", False)   # numexpr 多线程偶尔算错（12-09 查明），本项目一律关掉

ST_RE = re.compile(r"^(S\*?|\*)?ST|^PT")
A_SHARE = re.compile(r"^(0|3|6)\d{5}$")
START = "2002-01-04"            # 与原 hist/ 起点相同（P2 对账时保持同一起点）
REBUILD_DAYS = 40               # 增量时重建的交易日数（采集层回取 5 天，这里多留余量）
PANEL = {"close": "close", "preclose": "pre_close", "amount": "amount", "high": "high"}   # daily 列
BASIC = {"turnover": "turnover_rate", "pb_mrq": "pb", "pe_ttm": "pe_ttm"}                # daily_basic 列
FUND = ("is_st", "pb_mrq", "pe_ttm")
INDEX_BARS = {"000985": "000985_CSI", "000016": "000016_SH", "000300": "000300_SH", "000852": "000852_SH",
              "000905": "000905_SH", "000918": "000918_CSI", "000919": "000919_CSI", "932000": "932000_CSI",
              "sz399303": "399303_SZ", "sz399370": "399370_SZ", "sz399371": "399371_SZ"}
ETF_BARS = ["510050", "510300", "510310", "510330", "510500", "512100", "588000", "588080",
            "159845", "159915", "159919", "159952"]
ETF_SHARES = ["510050", "510300", "510310", "510330", "510500", "512100", "588000", "588080",
              "159845", "159915", "159919", "159952"]
MARGIN = {"margin_balance": "rzye", "margin_buy": "rzmre"}


def ymd(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s.astype(str), format="%Y%m%d", errors="coerce")


def _write(df: pd.DataFrame, p: Path, index: bool = True) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    df.to_parquet(tmp, index=index)
    os.replace(tmp, p)


def _year(d: Path, stem: str, y: int, cols: list[str]) -> pd.DataFrame:
    p = d / f"{stem}_{y}.parquet"
    return pd.read_parquet(p, columns=cols) if p.exists() else pd.DataFrame(columns=cols)


def _a_share(df: pd.DataFrame, lo: str, hi: str) -> pd.DataFrame:
    df = df[(df["trade_date"].astype(str) >= lo) & (df["trade_date"].astype(str) <= hi)]
    code = df["ts_code"].astype(str).str[:6]
    df = df.assign(code=code)[code.str.match(A_SHARE).to_numpy()]
    return df.drop_duplicates(["trade_date", "code"], keep="last")


def _grid(df: pd.DataFrame, dates: np.ndarray, codes: np.ndarray, col: str, scale: float = 1.0) -> pd.DataFrame:
    """长表 → 宽表（日期 × 代码，float32）。dates 为 YYYYMMDD 字符串数组（已排序），codes 已排序。"""
    di = np.searchsorted(dates, df["trade_date"].astype(str).to_numpy())
    ci = np.searchsorted(codes, df["code"].to_numpy())
    ok = (di < len(dates)) & (ci < len(codes))
    ok[ok] &= (dates[di[ok]] == df["trade_date"].astype(str).to_numpy()[ok]) & (codes[ci[ok]] == df["code"].to_numpy()[ok])
    arr = np.full((len(dates), len(codes)), np.nan, dtype="float32")
    v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype="float64") * scale
    arr[di[ok], ci[ok]] = v[ok]
    return pd.DataFrame(arr, index=pd.DatetimeIndex(pd.to_datetime(dates, format="%Y%m%d"), name="date"),
                        columns=pd.Index(codes, name=None))


def _st_from_namechange(raw: Path, dates: pd.DatetimeIndex, codes) -> pd.DataFrame:
    """历次更名 → 日度 ST（与原 scripts/build_hist.py 相同：名称以 ST、*ST、SST、S*ST、PT 开头的区间记 1）。"""
    nc = pd.read_parquet(raw / "namechange" / "namechange_all.parquet")
    nc = nc.assign(code=nc["ts_code"].astype(str).str[:6], s=ymd(nc["start_date"])).dropna(subset=["s"])
    nc = nc.sort_values(["code", "s", "ann_date"]).drop_duplicates(["code", "s"], keep="last")
    out = pd.DataFrame(np.nan, index=dates, columns=pd.Index(codes), dtype="float32")
    cs = set(codes)
    for c, g in nc.groupby("code"):
        if c not in cs:
            continue
        pos = dates.searchsorted(pd.DatetimeIndex(g["s"]))
        v = np.full(len(dates), np.nan, dtype="float32")
        for i, name in zip(pos, g["name"].astype(str)):
            if i < len(dates):
                v[i:] = 1.0 if ST_RE.match(name.strip()) else 0.0
        out[c] = v
    return out


def _splice(old: pd.DataFrame | None, new: pd.DataFrame, since: pd.Timestamp) -> tuple[pd.DataFrame, dict]:
    """旧表 since 以前的行 + 新表（since 起）。返回（拼好的表, 重叠段核对）。"""
    if old is None:
        return new, {"mode": "full"}
    cols = old.columns.union(new.columns)
    ov = old.index[old.index >= since]
    o, n = old.reindex(index=ov, columns=cols), new.reindex(index=ov, columns=cols)
    a, b = o.to_numpy(), n.to_numpy()
    both = ~np.isnan(a) & ~np.isnan(b)
    diff = both & (a != b)
    chk = {"mode": "incremental", "since": str(since.date()), "overlap_days": int(len(ov)),
           "changed_cells": int(diff.sum()), "lost_cells": int((~np.isnan(a) & np.isnan(b)).sum()),
           "new_cells": int((np.isnan(a) & ~np.isnan(b)).sum()), "new_days": int((new.index > old.index.max()).sum()),
           "new_codes": int(len(new.columns.difference(old.columns)))}
    head = old.loc[old.index < since].reindex(columns=cols)
    out = pd.concat([head, new.reindex(columns=cols)])
    return out.astype("float32"), chk


# ---------------------------------------------------------------- 个股宽表
def build_panels(raw: Path, out: Path, end: str, full: bool, log) -> dict:
    rep: dict = {}
    pc = out / "panel" / "close.parquet"
    since = pd.Timestamp(START)
    old_ok = (not full) and pc.exists() and all((out / "fund" / f"{f}.parquet").exists() for f in FUND)
    if old_ok:
        idx = pd.read_parquet(pc, columns=[]).index
        since = max(since, idx[max(0, len(idx) - REBUILD_DAYS)])
    lo, hi = since.strftime("%Y%m%d"), end
    log(f"个股：读原始层 {lo} ~ {hi}")
    parts: dict[str, list] = {k: [] for k in (*PANEL, "turnover", *FUND)}
    st_missing: list[str] = []
    n = {"daily": 0, "basic": 0, "st": 0}
    for y in range(since.year, int(hi[:4]) + 1):          # 逐年读、逐年转宽表，省内存
        d = _a_share(_year(raw / "daily", "daily", y, ["ts_code", "trade_date", *PANEL.values()]), lo, hi)
        if d.empty:
            continue
        b = _a_share(_year(raw / "daily_basic", "daily_basic", y, ["ts_code", "trade_date", *BASIC.values()]), lo, hi)
        s = _a_share(_year(raw / "stock_st", "stock_st", y, ["ts_code", "trade_date"]), lo, hi)
        n["daily"] += len(d)
        n["basic"] += len(b)
        n["st"] += len(s)
        dates = np.sort(d["trade_date"].astype(str).unique())
        codes = np.sort(d["code"].unique())
        for k, c in PANEL.items():
            parts[k].append(_grid(d, dates, codes, c, 1000.0 if k == "amount" else 1.0))
        parts["turnover"].append(_grid(b, dates, codes, "turnover_rate"))
        parts["pb_mrq"].append(_grid(b, dates, codes, "pb"))
        parts["pe_ttm"].append(_grid(b, dates, codes, "pe_ttm"))
        # ST：有行情的格子才记（在当日 stock_st 名单里记 1，否则 0）；名单为空的日子下面用历次更名还原（也只记有行情的格子）。
        # 没行情的格子一律空：停牌股在不在本段的列里取决于读的起点，记了会让增量和整段 build 不一样（12-14 对账查出 95 格）
        has = parts["close"][-1].notna().to_numpy()
        hit = ~np.isnan(_grid(s.assign(one=1.0), dates, codes, "one").to_numpy())
        st = np.where(has, np.where(hit, 1.0, 0.0), np.nan).astype("float32")
        parts["is_st"].append(pd.DataFrame(st, index=parts["close"][-1].index, columns=parts["close"][-1].columns))
        st_missing += sorted(set(dates) - set(s["trade_date"].astype(str)))
        del d, b, s
    rep.update({f"rows_{k}": v for k, v in n.items()})

    def cat(xs):
        w = pd.concat(xs)
        return w.reindex(columns=sorted(w.columns)).astype("float32")

    W = {k: cat(parts.pop(k)) for k in (*PANEL, "turnover")}
    F = {k: cat(parts.pop(k)) for k in FUND}
    if st_missing:
        md = pd.DatetimeIndex(pd.to_datetime(st_missing, format="%Y%m%d"))
        nc = _st_from_namechange(raw, md, F["is_st"].columns)
        F["is_st"].loc[md] = nc.where(W["close"].loc[md].notna()).to_numpy()
    rep["st_fallback_days"] = len(st_missing)
    rep["st_fallback_range"] = [st_missing[0], st_missing[-1]] if st_missing else None
    for k, w in W.items():
        p = out / "panel" / f"{k}.parquet"
        o = pd.read_parquet(p) if old_ok else None
        w2, chk = _splice(o, w, since)
        _write(w2, p)
        rep[f"panel/{k}"] = {**chk, "shape": list(w2.shape), "range": [str(w2.index.min().date()), str(w2.index.max().date())]}
    for k, w in F.items():
        p = out / "fund" / f"{k}.parquet"
        o = pd.read_parquet(p) if old_ok else None
        w2, chk = _splice(o, w, since)
        _write(w2, p)
        rep[f"fund/{k}"] = {**chk, "shape": list(w2.shape)}
    log(f"个股宽表 {rep['panel/close']['range']}，{rep['panel/close']['shape'][1]} 只")
    return rep


# ---------------------------------------------------------------- 名单
def build_meta(raw: Path, out: Path) -> dict:
    sb = pd.concat([pd.read_parquet(p) for p in sorted((raw / "stock_basic").glob("stock_basic_*.parquet"))], ignore_index=True)
    sb = sb.assign(code=sb["ts_code"].astype(str).str[:6])
    sb = sb[sb["code"].str.match(A_SHARE)]
    prio = sb["list_status"].map({"L": 0, "P": 1, "D": 2}).fillna(3)
    sb = sb.assign(_p=prio).sort_values(["code", "_p"]).drop_duplicates("code", keep="first")
    close = pd.read_parquet(out / "panel" / "close.parquet")
    m = pd.DataFrame({"code": sb["code"], "name": sb["name"].astype(str), "list_date": ymd(sb["list_date"]),
                      "delist_date": ymd(sb["delist_date"])})
    miss = sorted(set(close.columns) - set(m["code"]))
    rows = []
    if miss:      # 换了代码的老股票等，tushare 名单里没有：上市日取更名记录最早生效日或第一天行情
        nc = pd.read_parquet(raw / "namechange" / "namechange_all.parquet")
        nc = nc.assign(code=nc["ts_code"].astype(str).str[:6], s=ymd(nc["start_date"])).sort_values(["code", "s"])
        first = close[miss].apply(lambda x: x.first_valid_index())
        for c in miss:
            g = nc[nc["code"] == c]
            ld = min(t for t in (g["s"].min() if len(g) else pd.NaT, first[c]) if pd.notna(t))
            rows.append({"code": c, "name": g["name"].iloc[-1] if len(g) else "", "list_date": ld, "delist_date": pd.NaT})
        m = pd.concat([m, pd.DataFrame(rows)], ignore_index=True)
    m["board"] = np.where(m["code"].str.startswith("30"), "gem", np.where(m["code"].str.startswith("68"), "star", "main"))
    m["is_st_now"] = m["name"].map(lambda x: bool(ST_RE.match(str(x).strip())))
    m = m.sort_values("code").reset_index(drop=True)
    _write(m, out / "meta" / "stocks.parquet", index=False)
    del close
    return {"rows": len(m), "not_in_stock_basic": miss}


# ---------------------------------------------------------------- 日线
def _bars(p: Path, vol_scale: float, amt_scale: float, src: str) -> pd.DataFrame:
    x = pd.read_parquet(p)
    x = x.assign(date=ymd(x["trade_date"])).dropna(subset=["date"]).drop_duplicates("date", keep="last").sort_values("date")
    return pd.DataFrame({"date": x["date"].to_numpy(), "open": x["open"].astype(float).to_numpy(),
                         "high": x["high"].astype(float).to_numpy(), "low": x["low"].astype(float).to_numpy(),
                         "close": x["close"].astype(float).to_numpy(),
                         "volume": x["vol"].astype(float).to_numpy() * vol_scale,
                         "amount": x["amount"].astype(float).to_numpy() * amt_scale,
                         "source": src, "fetched_at": pd.to_datetime(x["_fetched_utc"]).to_numpy()})


def build_bars(raw: Path, out: Path, end: str) -> dict:
    made, missing = {}, []
    jobs = [(k, raw / "index_daily" / f"{v}.parquet", 100.0, 1000.0, "tushare/index_daily") for k, v in INDEX_BARS.items()]
    jobs += [(f"SW{p.stem[:6]}", p, 1e4, 1e4, "tushare/sw_daily") for p in sorted((raw / "sw_daily").glob("8*_SI.parquet"))]
    jobs += [(("sh" if c.startswith("5") else "sz") + c, raw / "fund_daily" / f"{c}_{'SH' if c.startswith('5') else 'SZ'}.parquet",
              100.0, 1000.0, "tushare/fund_daily") for c in ETF_BARS]
    for name, p, vs, as_, src in jobs:
        if not p.exists():
            missing.append(name)
            continue
        b = _bars(p, vs, as_, src)
        b = b[b["date"] <= pd.Timestamp(end)]
        _write(b, out / "bars" / f"{name}.parquet", index=False)
        made[name] = [str(b["date"].min().date()), str(b["date"].max().date()), len(b)]
    return {"tushare": made, "missing": missing}


# ---------------------------------------------------------------- 序列
def _next_open(raw: Path) -> pd.Series:
    """交易日 → 下一个交易日（公布日）。"""
    cal = pd.read_parquet(raw / "trade_cal" / "trade_cal_SSE.parquet")
    op = pd.DatetimeIndex(sorted(ymd(cal.loc[cal["is_open"].astype(int) == 1, "cal_date"]).dropna()))
    return pd.Series(op[1:], index=op[:-1])


def _series(period_end: pd.Series, value: pd.Series, fetched, src: str, nxt: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"period_end": period_end.to_numpy(), "value": value.astype(float).to_numpy(),
                       "fetched_at": pd.to_datetime(fetched).to_numpy(), "source": src})
    df = df.dropna(subset=["period_end", "value"]).drop_duplicates("period_end", keep="last").sort_values("period_end")
    rel = nxt.reindex(pd.DatetimeIndex(df["period_end"])).to_numpy()
    df.insert(1, "release_date", pd.to_datetime(rel))
    df["release_date"] = df["release_date"].fillna(df["period_end"] + pd.Timedelta(days=1))
    return df.reset_index(drop=True)


def build_series(raw: Path, out: Path, end: str) -> dict:
    nxt = _next_open(raw)
    made = {}
    E = pd.Timestamp(end)
    for ex, tag in (("SSE", "sh"), ("SZSE", "sz")):
        m = pd.read_parquet(raw / "margin" / f"margin_{ex}.parquet")
        m = m.assign(d=ymd(m["trade_date"]))
        m = m[m["d"] <= E]
        for field, col in MARGIN.items():
            s = _series(m["d"], m[col], m["_fetched_utc"], f"tushare/margin.{col}", nxt)
            _write(s, out / "series" / f"{field}_{tag}.parquet", index=False)
            made[f"{field}_{tag}"] = [str(s["period_end"].min().date()), str(s["period_end"].max().date()), len(s)]
    for c in ETF_SHARES:
        p = raw / "fund_share" / f"{c}_{'SH' if c.startswith('5') else 'SZ'}.parquet"
        if not p.exists():
            continue
        x = pd.read_parquet(p)
        x = x.assign(d=ymd(x["trade_date"]))
        x = x[x["d"] <= E]
        s = _series(x["d"], x["fd_share"].astype(float) * 1e4, x["_fetched_utc"], "tushare/fund_share", nxt)
        _write(s, out / "series" / f"etf_shares_{c}.parquet", index=False)
        made[f"etf_shares_{c}"] = [str(s["period_end"].min().date()), str(s["period_end"].max().date()), len(s)]
    p = raw / "index_dailybasic" / "index_dailybasic_000985_CSI.parquet"
    if p.exists():
        x = pd.read_parquet(p, columns=["trade_date", "pe_ttm", "_fetched_utc"])
        x = x.assign(d=ymd(x["trade_date"]))
        x = x[x["d"] <= E]
        s = _series(x["d"], x["pe_ttm"], x["_fetched_utc"], "tushare/index_dailybasic.pe_ttm", nxt)
        s["release_date"] = s["period_end"]            # 当日收盘算出来的，当日盘后就有，不用等下一个交易日
        _write(s, out / "series" / "pe_ttm_000985.parquet", index=False)
        made["pe_ttm_000985"] = [str(s["period_end"].min().date()), str(s["period_end"].max().date()), len(s)]
    return made


INSIDER_SRC = "tushare/stk_holdertrade；缺均价用 tushare 公告日不复权收盘"
INSIDER_BIG = 5.0      # 单笔变动占总股本（%）≥ 这个数的不计：协议转让、无偿划转、重组一类（我定 12-16）
INSIDER_NOAVG = 1.0    # 没有成交均价、单笔变动占总股本（%）≥ 这个数的不计：多为无偿划转（我定 12-16）


def build_insider(raw: Path, out: Path, end: str) -> dict | None:
    """MS-23-01 股东增减持净额（P0-1 12-15 版；用户 12-16 定「全部用 tushare」）：tushare stk_holdertrade 逐条
    （<raw>/stk_holdertrade/stk_holdertrade.parquet，mstate collect 每天按公告日增量取）→ series/insider_net_amount.parquet
    （按变动公告日所在交易日汇总，元）。
    - 金额 = 变动股数 × 成交均价 × (增持 +1 / 减持 −1)；没有均价（或 ≤ 0）时用变动公告日该股不复权收盘价
      （panel/close；公告日不是交易日或当天停牌的，用此前最近一个有收盘价的交易日）。P0-1 12-15 版写明。
    - tushare 明细里混有不是二级市场买卖的变动，按下面规则剔除（我定 12-16，写进口径说明）：
      1. 同一笔（股票、股东、方向、股数、起止日都相同）被多次公告的，只计第一次；
      2. 同一股东、同一方向、同一起始日的进展公告报的是累计股数（截止日越来越晚、股数不减）的，改成与上一条的差；
      3. 单笔变动 ≥ 5% 总股本的不计（协议转让、无偿划转、重组）；
      4. 没有成交均价、单笔变动 ≥ 1% 总股本的不计（无偿划转一类，例如 2020 年茅台集团两次各 4%）。
    - 只算沪深 A 股（看板口径不含北交所）；周末、节假日的公告计入下一个交易日。
    - 覆盖期：2015 年第一个交易日到 end，其间没有公告的交易日记 0。
    没有明细文件时返回 None。"""
    p = raw / "stk_holdertrade" / "stk_holdertrade.parquet"
    if not p.exists():
        return None
    x = pd.read_parquet(p, columns=["ts_code", "ann_date", "holder_name", "in_de", "change_vol", "change_ratio",
                                    "avg_price", "begin_date", "close_date", "_fetched_utc"])
    st = {"rows": len(x)}
    x = x.assign(code=x["ts_code"].astype(str).str[:6], nd=ymd(x["ann_date"]),
                 n=pd.to_numeric(x["change_vol"], errors="coerce"), avg=pd.to_numeric(x["avg_price"], errors="coerce"),
                 ratio=pd.to_numeric(x["change_ratio"], errors="coerce").fillna(0.0))
    a_sh = x["ts_code"].astype(str).str.endswith((".SH", ".SZ")) & x["code"].str.match(A_SHARE.pattern)
    st["rows_not_a_share"] = int((~a_sh).sum())
    sign = x["in_de"].map({"IN": 1.0, "DE": -1.0})
    st["rows_bad_direction"] = int(sign.isna().sum())
    st["rows_no_change_num"] = int(x["n"].isna().sum())
    x = x[a_sh & sign.notna() & x["n"].notna() & x["nd"].notna() & (x["nd"] >= pd.Timestamp("2014-12-01"))].assign(sign=sign)
    # 1. 重复公告
    rep = x.duplicated(["ts_code", "holder_name", "in_de", "change_vol", "begin_date", "close_date"], keep="first")
    st["rows_repeat_notice"] = int(rep.sum())
    x = x[~rep]
    # 2. 累计数改成增量
    g = x.sort_values(["ts_code", "holder_name", "in_de", "begin_date", "close_date", "ann_date"])
    prev = g.groupby(["ts_code", "holder_name", "in_de", "begin_date"], dropna=False)["n"].shift(1)
    cum = prev.notna() & (g["n"] >= prev)
    x = x.assign(n=(g["n"] - prev.where(cum, 0.0)).reindex(x.index))
    st["rows_cumulative_to_increment"] = int(cum.sum())
    # 3、4. 非二级市场的大额变动
    has_avg = x["avg"].notna() & (x["avg"] > 0)
    big = x["ratio"] >= INSIDER_BIG
    noavg_big = ~has_avg & (x["ratio"] >= INSIDER_NOAVG) & ~big
    st["rows_ge_5pct"] = int(big.sum())
    st["rows_no_price_ge_1pct"] = int(noavg_big.sum())
    x = x[~big & ~noavg_big]
    has_avg = x["avg"].notna() & (x["avg"] > 0)
    cal = _next_open(raw)
    cal = pd.DatetimeIndex(cal.index.append(pd.DatetimeIndex([cal.iloc[-1]])))   # 全部开市日
    close = pd.read_parquet(out / "panel" / "close.parquet")
    close = close.loc[close.index >= x["nd"].min() - pd.Timedelta(days=60)].astype("float64").ffill()
    ci = close.columns.get_indexer(x["code"])
    ri = close.index.searchsorted(x["nd"].to_numpy(), side="right") - 1
    ok = (ci >= 0) & (ri >= 0)
    c_on = np.full(len(x), np.nan)
    c_on[ok] = close.to_numpy()[ri[ok], ci[ok]]
    del close
    px = np.where(has_avg, x["avg"], c_on)
    st["price_avg"] = int(has_avg.sum())
    st["price_close_on_notice"] = int((~has_avg & ~np.isnan(c_on)).sum())
    st["rows_no_price"] = int(np.isnan(px).sum())
    amt = x["n"].to_numpy() * px * x["sign"].to_numpy()
    td = cal[cal.searchsorted(x["nd"].to_numpy(), side="left").clip(max=len(cal) - 1)]
    st["rows_moved_to_next_trading_day"] = int((td != x["nd"].to_numpy()).sum())
    daily = pd.Series(amt, index=td).dropna().groupby(level=0).sum()
    last = pd.Timestamp(end)
    days = cal[(cal >= pd.Timestamp("2015-01-01")) & (cal <= last)]
    daily = daily.reindex(days, fill_value=0.0)
    s = pd.DataFrame({"period_end": days, "release_date": days, "value": daily.to_numpy(),
                      "fetched_at": pd.to_datetime(x["_fetched_utc"].max()), "source": INSIDER_SRC})
    _write(s, out / "series" / "insider_net_amount.parquet", index=False)
    st["range"] = [str(days.min().date()), str(days.max().date()), len(s)]
    return st


def copy_supp(supp: Path, out: Path, made_series: dict, made_bars: dict) -> dict:
    """tushare 没有或口径对不上的序列、日线：从补充来源目录原样复制（文件内容不动）。"""
    got = {"series": [], "bars": []}
    for sub, made in (("series", made_series), ("bars", made_bars)):
        for p in sorted((supp / sub).glob("*.parquet")):
            if p.stem in made:
                continue
            dst = out / sub / p.name
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_mtime < p.stat().st_mtime or dst.stat().st_size != p.stat().st_size:
                shutil.copy2(p, dst)
            got[sub].append(p.stem)
    return got


def build(raw: Path, out: Path, supp: Path | None, end: str | None = None, full: bool = False, log=print) -> dict:
    t0 = time.time()
    raw, out = Path(raw), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if end is None:   # 原始层日线的最后一天
        last = sorted((raw / "daily").glob("daily_[0-9][0-9][0-9][0-9].parquet"))[-1]
        end = str(pd.read_parquet(last, columns=["trade_date"])["trade_date"].astype(str).max())
    rep = {"end": end, "raw": str(raw), "supp": str(supp) if supp else None}
    rep["panel"] = build_panels(raw, out, end, full, log)
    rep["meta"] = build_meta(raw, out)
    rep["bars"] = build_bars(raw, out, end)
    log(f"日线 {len(rep['bars']['tushare'])} 个（tushare）")
    rep["series"] = build_series(raw, out, end)
    ins = build_insider(raw, out, end)
    if ins is not None:
        rep["insider"] = ins
        log(f"股东增减持（MS-23-01，tushare）明细 {ins['rows']} 行，剔除重复 {ins['rows_repeat_notice']}、≥5% {ins['rows_ge_5pct']}、"
            f"无均价≥1% {ins['rows_no_price_ge_1pct']} 行，缺均价用公告日收盘 {ins['price_close_on_notice']} 行，"
            f"无价 {ins['rows_no_price']} 行，{ins['range'][0]}～{ins['range'][1]}")
    if supp is not None:
        made = {**rep["series"], **({"insider_net_amount": ins["range"]} if ins is not None else {})}
        rep["supp"] = copy_supp(Path(supp), out, made, rep["bars"]["tushare"])
        log(f"补充来源复制：序列 {len(rep['supp']['series'])} 个、日线 {len(rep['supp']['bars'])} 个")
    src = {"built_utc": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M:%S"), "end": end,
           "panel": "tushare daily（不复权收盘、交易所前收盘、成交额 千元×1000、最高价）+ daily_basic（换手率%）",
           "st": "tushare stock_st 当日名单" + (f"（{rep['panel']['st_fallback_days']} 个名单为空的交易日用 namechange 还原）"
                                           if rep["panel"].get("st_fallback_days") else ""),
           "pb": "tushare daily_basic pb", "pe": "tushare daily_basic pe_ttm", "meta": "tushare stock_basic（L/P/D）",
           "bars_tushare": sorted(rep["bars"]["tushare"]), "series_tushare": sorted(rep["series"]),
           "series_supp": rep.get("supp", {}).get("series", []), "bars_supp": rep.get("supp", {}).get("bars", [])}
    if rep.get("insider"):
        src["insider_net_amount"] = INSIDER_SRC
    (out / "source.json").write_text(json.dumps(src, ensure_ascii=False, indent=1), "utf-8")
    rep["seconds"] = round(time.time() - t0, 1)
    (out / "build_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1, default=str), "utf-8")
    log(f"工作数据已写入 {out}（{rep['seconds']} 秒）")
    return rep
