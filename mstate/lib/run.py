"""`python -m mstate lib`：算三级指标库，写 derived/lib_*.（不动方案 v3.1 的 derived/ 原有 5 个文件。）"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..data import Data
from ..pct import SIGNED_PE, pe_order, rolling_pct
from . import catalog as C
from . import consensus as CF
from . import erp3 as E3
from . import evidence as E
from . import user_files as U
from .compute import END, compute_lib
from .lppl import os_06_01

AUX = ["WA", "EW", "AD", "N_U", "N_UL", "MICRO", "A", "FMV", "D", "DM", "PB_HS300", "ETF_FLOW", "PCR_N_UNDER", "SW_N_IND",
       "MS-15-01_user", "MS-15-02_user", "MS-15-04_user", "touch_n", "break_n", "DY_A", "PE_WA",
       "SWB_周期", "SWB_金融地产", "SWB_先进制造", "SWB_科技TMT", "SWB_消费", "SWB_医药医疗"]   # 6 个板块日收益（MS-35-02/11，12-15 起）


def _jd(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()[:10]
    if hasattr(o, "item"):
        return o.item()
    return str(o)


BOOT_DAYS = 7      # 增量时两端分档 bootstrap 每隔几天（自然日）重做一次（用户 12-14 定：每周）


def _values(data: Data, extra: Path, der: Path, log, workers, skip_lppl) -> tuple[pd.DataFrame, dict, list, set, list]:
    """全部指标值 + 辅助列（lib_values.parquet 的内容）。"""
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
    return pd.concat([vals, aux], axis=1), info, items, pending, codes


def _forecast(va: pd.DataFrame, data: Data, extra: Path, der: Path, full: bool, log) -> pd.DataFrame:
    """MS-31-01 动态EP−十年国债和全A 动态市盈率（consensus.py）：整列换上。没有券商预测数据时不出值。"""
    if CF.CODE not in va:
        return va
    x = CF.update(data, extra, der, va.index, full, log)
    if x is None:
        log("没有 p2-raw/tushare/report_rc（券商盈利预测），MS-31-01 不出值")
        return va.assign(**{CF.CODE: np.nan, CF.PE: np.nan})
    pe = x["pe"].reindex(va.index)
    return va.assign(**{CF.CODE: 100 / pe - data.series_pit("cn_bond_10y", va.index), CF.PE: pe})


def run_lib(data_dir: str | Path, extra_dir: str | Path, log=print, workers: int | None = None, skip_lppl: bool = False,
            incremental: bool = False, boot: str | None = None) -> dict:
    """incremental：个股面板只重算最后一段并接到已存结果上（见 mstate/incr.py）；没有已存结果时整段算。
    boot：两端分档 bootstrap，always / never / auto（距上次超过 BOOT_DAYS 天才做）；默认整段算时 always、增量时 auto。"""
    from .. import incr

    data = Data(data_dir)
    extra = Path(extra_dir).expanduser()
    der = data.root / "derived"
    der.mkdir(exist_ok=True)
    vp = der / "lib_values.parquet"
    inc, redo_boot = None, False
    if incremental and vp.exists() and not incr.same_rules(der / "lib_meta.json"):
        log("历史口径改过，已存结果是旧口径的：这次整段重算")
        incremental = False
    if incremental and vp.exists() and (der / "lib_meta.json").exists():
        stored = pd.read_parquet(vp)
        t0, r0 = incr.window(stored.index)
        log(f"增量：个股面板从 {t0.date()} 起重算，{r0.date()} 起替换已存结果（已存到 {stored.index[-1].date()}）")
        new, info, items, pending, codes = _values(Data(data_dir, start=t0), extra, der, log, workers, skip_lppl)
        from .compute import POST_SPLICE   # 回看比窗口长的：用已存的早段 + 新算的替换段拼起来重算
        tail = new.index >= r0
        for code, (fn, deps) in POST_SPLICE.items():
            if code in new and all(d in new and d in stored for d in deps):
                full = pd.concat([stored.loc[stored.index < r0, list(deps)], new.loc[tail, list(deps)]])
                new.loc[tail, code] = fn(full).reindex(new.index[tail]).to_numpy()
        stored = stored.drop(columns=[CF.PE], errors="ignore")          # 动态市盈率整列另算（下面 _forecast），不参加拼接
        fresh = CF.CODE in new and CF.CODE not in stored              # 12-23 起新接入：已存结果里还没有这一列
        if fresh:
            stored = stored.assign(**{CF.CODE: np.nan})[list(new.columns)]
        was_f = stored[CF.CODE].copy() if CF.CODE in stored else None
        if was_f is not None:
            new[CF.CODE] = was_f.reindex(new.index)
        va, inc = incr.splice(stored, new, r0)
        # 股债性价比每次都整段算好了（erp3.py），整列换掉，不只换最近一段；早先的值变了（换算法、贷款余额更正）时两端分档检验也重做
        whole = E3.series(extra)
        if whole is not None and E3.CODE in va:
            was = va[E3.CODE].copy()
            va[E3.CODE] = whole.reindex(va.index)
            redo_boot = not np.allclose(was, va[E3.CODE], rtol=0, atol=.02, equal_nan=True)
        va = _forecast(va, data, extra, der, False, log)
        if was_f is not None:
            i = was_f.index.intersection(va.index)
            redo_boot = redo_boot or fresh or not np.allclose(was_f[i], va.loc[i, CF.CODE], rtol=0, atol=.02, equal_nan=True)
        old_info = json.loads((der / "lib_meta.json").read_text(encoding="utf-8")).get("info", {})
        for k in ("panel_start", "cal_start"):     # 窗口起点不是面板起点
            if k in old_info:
                info[k] = old_info[k]
        info["incremental"] = {k: inc[k] for k in ("replace_from", "stored_last", "new_last", "new_days", "changed_cols")}
        log(f"增量：新增 {inc['new_days']} 天，替换段里有改动的列 {inc['changed_cols']} 个")
    else:
        va, info, items, pending, codes = _values(data, extra, der, log, workers, skip_lppl)
        va = _forecast(va, data, extra, der, True, log)
    cal = va.index
    vals = va[codes]
    pct = pd.DataFrame({it["code"]: rolling_pct(pe_order(vals[it["code"]]) if it["code"] in SIGNED_PE else vals[it["code"]], it["pct_w"], snap_sig=12)   # 12-14：先取 12 位有效数字，见 pct.snap
                        for it in items if it["code"] in vals and it.get("pct_w")}, index=cal)
    ep = der / "lib_eval.json"
    try:
        prev = json.loads(ep.read_text(encoding="utf-8")) if ep.exists() else None
    except ValueError:              # 写到一半断电留下的半截文件：当没有，这次重做
        prev = None
    prev_boot = (prev["meta"].get("boot_asof") or prev["meta"].get("asof")) if prev else None
    mode = boot or ("auto" if inc is not None else "always")
    do_boot = mode == "always" or prev is None or (redo_boot and mode == "auto") or (mode == "auto" and (cal[-1] - pd.Timestamp(prev_boot)).days >= BOOT_DAYS)
    log("历史证据 …" + ("" if do_boot else f"（两端分档 bootstrap 沿用 {prev_boot} 的结果）"))
    ev = E.evaluate(vals, pct, codes, {"WA": va["WA"], "EW": va["EW"]}, log, boot=do_boot, prev=prev)
    js = E.to_json(ev, cal[-1], None if do_boot else prev_boot)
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
    info["rules"] = incr.RULES
    chk = E3.compare(E3.series(extra), U.xz_erp3(extra))
    if chk:
        info["erp3_check"] = chk
    p = Path(extra).expanduser() / E3.DIR / "info.json"
    if p.is_file():                            # H 股、B 股股本逐家核对到哪天，详情页「每项数据到哪天」用
        info["erp3_shares"] = json.loads(p.read_text(encoding="utf-8")).get("shares_seen")
    meta = {"asof": str(cal[-1].date()), "cal_start": str(cal[0].date()), "n_days": len(cal), "codes": codes,
            "pending": sorted(pending), "cover": cover, "info": info, "method": E.METHOD}
    if inc is not None:
        (der / "lib_incremental.json").write_text(json.dumps(inc, ensure_ascii=False, default=_jd, indent=1), encoding="utf-8")
    va.to_parquet(der / "lib_values.parquet")
    parts = E3.load(extra)
    if parts is not None:                      # 股债性价比的全部分项，详情页「怎么算出来的」用
        parts.loc[: cal[-1]].to_parquet(der / "lib_erp3.parquet")
    pct.to_parquet(der / "lib_pct.parquet")
    (der / "lib_eval.json").write_text(json.dumps(js, ensure_ascii=False, default=_jd), encoding="utf-8")
    (der / "lib_meta.json").write_text(json.dumps(meta, ensure_ascii=False, default=_jd, indent=1), encoding="utf-8")
    log(f"指标库：{len(codes)} 个指标，{cal[0].date()} ~ {cal[-1].date()}，写入 {der}")
    return meta
