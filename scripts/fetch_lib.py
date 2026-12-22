"""三级指标库要用、现有数据里没有的公开数据（只连数据源）。

  csi_style   中证全指质量 932430、中证全指低波动 932833、中证红利 000922、中证全指自由现金流 932365、沪深300动量 H30260
              （中证指数公司 index_hist_csindex，2013-12-01 起）                          → MS-35-09/10
  sw_style    申万大类风格 801271–801276（申万宏源研究 index_hist_sw；公开接口只回溯约 4 年）   → 12-15 起看板不用
              （MS-35-02/11 改由申万一级行业拼板块，用户 12-15 定）；留着只为和官网对账，update.py 不再跑
  sw_l1       申万一级行业日报（index_analysis_daily_sw「一级行业」：收盘、流通市值等）       → MS-35-06/07/08 核对
  sw_clf      个股申万行业归属历史（stock_industry_clf_hist_sw）                          → MS-35-06/07/08
  opt_sse     上交所期权分品种每日统计（option_daily_stats_sse，2015-02-09 起）              → MS-14
  opt_szse    深交所期权分品种每日统计（option_daily_stats_szse，2019-12-23 起）             → MS-14（159919）
  hs300       沪深300 成分股（baostock query_hs300_stocks，每月第一个交易日）                → MS-36-14
  cffex       中金所每日全部股指期货合约行情（get_futures_daily，2015-01-05 起）            → MS-16
输出：<out>/raw/...（原样），截止 --end。csi_style、sw_style 每次整段重取，但只追加不覆盖（旧文件里这次没取到的日子留着）。
12-14 起 hs300、cffex 改由 tushare 原始层（p2-raw 的 index_weight、fut_daily）提供，scripts/update.py 只跑
opt_sse、opt_szse（持仓量 PCR）、csi_style、sw_l1、sw_clf 这几个 tushare 没有的（sw_style 12-15 起不跑）。
用法：python -I -X utf8 fetch_lib.py --data <市场状态数据目录> --out <输出目录> --stage <名字>
"""
from __future__ import annotations

import argparse
import faulthandler
import json
import os
import sys
import threading
import time
from pathlib import Path

import pandas as pd

END = "2026-12-01"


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


def tdays(data: Path, start, end=None):
    end = end or END   # 运行时取 END（--end 会改它；不能写成默认参数，那样定义时就定死了）
    b = pd.read_parquet(data / "bars" / "000985.parquet", columns=["date"])
    d = pd.to_datetime(b["date"]).drop_duplicates().sort_values()
    return [t for t in d if pd.Timestamp(start) <= t <= pd.Timestamp(end)]


def day_loop(out: Path, prefix: str, days, fetch, sleep=0.25, workers=1):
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
    last = [time.time()]
    stop = threading.Event()

    def watchdog():
        """超过 180 秒没有一天完成就打印一次全部线程的栈，看卡在哪（12-08 cffex 卡过两次，都没报错）。"""
        dumped = 0.0
        while not stop.wait(30):
            if time.time() - last[0] > 180 and last[0] != dumped:
                log("STALL", prefix, round(time.time() - last[0]), "sec without progress; thread stacks:")
                faulthandler.dump_traceback(file=sys.stdout, all_threads=True)
                dumped = last[0]

    threading.Thread(target=watchdog, daemon=True).start()

    def task(t):
        time.sleep(sleep)
        return retry(fetch, t)

    ex = ThreadPoolExecutor(max_workers=workers)
    futs = {ex.submit(task, t): t for t in todo}
    try:
        for i, fu in enumerate(as_completed(futs)):
            last[0] = time.time()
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
                if "date" in df.columns:   # 源表自带 date 列（中金所），留作 src_date，本列统一为交易日
                    df = df.rename(columns={"date": "src_date"})
                df.insert(0, "date", t)
                buf.setdefault(t.year, []).append(df)
                done["ok"].append(k)
            if (i + 1) % 60 == 0:
                flush()
                log(prefix, i + 1, "/", len(todo), k)
    except BaseException:
        # 循环里出错就别再等剩下的请求做完（12-08 cffex 因此空跑了两次）：取消未开始的，先存已到手的
        for f in futs:
            f.cancel()
        flush()
        stop.set()
        raise
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    stop.set()
    flush()
    log(prefix, "finished ok", len(done["ok"]), "empty", len(done["empty"]), "failed", len(done["failed"]))


