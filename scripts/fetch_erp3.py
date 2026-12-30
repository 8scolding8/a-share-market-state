"""股债性价比 3.0（MS-30-01）要的、tushare 没有的几样，增量更新（update.py 的 erp3 步，在算之前跑）。

  fx      美元兑人民币在岸价（美联储 H.10，FRED 的 DEXCHUS，每周一晚上补上一周）             erp3/fx.parquet
  fx_daily 同一个汇率的每日收盘（新浪财经），只补美联储还没公布的那几天                        erp3/fx_daily.parquet
  credit  人民币中长期贷款余额：央行每月金融统计数据报告（东方财富转载）里的当年累计增量 + 上年末余额  erp3/credit.parquet
  shares  有 H 股、B 股的公司的股本变动（新浪财经「股本结构」页）                            erp3/shares.parquet、shares_state.json

- fx：接口一次给全部历史，只追加和更正，不删旧的。
- fx_daily：每次留最近 400 天；和 fx 重叠的日子中位数差超过 0.2% 就不收（防网站换口径）。2024 年以来两边中位数差 0.02%。美联储公布以后用美联储的。
- credit：余额 = 上年 12 月余额 + 住户中长期、企（事）业单位中长期贷款当年累计增量。与央行信贷收支表比，2026 年 10、11 月差 0.002 万亿元，
  2025 年 12 月差 0.061 万亿元（年底有调整，月报不体现）。
  已有的月份不重取、不改；每月 9 日起找上个月的报告，找到为止。只搜标题：搜全文时按新旧排，隔两周就搜不到（2026-12-30 实测），断一次就再也补不上。
- shares：谁要重取：A+H 名单（tushare stk_ah_comparison）里还没有档案的；总股本和每日指标差 0.5% 以上的；超过 30 天没取的。每次最多 20 家。
单个任务失败不影响其余任务，保留旧数，退出码仍是 0（update.py 读「JOB <名字> <json>」这几行）。日期按北京时间。

用法：python -I -X utf8 scripts/fetch_erp3.py --extra <数据根目录> --src <原始层 tushare 目录> --end YYYY-MM-DD [--tasks fx fx_daily credit shares]
"""
from __future__ import annotations

import argparse
import html
import io
import json
import re
import sys
import time
import traceback
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd

pd.set_option("compute.use_numexpr", False)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXCHUS"
FX_DAILY = "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20x=/NewForexService.getDayKLine?symbol=fx_susdcny"
SEARCH = "https://search-api-web.eastmoney.com/search/jsonp"
SINA = "https://vip.stock.finance.sina.com.cn/corp/go.php/vCI_StockStructure/stockid/{}.phtml"
SHARE_COLS = ["ts_code", "change", "announcement", "total", "h", "b", "locked_b"]
PER_RUN, KEEP_DAYS, MOVED = 20, 30, .005


def get(url: str, tries: int = 3, **k) -> bytes:
    import requests
    head = {**UA, **k.pop("headers", {})}
    for i in range(tries):
        try:
            r = requests.get(url, headers=head, timeout=(10, 40), **k)
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(2 * 2 ** i)
    raise AssertionError


def save(df: pd.DataFrame, p: Path) -> None:
    tmp = p.with_name(p.name + ".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(p)


# ---------------------------------------------------------------- 汇率
def fx(root: Path, src: Path, end: pd.Timestamp) -> dict:
    d = pd.read_csv(io.BytesIO(get(FRED, headers={"User-Agent": None})))      # FRED 会一直不回应冒充浏览器的请求，用默认标识
    d = pd.DataFrame({"date": pd.to_datetime(d.iloc[:, 0]), "value": pd.to_numeric(d["DEXCHUS"], errors="coerce")}).dropna()
    d = d[(d["date"] >= "2008-01-01") & (d["date"] <= end)]
    if len(d) < 4000 or not d["value"].between(5, 10).all():
        raise ValueError(f"汇率不像样：{len(d)} 行")
    p = root / "fx.parquet"
    old = pd.read_parquet(p) if p.is_file() else d.iloc[:0]
    out = pd.concat([old, d]).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    save(out, p)
    return {"added": len(out) - len(old), "last": str(out["date"].iloc[-1].date())}


def fx_daily(root: Path, src: Path, end: pd.Timestamp) -> dict:
    """新浪财经的美元兑人民币日线（开、低、高、收），取收盘。"""
    t = get(FX_DAILY, headers={"Referer": "https://finance.sina.com.cn/"}).decode("gb18030", "replace")
    d = pd.DataFrame(re.findall(r"(\d{4}-\d\d-\d\d),[\d.]+,[\d.]+,[\d.]+,([\d.]+)", t), columns=["date", "value"])
    d = d.assign(date=pd.to_datetime(d["date"]), value=pd.to_numeric(d["value"]))
    d = d[(d["date"] > end - pd.Timedelta(days=400)) & (d["date"] <= end) & (d["date"].dt.weekday < 5)].drop_duplicates("date", keep="last").sort_values("date")
    if len(d) < 200 or not d["value"].between(5, 10).all():
        raise ValueError(f"每日汇率不像样：{len(d)} 行")
    both = d.merge(pd.read_parquet(root / "fx.parquet"), on="date", suffixes=("", "_fed"))
    gap = float((both["value"] / both["value_fed"] - 1).abs().median()) if len(both) >= 100 else float("nan")
    if not gap <= .002:
        raise ValueError(f"每日汇率和美联储的对不上：{len(both)} 天，中位数差 {gap:.2%}")
    save(d.reset_index(drop=True), root / "fx_daily.parquet")
    return {"last": str(d["date"].iloc[-1].date()), "gap": round(gap, 6)}


# ---------------------------------------------------------------- 贷款
def titles(m: pd.Period) -> list[str]:
    y, k = m.year, m.month
    alt = {3: ["一季度"], 6: ["上半年"], 9: ["前三季度"], 12: [""]}.get(k, [])
    return [f"{y}年{k}月金融统计数据报告"] + [f"{y}年{a}金融统计数据报告" for a in alt]


def plain(page: str) -> str:
    t = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S | re.I)
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", t)))


