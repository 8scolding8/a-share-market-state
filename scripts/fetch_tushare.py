"""tushare 补数（用户 12-08：「我现在有 tushare 数据源了」）：MS-24、OS-07、OS-08 用的宽基 ETF 名单、份额和收盘价，
MS-16 用的股指期货逐合约日线。期权隐含波动率 tushare 没有，用用户 12-08 提供的合约级 IV 文件（见 mstate/lib/iv.py）。

- token 运行时从 --token-file 指定的文件里读（用户放在 qe 目录下），只留在进程内存里：不写文件、不打印、不进日志；
  不用 tushare 包（它的 set_token 会把 token 存到用户目录），直接按官方 HTTP 接口 POST {api_name, token, params, fields}。
  只连 tushare；ETF 日线接口没有权限时回退新浪（akshare fund_etf_hist_sina）。
- 输出（--out，默认 <qe>/data/tushare）：
    raw/fund_basic.parquet         场内基金名单（上市 L、退市 D、发行中 I）
    raw/fund_share.parquet         名单内 ETF 每日份额（万份，原样），fund_share_done.json 记已抓代码
    raw/fund_daily.parquet         名单内 ETF 日线（原样），fund_daily_done.json
    raw/fut_basic_cffex.parquet    中金所期货合约表
    raw/fut_daily_cffex.parquet    IF、IH、IC、IM 各合约日线（原样），fut_daily_done.json
  build 阶段写 <qe>/data/etf-ts/：universe.csv、shares.parquet（份）、close.parquet、check.json（口径同 etf-ms24）。
    份额按深交所逐只规模订正日期错位（只有 2025-07-08 一天，见 szse_fix），订正记录写进 check.json 的 szse_fixes。
    raw/daily_basic/<年>.parquet   个股每日指标（--years 分段，几个进程并行），raw/fin/ 利润表、资产负债表（按报告期）和季度 GDP
- 阶段：probe | fund_basic | fund_share | fund_daily | fut | daily_basic | fin | build，都可中断续跑。
用法：python -I -X utf8 fetch_tushare.py --token-file <文件> --qe <qe 目录> --stage <阶段> [<阶段> ...]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_etf_ms24 import TARGET_CODES, TARGET_NAMES  # noqa: E402

URL = "https://api.tushare.pro"   # 只走 https：请求体里带 token，不能退回明文 http
START, END = "20150101", "20261201"
FUT = ("IF", "IH", "IC", "IM")
ETF_PREFIX = {"SH": ("51", "56", "58"), "SZ": ("159",)}   # 场内 ETF 代码段；LOF（16、50x）不算
WINDOWS = [("20150101", "20191231"), ("20200101", "20241231"), ("20250101", END)]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


class TSError(Exception):
    pass


def read_token(p: Path) -> str:
    """文件里找唯一一个 32 位以上的字母数字串；找不到或不止一个就退出（只报个数，不打印内容）。"""
    t = p.read_text("utf-8-sig", errors="ignore")
    c = sorted(set(re.findall(r"(?<![0-9A-Za-z])[0-9A-Za-z]{32,}(?![0-9A-Za-z])", t)))
    if len(c) != 1:
        sys.exit(f"token file: expected exactly 1 token-like string, found {len(c)}")
    return c[0]


class TS:
    def __init__(self, token: str, per_min: int = 160):
        self._token = token
        self.gap = 60.0 / per_min
        self.last = 0.0
        self.url = URL
        # 复用一个会话：每次 requests.post 都新建连接、重新加载 CA 证书，在这台机器上一次要 4 秒 CPU（12-08 cProfile 实测）
        self.s = requests.Session()

    def __repr__(self):  # 防止对象被打印时带出 token
        return "TS(<token hidden>)"

    def call(self, api: str, params: dict, fields: str = "") -> pd.DataFrame:
        for k in range(10):
            w = self.gap - (time.time() - self.last)
            if w > 0:
                time.sleep(w)
            self.last = time.time()
            try:
                r = self.s.post(self.url, json={"api_name": api, "token": self._token, "params": params, "fields": fields},
                                  timeout=60)
                j = json.loads(r.content)
            except Exception as e:  # noqa: BLE001
                log("net", api, type(e).__name__, "retry", k + 1)
                time.sleep(5 * (k + 1))
                continue
            code, msg = j.get("code"), str(j.get("msg") or "")
            if code == 0:
                d = j.get("data") or {}
                return pd.DataFrame(d.get("items") or [], columns=d.get("fields") or [])
            if "每分钟" in msg or "频" in msg:
                log("rate limit", api, msg[:60], "sleep 61s")
                time.sleep(61)
                continue
            raise TSError(f"{api} code={code} msg={msg[:200]}")
        raise TSError(f"{api}: retries exhausted")


def load_done(p: Path) -> set:
    return set(json.loads(p.read_text("utf-8"))) if p.exists() else set()


def save(df_parts: list, p: Path, done: set, done_p: Path):
    """先写临时文件再替换，进程中途被停也不会留下写了一半的文件。"""
    df = pd.concat(df_parts, ignore_index=True) if df_parts else pd.DataFrame()
    tp = p.with_name(p.name + ".tmp")
    df.to_parquet(tp, index=False)
    os.replace(tp, p)
    td = done_p.with_name(done_p.name + ".tmp")
    td.write_text(json.dumps(sorted(done)), "utf-8")
    os.replace(td, done_p)


# ---------------------------------------------------------------- probe
def stage_probe(ts: TS, out: Path, qe: Path):
    probes = [("trade_cal", {"exchange": "SSE", "start_date": "20261101", "end_date": "20261201"}),
              ("fund_basic", {"market": "E", "status": "L"}),
              ("fund_share", {"ts_code": "159919.SZ", "start_date": "20150101", "end_date": "20150131"}),
              ("fund_daily", {"ts_code": "159919.SZ", "start_date": "20261101", "end_date": "20261201"}),
              ("fut_basic", {"exchange": "CFFEX", "fut_type": "1"}),
              ("fut_daily", {"ts_code": "IF2212.CFX", "start_date": "20221101", "end_date": "20221130"}),
              ("opt_daily", {"trade_date": "20261201", "exchange": "SSE"}),
              ("daily", {"trade_date": "20080104"}),
              ("daily_basic", {"trade_date": "20261201"}),
              ("index_daily", {"ts_code": "000985.CSI", "start_date": "20261101", "end_date": "20261201"}),
              ("margin", {"start_date": "20261101", "end_date": "20261201"})]
    res = {}
    for api, p in probes:
        try:
            df = ts.call(api, p)
            res[api] = {"ok": True, "rows": len(df), "fields": list(df.columns)[:20]}
        except TSError as e:
            res[api] = {"ok": False, "error": str(e)}
        log(api, json.dumps(res[api], ensure_ascii=False)[:300])
    (out / "probe.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), "utf-8")


# ---------------------------------------------------------------- ETF
def stage_fund_basic(ts: TS, out: Path, qe: Path):
    parts = []
    for st in ("L", "D", "I"):
        df = ts.call("fund_basic", {"market": "E", "status": st})
        log("fund_basic", st, len(df))
        parts.append(df)
    pd.concat(parts, ignore_index=True).drop_duplicates("ts_code").to_parquet(out / "raw" / "fund_basic.parquet", index=False)


# tushare 基准字段里 7 个指数的其他写法（12-08 用 check_universe.py 逐条看过名字像宽基却没对上的 123 只后补；
# 「创业板50」「创业板综合」「中证500沪市」「上证50等权重」等是别的指数，不在这里）
BM_ALIAS = {"上海证券交易所50成份指数": "上证50指数", "创业板指数P": "创业板指数"}


def norm_bm(s) -> str:
    s = re.sub(r"\s+", "", str(s or ""))
    s = re.split(r"收益率|[*×xX＊]", s)[0]
    return BM_ALIAS.get(s, s)


def universe(out: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    fb = pd.read_parquet(out / "raw" / "fund_basic.parquet")
    code = fb["ts_code"].str[:6]
    ex = fb["ts_code"].str[-2:]
    etf = ((ex == "SH") & code.str.startswith(ETF_PREFIX["SH"])) | ((ex == "SZ") & code.str.startswith(ETF_PREFIX["SZ"]))
    fb = fb[etf].copy()
    fb["target"] = fb["benchmark"].map(norm_bm)
    fb["index"] = fb["target"].map(TARGET_NAMES)
    u = fb[fb["index"].notna()].copy()
    u = pd.DataFrame({"ts_code": u["ts_code"], "code": u["ts_code"].str[:6], "exchange": u["ts_code"].str[-2:],
                      "name": u["name"], "index": u["index"], "index_name": u["index"].map(TARGET_CODES),
                      "benchmark": u["benchmark"], "invest_type": u.get("invest_type"), "fund_type": u.get("fund_type"),
                      "status": u["status"], "list_date": u.get("list_date"), "delist_date": u.get("delist_date"),
                      "enhanced": u["name"].str.contains("增强") | u.get("invest_type", pd.Series("", index=u.index)).astype(str).str.contains("增强")})
    u = u.sort_values(["index", "exchange", "code"]).reset_index(drop=True)
    kw = "300|50|500|1000|A500|科创|创业板"
    review = fb[fb["index"].isna() & fb["target"].astype(str).str.contains(kw)][["ts_code", "name", "benchmark", "target"]]
    return u, review


def _per_code(ts: TS, out: Path, api: str, windows, extra_fields: str = ""):
    u, _ = universe(out)
    raw = out / "raw"
    p, dp = raw / f"{api}.parquet", raw / f"{api}_done.json"
    done = load_done(dp)
    parts = [pd.read_parquet(p)] if p.exists() else []
    todo = [c for c in u["ts_code"] if c not in done]
    log(api, "universe", len(u), "todo", len(todo))
    for i, c in enumerate(todo):
        got = []
        for a, b in windows:
            df = ts.call(api, {"ts_code": c, "start_date": a, "end_date": b}, extra_fields)
            if len(df):
                got.append(df)
        if got:
            parts.append(pd.concat(got, ignore_index=True))
        done.add(c)
        if (i + 1) % 20 == 0:
            save(parts, p, done, dp)
            log(api, i + 1, "/", len(todo), c)
    save(parts, p, done, dp)
    log(api, "finished", len(done))


def stage_fund_share(ts: TS, out: Path, qe: Path):
    _per_code(ts, out, "fund_share", WINDOWS)


def stage_fund_daily(ts: TS, out: Path, qe: Path):
    try:
        ts.call("fund_daily", {"ts_code": "510300.SH", "start_date": "20261101", "end_date": "20261201"})
    except TSError as e:
        log("fund_daily not available:", str(e)[:120], "-> fallback sina")
        return _fund_daily_sina(out)
    _per_code(ts, out, "fund_daily", [(START, END)])


def _fund_daily_sina(out: Path):
    import akshare as ak
    u, _ = universe(out)
    raw = out / "raw"
    p, dp = raw / "fund_daily.parquet", raw / "fund_daily_done.json"
    done = load_done(dp)
    parts = [pd.read_parquet(p)] if p.exists() else []
    for i, x in u.iterrows():
        if x["ts_code"] in done:
            continue
        try:
            df = ak.fund_etf_hist_sina(symbol=x["exchange"].lower() + x["code"])
            df = pd.DataFrame({"ts_code": x["ts_code"], "trade_date": pd.to_datetime(df["date"]).dt.strftime("%Y%m%d"),
                               "close": pd.to_numeric(df["close"], errors="coerce"), "src": "sina"})
            parts.append(df)
            done.add(x["ts_code"])
        except Exception as e:  # noqa: BLE001
            log("sina FAIL", x["ts_code"], type(e).__name__)
        if (i + 1) % 20 == 0:
            save(parts, p, done, dp)
        time.sleep(0.3)
    save(parts, p, done, dp)


# ---------------------------------------------------------------- 期货
def stage_fut(ts: TS, out: Path, qe: Path):
    raw = out / "raw"
    fb = ts.call("fut_basic", {"exchange": "CFFEX", "fut_type": "1"})
    fb.to_parquet(raw / "fut_basic_cffex.parquet", index=False)
    x = fb[fb["fut_code"].isin(FUT) & (fb["delist_date"].astype(str) >= START) & (fb["list_date"].astype(str) <= END)]
    p, dp = raw / "fut_daily_cffex.parquet", raw / "fut_daily_done.json"
    done = load_done(dp)
    parts = [pd.read_parquet(p)] if p.exists() else []
    todo = [r for _, r in x.iterrows() if r["ts_code"] not in done]
    log("fut contracts", len(x), "todo", len(todo))
    for i, r in enumerate(todo):
        a = max(str(r["list_date"]), START)
        b = min(str(r["delist_date"]), END)
        df = ts.call("fut_daily", {"ts_code": r["ts_code"], "start_date": a, "end_date": b})
        if len(df):
            parts.append(df)
        done.add(r["ts_code"])
        if (i + 1) % 40 == 0:
            save(parts, p, done, dp)
            log("fut", i + 1, "/", len(todo), r["ts_code"])
    save(parts, p, done, dp)
    log("fut finished", len(done))


# ---------------------------------------------------------------- 估值（MS-27、MS-28、MS-32、MS-36-12/13/14，用户 12-08：「你去用tushare抓取其他空缺的数据」）
DB_FIELDS = "ts_code,trade_date,total_mv,circ_mv,pe_ttm,pb,dv_ttm"
FIN_FIELDS = {"income_vip": "ts_code,ann_date,f_ann_date,end_date,report_type,update_flag,n_income_attr_p",
              "balancesheet_vip": "ts_code,ann_date,f_ann_date,end_date,report_type,update_flag,total_hldr_eqy_exc_min_int"}
CAPS = (2000, 3000, 4000, 5000, 6000, 8000, 10000, 12000, 15000)   # 行数正好等于这些数时可能被截断，打警告


def stage_daily_basic(ts: TS, out: Path, qe: Path, years=(2005, 2026)):
    """个股每日指标（总市值、流通市值，万元；滚动市盈率、市净率、股息率 TTM），按交易日取全市场，每年一个文件。"""
    d = out / "raw" / "daily_basic"
    d.mkdir(parents=True, exist_ok=True)
    y0, y1 = years
    cal = ts.call("trade_cal", {"exchange": "SSE", "start_date": f"{y0}0101", "end_date": min(f"{y1}1231", END), "is_open": "1"})
    days = sorted(cal["cal_date"].astype(str))
    for y in range(y0, y1 + 1):
        p, dp = d / f"{y}.parquet", d / f"{y}_done.json"
        done = load_done(dp)
        parts = [pd.read_parquet(p)] if p.exists() else []
        todo = [x for x in days if x[:4] == str(y) and x not in done]
        log("daily_basic", y, "todo", len(todo))
        for i, x in enumerate(todo):
            df = ts.call("daily_basic", {"trade_date": x}, DB_FIELDS)
            if len(df) in CAPS:
                log("WARN daily_basic rows at a round number", x, len(df))
            if len(df):
                parts.append(df)
            done.add(x)
            if (i + 1) % 50 == 0:
                save(parts, p, done, dp)
                log("daily_basic", y, i + 1, "/", len(todo), x)
        save(parts, p, done, dp)
    log("daily_basic finished", y0, y1)


def stage_fin(ts: TS, out: Path, qe: Path):
    """利润表归母净利润、资产负债表归母净资产（合并报表），按报告期取全市场；2003 年报起（2005 年初的 TTM 要用）。再取季度 GDP。"""
    d = out / "raw" / "fin"
    d.mkdir(parents=True, exist_ok=True)
    periods = [f"{y}{md}" for y in range(2003, 2027) for md in ("0331", "0630", "0930", "1231")]
    periods = [q for q in periods if "20031231" <= q <= "20260930"]
    for api, f in FIN_FIELDS.items():
        p, dp = d / f"{api}.parquet", d / f"{api}_done.json"
        done = load_done(dp)
        parts = [pd.read_parquet(p)] if p.exists() else []
        for q in [q for q in periods if q not in done]:
            # 一直翻页到返回空为止：单次上限因接口而异（12-08 实测资产负债表 7000、利润表 9000，都不在 CAPS 里，曾被截断）
            got, off, seen = [], 0, 0
            while True:
                df = ts.call(api, {"period": q, "offset": off}, f)
                if not len(df):
                    break
                got.append(df)
                n = len(pd.concat(got, ignore_index=True).drop_duplicates())
                if n == seen:                      # 翻页没带来新行（接口不认 offset 时）就停
                    log("WARN", api, q, "page added no new rows at offset", off)
                    break
                seen = n
                off += len(df)
                if len(got) > 1:
                    log(api, q, "page", len(got), "rows so far", n)
                if len(got) >= 20:
                    log("WARN", api, q, "stop after 20 pages")
                    break
            df = pd.concat(got, ignore_index=True).drop_duplicates() if got else pd.DataFrame()
            log(api, q, len(df))
            if len(df):
                parts.append(df)
            done.add(q)
            save(parts, p, done, dp)
    g = ts.call("cn_gdp", {"start_q": "2003Q1", "end_q": "2026Q4"})
    g.to_parquet(d / "cn_gdp.parquet", index=False)
    log("cn_gdp", len(g), "fin finished")


# ---------------------------------------------------------------- 宽表与核对
def _szse_ref(qe: Path) -> pd.DataFrame | None:
    """深交所逐只规模（etf-ms24/raw/szse_jjgm，万份，两位小数）→ 日期 × 代码的份额宽表（份）。"""
    zp = qe / "data" / "etf-ms24" / "raw" / "szse_jjgm.parquet"
    if not zp.exists():
        return None
    z = pd.read_parquet(zp).dropna(subset=["size_date"])
    r = pd.DataFrame({"date": pd.to_datetime(z["size_date"]), "code": z["code"].astype(str),
                      "shares": pd.to_numeric(z["current_size"].astype(str).str.replace(",", ""), errors="coerce") * 1e4}).dropna()
    return r.drop_duplicates(["date", "code"], keep="last").pivot(index="date", columns="code", values="shares").sort_index()


def szse_fix(shares: pd.DataFrame, qe: Path) -> tuple[pd.DataFrame, list]:
    """按深交所逐只规模订正 tushare 份额里的日期错位（第二阶段 6，12-08 查明）。

    - 深交所只公布到 0.01 万份（100 份），tushare 是整份，所以同一只 ETF 两者每天差一个固定的零头（28 只都在 100 份以内）。
    - 某天偏离这个零头超过 1000 份，就以深交所为准：订正值 = 深交所当天的份额 + 该只的固定零头。
    - 2015-01 到 2026-12-01 全历史只有 2025-07-08 一天：tushare 当天深交所 ETF 的份额全部沿用了 07-07 的值
      （深交所 58 只当天无一变化，上交所 94 只里 53 只照常变化）。
    - 没有深交所逐只数据的代码（含国家队的 159919、159845、159915）没法按交易所数据订正，保持原样：
      它们 07-08 的份额变化在净申购里会落到 07-09，效果等于缺一天。
    """
    ref = _szse_ref(qe)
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
            fixes.append({"code": c, "date": str(d.date()), "tushare": float(j.at[d, "ts"]),
                          "szse": round(float(j.at[d, "ref"])), "fixed": new})
            out.at[d, c] = new
    return out, fixes


def stage_build(ts, out: Path, qe: Path):
    raw = out / "raw"
    dst = qe / "data" / "etf-ts"
    dst.mkdir(parents=True, exist_ok=True)
    u, review = universe(out)
    review.to_csv(dst / "targets_review.csv", index=False, encoding="utf-8-sig")
    fs = pd.read_parquet(raw / "fund_share.parquet")
    fs = fs.assign(date=pd.to_datetime(fs["trade_date"]), code=fs["ts_code"].str[:6],
                   shares=pd.to_numeric(fs["fd_share"], errors="coerce") * 1e4)
    shares = fs.dropna(subset=["shares"]).drop_duplicates(["date", "code"], keep="last") \
        .pivot(index="date", columns="code", values="shares").sort_index()
    shares = shares[shares.index <= pd.Timestamp(END)]
    shares, fixes = szse_fix(shares, qe)
    fd = pd.read_parquet(raw / "fund_daily.parquet")
    fd = fd.assign(date=pd.to_datetime(fd["trade_date"]), code=fd["ts_code"].str[:6], close=pd.to_numeric(fd["close"], errors="coerce"))
    close = fd.dropna(subset=["close"]).drop_duplicates(["date", "code"], keep="last") \
        .pivot(index="date", columns="code", values="close").sort_index()
    close = close[close.index <= pd.Timestamp(END)]
    shares.to_parquet(dst / "shares.parquet")
    close.to_parquet(dst / "close.parquet")
    u["shares_first"] = u["code"].map(shares.apply(lambda s: s.first_valid_index()))
    u["shares_last"] = u["code"].map(shares.apply(lambda s: s.last_valid_index()))
    u["px_first"] = u["code"].map(close.apply(lambda s: s.first_valid_index()))
    u.drop(columns=["ts_code"]).to_csv(dst / "universe.csv", index=False, encoding="utf-8-sig")
    chk: dict = {"source": "tushare fund_basic / fund_share / fund_daily", "n_universe": int(len(u)),
                 "szse_fixes": fixes}

    def compare(ref: pd.DataFrame, name: str):
        """ref: date, code, shares（份）。同日比较，并看 tushare 错开一个交易日是否更吻合。"""
        res = {}
        for c, g in ref.groupby("code"):
            if c not in shares:
                res[c] = {"in_tushare": False}
                continue
            r = g.drop_duplicates("date", keep="last").set_index("date")["shares"]
            n = shares[c].dropna()
            j0 = pd.concat([r.rename("ref"), n.rename("ts")], axis=1, join="inner").dropna()
            j1 = pd.concat([r.rename("ref"), n.shift(-1).rename("ts")], axis=1, join="inner").dropna()
            rel0 = (j0["ts"] / j0["ref"] - 1).abs()
            rel1 = (j1["ts"] / j1["ref"] - 1).abs()
            res[c] = {"overlap": int(len(j0)), "match_1e-6": float((rel0 <= 1e-6).mean()) if len(j0) else None,
                      # 深交所只公布到 100 份：小规模 ETF 的固定零头（几十份）就会超过 1e-6，按 100 份比更合适
                      "match_100shares": float(((j0["ts"] - j0["ref"]).abs() <= 100).mean()) if len(j0) else None,
                      "match_shift1": float((rel1 <= 1e-6).mean()) if len(j1) else None,
                      "max_rel": float(rel0.max()) if len(j0) else None,
                      "ref_days_missing_in_ts": int(len(r.index.difference(n.index)))}
        ok = [v for v in res.values() if v.get("overlap")]
        chk[name] = {"codes": len(res), "codes_missing_in_ts": [c for c, v in res.items() if not v.get("in_tushare", True)],
                     "median_match": float(pd.Series([v["match_1e-6"] for v in ok]).median()) if ok else None,
                     "median_match_shift1": float(pd.Series([v["match_shift1"] for v in ok]).median()) if ok else None,
                     "min_match_100shares": float(pd.Series([v["match_100shares"] for v in ok]).min()) if ok else None,
                     "worst": sorted(((c, v["match_1e-6"]) for c, v in res.items() if v.get("overlap")), key=lambda t: t[1])[:10],
                     "detail": res}

    # 核对一：上交所每日快照（etf-ms24/raw/sse_scale_*，已抓 2015 至 2025-12）
    ps = sorted((qe / "data" / "etf-ms24" / "raw").glob("sse_scale_[0-9][0-9][0-9][0-9].parquet"))
    if ps:
        s = pd.concat([pd.read_parquet(p) for p in ps], ignore_index=True)
        s = s[s["基金代码"].astype(str).isin(set(u.loc[u["exchange"] == "SH", "code"]))]
        compare(pd.DataFrame({"date": pd.to_datetime(s["date"]), "code": s["基金代码"].astype(str),
                              "shares": pd.to_numeric(s["基金份额"], errors="coerce")}).dropna(), "vs_sse_snapshot")
    # 核对二：深交所逐只规模（etf-ms24/raw/szse_jjgm，已抓 28/36 只）
    zp = qe / "data" / "etf-ms24" / "raw" / "szse_jjgm.parquet"
    if zp.exists():
        z = pd.read_parquet(zp).dropna(subset=["size_date"])
        compare(pd.DataFrame({"date": pd.to_datetime(z["size_date"]), "code": z["code"].astype(str),
                              "shares": pd.to_numeric(z["current_size"].astype(str).str.replace(",", ""), errors="coerce") * 1e4}).dropna(),
                "vs_szse_jjgm")
    # 核对三：深交所 ETF 列表（拟合指数）里属于 7 个指数的，tushare 名单是否都有
    lp = qe / "data" / "etf-ms24" / "raw" / "szse_etf_list.parquet"
    if lp.exists():
        lst = pd.read_parquet(lp)
        tgt = set(lst.loc[lst["index"].isin(TARGET_CODES), "code"].astype(str))
        mine = set(u.loc[u["exchange"] == "SZ", "code"])
        chk["szse_list_vs_ts"] = {"szse_targets": len(tgt), "ts_sz": len(mine), "missing_in_ts": sorted(tgt - mine),
                                  "extra_in_ts": sorted(mine - tgt)}
    # 核对四：旧序列 series/etf_shares_<code>
    old = {}
    for f in sorted((qe / "data" / "a-share-market-state" / "series").glob("etf_shares_*.parquet")):
        c = f.stem.replace("etf_shares_", "")
        o = pd.read_parquet(f).sort_values("release_date").drop_duplicates("period_end", keep="first")
        o = pd.Series(o["value"].to_numpy(float), index=pd.to_datetime(o["period_end"]))
        if c in shares:
            j = pd.concat([o.rename("old"), shares[c].rename("new")], axis=1, join="inner").dropna()
            if len(j):
                ratio = float((j["new"] / j["old"]).median())
                rel = (j["new"] / (j["old"] * ratio) - 1).abs()
                old[c] = {"overlap": int(len(j)), "unit_ratio": ratio, "max_rel": float(rel.max()),
                          "n_gt_1e-6": int((rel > 1e-6).sum())}
    chk["vs_old_series"] = old
    # 逐年只数、总份额；名单分布；增强型；退市
    chk["by_year"] = {int(y): {"n_etf_last_day": int(g.iloc[-1].notna().sum()), "shares_bn_last_day": round(float(g.iloc[-1].sum() / 1e8), 2)}
                      for y, g in shares.groupby(shares.index.year)}
    chk["universe_counts"] = json.loads(u.groupby(["index_name", "exchange"]).size().unstack(fill_value=0).to_json(force_ascii=False))
    chk["enhanced"] = u.loc[u["enhanced"], ["code", "name"]].values.tolist()
    chk["delisted"] = u.loc[u["status"] == "D", ["code", "name", "delist_date"]].values.tolist()
    chk["no_shares"] = u.loc[u["shares_first"].isna(), ["code", "name", "status"]].values.tolist()
    chk["no_close"] = u.loc[u["px_first"].isna(), ["code", "name", "status"]].values.tolist()
    chk["close_source"] = sorted(set(fd["src"].dropna())) if "src" in fd else ["tushare"]
    (dst / "check.json").write_text(json.dumps(chk, ensure_ascii=False, indent=1, default=str), "utf-8")
    summ = {k: v for k, v in chk.items() if k not in ("vs_sse_snapshot", "vs_szse_jjgm")}
    for k in ("vs_sse_snapshot", "vs_szse_jjgm"):
        if k in chk:
            summ[k] = {kk: vv for kk, vv in chk[k].items() if kk != "detail"}
    log(json.dumps(summ, ensure_ascii=False, default=str)[:4000])


# ---------------------------------------------------------------- 增量（用户 12-09：「将看板给我更新到最新数据」）
FUT_RE = r"^(IF|IH|IC|IM)\d{4}\.CFX$"


def _append(p: Path, new: pd.DataFrame, keys: list[str]) -> tuple[int, int]:
    """把 new 追加进 p（按 keys 去重，同键留新抓的），先写临时文件再替换。返回 (原行数, 现行数)。"""
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=new.columns)
    n0 = len(old)
    if not len(new):
        return n0, n0
    new = new.reindex(columns=old.columns.union(new.columns, sort=False))
    df = pd.concat([old, new], ignore_index=True).drop_duplicates(keys, keep="last")
    tp = p.with_name(p.name + ".tmp")
    df.to_parquet(tp, index=False)
    os.replace(tp, p)
    return n0, len(df)


def stage_update(ts: TS, out: Path, qe: Path):
    """按交易日补 ETF 份额、ETF 日线、中金所期指日线：从 raw 里已有的最后一天之后到 END，每天全市场取一次，
    只留名单内 ETF 和 IF/IH/IC/IM 合约，追加进 raw/fund_share、fund_daily、fut_daily_cffex。
    先跑 fund_basic 阶段刷新名单（新上市的 ETF 才进名单）。个股每日指标照旧用 daily_basic 阶段（按日已是增量）。"""
    raw = out / "raw"
    u, _ = universe(out)
    codes = set(u["ts_code"])
    rep = {}
    for name, fname, fetch, keep in (
            ("fund_share", "fund_share.parquet",
             lambda d: pd.concat([ts.call("fund_share", {"trade_date": d, "market": m}) for m in ("SH", "SZ")], ignore_index=True),
             lambda df: df[df["ts_code"].isin(codes)]),
            ("fund_daily", "fund_daily.parquet", lambda d: ts.call("fund_daily", {"trade_date": d}),
             lambda df: df[df["ts_code"].isin(codes)]),
            ("fut_daily", "fut_daily_cffex.parquet", lambda d: ts.call("fut_daily", {"trade_date": d, "exchange": "CFFEX"}),
             lambda df: df[df["ts_code"].astype(str).str.match(FUT_RE)])):
        p = raw / fname
        last = str(pd.read_parquet(p, columns=["trade_date"])["trade_date"].astype(str).max())
        cal = ts.call("trade_cal", {"exchange": "SSE", "start_date": last, "end_date": END, "is_open": "1"})
        days = sorted(d for d in cal["cal_date"].astype(str) if last < d <= END)
        got = []
        for d in days:
            df = fetch(d)
            got.append(keep(df) if len(df) else df)
            log(name, d, len(df), "kept", len(got[-1]))
        new = pd.concat(got, ignore_index=True) if got else pd.DataFrame()
        n0, n1 = _append(p, new, ["ts_code", "trade_date"])
        rep[name] = {"last_before": last, "days": days, "rows_before": n0, "rows_after": n1}
    (raw / "update_log.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), "utf-8")
    log(json.dumps(rep, ensure_ascii=False))


STAGES = {"probe": stage_probe, "fund_basic": stage_fund_basic, "fund_share": stage_fund_share,
          "fund_daily": stage_fund_daily, "fut": stage_fut, "daily_basic": stage_daily_basic, "fin": stage_fin,
          "build": stage_build, "update": stage_update}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--qe", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--stage", required=True, nargs="+", choices=list(STAGES))
    ap.add_argument("--per-min", type=int, default=160)
    ap.add_argument("--years", default="2005-2026", help="daily_basic 的年份范围，如 2005-2012（几个进程分段并行）")
    ap.add_argument("--end", default="", help="截止日（YYYY-MM-DD 或 YYYYMMDD，默认 2026-12-01，即第一版的截止日）")
    a = ap.parse_args()
    if a.end:
        global END, WINDOWS
        END = pd.Timestamp(a.end).strftime("%Y%m%d")
        WINDOWS = [*WINDOWS[:-1], (WINDOWS[-1][0], END)]
        log("END", END)
    qe = Path(a.qe)
    out = Path(a.out) if a.out else qe / "data" / "tushare"
    (out / "raw").mkdir(parents=True, exist_ok=True)
    ts = None if a.stage == ["build"] else TS(read_token(Path(a.token_file)), a.per_min)
    for st in a.stage:
        t0 = time.time()
        if st == "daily_basic":
            y0, y1 = (int(v) for v in a.years.split("-"))
            STAGES[st](ts, out, qe, (y0, y1))
        else:
            STAGES[st](ts, out, qe)
        log("STAGE", st, "done sec", round(time.time() - t0, 1))


if __name__ == "__main__":
    sys.exit(main())
