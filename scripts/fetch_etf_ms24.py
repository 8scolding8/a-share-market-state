"""MS-24 宽基 ETF 份额全量重抓（用户 12-08 定：MS-24 的 ETF 范围数据必须重新全量抓取），同一份数据也用于 OS-07/08。

名单（P0-1 MS-24 参数）：跟踪沪深300、上证50、中证500、中证1000、中证A500、科创50、创业板指这 7 个指数的全部 ETF，
新上市的自动纳入；增强型单独标出（是否计入请经理定，默认计入）。

来源（只连数据源）：
  上交所  fund_etf_scale_sse(date)                      每个交易日全部上交所 ETF 份额（2015-01-05 起）
  深交所  www.szse.cn 报表 1945（ETF 列表，含拟合指数）    名单
          fund.szse.cn 报表 fund_jjgm（单只基金每日规模）  份额历史，一次最多查约 3 个月，每页 20 行
  东方财富 fund_overview_em(code)                         跟踪标的、基金类型（定上交所名单）
  新浪    fund_etf_hist_sina                              ETF 日线（收盘价）

输出（--out，默认 <qe>/data/etf-ms24）：
  raw/sse_scale_<年>.parquet   上交所每日快照原样拼接（加 date 列）
  raw/szse_etf_list.parquet    深交所 ETF 列表（抓取当日）
  raw/szse_jjgm.parquet        深交所名单内各 ETF 的每日规模原样（万份）
  raw/overview.parquet         东方财富基金概况
  raw/px.parquet               名单内 ETF 日线
  universe.csv / shares.parquet / close.parquet / check.json   名单、份额宽表（份）、收盘价宽表、核对结果
用法：python -I -X utf8 fetch_etf_ms24.py --data <市场状态数据目录> --out <输出目录> --stage sse|szse|overview|px|wide
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

START, END = "2015-01-05", "2026-12-01"
TARGET_CODES = {"000300": "沪深300", "000016": "上证50", "000905": "中证500", "000852": "中证1000",
                "000510": "中证A500", "000688": "科创50", "399006": "创业板指"}
TARGET_NAMES = {"沪深300指数": "000300", "沪深300": "000300", "上证50指数": "000016", "上证50": "000016",
                "中证500指数": "000905", "中证小盘500指数": "000905", "中证500": "000905", "中证1000指数": "000852",
                "中证1000": "000852", "中证A500指数": "000510", "中证A500": "000510", "上证科创板50成份指数": "000688",
                "科创50指数": "000688", "上证科创板50指数": "000688", "创业板指数": "399006", "创业板指": "399006",
                "创业板指数(价格)": "399006"}
KEYWORDS = ("300", "50", "500", "1000", "A500", "科创", "创业板")
UA = {"User-Agent": "Mozilla/5.0"}


def log(*a):
    print(*a, flush=True)


def retry(fn, *a, tries=4, wait=3.0, **k):
    last = None
    for i in range(tries):
        try:
            return fn(*a, **k)
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(wait * (i + 1))
    raise last


def tdays(data: Path, start=START, end=END) -> list[pd.Timestamp]:
    b = pd.read_parquet(data / "bars" / "000985.parquet", columns=["date"])
    d = pd.to_datetime(b["date"]).drop_duplicates().sort_values()
    return [t for t in d if pd.Timestamp(start) <= t <= pd.Timestamp(end)]


def day_loop(out: Path, prefix: str, days, fetch, sleep=0.25, workers=1):
    """逐日抓取，按年存 raw/<prefix>_<年>.parquet；可中断续跑（已抓日期和空结果日期记在 <prefix>_done.json）。
    workers > 1 时用几个线程并行（上交所查询接口单次约 10 秒，逐日串行要十几个小时）。"""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    done_p = raw / f"{prefix}_done.json"
    done = json.loads(done_p.read_text("utf-8")) if done_p.exists() else {"ok": [], "empty": [], "failed": []}
    have = set(done["ok"]) | set(done["empty"])
    buf: dict[int, list[pd.DataFrame]] = {}

    def flush():
        for y, parts in buf.items():
            p = raw / f"{prefix}_{y}.parquet"
            df = pd.concat(([pd.read_parquet(p)] if p.exists() else []) + parts, ignore_index=True)
            df.to_parquet(p, index=False)
        buf.clear()
        done["failed"] = sorted(set(done["failed"]) - set(done["ok"]) - set(done["empty"]))
        done_p.write_text(json.dumps(done, ensure_ascii=False), "utf-8")

    todo = [t for t in days if t.strftime("%Y-%m-%d") not in have]
    log(prefix, "days", len(days), "todo", len(todo), "workers", workers)

    def task(t):
        time.sleep(sleep)
        return retry(fetch, t)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(task, t): t for t in todo}
        for i, fu in enumerate(as_completed(futs)):
            t = futs[fu]
            k = t.strftime("%Y-%m-%d")
            try:
                df = fu.result()
            except Exception as e:  # noqa: BLE001
                done["failed"].append(k)
                log("FAIL", prefix, k, type(e).__name__, str(e)[:120])
                continue
            if df is None or len(df) == 0:
                done["empty"].append(k)
            else:
                df = df.copy()
                df.insert(0, "date", t)
                buf.setdefault(t.year, []).append(df)
                done["ok"].append(k)
            if (i + 1) % 60 == 0:
                flush()
                log(prefix, i + 1, "/", len(todo), k)
    flush()
    log(prefix, "finished ok", len(done["ok"]), "empty", len(done["empty"]), "failed", len(done["failed"]))
    return done


def read_years(out: Path, prefix: str) -> pd.DataFrame:
    ps = sorted((out / "raw").glob(f"{prefix}_[0-9][0-9][0-9][0-9].parquet"))
    return pd.concat([pd.read_parquet(p) for p in ps], ignore_index=True) if ps else pd.DataFrame()


# ---------------------------------------------------------------- 上交所
SSE_SCALE_COLS = {"SEC_CODE": "基金代码", "SEC_NAME": "基金简称", "ETF_TYPE": "ETF类型", "STAT_DATE": "统计日期", "TOT_VOL": "基金份额"}


def sse_scale(t: pd.Timestamp) -> pd.DataFrame:
    """同 akshare fund_etf_scale_sse（上交所 ETF 规模查询），直接请求以便把超时放宽到 60 秒；份额单位万份 → 份。"""
    p = {"isPagination": "true", "pageHelp.pageSize": "10000", "pageHelp.pageNo": "1", "pageHelp.beginPage": "1",
         "pageHelp.cacheSize": "1", "pageHelp.endPage": "1", "sqlId": "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L",
         "STAT_DATE": t.strftime("%Y-%m-%d")}
    r = requests.get("https://query.sse.com.cn/commonQuery.do", params=p, timeout=60,
                     headers={**UA, "Referer": "https://www.sse.com.cn/"})
    df = pd.DataFrame(r.json()["result"])
    if df.empty:
        return df
    df = df.rename(columns=SSE_SCALE_COLS)[list(SSE_SCALE_COLS.values())]
    df["基金份额"] = pd.to_numeric(df["基金份额"], errors="coerce") * 10000
    return df.astype({"基金代码": str, "基金简称": str, "ETF类型": str, "统计日期": str})


def stage_sse(data: Path, out: Path):
    day_loop(out, "sse_scale", tdays(data), sse_scale, sleep=0.5, workers=6)


# ---------------------------------------------------------------- 深交所
def _txt(html: str) -> str:
    return re.sub(r"<[^>]+>", "", str(html)).strip()


def szse_list() -> pd.DataFrame:
    url = "https://www.szse.cn/api/report/ShowReport/data"
    h = {**UA, "Referer": "https://www.szse.cn/market/product/list/etfList/index.html"}
    rows, page, pages = [], 1, 1
    while page <= pages:
        j = retry(lambda: requests.get(url, params={"SHOWTYPE": "JSON", "CATALOGID": "1945", "TABKEY": "tab1",
                                                    "PAGENO": str(page)}, headers=h, timeout=30).json(), tries=8, wait=5.0)
        tab = j[0] if isinstance(j, list) else j
        pages = int(tab["metadata"].get("pagecount") or 0)
        for x in tab.get("data", []):
            rows.append({"code": _txt(x.get("sys_key")), "name": _txt(x.get("kzjcurl")), "index": _txt(x.get("nhzs")),
                         "size_wan": _txt(x.get("dqgm")), "manager": _txt(x.get("glrmc"))})
        page += 1
        time.sleep(0.2)
    df = pd.DataFrame(rows)
    df["fetched"] = date.today().isoformat()
    return df


def jjgm(code: str, a: date, b: date) -> list[dict]:
    url = "https://fund.szse.cn/api/report/ShowReport/data"
    h = {**UA, "Referer": "https://fund.szse.cn/marketdata/fundslist/index.html"}
    rows, page, pages = [], 1, 1
    while page <= pages:
        p = {"SHOWTYPE": "JSON", "CATALOGID": "fund_jjgm", "TABKEY": "tab1", "txtDm": code,
             "txtStart": a.isoformat(), "txtEnd": b.isoformat(), "PAGENO": str(page)}
        # 12-08 连接中断持续过半分钟，4 次重试不够，整段作业退出；这里多给几次、间隔拉长（最长约 3 分钟）
        j = retry(lambda: requests.get(url, params=p, headers=h, timeout=30).json(), tries=8, wait=5.0)
        tab = j[0] if isinstance(j, list) else j
        pages = int(tab["metadata"].get("pagecount") or 0)
        rows += tab.get("data", [])
        page += 1
        time.sleep(0.15)
    return rows


def stage_szse(data: Path, out: Path):
    raw = out / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    lst = szse_list()
    lst.to_parquet(raw / "szse_etf_list.parquet", index=False)
    tgt = lst[lst["index"].isin(TARGET_CODES)]
    log("szse list", len(lst), "targets", len(tgt))
    p = raw / "szse_jjgm.parquet"
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["code"])
    done = set(old["code"].astype(str)) if len(old) else set()
    parts = [old] if len(old) else []
    s, e = date.fromisoformat("2015-01-01"), date.fromisoformat(END)
    for i, code in enumerate(tgt["code"]):
        if code in done:
            continue
        rows, a = [], s
        while a <= e:
            b = min(a + timedelta(days=88), e)
            rows += jjgm(code, a, b)
            a = b + timedelta(days=1)
        df = pd.DataFrame(rows)
        if df.empty:
            df = pd.DataFrame({"size_date": [None], "current_size": [None]})
        df["code"] = code
        parts.append(df)
        pd.concat(parts, ignore_index=True).to_parquet(p, index=False)
        log("szse", i + 1, "/", len(tgt), code, "rows", len(rows))


# ---------------------------------------------------------------- 东方财富概况、新浪日线
def stage_overview(data: Path, out: Path):
    import akshare as ak
    raw = out / "raw"
    sse = read_years(out, "sse_scale")
    lst = pd.read_parquet(raw / "szse_etf_list.parquet")
    codes = sorted(set(sse["基金代码"].astype(str)) | set(lst.loc[lst["index"].isin(TARGET_CODES), "code"]))
    p = raw / "overview.parquet"
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["code"])
    if "error" in old:  # 上次出错的代码重跑时再试，不当作已抓
        old = old[old["error"].isna()]
    have = set(old["code"].astype(str))
    rows = old.to_dict("records")
    todo = [c for c in codes if c not in have]
    log("overview codes", len(codes), "todo", len(todo))
    for i, c in enumerate(todo):
        try:
            x = retry(ak.fund_overview_em, symbol=c, tries=3)
            d = x.iloc[0].to_dict() if len(x) else {}
        except Exception as e:  # noqa: BLE001
            d = {"error": f"{type(e).__name__}: {e}"[:200]}
        d = {k: (None if v is None else str(v)) for k, v in d.items()}
        d["code"] = c
        rows.append(d)
        if (i + 1) % 50 == 0:
            pd.DataFrame(rows).to_parquet(p, index=False)
            log("overview", i + 1, "/", len(todo))
        time.sleep(0.2)
    pd.DataFrame(rows).to_parquet(p, index=False)


def norm_target(s) -> str:
    s = re.sub(r"\s+", "", str(s or ""))
    return re.sub(r"(收益率|\*.*|×.*)$", "", s)


def universe(out: Path) -> pd.DataFrame:
    raw = out / "raw"
    ov = pd.read_parquet(raw / "overview.parquet")
    ov["target"] = ov.get("跟踪标的", pd.Series(dtype=str)).map(norm_target)
    lst = pd.read_parquet(raw / "szse_etf_list.parquet")
    sse = read_years(out, "sse_scale")
    sse_names = sse.sort_values("date").groupby(sse["基金代码"].astype(str))["基金简称"].last()
    rows = []
    for c, name in sse_names.items():
        o = ov[ov["code"] == c]
        tgt = o["target"].iloc[0] if len(o) else ""
        idx = TARGET_NAMES.get(tgt)
        if idx:
            typ = str(o["基金类型"].iloc[0]) if "基金类型" in o else ""
            full = str(o["基金简称"].iloc[0]) if "基金简称" in o else ""
            rows.append({"code": c, "exchange": "SH", "name": name, "full_name": full, "index": idx,
                         "index_name": TARGET_CODES[idx], "target_text": tgt, "fund_type": typ,
                         "enhanced": ("增强" in name) or ("增强" in full) or ("增强" in typ)})
    for _, x in lst[lst["index"].isin(TARGET_CODES)].iterrows():
        o = ov[ov["code"] == x["code"]]
        typ = str(o["基金类型"].iloc[0]) if len(o) and "基金类型" in o else ""
        tgt = o["target"].iloc[0] if len(o) else ""
        rows.append({"code": x["code"], "exchange": "SZ", "name": x["name"], "full_name": "", "index": x["index"],
                     "index_name": TARGET_CODES[x["index"]], "target_text": tgt, "fund_type": typ,
                     "enhanced": ("增强" in x["name"]) or ("增强" in typ)})
    u = pd.DataFrame(rows).sort_values(["index", "exchange", "code"]).reset_index(drop=True)
    # 供人工复核：上交所里名称像宽基、却没对上的跟踪标的
    review = ov[ov["code"].isin(sse_names.index) & ~ov["target"].isin(TARGET_NAMES)
                & ov["target"].astype(str).str.contains("|".join(KEYWORDS))][["code", "基金简称", "target"]]
    review.to_csv(out / "targets_review.csv", index=False, encoding="utf-8-sig")
    return u


def stage_px(data: Path, out: Path):
    import akshare as ak
    u = universe(out)
    u.to_csv(out / "universe.csv", index=False, encoding="utf-8-sig")
    p = out / "raw" / "px.parquet"
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=["code"])
    if "date" in old:  # 上次失败（只留了空日期占位）的代码重跑时再试
        old = old[old["date"].notna()]
    parts = [old] if len(old) else []
    have = set(old["code"].astype(str)) if len(old) else set()
    for i, x in u.iterrows():
        if x["code"] in have:
            continue
        sym = ("sh" if x["exchange"] == "SH" else "sz") + x["code"]
        try:
            df = retry(ak.fund_etf_hist_sina, symbol=sym, tries=3)
        except Exception as e:  # noqa: BLE001
            log("px FAIL", sym, e)
            df = pd.DataFrame({"date": [None]})
        df["code"] = x["code"]
        parts.append(df)
        if (i + 1) % 20 == 0:
            pd.concat(parts, ignore_index=True).to_parquet(p, index=False)
            log("px", i + 1, "/", len(u))
        time.sleep(0.2)
    pd.concat(parts, ignore_index=True).to_parquet(p, index=False)


# ---------------------------------------------------------------- 宽表与核对
def stage_wide(data: Path, out: Path):
    raw = out / "raw"
    u = universe(out)
    u_codes = set(u["code"])
    sse = read_years(out, "sse_scale")
    sse = sse[sse["基金代码"].astype(str).isin(u_codes)]
    s1 = sse.assign(code=sse["基金代码"].astype(str), shares=pd.to_numeric(sse["基金份额"], errors="coerce"))
    s1 = s1[["date", "code", "shares"]]
    z = pd.read_parquet(raw / "szse_jjgm.parquet").dropna(subset=["size_date"])
    z = z[z["code"].isin(u_codes)]
    s2 = pd.DataFrame({"date": pd.to_datetime(z["size_date"]), "code": z["code"],
                       "shares": pd.to_numeric(z["current_size"].astype(str).str.replace(",", ""), errors="coerce") * 1e4})
    sh = pd.concat([s1, s2]).dropna().drop_duplicates(["date", "code"], keep="last")
    shares = sh.pivot(index="date", columns="code", values="shares").sort_index()
    shares = shares[shares.index <= pd.Timestamp(END)]
    px = pd.read_parquet(raw / "px.parquet").dropna(subset=["date"])
    px["date"] = pd.to_datetime(px["date"])
    close = px.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    close = close[close.index <= pd.Timestamp(END)]
    shares.to_parquet(out / "shares.parquet")
    close.to_parquet(out / "close.parquet")
    first = shares.apply(lambda s: s.first_valid_index())
    last = shares.apply(lambda s: s.last_valid_index())
    u["shares_first"] = u["code"].map(first)
    u["shares_last"] = u["code"].map(last)
    u["px_first"] = u["code"].map(close.apply(lambda s: s.first_valid_index()))
    u.to_csv(out / "universe.csv", index=False, encoding="utf-8-sig")
    # 核对一：新抓的与旧序列（series/etf_shares_<code>）重叠日逐日比较
    chk = {"old_vs_new": {}}
    for f in sorted((data / "series").glob("etf_shares_*.parquet")):
        code = f.stem.replace("etf_shares_", "")
        if code not in shares:
            continue
        o = pd.read_parquet(f)
        o = o.sort_values("release_date").drop_duplicates("period_end", keep="first")
        o = pd.Series(o["value"].to_numpy(float), index=pd.to_datetime(o["period_end"]))
        n = shares[code].dropna()
        j = pd.concat([o.rename("old"), n.rename("new")], axis=1, join="inner").dropna()
        if j.empty:
            chk["old_vs_new"][code] = {"overlap": 0}
            continue
        ratio = (j["new"] / j["old"]).median()
        rel = (j["new"] / (j["old"] * ratio) - 1).abs()
        chk["old_vs_new"][code] = {"overlap": int(len(j)), "unit_ratio": float(ratio),
                                   "max_rel_diff": float(rel.max()), "n_diff_gt_1e-6": int((rel > 1e-6).sum()),
                                   "first": str(j.index.min().date()), "last": str(j.index.max().date())}
    # 核对二：逐年只数、总份额
    yr = shares.groupby(shares.index.year)
    chk["by_year"] = {int(y): {"n_etf_last_day": int(g.iloc[-1].notna().sum()), "shares_bn_last_day": float(g.iloc[-1].sum() / 1e8)}
                      for y, g in yr}
    by_ex = u.groupby(["index_name", "exchange"]).size().unstack(fill_value=0)
    chk["universe_counts"] = json.loads(by_ex.to_json(force_ascii=False))
    chk["enhanced"] = u.loc[u["enhanced"], ["code", "name"]].values.tolist()
    chk["szse_first_share_date"] = str(s2["date"].min().date()) if len(s2) else None
    (out / "check.json").write_text(json.dumps(chk, ensure_ascii=False, indent=1, default=str), "utf-8")
    log(json.dumps(chk, ensure_ascii=False, default=str)[:3000])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", required=True, choices=["sse", "szse", "overview", "px", "wide"])
    a = ap.parse_args()
    data, out = Path(a.data), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    {"sse": stage_sse, "szse": stage_szse, "overview": stage_overview, "px": stage_px, "wide": stage_wide}[a.stage](data, out)
    log("STAGE", a.stage, "done sec", round(time.time() - t0, 1))


if __name__ == "__main__":
    sys.exit(main())