def _cap(df: pd.DataFrame, col: str) -> pd.DataFrame:
    return df[pd.to_datetime(df[col]) <= pd.Timestamp(END)]


def stage_csi_style(data, out):
    import akshare as ak
    parts = []
    for c in ("932430", "932833", "000922", "932365", "H30260"):
        x = retry(ak.index_hist_csindex, symbol=c, start_date="20131201", end_date=END.replace("-", ""))
        x["code"] = c
        parts.append(x)
        log(c, len(x), x["日期"].min(), x["日期"].max())
        time.sleep(0.5)
    df = _cap(pd.concat(parts, ignore_index=True), "日期")
    _append_only(out / "raw" / "csi_style.parquet", df.astype({c: str for c in df.columns if df[c].dtype == object}), "code")


def stage_sw_style(data, out):
    import akshare as ak
    parts = []
    for c in ("801271", "801272", "801273", "801274", "801275", "801276"):
        x = retry(ak.index_hist_sw, symbol=c, period="day")
        parts.append(x)
        log(c, len(x), x["日期"].min(), x["日期"].max())
        time.sleep(0.5)
    _append_only(out / "raw" / "sw_style.parquet", _cap(pd.concat(parts, ignore_index=True), "日期"), "代码")


def _append_only(p: Path, new: pd.DataFrame, code_col: str) -> None:
    """整段重取的表只追加不覆盖：旧文件里有、这次没取到的（代码, 日期）行留着，两边都有的以这次为准。
    12-14 sw_style 整份覆盖丢过 12-02、12-04（公开接口只回溯约 4 年，而且偶尔漏日子）。"""
    def norm(x):
        return x.assign(**{code_col: x[code_col].astype(str), "日期": pd.to_datetime(x["日期"]).dt.strftime("%Y-%m-%d")})
    new = norm(new)
    if p.exists():
        old = norm(pd.read_parquet(p))
        keep = old.merge(new[[code_col, "日期"]], on=[code_col, "日期"], how="left", indicator=True)["_merge"].eq("left_only").to_numpy()
        log(p.stem, "旧文件保留", int(keep.sum()), "行（这次没取到）")
        new = pd.concat([old[keep], new], ignore_index=True)
    tmp = p.with_name(p.name + ".tmp")
    new.sort_values([code_col, "日期"]).to_parquet(tmp, index=False)
    tmp.replace(p)


def stage_sw_l1(data, out):
    import akshare as ak
    p = out / "raw" / "sw_l1.parquet"
    old = pd.read_parquet(p) if p.exists() else pd.DataFrame()
    y_end = pd.Timestamp(END).year
    if len(old):   # 截止日所在的年份整年重取（更新到新截止日时补上这一年后来的日子）
        old = old[pd.to_datetime(old["发布日期"]).dt.year < y_end]
    parts = [old] if len(old) else []
    have = set(pd.to_datetime(old["发布日期"]).dt.year) if len(old) else set()
    for y in range(2015, y_end + 1):
        if y in have:
            continue
        a, b = f"{y}0101", (f"{y}1231" if y < y_end else END.replace("-", ""))
        x = retry(ak.index_analysis_daily_sw, symbol="一级行业", start_date=a, end_date=b)
        parts.append(x)
        pd.concat(parts, ignore_index=True).to_parquet(p, index=False)
        log("sw_l1", y, len(x))


def stage_sw_clf(data, out):
    import akshare as ak
    x = retry(ak.stock_industry_clf_hist_sw)
    x = x.astype(str)
    x.to_parquet(out / "raw" / "sw_clf.parquet", index=False)
    log("sw_clf", x.shape)