def _amount(sign: str, num: str, unit: str) -> float:
    return (-1 if sign == "减少" else 1) * float(num) * {"万亿元": 1.0, "亿元": 1e-4}[unit]


def loan_flows(text: str, m: pd.Period) -> dict:
    """报告正文 → 当年累计的住户、企（事）业单位中长期贷款增量（万亿元）。认不准就报错，不猜。"""
    amt = r"(增加|减少)([0-9.]+)(万亿元|亿元)"
    span = {1: "1月份?|一月份?", 2: "前两个月|1[-—至~]2月", 3: "一季度|前三个月", 4: "前四个月", 5: "前五个月", 6: "上半年|前六个月", 7: "前七个月", 8: "前八个月",
            9: "前三季度|前九个月", 10: "前十个月", 11: "前十一个月", 12: "全年|" + str(m.year) + "年"}[m.month]
    k = re.search(rf"(?:{span})(?:，)?人民币(?:各项)?贷款增加[0-9.]+万亿元", text)
    if not k:
        raise ValueError(f"没找到 {m} 的累计贷款增量")
    para = text[k.start():k.start() + 700]
    hh = re.search(rf"住户贷款{amt}(.*?)(?=企（?\(?事）?\)?业单位贷款)", para)
    co = re.search(rf"企（?\(?事）?\)?业单位贷款{amt}(.*?)(?=非银行业金融机构贷款|月末|$)", para)
    out = {}
    for name, x in (("household", hh), ("corporate", co)):
        parts = re.findall(rf"中长期贷款{amt}", x.group(4)) if x else []
        if len(parts) != 1:
            raise ValueError(f"{m} 的 {name} 中长期贷款认不准（{len(parts)} 处）")
        out[name] = _amount(*parts[0])
        total, short = _amount(*x.groups()[:3]), re.findall(rf"短期贷款{amt}", x.group(4))
        if short and name == "household" and abs(total - _amount(*short[0]) - out[name]) > .02:      # 住户贷款 = 短期 + 中长期
            raise ValueError(f"{m} 的住户贷款分项加起来和合计对不上")
    return out


def _search(word: str) -> list[tuple[str, str, str]]:
    """东方财富的文章搜索，只搜标题、新的在前：（去掉空格的标题, 日期, 网址）。"""
    q = {"uid": "", "keyword": word, "type": ["cmsArticleWebOld"], "client": "web", "clientType": "web", "clientVersion": "curr",
         "param": {"cmsArticleWebOld": {"searchScope": "title", "sort": "time", "pageIndex": 1, "pageSize": 50, "preTag": "", "postTag": ""}}}
    r = get(SEARCH, params={"cb": "x", "param": json.dumps(q, ensure_ascii=False)}, headers={"Referer": "https://so.eastmoney.com/"}).decode("utf-8", "replace")
    a = (json.loads(r[r.index("(") + 1:r.rindex(")")]).get("result") or {}).get("cmsArticleWebOld") or []
    return [(re.sub(r"<[^>]+>|\s", "", x.get("title", "")), str(x.get("date", ""))[:10], x["url"]) for x in a
            if re.match(r"https?://([a-z0-9-]+\.)+eastmoney\.com/", x.get("url", ""))]


