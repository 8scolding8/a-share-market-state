"""三级指标页（第三版 2026-12-23）：答案一行（几个到了极端）→ 工具条一行 → 总图（每个二级一行）→ 清单（每个指标一行，点开就地展开）。

- 卡片墙换成清单：默认按离两端多近排，可切到按二级分组（用户 12-08 定的「按二级成组、按一级分色」：二级为组头，一级色在行首小条）。
- 详情不再是右侧抽屉，改成在行下面展开：清单每行要用满页宽，展开后三栏并排，一屏放得下；窄屏同一套，变成一栏。
- 一级的分组色（--l1-1 … --l1-9，P0-1 顺序）只画在行首小条、组头色块和总图的点上，文字一律用文字色。

清单由生成器写进 HTML，关掉脚本也能读；筛选、搜索、排序、持有期和标的切换、展开由 docs/lib.js 负责。
所有读数、分位、统计取 derived/lib_*；分类、名称、公式取 config/p01_catalog.json（P0-1 最终版），这里只负责呈现。
两张图的画法在 lib_page.py。本页的 class 一律以 lb- / lc- / lh / lsc / pm- / ldr- / tier 开头，不和其他页的样式混用。
"""
from __future__ import annotations

from collections import OrderedDict

from ..lib import evidence as EV
from .fmt import E, tip
from .icons import icon
from .lib_page import KEY, fact_text, grid_html, groups, l1_index, l1_var, map_html
from .lib_payload import DEFAULT, counts

__all__ = ["VID", "view_lib", "fact_text", "l1_index"]
VID = "lib"


def _key(t=DEFAULT[0], h=DEFAULT[1]) -> str:
    return f"{t}_{h}"


def answer_html(k: dict, line: str = "") -> str:
    """本页的答案：几个指标到了极端，旁边一条近 1 年的趋势线（line，lib_hist.line_html）；右边三类各有几个，按一下只看这一类（总图和清单一起筛）。"""
    hot_tip = tip(E(f"{k['n']} 个独立指标里，按下面选的持有期和标的：分位在最低一档（≤ {EV.EDGES[1] * 100:g}%，低端）"
                    f"或最高一档（≥ {EV.EDGES[-1] * 100:g}%，高端），且这一档历史事件 ≥ {EV.MIN_EP} 次；取值类指标出现规定的取值记「触发」。"
                    "超跌分级页只数超跌确认四类（OS-01～04）进入低分位的指标，门槛也按它自己的，所以个数不同。"
                    + ("旁边的线是近 1 年每天的个数：每个交易日按同样的规则重数一遍，只用当天及以前的数据。" if line else "")), "极端档怎么算")
    # 四个按钮看起来都叫「只看这些」，读屏另读出是哪一类（L3）
    btn = lambda f, lab: (f'<button type="button" class="lb-kb" data-filter="{f}" aria-pressed="false">只看这些'  # noqa: E731
                          f'<span class="sr">：{lab}</span></button>')
    cell = lambda key, lab, val: (f'<div class="lb-kc" data-k="{key}"><p class="lb-kl">{lab}</p>'  # noqa: E731
                                  f'<p class="lb-kv"><b data-kv>{val}</b>{btn(key, lab)}</p></div>')
    pend = "待接入 · 补抓中" if k["fetching"] else "待接入"
    return ('<div class="lb-k" role="group" aria-label="指标库概况">'
            f'<div class="lb-kc{" is-hot" if k["hot"] else ""}" data-k="hot"><p class="lb-an"><b data-kv>{k["hot"]}</b><span>个到了极端</span></p>'
            f'<div class="lb-as"><p><span data-ks>低端 {k["hot_lo"]} · 高端 {k["hot_hi"]} · 触发 {k["hot"] - k["hot_lo"] - k["hot_hi"]}</span>{hot_tip}</p>'
            f'<p>共 {k["n"]} 个独立指标 · {k["rows"]} 行 {btn("hot", "极端档")}</p></div>{line}</div>'
            + cell("strong", "证据 ≥ 2 星", k["strong"]) + cell("sub", "替代 · 部分覆盖", k["sub"]) + cell("pending", pend, k["pending"]) + "</div>")


def outline_html(cards: list[dict], l2: list[dict]) -> str:
    """二级目录：收在工具条的「目录」里，点一条就切到按二级分组并跳过去。"""
    tree = OrderedDict()
    idx = l1_index(l2)
    for g, cs in groups(cards, l2):
        tree.setdefault(g["dim"], OrderedDict()).setdefault(g["l1"], []).append((g, len(cs)))
    out = []
    for dim, l1s in tree.items():
        items = []
        for l1, gs in l1s.items():
            li = "".join(f'<li><a href="#lib-g-{E(g["code"])}" data-g="{E(g["code"])}"><span class="lb-ot">{E(g["l2"])}</span>'
                         f'<span class="lb-oc">{E(g["code"])}</span><span class="lb-on" data-n>{n}</span></a></li>' for g, n in gs)
            items.append(f'<li {l1_var(idx, l1)}><span class="lb-o1">{E(l1)}</span><ol>{li}</ol></li>')
        n = sum(n for gs in l1s.values() for _, n in gs)
        out.append(f'<li><span class="lb-od">{E(dim)} <i>{n}</i></span><ol>{"".join(items)}</ol></li>')
    return (f'<nav class="lb-o" aria-label="指标目录"><details><summary>目录<span class="lb-oh" id="lib-here"></span>{icon("chevron")}</summary>'
            f'<ol>{"".join(out)}</ol></details></nav>')


