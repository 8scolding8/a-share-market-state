"""把市场状态各页的个股面板和加权全A补到 2005 年（用户 12-09：「有 tushare 就不该留缺口」，「方法与数据」页已知缺口里的历史长度两条）。

现在的个股面板（腾讯不复权日线 + 自算除权）2014-04-16 起才齐，加权全A（中证全指 000985）2015 年起。
这里只用 tushare 补 2002-01-04 到 2014-12-31（2014-04-16 以后的部分只用来和现有数据对账，不替换）。
个股从 2002 年起：中证全指基日是 2004-12-31，加权全A 最早只能从 2005 年起；全A PE 的分位窗口 2520 日、要满 1008 个
有效日，个股多补 3 年，PE 分位才能在第一个判定日（约 2007 年）之前出数。

- token 的读法与 fetch_tushare.py 相同（--token-file，只留在进程内存里，不写文件、不打印）。只连 tushare。
- 输出（--out，默认 <qe>/data/hist-ts）：
    raw/trade_cal.parquet          上交所交易日
    raw/daily/<年>.parquet         个股日线（不复权 OHLC、交易所前收盘 pre_close、成交量手、成交额千元），按交易日取全市场
    raw/basic/<年>.parquet         个股换手率（%，按流通股本），按交易日取全市场
    raw/stock_basic.parquet        股票名单（上市 L、退市 D、暂停 P），补上 2013 年以前退市的上市、退市日期
    raw/namechange.parquet         历次更名（含 ST、*ST 的起止日），用来还原 2014 年以前的 ST 状态
    raw/index_000985.parquet       中证全指日线（与中证指数公司官网的那份对账用）
    raw/daily_basic/<年>.parquet   2002–2004 年个股总市值、流通市值、市盈率、市净率、股息率（同 fetch_tushare.py 的字段；
                                   2005 年起那份已在 <qe>/data/tushare/raw/daily_basic）
    raw/fin/*.parquet              2000 年报到 2003 三季报的归母净利润、归母净资产（同 fetch_tushare.py 的字段；
                                   2003 年报起那份已在 <qe>/data/tushare/raw/fin），2000–2003 年季度 GDP
- 阶段：cal | daily | basic | stock_basic | namechange | index | db | fin，都可中断续跑（每个交易日一次调用，*_done.json 记已抓）。
用法：python -I -X utf8 fetch_hist.py --token-file <文件> --qe <qe 目录> --stage <阶段> [<阶段> ...]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_tushare import CAPS, DB_FIELDS, FIN_FIELDS, TS, TSError, load_done, log, read_token, save  # noqa: E402

START, END = "20020101", "20141231"
DB_END = "20041231"                        # 2005 年起的 daily_basic 已有
FIN_PERIODS = [f"{y}{md}" for y in range(2000, 2004) for md in ("0331", "0630", "0930", "1231")]
FIN_PERIODS = [q for q in FIN_PERIODS if "20001231" <= q <= "20030930"]   # 20031231 起的已有
DAILY_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,vol,amount"
BASIC_FIELDS = "ts_code,trade_date,turnover_rate"
SB_FIELDS = "ts_code,symbol,name,exchange,market,list_status,list_date,delist_date"
NC_FIELDS = "ts_code,name,start_date,end_date,ann_date,change_reason"


def days(out: Path) -> list[str]:
    return sorted(pd.read_parquet(out / "raw" / "trade_cal.parquet")["cal_date"].astype(str))


def stage_cal(ts: TS, out: Path):
    cal = ts.call("trade_cal", {"exchange": "SSE", "start_date": START, "end_date": END, "is_open": "1"})
    cal.to_parquet(out / "raw" / "trade_cal.parquet", index=False)
    log("trade_cal", len(cal))


def _by_day(ts: TS, out: Path, api: str, sub: str, fields: str, last: str = END):
    d = out / "raw" / sub
    d.mkdir(parents=True, exist_ok=True)
    all_days = [x for x in days(out) if x <= last]
    for y in sorted({x[:4] for x in all_days}):
        p, dp = d / f"{y}.parquet", d / f"{y}_done.json"
        done = load_done(dp)
        parts = [pd.read_parquet(p)] if p.exists() else []
        todo = [x for x in all_days if x[:4] == y and x not in done]
        log(api, y, "todo", len(todo))
        for i, x in enumerate(todo):
            df = ts.call(api, {"trade_date": x}, fields)
            if len(df) in CAPS:
                log("WARN", api, "rows at a round number", x, len(df))
            if not len(df):
                log("WARN", api, "empty day", x)
            else:
                parts.append(df)
            done.add(x)
            if (i + 1) % 50 == 0:
                save(parts, p, done, dp)
                log(api, y, i + 1, "/", len(todo), x)
        save(parts, p, done, dp)
    log(api, "finished")


def stage_daily(ts: TS, out: Path):
    _by_day(ts, out, "daily", "daily", DAILY_FIELDS)


def stage_basic(ts: TS, out: Path):
    _by_day(ts, out, "daily_basic", "basic", BASIC_FIELDS)


def stage_stock_basic(ts: TS, out: Path):
    parts = []
    for st in ("L", "D", "P"):
        df = ts.call("stock_basic", {"list_status": st}, SB_FIELDS)
        log("stock_basic", st, len(df))
        parts.append(df)
    pd.concat(parts, ignore_index=True).drop_duplicates("ts_code").to_parquet(out / "raw" / "stock_basic.parquet", index=False)


def stage_namechange(ts: TS, out: Path):
    """不带代码一次取全市场，翻页到返回空为止。"""
    got, off, seen = [], 0, 0
    while True:
        df = ts.call("namechange", {"offset": off}, NC_FIELDS)
        if not len(df):
            break
        got.append(df)
        n = len(pd.concat(got, ignore_index=True).drop_duplicates())
        if n == seen:
            log("WARN namechange page added no new rows at offset", off)
            break
        seen = n
        off += len(df)
        log("namechange rows so far", n)
        if len(got) >= 40:
            log("WARN namechange stop after 40 pages")
            break
    df = pd.concat(got, ignore_index=True).drop_duplicates()
    df.to_parquet(out / "raw" / "namechange.parquet", index=False)
    log("namechange", len(df), "codes", df["ts_code"].nunique())


def stage_index(ts: TS, out: Path):
    parts = []
    for a, b in (("20041231", "20091231"), ("20100101", END)):
        df = ts.call("index_daily", {"ts_code": "000985.CSI", "start_date": a, "end_date": b})
        log("index_daily 000985.CSI", a, b, len(df))
        parts.append(df)
    pd.concat(parts, ignore_index=True).drop_duplicates("trade_date").to_parquet(out / "raw" / "index_000985.parquet", index=False)


def stage_db(ts: TS, out: Path):
    _by_day(ts, out, "daily_basic", "daily_basic", DB_FIELDS, DB_END)


def stage_fin(ts: TS, out: Path):
    """同 fetch_tushare.stage_fin，只取更早的报告期；翻页到返回空为止。"""
    d = out / "raw" / "fin"
    d.mkdir(parents=True, exist_ok=True)
    for api, f in FIN_FIELDS.items():
        p, dp = d / f"{api}.parquet", d / f"{api}_done.json"
        done = load_done(dp)
        parts = [pd.read_parquet(p)] if p.exists() else []
        for q in [q for q in FIN_PERIODS if q not in done]:
            got, off, seen = [], 0, 0
            while True:
                df = ts.call(api, {"period": q, "offset": off}, f)
                if not len(df):
                    break
                got.append(df)
                n = len(pd.concat(got, ignore_index=True).drop_duplicates())
                if n == seen:
                    log("WARN", api, q, "page added no new rows at offset", off)
                    break
                seen = n
                off += len(df)
                if len(got) >= 20:
                    log("WARN", api, q, "stop after 20 pages")
                    break
            df = pd.concat(got, ignore_index=True).drop_duplicates() if got else pd.DataFrame()
            log(api, q, len(df))
            if len(df):
                parts.append(df)
            done.add(q)
            save(parts, p, done, dp)
    g = ts.call("cn_gdp", {"start_q": "2000Q1", "end_q": "2003Q4"})
    g.to_parquet(d / "cn_gdp.parquet", index=False)
    log("cn_gdp", len(g), "fin finished")


STAGES = {"cal": stage_cal, "daily": stage_daily, "basic": stage_basic, "stock_basic": stage_stock_basic,
          "namechange": stage_namechange, "index": stage_index, "db": stage_db, "fin": stage_fin}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token-file", required=True)
    ap.add_argument("--qe", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--stage", required=True, nargs="+", choices=list(STAGES))
    ap.add_argument("--per-min", type=int, default=160)
    a = ap.parse_args()
    qe = Path(a.qe)
    out = Path(a.out) if a.out else qe / "data" / "hist-ts"
    (out / "raw").mkdir(parents=True, exist_ok=True)
    ts = TS(read_token(Path(a.token_file)), a.per_min)
    for st in a.stage:
        t0 = time.time()
        try:
            STAGES[st](ts, out)
        except TSError as e:
            log("STAGE", st, "FAILED", str(e)[:200])
            continue
        log("STAGE", st, "done sec", round(time.time() - t0, 1))


if __name__ == "__main__":
    sys.exit(main())
