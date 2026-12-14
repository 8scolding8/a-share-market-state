"""三级指标页：卡片网格 + 右侧抽屉（dashboard-design 的 Control center 版式，用户 12-08 选定）。

版式偏离 DESIGN.md 的地方（按 dashboard-design 第 5 步写在这里）：
- 这一页不受主区 1360px 上限约束，宽屏加列（dashboard-design：Width grows with the screen）。
- 两层分组（用户 12-08 要求：二级之间要分得开，按一级指标分色）：每个一级一块，块头一行一级标题；
  每个二级是一个独立的带框区块（组头横跨整行、吸在工具条下面），卡片在框里自成一张网格。
  初版为了不留半空的行把组头和卡片摊进同一张网格，结果上一组和下一组连在一起，这次改掉；行末留白在框里，看得出这一组到此为止。
- 一级的分组色（--l1-1 … --l1-9，P0-1 顺序）只画在组框、竖条、大纲圆点和分位地图上，文字一律用文字色。

卡片由生成器写进 HTML，关掉脚本也能读；筛选、搜索、持有期和标的切换、抽屉由 docs/lib.js 负责。
所有读数、分位、统计取 derived/lib_*；分类、名称、公式取 config/p01_catalog.json（P0-1 最终版），这里只负责呈现。
本页的 class 一律以 lb- / lc- / pm- / ldr- / tier 开头，不和市场状态各页的样式混用。
设计说明：review/2026-12-08-指标库合并/设计说明.md（不进仓库）。
"""
from __future__ import annotations

from collections import OrderedDict

from ..lib import evidence as EV
from .charts import spark_svg
from .fmt import E, num, tip
from .icons import icon
from .lib_payload import DEFAULT, boot_note, counts

VID = "lib"


def _key(t=DEFAULT[0], h=DEFAULT[1]) -> str:
    return f"{t}_{h}"


def fact_text(f: dict, h: int, no_eval: bool = False) -> str:
    """一条短事实：「20日后涨 71% · 平时 53% · 6次」。没有统计时写「—」，不做统计的写「不做统计」。"""
    if no_eval:
        return "不做统计"
    if not f or f.get("k") is None or f.get("win") is None:
        return "—"
    return f"{h}日后涨 {f['win']}% · 平时 {f['base']}% · {f['ep']}次"


def pips(n: int) -> str:
    n = int(n or 0)
    # title：鼠标悬停也看得到星数（12-09 L14）；依据在详情「常规理解与历史证据」里
    return (f'<span class="pips" role="img" aria-label="证据 {n} 星（共 3 星）" title="证据 {n} 星（共 3 星）· 依据见详情">'
            + "".join(f'<i{" class=on" if i < n else ""}></i>' for i in range(3)) + "</span>")


def _tier_cls(f: dict) -> tuple[str, str]:
    hot = f.get("hot") if f else ""
    return {"hot": " tier-hot", "thin": " tier-thin"}.get(hot, ""), ('<span class="q">样本少</span>' if hot == "thin" else "")


def tier_chip(card: dict, f: dict) -> str:
    """档位标签：需要注意的实心白底（DESIGN.md：实心白 = 已触发）；极端但事件少于 3 次的虚线框 + 样本少；其余只写字。"""
    k = f.get("k") if f else None
    if k is None or not card.get("labels"):
        return '<span class="tier" data-tier></span>'
    cls, thin = _tier_cls(f)
    return f'<span class="tier{cls}" data-tier>{E(card["labels"][k])}{thin}</span>'


def scale_html(pos) -> str:
    """7 段刻度尺：轨道上 5 / 20 / 40 / 60 / 80 / 95 处有刻线（CSS 画），当前位置一根竖游标。"""
    if pos is None:
        return ""
    return f'<span class="lsc" aria-hidden="true"><i style="left:{min(max(pos, 0), 1) * 100:.2f}%"></i></span>'


def tags(card: dict, f: dict) -> str:
    t = []
    if card["reuse"]:
        t.append(f'<span class="lb-t">复用 {E(card["src"])}</span>')
    if card["status"] in ("substitute", "partial"):
        t.append(f'<span class="lb-t lb-tq">{E(card["status_cn"])}</span>')
    if card.get("stale"):
        t.append(f'<span class="lb-t lb-tq">数据到 {E(card["stale"])}</span>')
    if card["v31"] and card.get("v31_diff"):
        t.append('<span class="lb-t lb-tq" title="读数与「指标拆解」页（方案 v3.1）不同，原因见详情里的数据状态">v3.1 用到 · 读数不同</span>')
    elif card["v31"]:
        t.append('<span class="lb-t">v3.1 用到</span>')
    if f and f.get("dir_check") == "相反·存疑":
        t.append('<span class="lb-t lb-tq" data-dirq>方向存疑</span>')
    if card["dir"]:
        t.append(f'<span class="lb-t lb-td">{E(card["dir"])}</span>')
    return f'<span class="lc-tags">{"".join(t)}</span>'