def find_report(m: pd.Period) -> tuple[str, str]:
    """找那个月的报告，返回（网址, 正文）；没有返回两个空串。标准标题的先看；有的月份只有改了标题的转载，
    就看次月发布、标题提到金融统计数据或人民币贷款的那几篇：正文要有广义货币（各省的报告没有）、贷款增量认得准，才算。"""
    want, seen, odd, err = titles(m), set(), ("", ""), None
    span = {1: "1月", 2: "前两个月", 3: "一季度", 6: "上半年", 9: "前三季度", 12: f"{m.year}年"}.get(m.month) or f"前{'四五六七八九十'[m.month - 4] if m.month < 11 else '十一'}个月"
    for word in [*want, span + "人民币贷款增加"]:
        hits = [(not any(w in t for w in want), u.replace("http://", "https://", 1)) for t, d, u in _search(word)
                if any(w in t for w in want) or (d.startswith(str(m + 1)) and re.search("金融统计数据|人民币贷款增加", t))]
        for other, url in sorted(hits, key=lambda x: x[0])[:8]:
            if url in seen:
                continue
            seen.add(url)
            try:
                text = plain(get(url, tries=2).decode("utf-8", "replace"))
            except OSError as e:                                    # 一篇打不开就看下一篇（requests 的异常都是 OSError）
                err = e
                continue
            if "中长期贷款" not in text or (other and "广义货币" not in text):
                continue
            try:
                loan_flows(text, m)
            except ValueError:
                odd = odd if other or odd[0] else (url, text)      # 标准报告认不出来：最后交回去，让错误报出来，不当没找到
                continue
            return url, text
    if err and not odd[0]:
        raise err
    return odd


def credit(root: Path, src: Path, end: pd.Timestamp) -> dict:
    p = root / "credit.parquet"
    d = pd.read_parquet(p)
    have = pd.PeriodIndex(d["month"], freq="M")
    newest = end.to_period("M") - 1 if end.day >= 9 else end.to_period("M") - 2
    got, late = [], []
    m = have.max() + 1
    while m <= newest:
        base = d.loc[d["month"] == f"{m.year - 1}-12", "balance"]
        if base.empty:
            raise ValueError(f"缺 {m.year - 1}-12 的余额，推不出 {m}")
        url, text = find_report(m)
        if not url:
            late.append(str(m))
            break
        f = loan_flows(text, m)
        v = float(base.iloc[0]) + f["household"] + f["corporate"]
        prev = float(d["balance"].iloc[-1])
        if not .97 < v / prev < 1.05:
            raise ValueError(f"{m} 推出来 {v:.3f} 万亿元，和上个月 {prev:.3f} 差太多")
        row = {"month": str(m), "balance": round(v, 6), "kind": "月报推算", "household": f["household"], "corporate": f["corporate"], "url": url,
               "fetched": pd.Timestamp.now(tz="Asia/Shanghai").strftime("%Y-%m-%d")}
        d = pd.concat([d, pd.DataFrame([row])], ignore_index=True)
        save(d, p)
        got.append(str(m))
        m += 1
    r = {"added": got, "last": str(d["month"].iloc[-1])}
    # 15 日起就该用上个月的数了；过了 20 日还没有才算出问题
    if late and (end.day >= 20 or pd.Period(late[0], freq="M") < newest):
        raise ValueError(f"还没找到 {late[0]} 的金融统计数据报告，先用 {r['last']} 的")
    return {**r, **({"waiting": late} if late else {})}


