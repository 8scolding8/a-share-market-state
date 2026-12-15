"""把工作数据目录里旧系统采集的部分（指数日线、序列、股票列表、个股日线）增量更新到指定截止日。

调用旧系统 v0.3 现成的采集任务（`timing/collect`，只导入、不修改），写入前丢掉截止日之后的行。
- 股票列表去掉北交所：看板口径不含北交所，数据目录里一直没有北交所；旧系统在北交所列表取得到时会带上它们
  （2026-12-09 就带上了 358 只，个股增量随之给每只建了只有最近 30 条的日线文件）。
- 个股日线用腾讯，每只取最近 640 条、写最后 30 行，与本地按日期合并（同日以新取的为准）。
- 乐咕乐股（legulegu）任务 2026-12-08 起报 KeyError（对方表格少了「股债利差均线」列）；它只是破净率和估值的退路，失败不影响读数。
- 两个只取看板要用部分的任务（12-15 提速，旧任务本身不改）：
    csi_pe      只取中证全指 000985：日线 + 滚动市盈率 pe_ttm_csi_all（旧任务 csindex_indices 一次取 18 个中证指数，
                看板只用这一个；旧任务的交易日历也从 bars/000985 来，所以它要排在别的任务前面）
    hsgt_south  只取南向（southbound_net、southbound_turnover）；北向 2024-08-16 起停更，旧任务 hsgt 每天重取整段没有新值
- insider（12-15 起替换旧任务，P0-1 12-15 版 MS-23-01「成交均价缺失时用变动公告日收盘价」）：东方财富股东增减持明细逐条存到
  <工作数据目录>/raw/insider_em.parquet（旧任务只存按公告日汇总的净额，补不了缺的均价）；金额在 `mstate build` 里算。
  没有这个文件时从 2015-01-01 取全段，之后每次从已存最后公告日往前 40 天起重取、整段替换。按公告日分段请求，
  每段不超过接口单页上限 500 行（超过就对半再分），不跨页取，避免翻页时同日多行排序不定造成的重复和漏行。
只连数据源（中证指数、腾讯、新浪、交易所、东方财富、乐咕乐股、申万、外汇交易中心）。

用法：python -I -X utf8 scripts/update_collect.py <工作数据目录> <旧系统 v0.3 目录> <截止日 YYYY-MM-DD> [任务名 ...]
"""
import json
import logging
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests

DATA, OLD, CUT_S = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, OLD)
import timing.collect.jobs as J  # noqa: E402
from timing.collect.jobs import JOBS, Ctx  # noqa: E402
from timing.collect.stocks import update_panel  # noqa: E402
from timing.store import Store  # noqa: E402

CUT = pd.Timestamp(CUT_S)
DEFAULT = ["stock_list", "csindex_indices", "tx_indices", "sw_indices", "futures", "margin", "hsgt", "new_funds",
           "insider", "sse_options", "legulegu", "csindex_value", "bond_yields", "stocks"]


class CappedStore(Store):
    def write_series(self, field, df, source, mode="backfill"):
        df = df[pd.to_datetime(df["period_end"]) <= CUT]
        return super().write_series(field, df, source, mode)

    def write_bars(self, code, df, source):
        df = df[pd.to_datetime(df["date"]) <= CUT]
        return super().write_bars(code, df, source)

    def write_stock(self, code, df):
        df = df[pd.to_datetime(df["date"]) <= CUT]
        if not len(df):
            return 0
        return super().write_stock(code, df)

    def write_meta(self, name, df):
        if name == "stocks" and "board" in df:
            df = df[df["board"].astype(str) != "bse"].reset_index(drop=True)
        return super().write_meta(name, df)


def csi_pe(ctx):
    """旧任务 csindex_indices 只跑中证全指 000985（写法、来源、字段都与旧任务相同）。"""
    keep = J.CSI_INDICES
    J.CSI_INDICES = {"000985": keep["000985"]}
    try:
        return JOBS["csindex_indices"]["fn"](ctx)
    finally:
        J.CSI_INDICES = keep