def _formula(c: dict) -> str:
    """不开脚本时卡片里可展开的公式（开脚本时藏起，抽屉里有完整的公式与口径）。"""
    return (f'<details class="lc-x"><summary>公式</summary><p class="fx">{E(c["formula"])}</p>'
            f'<p>{E(c["formula_text"])}</p></details>')


def _na(c: dict) -> str:
    """不出读数的卡片写哪种：待接入；初版里数据还在补抓的写「补抓中」。"""
    return "补抓中" if c["status"] == "fetching" else "待接入"


def card_html(c: dict) -> str:
    key = _key()
    code = c["code"]
    attrs = (f'id="lib/{E(code)}" class="lc{" lc-pend" if c["pending"] else ""}{" is-hot" if c["hot"] == "hot" else ""}" '
             f'data-code="{E(code)}" data-src="{E(c["src"])}" data-g="{E(c["l2_code"])}" data-dim="{E(c["dim"])}" data-l1="{E(c["l1"])}" '
             f'data-st="{E(c["status"])}" data-reuse="{1 if c["reuse"] else 0}" role="listitem"')
    head = f'<span class="lc-c">{E(code)}</span><span class="lc-n">{E(c["name"])}</span>'
    if c["pending"]:
        miss = (c.get("note") or "").split("，")[0].split("；")[0]
        body = (f'{head}<span class="lc-pv"><span class="tier tier-na">{_na(c)}</span></span>'
                f'<span class="lc-miss">{E(miss)}</span>{tags(c, {})}')
        return f'<li {attrs}><a class="lc-a" href="#lib/{E(code)}">{body}</a>{_formula(c)}</li>'
    f = c["facts"].get(key, {})
    sp = spark_svg([float("nan") if v is None else v for v in c["spark"]], w=88, h=24, cls="lc-sp")
    if c["kind"] == "label" or c["unit"] == "label":
        cls, thin = _tier_cls(f)
        val = f'<span class="tier tier-v{cls}" data-tier>{E(c["value"])}{thin}</span>'
        mid = ""
    else:
        val = f'<b class="lc-v">{E(c["value"])}</b>'
        ptxt = "" if c.get("pct") is None else f'<span class="lc-p">分位 {num(c["pct"] * 100, 1)}%</span>'
        mid = f'{scale_html(c["pos"])}<span class="lc-b">{tier_chip(c, f)}{ptxt}</span>'
    fact = fact_text(f, DEFAULT[1], c.get("no_eval"))
    body = (f'{head}<span class="lc-pv">{val}{sp}</span>{mid}'
            f'<span class="lc-f"><span data-fact>{E(fact)}</span>{"" if c.get("no_eval") else pips(f.get("stars"))}</span>{tags(c, f)}')
    return f'<li {attrs}><a class="lc-a" href="#lib/{E(code)}">{body}</a>{_formula(c)}</li>'


def _groups(cards: list[dict], l2: list[dict]):
    """按二级编号分组（顺序与 P0-1 一致）；返回 [(二级行, [卡片])]。"""
    by = OrderedDict((g["code"], (g, [])) for g in l2)
    for c in cards:
        by[c["l2_code"]][1].append(c)
    return [v for v in by.values() if v[1]]


def l1_index(l2: list[dict]) -> dict[str, int]:
    """一级指标按 P0-1 里第一次出现的顺序编号 1、2、3……，对应 style.css 的分组色 --l1-1 … --l1-9。"""
    out: dict[str, int] = OrderedDict()
    for g in l2:
        out.setdefault(g["l1"], len(out) + 1)
    return out


def _l1_var(idx: dict[str, int], l1: str) -> str:
    return f'style="--l1:var(--l1-{idx[l1]})"'


