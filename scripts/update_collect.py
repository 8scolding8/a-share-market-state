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
只连数据源（中证指数、腾讯、新浪、交易所、东方财富、乐咕乐股、申万、外汇交易中心）。

用法：python -I -X utf8 scripts/update_collect.py <工作数据目录> <旧系统 v0.3 目录> <截止日 YYYY-MM-DD> [任务名 ...]
"""
import json
import logging
import sys
import time
import traceback

import pandas as pd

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


LOCAL = {"csi_pe": csi_pe, "hsgt_south": hsgt_south}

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