def stage_opt_sse(data, out):
    import akshare as ak
    day_loop(out, "opt_stats_sse", tdays(data, "2015-02-09"),
             lambda t: ak.option_daily_stats_sse(date=t.strftime("%Y%m%d")).astype(str), sleep=0.5, workers=3)


def stage_opt_szse(data, out):
    import akshare as ak
    day_loop(out, "opt_stats_szse", tdays(data, "2019-12-23"),
             lambda t: ak.option_daily_stats_szse(date=t.strftime("%Y%m%d")).astype(str), sleep=0.3, workers=2)


def stage_hs300(data, out):
    import baostock as bs
    days = pd.DatetimeIndex(tdays(data, "2015-01-01"))
    firsts = days.to_series().groupby([days.year, days.month]).min().tolist()
    lg = bs.login()
    log("baostock login", lg.error_code)
    rows = []
    try:
        for t in firsts:
            rs = bs.query_hs300_stocks(date=t.strftime("%Y-%m-%d"))
            n = 0
            while rs.error_code == "0" and rs.next():
                r = rs.get_row_data()
                rows.append({"date": t, "updateDate": r[0], "code": r[1], "name": r[2]})
                n += 1
            if n != 300:
                log("hs300", t.date(), rs.error_code, n)
            time.sleep(0.2)
    finally:
        bs.logout()
    pd.DataFrame(rows).to_parquet(out / "raw" / "hs300_members.parquet", index=False)
    log("hs300 snapshots", len(firsts), "rows", len(rows))


def stage_cffex(data, out):
    """中金所每日全部合约行情（akshare futures_daily market=CFFEX），只留 IF/IH/IC/IM；MS-16 近月合约与剩余天数要用。"""
    import akshare as ak

    def fetch(t):
        s = t.strftime("%Y%m%d")
        x = ak.futures_daily(start_date=s, end_date=s, market="CFFEX")
        # 交易日不该没有股指期货行情：接口偶尔返回空表（12-08 探测 2020-01-06 先空后有 21 行），当失败重试
        if x is None or len(x) == 0:
            raise RuntimeError("empty CFFEX table")
        x = x[x["variety"].astype(str).isin(["IF", "IH", "IC", "IM"])]
        if len(x) == 0:
            raise RuntimeError("no IF/IH/IC/IM rows")
        return x.astype(str)

    # 多线程会卡住（akshare 这一接口不能并发），只用 1 个线程
    day_loop(out, "cffex", tdays(data, "2015-01-05"), fetch, sleep=0.2, workers=1)


STAGES = {"csi_style": stage_csi_style, "sw_style": stage_sw_style, "sw_l1": stage_sw_l1, "sw_clf": stage_sw_clf,
          "opt_sse": stage_opt_sse, "opt_szse": stage_opt_szse, "hs300": stage_hs300, "cffex": stage_cffex}


def default_timeout(sec: float = 30.0):
    """akshare 多数接口不给 requests 设超时，连接卡住就一直等（cffex 12-08 卡过 40 分钟）；统一补 30 秒超时，超时按失败重试。"""
    try:
        import requests
    except ImportError:
        return
    orig = requests.Session.request

    def req(self, *a, **k):
        if k.get("timeout") is None:
            k["timeout"] = sec
        return orig(self, *a, **k)
    requests.Session.request = req


def main():
    default_timeout()
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stage", required=True, nargs="+", choices=list(STAGES))
    ap.add_argument("--end", default="", help="截止日 YYYY-MM-DD（默认 2026-12-01，即第一版的截止日；按日的阶段只补新日子）")
    a = ap.parse_args()
    if a.end:
        global END
        END = str(pd.Timestamp(a.end).date())
        log("END", END)
    out = Path(a.out)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    for s in a.stage:
        t0 = time.time()
        try:
            STAGES[s](Path(a.data), out)
            log("STAGE", s, "ok sec", round(time.time() - t0, 1))
        except Exception as e:  # noqa: BLE001
            log("STAGE", s, "FAIL", type(e).__name__, str(e)[:300])


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)          # 直接结束：akshare 带的脚本引擎在 Linux 上收尾时偶尔会崩（同 fetch_supp.py 的 quit_now）
