"""三级指标数据状态表：生成 docs/三级指标数据状态.md。

P0-1 最终版的 138 个独立指标逐条列出编号、名称、数据状态、来源、有值区间和说明。
分类、名称取 config/p01_catalog.json，状态、来源、说明取 config/p01_status.yaml（与三级指标页同一份），
有值区间取 derived/lib_meta.json 的 cover。给了 --extra 时，另附 ETF 份额核对（etf-ts/check.json）。

用法：
  python scripts/status_table.py --data <数据目录> [--extra <qe/data>] [--out docs/三级指标数据状态.md]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mstate.lib import catalog as C  # noqa: E402

MEANING = {
    "computed": "数据和公式都按 P0-1",
    "substitute": "数据或口径与 P0-1 不同，差在哪写在说明里",
    "partial": "只覆盖 P0-1 要求的一部分（时间或范围），缺什么写在说明里",
    "pending": "没有可用的数据，页面上不出读数",
    "fetching": "数据还在补抓，页面上不出读数",
}


def cell(s) -> str:
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def etf_section(extra: Path) -> list[str]:
    ck = extra / "etf-ts" / "check.json"
    if not ck.exists():
        return []
    c = json.loads(ck.read_text(encoding="utf-8"))
    sh, sz = c.get("vs_sse_snapshot", {}), c.get("vs_szse_jjgm", {})
    n_sz = sum(c.get("universe_counts", {}).get("SZ", {}).values())
    fixes = c.get("szse_fixes", [])
    days = sorted({f["date"] for f in fixes})
    pct = lambda x: f"{x:.0%}" if isinstance(x, (int, float)) else "—"
    L = ["\n## ETF 份额核对（MS-24、OS-07、OS-08）\n",
         f"- 名单：两所基准是 P0-1 那 7 个指数的全部 ETF，共 {c.get('n_universe')} 只（深交所 {n_sz} 只），"
         f"含增强型 {len(c.get('enhanced', []))} 只、已退市 {len(c.get('delisted', []))} 只。份额和收盘价来自 {c.get('source', '—')}。",
         f"- 上交所 {sh.get('codes', '—')} 只与上交所每日份额快照逐日对照，深交所 {sz.get('codes', '—')} 只与深交所逐只规模逐日对照；"
         f"按 100 份的容差，逐日一致的天数占比在各只里最低为：上交所 {pct(sh.get('min_match_100shares'))}，深交所 {pct(sz.get('min_match_100shares'))}。",
         "- 深交所 4 只增强型 ETF（159685、159240、159238、159678）按相对差 1e−6 对照时一致率很低：深交所逐只规模只公布到 0.01 万份（100 份），"
         "tushare 的份额比它多一个每只固定的零头（不到 100 份），而这几只规模小，零头超过了相对容差。按 100 份容差逐日一致，不是差错，读数不动。"]
    if fixes:
        L.append(f"- tushare 在 {'、'.join(days)} 这天给出的深交所 ETF 份额全部等于前一天（同日上交所 ETF 份额照常变化）。"
                 f"有深交所逐只规模的，按深交所订正了 {len(fixes)} 只（订正值 = 深交所当天规模 + 该只的固定零头），"
                 "逐条记录在 `etf-ts/check.json` 的 `szse_fixes`；"
                 f"没有深交所逐只规模的 {n_sz - int(sz.get('codes') or 0)} 只（含国家队 159919、159845、159915）没有订正，"
                 "这一天的份额变化并进了下一个交易日。")
    return L


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--extra", help="qe/data：附 ETF 份额核对（etf-ts/check.json）")
    ap.add_argument("--out", default=str(ROOT / "docs" / "三级指标数据状态.md"))
    a = ap.parse_args(argv)
    meta = json.loads((Path(a.data).expanduser() / "derived" / "lib_meta.json").read_text(encoding="utf-8"))
    cover = meta.get("cover", {})
    rows = C.independent()
    n_reuse = len(C.items()) - len(rows)

    counts = {}
    for it in rows:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    L = ["# 三级指标数据状态\n",
         f"P0-1 最终版的 {len(rows)} 个独立指标（另有 {n_reuse} 个复用行，读数同被复用的指标，不重复列）。数据截至 {meta.get('asof', '—')}。"
         "本文件由 `scripts/status_table.py` 从 `config/p01_catalog.json`、`config/p01_status.yaml` 和 `derived/lib_meta.json` 生成，"
         "状态、来源和说明与三级指标页卡片上的相同。\n",
         "| 状态 | 个数 | 含义 |", "| --- | ---: | --- |"]
    for k in ("computed", "substitute", "partial", "pending", "fetching"):
        if counts.get(k):
            L.append(f"| {C.STATUS_CN[k]} | {counts[k]} | {MEANING[k]} |")
    L.append("\n“有值区间”是第一个和最后一个有读数的交易日；空着的是没有读数。\n")

    head = None
    for it in rows:
        g = (it["dim"], it["l1"])
        if g != head:
            head = g
            L += [f"\n## {it['dim']} · {it['l1']}\n", "| 编号 | 名称 | 状态 | 来源 | 有值区间 | 说明 |", "| --- | --- | --- | --- | --- | --- |"]
        cv = cover.get(it["code"]) if it["status"] not in C.NO_VALUE else None
        span = f"{cv['first']} ~ {cv['last']}" if cv else ""
        L.append(f"| {it['code']} | {cell(it['name'])} | {C.STATUS_CN[it['status']]} | {cell(it.get('source'))} | {span} | {cell(it.get('note'))} |")

    if a.extra:
        L += etf_section(Path(a.extra).expanduser())
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")   # 固定 LF
    print(f"已写入 {a.out}：{len(rows)} 个指标，" + "、".join(f"{C.STATUS_CN[k]} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