def pmap_html(cards: list[dict], l2: list[dict]) -> str:
    """分位地图：153 格按二级分组，每格一根小竖条（高度 = 分位或取值位置），需要注意的格荧光黄；每组下沿一条一级分组色细线；整张只占一个 Tab 停留点（lib.js）。"""
    dims = OrderedDict()
    idx = l1_index(l2)
    for g, cs in _groups(cards, l2):
        dims.setdefault(g["dim"], []).append((g, cs))
    rows, thin = [], False
    for dim, groups in dims.items():
        gs = []
        for g, cs in groups:
            sq = []
            for c in cs:
                f = c["facts"].get(_key(), {}) if not c["pending"] else {}
                thin = thin or f.get("hot") == "thin"
                if c["pending"]:
                    cls, h, tip = "pm-na", 0, _na(c)
                elif c["pos"] is None:
                    cls, h, tip = "pm-lab", 0, c["value"]
                else:
                    cls, h = "", c["pos"]
                    tip = c["value"] + ("" if c.get("pct") is None else f" · 分位 {num(c['pct'] * 100, 1)}%")
                cls += {"hot": " pm-hot", "thin": " pm-thin"}.get(f.get("hot", ""), "")
                lab = f'{c["code"]} {c["name"]}：{tip}' + ("（复用）" if c["reuse"] else "")
                sq.append(f'<a class="pm-s {cls.strip()}" href="#lib/{E(c["code"])}" data-code="{E(c["code"])}" style="--h:{h * 100:.1f}%" '
                          f'aria-label="{E(lab)}" title="{E(lab)}"></a>')
            gs.append(f'<span class="pm-g" data-g="{E(g["code"])}" {_l1_var(idx, g["l1"])}><span class="pm-q">{"".join(sq)}</span>'
                      f'<span class="pm-c" aria-hidden="true">{E(g["code"][3:])}</span></span>')
        rows.append(f'<div class="pm-r"><span class="pm-d">{E(dim)}</span><span class="pm-gs">{"".join(gs)}</span></div>')
    legend = ('<p class="pm-lg" aria-hidden="true"><span><i class="pm-s" style="--h:15%"></i><i class="pm-s" style="--h:55%"></i>'
              '<i class="pm-s" style="--h:90%"></i>竖条高度 = 分位</span><span><i class="pm-s pm-hot" style="--h:3%"></i>极端档</span>'
              # 「极端 · 样本少」只在地图上真有这种格时列出（12-14 更新到 12-11 后一格都没有；图例照列会让「样本少」只出现在 aria-hidden 的图例里）
              + ('<span><i class="pm-s pm-thin" style="--h:97%"></i>极端 · 样本少</span>' if thin else "")
              + '<span><i class="pm-s pm-lab"></i>取值类</span>'
              f'<span><i class="pm-s pm-na"></i>待接入{" · 补抓中" if any(c["status"] == "fetching" for c in cards) else ""}</span></p>')
    return (f'<figure class="pm" aria-labelledby="pm-h"><figcaption id="pm-h" class="pm-t">分位地图'
            f'<span class="pm-n">{len(cards)} 格 · 按二级排列</span></figcaption>'
            f'<div class="pm-b" role="group" aria-label="分位地图，{len(cards)} 个指标；方向键移动，Enter 打开">{"".join(rows)}</div>{legend}</figure>')


def outline_html(cards: list[dict], l2: list[dict]) -> str:
    tree = OrderedDict()
    idx = l1_index(l2)
    for g, cs in _groups(cards, l2):
        tree.setdefault(g["dim"], OrderedDict()).setdefault(g["l1"], []).append((g, len(cs)))
    out = []
    for dim, l1s in tree.items():
        n_dim = sum(n for gs in l1s.values() for _, n in gs)
        items = []
        for l1, gs in l1s.items():
            li = "".join(f'<li><a href="#lib-g-{E(g["code"])}" data-g="{E(g["code"])}"><span class="lb-oc">{E(g["code"])}</span>'
                         f'<span class="lb-ot">{E(g["l2"])}</span><span class="lb-on" data-n>{n}</span></a></li>' for g, n in gs)
            items.append(f'<li {_l1_var(idx, l1)}><span class="lb-o1">{E(l1)}</span><ol>{li}</ol></li>')
        out.append(f'<li><span class="lb-od">{E(dim)}<span class="lb-on">{n_dim}</span></span><ol>{"".join(items)}</ol></li>')
    return f'<nav class="lb-o" aria-label="指标目录"><ol>{"".join(out)}</ol></nav>'


