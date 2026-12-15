"""读 P0-1 最终版（择时指标体系搭建任务/P0-1/P0-1_最终版_12-16.xlsx），生成 config/p01_catalog.json。

指标库页面的分类、顺序和每个指标的公式口径只从这份目录来（经理 12-08：分类严格照 P0-1 最终版）。
12-15 起用用户 12-15 定稿的版本（删 MS-20-01/02、MS-21-03、MS-25-01/04、MS-26-01 及二级 MS-20、MS-25、MS-26；
MS-35-02/11 的板块改由申万一级行业拼成；MS-23-01 成交均价缺失用公告日收盘价）。
12-16 起用 12-16 版（再删 MS-21-01 北向、MS-21-02 南向资金净买入及二级 MS-21，用户 12-16 定）。
目录逐格照抄表格原文，不改字；另外只加两样派生字段：
  reuse_of   该行写明「同 XX-xx-xx」复用时，被复用的三级编号
  order      在三级指标表里的行序（从 0 起）

用法：python scripts/build_catalog.py [xlsx 路径]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_XLSX = ROOT.parent / "择时指标体系搭建任务" / "P0-1" / "P0-1_最终版_12-16.xlsx"
OUT = ROOT / "config" / "p01_catalog.json"

L2_COLS = {"二级编号": "code", "框架行": "frame_row", "维度": "dim", "一级": "l1", "二级": "l2",
           "框架备注（原文）": "note", "三级指标": "items_text", "三级数": "n_items", "复用数": "n_reuse"}
L3_COLS = {"三级编号": "code", "二级编号": "l2_code", "维度": "dim", "一级": "l1", "二级": "l2", "三级指标": "name",
           "公式": "formula", "公式（文字描述）": "formula_text", "参数": "params", "频率": "freq",
           "分位窗口": "pct_window", "方向": "direction", "数据可得时间": "available"}
CODE = re.compile(r"(?:MS|OS)-\d{2}-\d{2}")
REUSE = re.compile(r"同\s*((?:MS|OS)-\d{2}-\d{2})\s*（复用）")


def _clean(v):
    if v is None:
        return None
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


def _sheet(ws, cols: dict) -> list[dict]:
    rows = list(ws.iter_rows(values_only=True))
    head = [(_clean(h) or "") for h in rows[0]]
    missing = [h for h in cols if h not in head]
    if missing:
        raise SystemExit(f"{ws.title} 缺列：{missing}")
    idx = {cols[h]: head.index(h) for h in cols}
    out = []
    for r in rows[1:]:
        if all(_clean(x) is None for x in r):
            continue
        out.append({k: _clean(r[i]) for k, i in idx.items()})
    return out


def build(xlsx: Path) -> dict:
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    l2 = _sheet(wb["二级指标"], L2_COLS)
    l3 = _sheet(wb["三级指标"], L3_COLS)
    sym = [{"symbol": _clean(a), "meaning": _clean(b)} for a, b in list(wb["符号说明"].iter_rows(values_only=True))[1:] if _clean(a)]
    for i, it in enumerate(l3):
        it["order"] = i
        # 复用行的公式一格原文就是「同 XX-xx-xx（复用）」；公式里顺带引用别的编号（如「品种同 MS-14-01」）不算复用
        m = REUSE.fullmatch(str(it.get("formula") or ""))
        it["reuse_of"] = m.group(1) if m else None
    for g in l2:
        g["n_items"] = int(g["n_items"]) if g["n_items"] is not None else None
        g["n_reuse"] = int(g["n_reuse"]) if g["n_reuse"] is not None else 0
    # 自检：编号唯一、二级归属一致、计数与二级表一致、复用目标存在
    codes = [it["code"] for it in l3]
    assert len(codes) == len(set(codes)), "三级编号重复"
    assert all(CODE.fullmatch(c) for c in codes), "三级编号格式不对"
    by2 = {g["code"]: g for g in l2}
    for it in l3:
        g = by2[it["l2_code"]]
        assert (it["dim"], it["l1"], it["l2"]) == (g["dim"], g["l1"], g["l2"]), it["code"]
        if it["reuse_of"]:
            assert it["reuse_of"] in codes, (it["code"], it["reuse_of"])
    for g in l2:
        mine = [it for it in l3 if it["l2_code"] == g["code"]]
        n_reuse = sum(1 for it in mine if it["reuse_of"])
        assert n_reuse == g["n_reuse"], (g["code"], "复用数", n_reuse, g["n_reuse"])
        assert len(mine) - n_reuse == g["n_items"], (g["code"], "三级数（不含复用）", len(mine) - n_reuse, g["n_items"])
    return {
        "source": f"择时指标体系搭建任务/P0-1/{Path(xlsx).name}",
        "counts": {"l3": len(l3), "reuse": sum(1 for it in l3 if it["reuse_of"]),
                   "l2": len(l2), "l1": len({(g["dim"], g["l1"]) for g in l2}), "dim": len({g["dim"] for g in l2})},
        "symbols": sym,
        "l2": l2,
        "items": l3,
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    xlsx = Path(argv[0]) if argv else DEFAULT_XLSX
    cat = build(xlsx)
    OUT.write_text(json.dumps(cat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(OUT, cat["counts"])


if __name__ == "__main__":
    main()
