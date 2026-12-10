"""交互图表用的数据（docs/chart-data.js）。

- 全部取自模型输出（out）、指标（ind）、评估结果（ev）和方案参数（p），不引入新的口径。
- 逐日未来收益用评估里同一个函数 `evaluate.fwd` 计算，只用来画分布；均值、天数与 eval.json 一致（有测试守着）。
- 页面内嵌的 hover-data（9 个字段）保持原样，这里只放交互图另外要用的列。
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

from ..evaluate import fwd
from .charts import yes

__all__ = ["chart_payload", "dist_values", "group_values", "main_cols", "override_transitions", "to_js"]

DIST_H = 20        # 分布图看 20 日后收益（与矩阵格上的口径一致）
DIST_STEP = 0.02   # 直方图每格 2 个百分点


def _clean(v):
    """转成能写进 JSON 的值：缺失 → null，numpy 类型 → Python 类型。"""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    return v


def _col(s: pd.Series, d: int) -> list:
    return [None if v != v else round(float(v), d) for v in s]


def timeline_cols(ctx) -> dict:
    """时间线交互图另外要用的逐日列（与 hover-data 逐日对齐）。"""
    o = ctx.o
    ov = o["override"].fillna("")
    return {
        "c": [int(v) for v in o["cell"]],
        "tl": [int(v) for v in o["trend_lvl"]],
        "ml": [int(v) for v in o["temp_lvl"]],
        "cf": [1 if yes(v) else (0 if v is not None and v == v else -1) for v in o["confirmed"]],  # −1：不涉及（不在 ③ / ⑨）
        "ov": [1 if v == "恐慌" else 2 if v == "过热" else 0 for v in ov],
        "rp": [1 if yes(v) else 0 for v in o["repair"]],
        "heat": _col(o["heat"], 3), "panic": _col(o["panic"], 3),
        "rv": _col(o["rv"], 3), "corr": _col(o["corr"], 3),
        "sub": {k: _col(o[k], 2) for k in ("t_wa_ma", "t_ew_ma", "t_slope", "t_breadth", "t_mom")},
    }


def dist_values(ctx, h: int = DIST_H) -> dict:
    """各格在前段 / 后段的 h 日后收益（逐日）。取数方式与 evaluate.cell_table 相同。"""
    f = fwd(ctx.ind["EW"], h)
    res = {}
    for name, seg in (("前段", ctx.ev["train"]), ("后段", ctx.ev["test"])):
        oo = ctx.out.loc[seg[0]:seg[1]].dropna(subset=["cell"])
        for c in range(1, 10):
            res[(c, name)] = f.reindex(oo.index[oo["cell"] == c]).dropna()
    return res


def group_values(ctx, h: int = DIST_H) -> dict:
    """③ / ⑨ 按确认与否分组的 h 日后收益（全样本）。取数方式与 evaluate.semantic_table 相同。"""
    f = fwd(ctx.ind["EW"], h)
    o = ctx.o
    res = {}
    for c in (3, 9):
        for name, flag in (("经确认", True), ("未确认", False)):
            m = ((o["cell"] == c) & (o["confirmed"] == flag)).fillna(False).astype(bool)
            res[(c, name)] = f.reindex(o.index[m]).dropna()
    return res


def _hist(v: pd.Series, lo: float, n: int, step: float) -> list[int]:
    if not len(v):
        return [0] * n
    k = np.floor((v.to_numpy() - lo) / step + 1e-9).astype(int)
    k = np.clip(k, 0, n - 1)
    return np.bincount(k, minlength=n).astype(int).tolist()


def distributions(ctx) -> dict:
    cells, groups = dist_values(ctx), group_values(ctx)
    allv = pd.concat(list(cells.values()))
    lo = math.floor(float(allv.min()) / DIST_STEP) * DIST_STEP
    hi = math.ceil(float(allv.max()) / DIST_STEP) * DIST_STEP
    n = int(round((hi - lo) / DIST_STEP))
    return {
        "h": DIST_H, "step": DIST_STEP, "lo": round(lo, 6), "n": n,
        "cells": {str(c): {seg: _hist(cells[(c, seg)], lo, n, DIST_STEP) for seg in ("前段", "后段")} for c in range(1, 10)},
        "groups": {str(c): {g: _hist(groups[(c, g)], lo, n, DIST_STEP) for g in ("经确认", "未确认")} for c in (3, 9)},
        "group_n": {str(c): {g: int(len(groups[(c, g)])) for g in ("经确认", "未确认")} for c in (3, 9)},
    }


def override_transitions(ctx) -> dict:
    """切换事件里，切入当天或切出前一天带 override 的次数（9×9，行 = 切出格，列 = 切入格）。

    前段 / 后段的切分、切换事件的数法都与 evaluate.transition_matrix 相同；这里只多看一眼 override 列。
    """
    res = {}
    for name, seg in (("前段", ctx.ev["train"]), ("后段", ctx.ev["test"])):
        c = ctx.out["cell"].loc[seg[0]:seg[1]].dropna()
        ov = ctx.out["override"].reindex(c.index).fillna("")
        cv, ovv = c.to_numpy().astype(int), ov.to_numpy()
        m = [[0] * 9 for _ in range(9)]
        for i in range(1, len(cv)):
            if cv[i] != cv[i - 1] and (ovv[i] != "" or ovv[i - 1] != ""):
                m[cv[i - 1] - 1][cv[i] - 1] += 1
        res[name] = m
    return res


def main_cols(ctx, oversold=None) -> dict:
    """主图（01 市场总览、02 历史时间线，用户 12-10 要求）另外要用的两维：超跌分级、股债性价比，按 hover-data 的日期逐日对齐。
    超跌分级取超跌分级页的现行口径（mstate.lib.oversold）：lv = 级别（0–3，一天一个字符），ne = 进入极端分位的指标个数（36 进制一个字符）；
    没有读数的日子写「-」。股债性价比是指标库里 overlay.code 那一列（不向后填）。没有超跌分级的结果时两项都不给。"""
    if oversold is None:
        return {}
    idx = ctx.o.index
    cfg = oversold.cfg
    lv = oversold.lv["level"].reindex(idx)
    ne = oversold.n_ext().reindex(idx)
    out = {"ovs": {"lv": "".join("-" if v != v else str(int(v)) for v in lv.to_numpy(float)),
                   "ne": "".join("-" if v != v else np.base_repr(int(v), 36).lower() for v in ne.to_numpy(float)),
                   "nmax": len(oversold.mem), "x": cfg["level3_min"], "ext": cfg["extreme_tail"],
                   # 级别名（图例用，同超跌分级页 oversold_view.lv_name：框架原文的名字）
                   "names": {str(x["level"]): x["name"] for x in (cfg.get("frame") or {}).get("levels", [])}}}
    if getattr(oversold, "ov", None) is not None:
        out["erp"] = _col(oversold.ov.reindex(idx), 4)
        out["erpName"] = (cfg.get("overlay") or {}).get("name", "股债性价比")
    return out


def chart_payload(ctx, extra: dict | None = None, main: dict | None = None) -> dict:
    ev, p = ctx.ev, ctx.p
    return _clean({
        **(main or {}),
        "x": extra or {},
        "tl": timeline_cols(ctx),
        "dist": distributions(ctx),
        "ovt": override_transitions(ctx),
        "ev": {k: ev[k] for k in ("train", "test", "first", "last", "cells", "base", "info", "oos_ic", "stability",
                                  "semantic", "sensitivity", "transition") if k in ev},
        "keys": [{"date": k["date"], "note": k["note"]} for k in ev.get("key_dates", [])],
        "p": {"trend": {"enter": p["trend"]["enter"], "exit": p["trend"]["exit"]},
              "temp": {"enter": p["temperature"]["enter"], "exit": p["temperature"]["exit"]},
              "split": ev["test"][0]},
    })


def to_js(payload: dict) -> str:
    return "window.__MS=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("</", "<\\/") + ";\n"
