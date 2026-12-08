"""MS-15 期权隐含波动率的原始数据（30 日平值 IV 的计算在 mstate/lib/iv.py）。

来源：上交所「期权风险指标」（与 akshare option_risk_indicator_sse 同一查询，直接请求以放宽超时），每个交易日全部上交所
期权合约的隐含波动率（交易所公布值，2015-02-09 起）。合约 IV 用交易所公布值，不自己由期权价格反算
（与 P0-1 写的 Black-Scholes 反解不同，写进口径说明，请经理定）。
另一阶段 user：读用户提供的《A股期权日频IV数据.xlsx》（<qe>/data/iv-user/），原样转存并列出各表的列，供抓不到或核对时用。

输出（--out，默认 <qe>/data/iv-sse）：raw/sse_risk_<年>.parquet、raw/sse_risk_done.json；user 阶段写 user_iv_raw.parquet、user_iv_info.json
用法：python -I -X utf8 fetch_iv.py --data <市场状态数据目录> --out <输出目录> --stage sse|user [--user-dir <iv-user 目录>]
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests

START, END = "2015-02-09", "2026-12-01"
UA = {"User-Agent": "Mozilla/5.0"}
_tl = threading.local()


def _session() -> requests.Session:
    """每个线程复用一个会话：每次 requests.get 都重新加载 CA 证书，在这台机器上一次要 4 秒 CPU，几个线程还抢同一把 GIL（12-08 实测）。"""
    s = getattr(_tl, "s", None)
    if s is None:
        s = _tl.s = requests.Session()
    return s
RISK_COLS = {"TRADE_DATE": "交易日期", "SECURITY_ID": "合约编码", "CONTRACT_ID": "合约交易代码", "CONTRACT_SYMBOL": "合约简称",
             "DELTA_VALUE": "Delta", "THETA_VALUE": "Theta", "GAMMA_VALUE": "Gamma", "VEGA_VALUE": "Vega", "RHO_VALUE": "Rho",
             "IMPLC_VOLATLTY": "隐含波动率"}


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


def tdays(data: Path, start=START, end=END):
    b = pd.read_parquet(data / "bars" / "000985.parquet", columns=["date"])
    d = pd.to_datetime(b["date"]).drop_duplicates().sort_values()
    return [t for t in d if pd.Timestamp(start) <= t <= pd.Timestamp(end)]


def day_loop(out: Path, prefix: str, days, fetch, sleep=0.25, workers=1):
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


def sse_risk(t: pd.Timestamp) -> pd.DataFrame:
    p = {"isPagination": "false", "trade_date": t.strftime("%Y%m%d"), "sqlId": "SSE_ZQPZ_YSP_GGQQZSXT_YSHQ_QQFXZB_DATE_L",
         "contractSymbol": ""}
    r = _session().get("https://query.sse.com.cn/commonQuery.do", params=p, timeout=60,
                     headers={**UA, "Referer": "https://www.sse.com.cn/"})
    df = pd.DataFrame(r.json()["result"])
    if df.empty:
        return df
    df = df.rename(columns=RISK_COLS)[list(RISK_COLS.values())]
    for c in ("Delta", "Theta", "Gamma", "Vega", "Rho", "隐含波动率"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.astype({"交易日期": str, "合约编码": str, "合约交易代码": str, "合约简称": str})


WORKERS = 3  # --workers 可改；上交所 ETF 份额抓完后提到 6，同一接口的总并发不超过两者同时跑时的 9


def stage_sse(data: Path, out: Path, _user):
    day_loop(out, "sse_risk", tdays(data), sse_risk, sleep=0.5, workers=WORKERS)


def stage_user(data: Path, out: Path, user: Path):
    files = sorted(user.glob("*.xlsx"))
    info = {"files": [f.name for f in files], "sheets": {}}
    parts = []
    for f in files:
        xl = pd.ExcelFile(f)
        for sh in xl.sheet_names:
            df = xl.parse(sh)
            info["sheets"][f"{f.name}:{sh}"] = {"rows": int(len(df)), "cols": [str(c) for c in df.columns],
                                                "head": df.head(5).astype(str).values.tolist(),
                                                "tail": df.tail(3).astype(str).values.tolist()}
            df = df.copy()
            df.columns = [str(c) for c in df.columns]
            df.insert(0, "_sheet", sh)
            df.insert(0, "_file", f.name)
            parts.append(df.astype(str))
    if parts:
        pd.concat(parts, ignore_index=True).to_parquet(out / "user_iv_raw.parquet", index=False)
    (out / "user_iv_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), "utf-8")
    log(json.dumps(info, ensure_ascii=False)[:4000])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", required=True, choices=["sse", "user"])
    ap.add_argument("--user-dir", default="")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    global WORKERS
    WORKERS = max(1, min(a.workers, 6))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    {"sse": stage_sse, "user": stage_user}[a.stage](Path(a.data), out, Path(a.user_dir) if a.user_dir else None)
    log("STAGE", a.stage, "done sec", round(time.time() - t0, 1))


if __name__ == "__main__":
    sys.exit(main())