def grid_html(cards: list[dict], l2: list[dict]) -> str:
    """两层：一级块（.lb-l1，带一级标题和分组色）> 二级框（.lb-g：组头 + 卡片网格）。组头文字与初版相同，二级标题降为 h4。"""
    idx = l1_index(l2)
    by_l1: dict[str, list] = OrderedDict()
    for g, cs in _groups(cards, l2):
        by_l1.setdefault(g["l1"], []).append((g, cs))
    out = []
    for l1, groups in by_l1.items():
        i = idx[l1]
        blocks = []
        for g, cs in groups:
            n_re = sum(1 for c in cs if c["reuse"])
            cnt = f'{len(cs)} 个' + (f'（复用 {n_re}）' if n_re else "")
            # 12-09 精简：框架备注原文进提示；「维度 · 一级」与上面的一级标题重复，只留给读屏（L8，组头吸顶时只占一行）
            note = tip(E(g["note"]), f'{g["code"]} 框架备注') if g.get("note") else ""
            head = (f'<div class="lb-gh" id="lib-g-{E(g["code"])}" data-g="{E(g["code"])}" tabindex="-1">'
                    f'<p class="lb-gp sr">{E(g["dim"])} · {E(g["l1"])}</p>'
                    f'<h4 id="lgh-{E(g["code"])}"><span class="lb-gc">{E(g["code"])}</span>{E(g["l2"])}</h4>{note}'
                    f'<p class="lb-gn" data-tot="{len(cs)}">{cnt}</p></div>')   # 筛选时 lib.js 改写成「剩几 / 共几 个」，不筛选时恢复原文
            blocks.append(f'<section class="lb-g" aria-labelledby="lgh-{E(g["code"])}" data-g="{E(g["code"])}">{head}'
                          f'<ol class="lb-cards" role="list">{"".join(card_html(c) for c in cs)}</ol></section>')
        n = sum(len(cs) for _, cs in groups)
        out.append(f'<section class="lb-l1" data-l1="{E(l1)}" {_l1_var(idx, l1)} aria-labelledby="lb-l1-{i}">'
                   f'<h3 class="lb-l1h" id="lb-l1-{i}">{E(l1)}<span class="lb-l1n">{n} 个</span></h3>{"".join(blocks)}</section>')
    # 整张卡片网格只占一个 Tab 停留点（lib.js 的 rove）：读屏进来时先听到怎么操作（L3）
    return (f'<div class="lb-grid" id="lib-grid" role="group" aria-label="指标卡片" aria-describedby="lib-grid-h">{"".join(out)}</div>'
            '<p id="lib-grid-h" class="sr">方向键在卡片之间移动，Enter 打开详情</p>')


def kpis_html(cards: list[dict]) -> str:
    k = counts(cards, _key())
    # 12-09 复核 A：「极端档」个数是本页要回答的数，原来四格一样重，视线先落在地图的黄块上 → 有极端档时数字加荧光黄字晕（同卡片读数），
    # 标签旁加提示写明怎么算、与超跌分级页的范围差在哪（那一页只数超跌确认四类）
    hot_tip = tip(E(f"{k['n']} 个独立指标里，按上面选的持有期和标的：分位在最低一档（≤ {EV.EDGES[1] * 100:g}%，低端）"
                    f"或最高一档（≥ {EV.EDGES[-1] * 100:g}%，高端），且这一档历史事件 ≥ {EV.MIN_EP} 次；取值类指标出现规定的取值记「触发」。"
                    "超跌分级页只数超跌确认四类（OS-01～04）进入低分位的指标，门槛也按它自己的，所以个数不同。"), "极端档怎么算")
    cell = lambda key, lab, val, sub, act: (  # noqa: E731
        f'<div class="lb-kc{" is-hot" if key == "hot" and val else ""}" data-k="{key}"><p class="lb-kl">{lab}{hot_tip if key == "hot" else ""}</p>'
        f'<p class="lb-kv"><b data-kv>{val}</b><span class="lb-ks" data-ks>{sub}</span></p>{act}</div>')
    # 四个按钮看起来都叫「只看这些」，读屏另读出是哪一类（L3）
    btn = lambda f, lab: (f'<button type="button" class="lb-kb" data-filter="{f}" aria-pressed="false">只看这些'  # noqa: E731
                          f'<span class="sr">：{lab}</span></button>')
    pend = "待接入 · 补抓中" if k["fetching"] else "待接入"
    return ('<div class="lb-k" role="group" aria-label="指标库概况">'
            + cell("hot", "极端档", k["hot"], f'低端 {k["hot_lo"]} · 高端 {k["hot_hi"]} · 触发 {k["hot"] - k["hot_lo"] - k["hot_hi"]}', btn("hot", "极端档"))
            + cell("strong", "证据 ≥ 2 星", k["strong"], f'共 {k["n"]} 个独立指标', btn("strong", "证据 ≥ 2 星"))
            + cell("sub", "替代 · 部分覆盖", k["sub"], f'共 {k["n"]}', btn("sub", "替代 · 部分覆盖"))
            + (cell("pending", pend, k["pending"], f'补抓中 {k["fetching"]} · 共 {k["n"]}', btn("pending", pend)) if k["fetching"]
               else cell("pending", pend, k["pending"], f'共 {k["n"]}', btn("pending", pend)))
            + "</div>")