def hsgt_south(ctx):
    """旧任务 hsgt 只取南向（与 jobs.j_hsgt 里南向那一半逐行相同）。"""
    df = J.retry_call(J.ak.stock_hsgt_hist_em, symbol="南向资金")
    d = pd.to_datetime(df["日期"])
    ctx.write("southbound_net", d, df["当日成交净买额"], d, "eastmoney")
    ctx.write("southbound_turnover", d, J._num(df["买入成交额"]) + J._num(df["卖出成交额"]), d, "eastmoney")
    return {"southbound": len(df)}


EM_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
EM_COLS = ["NOTICE_DATE", "SECURITY_CODE", "SECURITY_NAME_ABBR", "HOLDER_NAME", "DIRECTION", "CHANGE_NUM", "TRADE_AVERAGE_PRICE",
           "CLOSE_PRICE", "START_DATE", "END_DATE", "MARKET", "EITIME"]
EM_PAGE = 500          # 接口单页上限（给 5000 也只回 500，12-15 实测）
EM_START = pd.Timestamp("2015-01-01")   # 与旧任务相同的起点
EM_THREADS = 3       # 同旧任务（slow_threads = 3）：接口每次查询要几秒到十几秒，单线程取 2015 年以来全段要一个多小时
_EM = threading.local()    # 每个线程复用自己的连接（新建连接还要多花约 10 秒）


def _em(flt: str, page: int = 1, sort: str = "NOTICE_DATE", st: str = "-1") -> dict:
    p = {"sortColumns": sort, "sortTypes": st, "pageSize": str(EM_PAGE), "pageNumber": str(page),
         "reportName": "RPT_SHARE_HOLDER_INCREASE", "columns": ",".join(EM_COLS), "source": "WEB", "client": "WEB", "filter": flt}
    for k in range(6):
        try:
            if getattr(_EM, "s", None) is None:
                _EM.s = requests.Session()
            j = _EM.s.get(EM_URL, params=p, timeout=60, headers={"User-Agent": "Mozilla/5.0"}).json()
            if j.get("result") is None:
                if j.get("code") == 9201:          # 返回数据为空
                    return {"count": 0, "pages": 0, "data": []}
                raise RuntimeError(f"东方财富返回 {j.get('code')} {j.get('message')}")
            return j["result"]
        except Exception:  # noqa: BLE001
            _EM.s = None                          # 出错就换新连接再试
            if k == 5:
                raise
            time.sleep(3 * (k + 1))
        finally:
            time.sleep(0.2)


