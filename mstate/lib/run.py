"""`python -m mstate lib`：算三级指标库，写 derived/lib_*.（不动方案 v3.1 的 derived/ 原有 5 个文件。）"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..data import Data
from ..pct import rolling_pct
from . import catalog as C
from . import evidence as E
from . import user_files as U
from .compute import END, compute_lib
from .lppl import os_06_01

AUX = ["WA", "EW", "AD", "N_U", "N_UL", "MICRO", "A", "FMV", "D", "DM", "PB_HS300", "ETF_FLOW", "PCR_N_UNDER", "SW_N_IND",
       "MS-15-01_user", "MS-15-02_user", "MS-15-04_user", "touch_n", "break_n", "DY_A", "PE_CSI"]


def _jd(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()[:10]
    if hasattr(o, "item"):
        return o.item()
    return str(o)


def run_lib(data_dir: str | Path, extra_dir: str | Path, log=print, workers: int | None = None, skip_lppl: bool = False) -> dict:
    data = Data(data_dir)
    extra = Path(extra_dir).expanduser()
    der = data.root / "derived"
    der.mkdir(exist_ok=True)
    v, info = compute_lib(data, extra, log)
    last = v["WA"].last_valid_index()
    v = v.loc[: min(last, END)]
    cal = v.index
    lp = U.lppls_neg(extra)
    if lp is not None:      # 12-10 起：用户提供的 LPPLS 明细「万得全A」页 neg_conf（用户要求），不再自己拟合
        v["OS-06-01"] = lp.reindex(cal)
    elif not skip_lppl:     # 没有用户文件时退回自己拟合（加权全A，24 个窗口，缓存 derived/lib_lppl.parquet）
        wa = data.bars("000985")["close"].astype("float64")
        wa = wa[wa.index <= cal[-1]]
        v["OS-06-01"] = os_06_01(wa, der / "lib_lppl.parquet", workers, log).reindex(cal)
    info["user_files"] = U.sources(extra)

    items = C.independent()
    pending = {it["code"] for it in items if it["status"] in C.NO_VALUE}
    codes = [it["code"] for it in items if it["code"] not in pending]
    vals = pd.DataFrame({k: v[k] if k in v else np.nan for k in codes}, index=cal)
    aux = pd.DataFrame({k: v[k] for k in AUX if k in v}, index=cal)
    pct = pd.DataFrame({it["code"]: rolling_pct(vals[it["code"]], it["pct_w"])
                        for it in items if it["code"] in vals and it.get("pct_w")}, index=cal)
    log("历史证据 …")
    ev = E.evaluate(vals, pct, codes, {"WA": v["WA"], "EW": v["EW"]}, log)
    js = E.to_json(ev, cal[-1])
    js["dir_check"] = {}
    for it in C.items():
        o = ev.get(it["src_code"])
        if o is None:
            continue
        js["dir_check"][it["code"]] = {f"{tk}_{h}": E.dir_check(r, it["dir_sign"]) for tk, by_h in o["res"].items() for h, r in by_h.items()}

    cover = {}
    for k in codes:
        s = vals[k].dropna()
        cover[k] = {"first": str(s.index[0].date()) if len(s) else None, "last": str(s.index[-1].date()) if len(s) else None,
                    "n": int(len(s))}
    meta = {"asof": str(cal[-1].date()), "cal_start": str(cal[0].date()), "n_days": len(cal), "codes": codes,
            "pending": sorted(pending), "cover": cover, "info": info, "method": E.METHOD}
    pd.concat([vals, aux], axis=1).to_parquet(der / "lib_values.parquet")
    pct.to_parquet(der / "lib_pct.parquet")
    (der / "lib_eval.json").write_text(json.dumps(js, ensure_ascii=False, default=_jd), encoding="utf-8")
    (der / "lib_meta.json").write_text(json.dumps(meta, ensure_ascii=False, default=_jd, indent=1), encoding="utf-8")
    log(f"指标库：{len(codes)} 个指标，{cal[0].date()} ~ {cal[-1].date()}，写入 {der}")
    return meta
