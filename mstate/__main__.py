"""命令行：

  python -m mstate run  --data ~/data/a-share-market-state   计算指标 → 状态 → 评估 → 生成网站（docs/）
  python -m mstate run  --data ... --reuse                   沿用上次的指标，只重跑状态机、评估和网站
  python -m mstate site --data ~/data/a-share-market-state   只用上次的计算结果重新生成网站
  python -m mstate erp3 --extra <qe>/data --raw ... --supp ...  算股债性价比 3.0（MS-30-01 用，写 <extra>/erp3/）
  python -m mstate lib  --data ... --extra <qe>/data          按 P0-1 最终版算三级指标库（写 derived/lib_*）
  python -m mstate collect --raw <qe>/data/p2-raw/tushare --log <日志目录>   增量采集原始层（tushare）
  python -m mstate build --raw <qe>/data/p2-raw/tushare --out <工作数据目录> --supp <补充来源>   原始层 → 工作数据
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

from . import __version__
from .config import ROOT, load_params


def _log(msg):
    print(time.strftime("%H:%M:%S", time.gmtime(time.time() + 8 * 3600)), msg, flush=True)     # 北京时间，不看机器的时区设置


def cmd_run(a):
    from .data import Data
    from .evaluate import evaluate
    from .inputs import add_trend, compute, percentiles
    from .model import run

    data = Data(a.data)
    p = load_params()
    der = data.root / "derived"
    der.mkdir(exist_ok=True)
    inc = stored = None
    from . import incr
    if getattr(a, "incremental", False) and (der / "indicators.parquet").exists() and not incr.same_rules(der / "info.json"):
        _log("历史口径改过，已存指标是旧口径的：这次整段重算")
        a.incremental = False
    if a.reuse:  # 指标不变，只重跑状态机、评估和网站（改了方案层参数或评估代码时用）
        _log("沿用上次的指标…")
        ind = pd.read_parquet(der / "indicators.parquet")
        info = json.loads((der / "info.json").read_text(encoding="utf-8"))
    elif getattr(a, "incremental", False) and (der / "indicators.parquet").exists() and (der / "info.json").exists():
        # 增量（用户 12-14：只算新增的几天）：个股面板只重算最后一段，接到已存指标上（见 incr.py）
        stored = pd.read_parquet(der / "indicators.parquet")
        t0, r0 = incr.window(stored.index)
        _log(f"增量：个股面板从 {t0.date()} 起重算，{r0.date()} 起替换已存指标（已存到 {stored.index[-1].date()}）")
        ind, info = compute(Data(a.data, start=t0), _log, use_fund=not a.no_fund)
        old_info = json.loads((der / "info.json").read_text(encoding="utf-8"))
        for k in ("panel_start", "st_cover", "bad_ret_share"):    # 整段口径的统计沿用上次整段重算的值
            if k in old_info:
                info[k] = old_info[k]
        inc = r0
    else:
        _log("计算指标…")
        ind, info = compute(data, _log, use_fund=not a.no_fund)
    # 趋势分按 params.yaml 的均线长度要用的列（经理 12-09 通知改 20 日线；沿用旧指标时也补上）
    ind = add_trend(ind, data, p)
    # 期权 IV、全A PE、国家队 ETF 用三级指标库按 P0-1 算好的值（用户 12-09；没有指标库结果时不变，见 bridge.py）
    from .bridge import from_lib
    ind = from_lib(ind, der, info)
    if a.end:
        ind = ind.loc[: a.end]
    # 截到加权全A 有收盘价的最后一天（中证指数晚间才发布当日数据）
    last = ind["WA"].last_valid_index()
    ind = ind.loc[:last]
    if inc is not None:
        ind, rep = incr.splice(stored, ind, inc)
        info["incremental"] = {k: rep[k] for k in ("replace_from", "stored_last", "new_last", "new_days", "changed_cols")}
        (der / "incremental.json").write_text(json.dumps(rep, ensure_ascii=False, default=_json_default, indent=1), encoding="utf-8")
        _log(f"增量：新增 {rep['new_days']} 天，替换段里有改动的列 {rep['changed_cols']} 个")
    if not a.reuse:
        info["rules"] = incr.RULES
    pct = percentiles(ind)
    _log(f"指标 {ind.index[0].date()} ~ {ind.index[-1].date()}，运行状态机…")
    out = run(ind, pct, p)
    _log("评估…")
    cp = der / "eval_cache.json"
    try:
        cache = json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    except ValueError:              # 半截文件：缓存没了重算就是
        cache = {}
    ev = evaluate(ind, pct, out, p, _log, grid=not a.no_grid, cache=cache)
    cp.write_text(json.dumps(cache, ensure_ascii=False, default=_json_default), encoding="utf-8")
    info = {k: (str(v.date()) if hasattr(v, "date") else v) for k, v in info.items()}
    ind.to_parquet(der / "indicators.parquet")
    pct.to_parquet(der / "percentiles.parquet")
    out.to_parquet(der / "daily.parquet")
    (der / "eval.json").write_text(json.dumps(ev, ensure_ascii=False, default=_json_default, indent=1), encoding="utf-8")
    (der / "info.json").write_text(json.dumps(info, ensure_ascii=False, default=_json_default, indent=1), encoding="utf-8")
    _log("生成网站…")
    cmd_site(a)


def _json_default(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()[:10]
    if hasattr(o, "item"):
        return o.item()
    return str(o)


def cmd_site(a):
    from .report import write_report
    from .site import build_site

    der = Path(a.data).expanduser() / "derived"
    ind = pd.read_parquet(der / "indicators.parquet")
    pct = pd.read_parquet(der / "percentiles.parquet")
    out = pd.read_parquet(der / "daily.parquet")
    ev = json.loads((der / "eval.json").read_text(encoding="utf-8"))
    from .bridge import fix_old_sources
    info = fix_old_sources(json.loads((der / "info.json").read_text(encoding="utf-8")))   # 旧 info.json 的来源说明还写「08 页」（导航分四块以前）
    p = load_params()
    docs = Path(a.docs).expanduser() if getattr(a, "docs", None) else ROOT / "docs"
    from .site.lib_payload import load_lib
    from .model import used_codes
    # 有 derived/lib_*（python -m mstate lib 的结果）时加「三级指标」页；「v3.1 用到」只标方案实际用到的列
    lib = None if getattr(a, "no_lib", False) else load_lib(der, used_codes(p, ind.columns))
    from .site.lowfreq_view import load_lowfreq
    lf = None if getattr(a, "no_lowfreq", False) else load_lowfreq(der)   # 有 derived/lowfreq/（scripts/sync_lowfreq.py 的结果）时加「低频信号」页
    from .lib.oversold import load as load_oversold
    ovs = None if getattr(a, "no_oversold", False) else load_oversold(der)   # 有三级指标库的分位时加「超跌分级」页（每次生成网站时现算，口径见 config/oversold.yaml）
    build_site(docs, ind, pct, out, ev, info, p, lib=lib, lowfreq=lf, oversold=ovs)
    write_report(docs / "评估报告.md", ind, pct, out, ev, info, p)
    _log(f"网站已写入 {docs}")


def cmd_lib(a):
    import os

    import pandas as pd

    end = a.end
    if not end:   # 默认取中证全指日线的最后一天（与 run 的默认截止日同一个口径：数据最后一天）
        from .data import Data
        end = str(Data(a.data).bars("000985").index.max().date())
    os.environ["MSTATE_LIB_END"] = str(pd.Timestamp(end).date())   # 必须在导入 mstate.lib 之前设（extra.END 导入时读）
    _log(f"指标库截止日 {os.environ['MSTATE_LIB_END']}")
    from .lib.run import run_lib

    run_lib(a.data, a.extra, _log, a.workers, a.skip_lppl, incremental=a.incremental, boot=a.boot)


def cmd_erp3(a):
    from .lib.erp3 import build
    build(Path(a.extra), Path(a.supp), Path(a.raw), a.end, a.full, _log)


def cmd_collect(a):
    from .collect.runner import main as collect_main
    return collect_main(a)


def cmd_build(a):
    from .build import build
    build(Path(a.raw), Path(a.out), Path(a.supp) if a.supp else None, a.end, a.full, _log)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m mstate", description=f"A股全市场状态判断 v{__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="计算、评估并生成网站")
    r.add_argument("--data", required=True, help="工作数据目录")
    r.add_argument("--end", help="截止日期（默认数据最后一天）")
    r.add_argument("--no-fund", action="store_true", help="不用 baostock 个股 ST/PB（退回替代口径）")
    r.add_argument("--no-grid", action="store_true", help="跳过前段参数敏感性网格")
    r.add_argument("--reuse", action="store_true", help="沿用 derived/ 里上次算好的指标，只重跑状态机、评估和网站")
    r.add_argument("--docs", help="网站输出目录（默认仓库的 docs/）")
    r.add_argument("--incremental", action="store_true",
                   help="增量：个股面板只重算最后 750 个交易日，替换已存指标的最后 250 天并接上新增日子（需新目录；见 mstate/incr.py）")
    s = sub.add_parser("site", help="用上次的计算结果重新生成网站")
    s.add_argument("--data", required=True)
    s.add_argument("--docs", help="网站输出目录（默认仓库的 docs/；预览和测试时指到别处）")
    s.add_argument("--no-oversold", action="store_true", help="不加「超跌分级」页（即使 derived/ 里有指标库结果）")
    s.add_argument("--no-lib", action="store_true", help="不加「三级指标」页（即使 derived/ 里有指标库结果）")
    s.add_argument("--no-lowfreq", action="store_true", help="不加「低频信号」页（即使 derived/lowfreq/ 里有研究结果）")
    lb = sub.add_parser("lib", help="按 P0-1 最终版计算三级指标库（写 derived/lib_*，不动方案 v3.1 的结果）")
    lb.add_argument("--data", required=True, help="工作数据目录")
    lb.add_argument("--extra", required=True, help="补抓数据的上一级目录（含 etf-ms24、iv-sse、lib-extra、iv-user）")
    lb.add_argument("--workers", type=int, default=None, help="负向泡沫拟合的进程数")
    lb.add_argument("--skip-lppl", action="store_true", help="不算 OS-06-01（调试用）")
    lb.add_argument("--end", help="截止日期（默认中证全指日线最后一天）")
    lb.add_argument("--incremental", action="store_true", help="增量：同 run --incremental")
    lb.add_argument("--boot", choices=["always", "never", "auto"],
                    help="两端分档 bootstrap：默认整段算时 always、增量时 auto（距上次满 7 天才做，用户 12-14 定每周）")
    c = sub.add_parser("collect", help="增量采集原始数据到原始层（tushare；任务书 P2-2）")
    c.add_argument("--raw", required=True, help="原始层目录（qe/data/p2-raw）")
    c.add_argument("--log", required=True, help="本次运行的日志目录（调用记录、备份、修订、报告）")
    c.add_argument("--end", help="截止日 YYYYMMDD（默认：今天日线已发布就取今天，否则前一个交易日）")
    c.add_argument("--modules", help="只跑这些模块，逗号分隔：cal,meta,stock,index,fund,deriv,flow,fin（默认全部）")
    c.add_argument("--refetch", type=int, default=5, help="回取已存最后一天之前的交易日数（核对修订，默认 5）")
    c.add_argument("--token-file", help="放 tushare token 的文件（没有环境变量 TUSHARE_TOKEN 时用）")
    c.add_argument("--gap", type=float, default=0.25, help="两次调用的最小间隔秒数")
    bd = sub.add_parser("build", help="原始层 → 计算用工作数据（宽表、名单、日线、序列；增量）")
    bd.add_argument("--raw", required=True, help="原始层 tushare 目录（qe/data/p2-raw/tushare）")
    bd.add_argument("--out", required=True, help="工作数据目录（mstate run/lib 的 --data）")
    bd.add_argument("--supp", help="补充来源目录（含 series/、bars/；tushare 没有的序列和日线从这里原样复制）")
    bd.add_argument("--end", help="截止日 YYYYMMDD（默认原始层日线最后一天）")
    bd.add_argument("--full", action="store_true", help="宽表整段重建（默认只重建最后 40 个交易日）")
    e3 = sub.add_parser("erp3", help="股债性价比 3.0（MS-30-01）：由个股数据、国债、汇率、贷款余额算出全部分项")
    e3.add_argument("--extra", required=True, help="数据根目录（读写下面的 erp3/）")
    e3.add_argument("--raw", required=True, help="原始层 tushare 目录（qe/data/p2-raw/tushare）")
    e3.add_argument("--supp", required=True, help="补充来源目录（取 series/cn_bond_10y）")
    e3.add_argument("--end", help="截止日（默认每日指标最后一天）")
    e3.add_argument("--full", action="store_true", help="股票端从 2009 年起整段重算（默认只重算最近一段，约两年）")
    a = ap.parse_args(argv)
    rc = {"run": cmd_run, "site": cmd_site, "lib": cmd_lib, "collect": cmd_collect, "build": cmd_build, "erp3": cmd_erp3}[a.cmd](a)
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
