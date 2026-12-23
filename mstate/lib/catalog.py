"""读 P0-1 目录（config/p01_catalog.json）和数据状态表（config/p01_status.yaml）。"""
from __future__ import annotations

import json
import re
from functools import lru_cache

import yaml

from ..config import ROOT

CATALOG = ROOT / "config" / "p01_catalog.json"
STATUS = ROOT / "config" / "p01_status.yaml"
STATUS_CN = {"computed": "按 P0-1 计算", "substitute": "替代口径", "partial": "部分覆盖", "pending": "待接入",
             "fetching": "补抓中"}
NO_VALUE = ("pending", "fetching")   # 不出读数的状态：待接入；初版里数据还在补抓的（见 p01_status.yaml 的 draft_fetching）


@lru_cache(maxsize=1)
def catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def status() -> dict:
    return yaml.safe_load(STATUS.read_text(encoding="utf-8"))


def items() -> list[dict]:
    """153 行，顺序与 xlsx 一致；每行补上 status 表里的单位、状态、来源；status 表的 replace 换掉公式等几栏。复用行继承被复用指标的单位和状态。"""
    full = status()
    st = full["items"]
    draft = full.get("draft_fetching") or {}
    fetching = set(draft.get("codes") or [])
    out = []
    for it in catalog()["items"]:
        src = it.get("reuse_of") or it["code"]
        s = dict(st.get(src, {}))
        if src in fetching:
            s["status"] = "fetching"
            s["note"] = draft["note"] + ("；" + s["note"] if s.get("note") else "")
        x = {**it, **{k: v for k, v in s.items() if k not in it}}
        if s.get("replace"):                     # 用户改用了别的公式：照现在用的显示，P0-1 原来的公式留在 formula_p01
            x["formula_p01"] = it.get("formula", "")
            x.update(s["replace"])
        x["status"] = s.get("status", "computed")
        x["src_code"] = src
        x["dir_sign"] = direction_sign(it.get("direction", ""))
        x["pct_w"] = pct_window(it.get("pct_window", ""))
        out.append(x)
    return out


def independent() -> list[dict]:
    return [x for x in items() if not x.get("reuse_of")]


def pct_window(text: str) -> int | None:
    """「近 1260 个交易日（5 年）」→ 1260；「不做分位…」→ None；按月的（近 60 个月）→ None（只有待接入的指标用）。"""
    t = str(text or "")
    if "不做分位" in t:
        return None
    m = re.search(r"近\s*(\d+)\s*个交易日", t)
    return int(m.group(1)) if m else None


def direction_sign(text: str) -> int | None:
    """表里「方向」列 → 读数越高后市越好 +1、越差 −1；写明「不单独判断」「作参考」或只描述形态的记 None。
    只有写明偏多或偏空（含超跌、托底、拥挤、确认这类含义明确的写法）的才与历史证据比较（计划 12-08，我定）。"""
    t = str(text or "").replace(" ", "")
    if not t or "不单独判断" in t or "作参考" in t or "不分涨跌" in t or t.startswith("向上偏多"):
        return None
    if t.startswith(("+1", "1=", ">0")):
        return 1
    if t.startswith("越低越超跌") or t.startswith("越低越趋同"):
        return -1 if "超跌" in t else 1
    if t.startswith("越高"):
        if "超跌" in t or "托底" in t:
            return 1
        if "偏空" in t or "拥挤" in t or "集中" in t or "趋同" in t:
            return -1
        if "偏多" in t:
            return 1
        return None
    return None