def _em_window(lo: pd.Timestamp, hi: pd.Timestamp, out: list, stat: dict) -> None:
    flt = f"(NOTICE_DATE>='{lo:%Y-%m-%d}')(NOTICE_DATE<='{hi:%Y-%m-%d}')"
    res = _em(flt)
    stat["requests"] += 1
    n = int(res["count"])
    if n <= EM_PAGE:
        if len(res["data"]) != n:
            raise RuntimeError(f"{lo.date()}~{hi.date()} 条数 {n}，本页 {len(res['data'])}")
        out.extend(res["data"])
        return
    if lo < hi:
        mid = lo + pd.Timedelta(days=(hi - lo).days // 2)
        _em_window(lo, mid, out, stat)
        _em_window(mid + pd.Timedelta(days=1), hi, out, stat)
        return
    # 单日超过 500 行（2015 年以来没见过）：按多列排序翻页，核对条数
    rows = []
    for pg in range(1, int(res["pages"]) + 1):
        rows += _em(flt, pg, sort="SECURITY_CODE,HOLDER_NAME,END_DATE,CHANGE_NUM", st="1,1,1,1")["data"]
        stat["requests"] += 1
    if len(rows) != n:
        raise RuntimeError(f"{lo.date()} 翻页取到 {len(rows)} 行，接口条数 {n}")
    stat["big_days"].append(str(lo.date()))
    out.extend(rows)


def insider(ctx):
    """东方财富股东增减持明细逐条 → <DATA>/raw/insider_em.parquet（只到截止日的公告），旁边 insider_em.json 记截止日。"""
    p = Path(DATA) / "raw" / "insider_em.parquet"
    old = pd.read_parquet(p) if p.exists() else None
    if old is not None and len(old):
        since = max(EM_START, pd.to_datetime(old["NOTICE_DATE"]).max().normalize() - pd.Timedelta(days=40))
    else:
        since = EM_START
    since = min(since, CUT)
    wins, a = [], since
    while a <= CUT:                                  # 按月分段，各段再按条数对半细分
        b = min(a + pd.offsets.MonthEnd(0), CUT)
        wins.append((a, b))
        a = b + pd.Timedelta(days=1)

    def one(w):
        out, st = [], {"requests": 0, "big_days": []}
        _em_window(w[0], w[1], out, st)
        return out, st

    parts, stat, done = [None] * len(wins), {"requests": 0, "big_days": []}, 0
    with ThreadPoolExecutor(EM_THREADS) as ex:
        futs = {ex.submit(one, w): i for i, w in enumerate(wins)}
        for f in as_completed(futs):
            out, st = f.result()                     # 任一段失败就整体失败，不写半截
            parts[futs[f]] = out
            stat["requests"] += st["requests"]
            stat["big_days"] += st["big_days"]
            done += 1
            if done % 12 == 0 or done == len(wins):
                print(f"insider {done}/{len(wins)} 个月，{sum(len(q) for q in parts if q)} 行，{stat['requests']} 次请求", flush=True)
    rows = [r for q in parts for r in q]
    new = pd.DataFrame(rows).reindex(columns=EM_COLS)
    new["fetched_utc"] = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M:%S")
    nd = pd.to_datetime(new["NOTICE_DATE"])
    new = new[(nd >= since) & (nd <= CUT + pd.Timedelta(days=1) - pd.Timedelta(seconds=1))]
    keep = old[pd.to_datetime(old["NOTICE_DATE"]) < since] if old is not None else None
    allr = pd.concat([keep, new], ignore_index=True) if keep is not None else new.reset_index(drop=True)
    allr = allr.sort_values(["NOTICE_DATE", "SECURITY_CODE"], kind="stable").reset_index(drop=True)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    allr.to_parquet(tmp, index=False)
    os.replace(tmp, p)
    meta = {"source": "东方财富 RPT_SHARE_HOLDER_INCREASE（数据中心 股东增减持）", "start": str(EM_START.date()), "cut": str(CUT.date()),
            "refetched_from": str(since.date()), "rows": len(allr), "rows_refetched": len(new), "requests": stat["requests"],
            "big_days": stat["big_days"], "fetched_utc": new["fetched_utc"].iloc[0] if len(new) else None}
    p.with_suffix(".json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    return meta


LOCAL = {"csi_pe": csi_pe, "hsgt_south": hsgt_south, "insider": insider}

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
names = sys.argv[4:] or DEFAULT
store = CappedStore(DATA)
ctx = Ctx(store=store, start="2015-01-01", mode="incremental", today=CUT.date())
report = {}
for n in names:
    t0 = time.time()
    try:
        if n == "stocks":
            r = update_panel(store, threads=8, today=CUT.date())
            failed = list(r["failed"]) if hasattr(r["failed"], "__iter__") else []
            r = {"ok": r["ok"], "failed": len(failed), "failed_codes": failed[:30]}
        else:
            r = (LOCAL[n] if n in LOCAL else JOBS[n]["fn"])(ctx)
        report[n] = {"ok": True, "result": r, "sec": round(time.time() - t0, 1)}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        report[n] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400], "sec": round(time.time() - t0, 1)}
    print("JOB", n, json.dumps(report[n], ensure_ascii=False, default=str), flush=True)
print("REPORT", json.dumps(report, ensure_ascii=False, default=str, indent=1))