def tools_html(cards: list[dict], l2: list[dict]) -> str:
    l1s = list(OrderedDict((g["l1"], g["dim"]) for g in l2).items())
    opt = "".join(f'<option value="{E(a)}">{E(b)} · {E(a)}</option>' for a, b in l1s)
    seg = lambda name, lab, items, cur: (  # noqa: E731
        f'<div class="seg" role="group" aria-label="{lab}" data-ctl="{name}">'
        + "".join(f'<button type="button" data-v="{E(str(v))}" aria-pressed="{"true" if str(v) == str(cur) else "false"}">{E(t)}</button>' for v, t in items)
        + "</div>")
    return ('<div class="lb-tools" role="search" aria-label="查找与筛选指标">'
            f'<label class="lb-s">{icon("search")}<span class="sr">搜索名称或编号</span>'
            '<input type="search" id="lib-q" placeholder="搜索名称或编号" autocomplete="off" spellcheck="false" aria-describedby="lib-cnt">'
            '<kbd aria-hidden="true">/</kbd></label>'
            f'<span id="lib-cnt" class="lb-n">{len(cards)} / {len(cards)}</span>'   # 用 span 不用 <output>：<output> 自带 role=status 会再播一次；筛选结果只由 lib.js 的 say() 播一次整句（12-09 L15、复核 B）
            + seg("h", "持有期", [(h, f"{h}日") for h in EV.HORIZONS], DEFAULT[1])
            + seg("t", "统计标的", list(EV.TARGETS.items()), DEFAULT[0])
            # 12-09 L14：手机上维度、一级、星级、密度四组收进「筛选」按钮（首屏不再被筛选控件占满）；宽屏上这一层 display: contents，照常排在一行里
            + f'<button type="button" class="lb-ft" id="lib-ft" aria-expanded="false" aria-controls="lib-more">{icon("filter")}<span>筛选</span><span class="lb-ftn" id="lib-ftn"></span></button>'
            + '<div class="lb-more" id="lib-more">'
            + seg("dim", "维度", [("", "全部"), ("市场状态", "市场状态"), ("超跌反弹", "超跌反弹")], "")
            + f'<label class="lb-sel"><span class="sr">一级分类</span><select id="lib-l1"><option value="">全部一级</option>{opt}</select></label>'
            + seg("star", "证据星级", [("0", "全部"), ("1", "≥1星"), ("2", "≥2星"), ("3", "3星")], "0")
            + seg("dens", "密度", [("std", "标准"), ("cmp", "紧凑")], "std")
            + "</div>"
            + '<button type="button" class="lb-clr" id="lib-clr" hidden>清除筛选</button>'
            + "</div>")


def view_lib(lib, cards: list[dict], asof: str, header, n: str = "") -> str:
    """header：views.view_header（同一个页头组件）；n：页码，空串时页头不写编号（用户 12-09 分四块后，三级指标一块不编号）。"""
    k = counts(cards, _key())
    desc = (f'P0-1 最终版的 {k["n"]} 个独立指标（共 {k["rows"]} 行，含复用），分类和顺序照表。卡片写读数、分位和这一档之后'
            f'{EV.TARGETS[DEFAULT[0]]}的走势；点开看历史证据和公式。' + boot_note(lib))
    empty = ('<div class="lb-empty" id="lib-empty" hidden><p>没有匹配的指标</p>'
             '<button type="button" class="lb-clr" data-clear>清除筛选</button></div>')
    return (f'<section class="view view-lib" id="{VID}" data-title="三级指标" aria-labelledby="h-{VID}">'
            + header(VID, n, "三级指标", desc, asof)
            + kpis_html(cards) + tools_html(cards, lib.l2) + pmap_html(cards, lib.l2)
            + f'<div class="lb-body">{outline_html(cards, lib.l2)}<div class="lb-main">{grid_html(cards, lib.l2)}{empty}</div></div>'
            + '<div class="ldr-host" id="lib-drawer-host"></div>'
            + "</section>")
