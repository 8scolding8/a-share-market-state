"""命令行：

  python -m mstate run  --data ~/data/a-share-market-state   计算指标 → 状态 → 评估 → 生成网站（docs/）
  python -m mstate run  --data ... --reuse                   沿用上次的指标，只重跑状态机、评估和网站
  python -m mstate site --data ~/data/a-share-market-state   只用上次的计算结果重新生成网站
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
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def cmd_run(a):
    from .data import Data
    from .evaluate import evaluate
    from .inputs import compute, percentiles
    from .model import run

    data = Data(a.data)
    p = load_params()
    der = data.root / "derived"
    der.mkdir(exist_ok=True)
    if a.reuse:  # 指标不变，只重跑状态机、评估和网站（改了方案层参数或评估代码时用）
        _log("沿用上次的指标…")
        ind = pd.read_parquet(der / "indicators.parquet")
        info = json.loads((der / "info.json").read_text(encoding="utf-8"))
    else:
        _log("计算指标…")
        ind, info = compute(data, _log, use_fund=not a.no_fund)
    if a.end:
        ind = ind.loc[: a.end]
    # 截到加权全A 有收盘价的最后一天（中证指数晚间才发布当日数据）
    last = ind["WA"].last_valid_index()
    ind = ind.loc[:last]
    pct = percentiles(ind)
    _log(f"指标 {ind.index[0].date()} ~ {ind.index[-1].date()}，运行状态机…")
    out = run(ind, pct, p)
    _log("评估…")
    ev = evaluate(ind, pct, out, p, _log, grid=not a.no_grid)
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
    info = json.loads((der / "info.json").read_text(encoding="utf-8"))
    p = load_params()
    docs = ROOT / "docs"
    build_site(docs, ind, pct, out, ev, info, p)
    write_report(docs / "评估报告.md", ind, pct, out, ev, info, p)
    _log(f"网站已写入 {docs}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m mstate", description=f"A股全市场状态判断 v{__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="计算、评估并生成网站")
    r.add_argument("--data", required=True, help="工作数据目录")
    r.add_argument("--end", help="截止日期（默认数据最后一天）")
    r.add_argument("--no-fund", action="store_true", help="不用 baostock 个股 ST/PB（退回替代口径）")
    r.add_argument("--no-grid", action="store_true", help="跳过前段参数敏感性网格")
    r.add_argument("--reuse", action="store_true", help="沿用 derived/ 里上次算好的指标，只重跑状态机、评估和网站")
    s = sub.add_parser("site", help="用上次的计算结果重新生成网站")
    s.add_argument("--data", required=True)
    a = ap.parse_args(argv)
    {"run": cmd_run, "site": cmd_site}[a.cmd](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
