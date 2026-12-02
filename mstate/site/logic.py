"""3.3 二次确认、override 与底部修复条件的逐条展示：条件树 + 三值判定（满足 / 不满足 / 缺数据）。

模型本身把缺数据当“不满足”（布尔量 fillna(False)、NaN 比较为 False）；这里的三值判定只用于展示，
组结论一律取模型输出，并用 strict()（缺数据按不满足）核对展示与模型一致。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Union


@dataclass
class Leaf:
    label: str
    value: str            # 当前值（已格式化）
    need: str             # 阈值 / 要求（已格式化）
    ok: Optional[bool]    # True 满足；False 不满足；None 缺数据
    skip: bool = False    # 按方案缺项规则跳过（如 IV 未接入），不参与判定
    note: str = ""


@dataclass
class Node:
    op: str                                   # "AND" / "OR"
    items: list = field(default_factory=list)  # Leaf 或 Node


Item = Union[Leaf, Node]


def kleene(node: Item) -> Optional[bool]:
    """三值逻辑：AND 有一条不满足即不满足，否则有缺数据即缺数据；OR 反之。跳过的条目不参与。"""
    if isinstance(node, Leaf):
        return node.ok
    vals = [kleene(x) for x in node.items if not (isinstance(x, Leaf) and x.skip)]
    if node.op == "AND":
        if any(v is False for v in vals):
            return False
        return None if any(v is None for v in vals) else True
    if any(v is True for v in vals):
        return True
    return None if any(v is None for v in vals) else False


def strict(node: Item) -> bool:
    """模型口径：缺数据按不满足。"""
    if isinstance(node, Leaf):
        return bool(node.ok)
    vals = [strict(x) for x in node.items if not (isinstance(x, Leaf) and x.skip)]
    return all(vals) if node.op == "AND" else any(vals)


def gt(v, thr) -> Optional[bool]:
    import math
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return bool(v > thr)


def lt(v, thr) -> Optional[bool]:
    import math
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    return bool(v < thr)