def tools_html(cards: list[dict], l2: list[dict]) -> str:
    """工具条：一行，吸在顶栏下面，总图和清单一起管。"""
    seg = lambda name, lab, items, cur: (  # noqa: E731
        f'<div class="seg" role="group" aria-label="{lab}" data-ctl="{name}">'
        + "".join(f'<button type="button" data-v="{E(str(v))}" aria-pressed="{"true" if str(v) == str(cur) else "false"}">{E(t)}</button>' for v, t in items)
        + "</div>")
    sel = lambda i, lab, opts: f'<label class="lb-sel"><span class="sr">{lab}</span><select id="{i}">{opts}</select></label>'  # noqa: E731
    opt = lambda items: "".join(f'<option value="{E(v)}">{E(t)}</option>' for v, t in items)  # noqa: E731
    dims: dict[str, dict] = OrderedDict()
    for g in l2:
        dims.setdefault(g["dim"], OrderedDict())[g["l1"]] = 1
    l1 = opt([("", "全部分类")]) + "".join(f'<optgroup label="{E(d)}">{opt([("@" + d, d + " · 全部")] + [(x, x) for x in xs])}</optgroup>' for d, xs in dims.items())
    fetching = any(c["status"] == "fetching" for c in cards)
    only = opt([("", "全部状态"), ("hot", "到极端"), ("sub", "替代 · 部分覆盖"), ("pending", "待接入 · 补抓中" if fetching else "待接入")])
    return ('<div class="lb-tools" role="search" aria-label="查找与筛选指标">'
            f'<label class="lb-s">{icon("search")}<span class="sr">搜索名称或编号</span>'
            '<input type="search" id="lib-q" placeholder="名称或编号" autocomplete="off" spellcheck="false" aria-describedby="lib-cnt">'
            '<kbd aria-hidden="true">/</kbd></label>'
            f'<span id="lib-cnt" class="lb-n">{len(cards)} / {len(cards)}</span>'   # 用 span 不用 <output>：<output> 自带 role=status 会再播一次；筛选结果只由 lib.js 的 say() 播一次整句（12-09 L15、复核 B）
            + seg("sort", "排序", [("x", "按极端程度"), ("g", "按二级")], "x")
            # 12-09 L14：手机上其余几组收进「筛选」按钮（首屏不被控件占满）；宽屏上这一层 display: contents，照常排在一行里
            + f'<button type="button" class="lb-ft" id="lib-ft" aria-expanded="false" aria-controls="lib-more">{icon("filter")}<span>筛选</span><span class="lb-ftn" id="lib-ftn"></span></button>'
            + '<div class="lb-more" id="lib-more">'
            + sel("lib-l1", "维度和一级分类", l1) + sel("lib-only", "状态", only)
            + sel("lib-star", "证据星级", opt([("0", "全部证据"), ("1", "≥ 1 星"), ("2", "≥ 2 星"), ("3", "3 星")]))
            + seg("h", "持有期", [(h, f"{h}日") for h in EV.HORIZONS], DEFAULT[1])
            + seg("t", "统计标的", list(EV.TARGETS.items()), DEFAULT[0])
            + "</div>" + outline_html(cards, l2)
            + '<button type="button" class="lb-clr" id="lib-clr" hidden>清除</button>'
            + "</div>")


def view_lib(lib, cards: list[dict], asof: str, header, n: str = "", line: str = "") -> str:
    """header：views.view_header（同一个页头组件）；n：页码，空串时页头不写编号（用户 12-09 分四块后，三级指标一块不编号）；line：页头右边的趋势线，没有时不画。"""
    k = counts(cards, KEY)
    empty = ('<div class="lb-empty" id="lib-empty" hidden><p>没有匹配的指标</p>'
             '<button type="button" class="lb-clr" data-clear>清除筛选</button></div>')
    return (f'<section class="view view-lib" id="{VID}" data-title="三级指标" aria-labelledby="h-{VID}">'
            + header(VID, n, "三级指标", "", asof) + answer_html(k, line) + tools_html(cards, lib.l2) + map_html(cards, lib.l2, k)
            + f'<div class="lb-main">{grid_html(cards, lib.l2)}{empty}</div></section>')