# ---------------------------------------------------------------- 股本
class _Tables(HTMLParser):
    """取 id 以 StockStructureNewTable 开头的表：每行是格子文字的列表。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.depth, self.cell = [], 0, None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            if self.depth:
                self.depth += 1
            elif (dict(attrs).get("id") or "").startswith("StockStructureNewTable"):
                self.depth = 1
                self.tables.append([])
        elif self.depth and tag == "tr":
            self.tables[-1].append([])
        elif self.depth and tag in ("td", "th"):
            if not self.tables[-1]:
                self.tables[-1].append([])
            self.tables[-1][-1].append("")
            self.cell = True

    def handle_endtag(self, tag):
        if tag == "table" and self.depth:
            self.depth -= 1
        elif tag in ("td", "th"):
            self.cell = None

    def handle_data(self, data):
        if self.depth and self.cell and self.tables[-1][-1]:
            self.tables[-1][-1][-1] += data


def _wan(x: str) -> float:
    x = x.replace(",", "").replace(" ", "")
    if x in ("--", ""):
        return 0.0
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)万股", x)
    if not m:
        raise ValueError("股本的单位认不出：" + x[:20])
    return float(m.group(1))


def parse_shares(page: bytes, code: str) -> pd.DataFrame:
    """新浪「股本结构」页 → 每次变动一行（万股）。"""
    t = _Tables()
    t.feed(page.decode("gb18030", "replace"))
    if not t.tables:
        raise ValueError(f"{code} 的页面里没有股本表")
    rows = []
    for tab in t.tables:
        f = {}
        for r in tab:
            c = [x.replace("\xa0", "").strip() for x in r]
            if len(c) > 1:
                f[re.sub(r"\s+|[·]|\(历史记录\)", "", c[0])] = c[1:]
        rows += zip(*(f[k] for k in ("变动日期", "公告日期", "总股本", "流通H股", "流通B股", "限售B股")), strict=True)
    d = pd.DataFrame([(code, *r) for r in rows], columns=SHARE_COLS)
    for k in ("change", "announcement"):
        d[k] = pd.to_datetime(d[k], format="%Y%m%d", errors="coerce")
    d = d.dropna(subset=["change", "announcement"])
    for k in SHARE_COLS[3:]:
        d[k] = d[k].map(_wan)
    if d.empty or not (d["total"] > 0).any():
        raise ValueError(f"{code} 的股本表是空的")
    return d.sort_values(["change", "announcement"], kind="stable").reset_index(drop=True)


def want_shares(have: pd.DataFrame, state: dict, ah: set[str], now_total: pd.Series, end: pd.Timestamp) -> list[str]:
    """这次要取哪些公司，急的在前：没有档案的 A+H → 总股本变了的 → 最久没取的。"""
    age = {c: (end - pd.Timestamp(state.get(c, "2000-01-01"))).days for c in have["ts_code"].unique()}
    new = sorted(ah - set(age))
    last = have.sort_values(["change", "announcement"]).groupby("ts_code")["total"].last()
    live = [c for c in age if c in now_total.index]
    moved = sorted((c for c in live if age[c] >= 3 and abs(now_total[c] / last[c] - 1) > MOVED), key=lambda c: -age[c])
    old = sorted((c for c in live if age[c] > KEEP_DAYS and c not in moved), key=lambda c: -age[c])
    return (new + moved + old)[:PER_RUN]


def shares(root: Path, src: Path, end: pd.Timestamp) -> dict:
    p, sp = root / "shares.parquet", root / "shares_state.json"
    have = pd.read_parquet(p)
    state = json.loads(sp.read_text("utf-8")) if sp.is_file() else {}
    a = pd.read_parquet(src / "stk_ah_comparison" / "stk_ah_comparison.parquet", columns=["ts_code", "trade_date"])
    q = pd.read_parquet(src / "daily_basic" / f"daily_basic_{end.year}.parquet", columns=["ts_code", "trade_date", "total_share"])
    q = q[q["trade_date"].astype(str) == q["trade_date"].astype(str).max()].set_index("ts_code")["total_share"]
    todo, bad = want_shares(have, state, set(a["ts_code"]), q, end), []
    for i, c in enumerate(todo):
        if i:
            time.sleep(1.5)
        try:
            new = parse_shares(get(SINA.format(c[:6])), c)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{c} {type(e).__name__}: {e}"[:120])
            if len(bad) >= 3 and len(bad) == i + 1:      # 一开头连着 3 家都不行：来源这会儿不通，不再试
                break
            continue
        old = have[have["ts_code"] == c]
        if len(new) < len(old) - 1:                      # 记录突然少了：多半是页面没给全，不覆盖
            bad.append(f"{c} 记录从 {len(old)} 条变成 {len(new)} 条，没有覆盖")
            continue
        have = pd.concat([have[have["ts_code"] != c], new], ignore_index=True)
        state[c] = str(end.date())
    if len(bad) < len(todo) or not todo:
        save(have.sort_values(["ts_code", "change", "announcement"], kind="stable").reset_index(drop=True), p)
        sp.write_text(json.dumps(state, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    if bad and len(bad) * 2 >= len(todo):
        raise ValueError("；".join(bad[:3]))
    return {"fetched": len(todo) - len(bad), "bad": bad, "codes": int(have["ts_code"].nunique())}


TASKS = {"fx": fx, "fx_daily": fx_daily, "credit": credit, "shares": shares}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--extra", required=True, help="数据根目录（下面有 erp3/）")
    ap.add_argument("--src", required=True, help="原始层的 tushare 目录")
    ap.add_argument("--end", required=True, help="截止日 YYYY-MM-DD")
    ap.add_argument("--tasks", nargs="+", choices=sorted(TASKS), default=list(TASKS))
    a = ap.parse_args(argv)
    root = Path(a.extra) / "erp3"
    for name in a.tasks:
        t0 = time.time()
        try:
            r = {"ok": True, **TASKS[name](root, Path(a.src), pd.Timestamp(a.end))}
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            r = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
        print("JOB", name, json.dumps({**r, "sec": round(time.time() - t0, 1)}, ensure_ascii=False, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
