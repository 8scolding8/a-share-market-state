"""三级指标页的两张图：总图（每个二级一行，每个指标一个点）和清单（每个指标一行）。

- 总图：横轴 0–100% 分位，两端 5% 描出来（不用黄色）。到极端档的点荧光黄，名字写在它那一侧的轴外；
  同一指标在第二处出现的画空心并标「同」；样本少的画虚线圈；没有分位的和待接入的在行尾用小记号，不当 0 画。
  点落在同一处时上下错开（lanes），不改横向位置。
- 清单：生成器按「离两端多近」排好（每个分位段一段），脚本切到「按二级」时把同一批行搬进各二级的空组里，不另写一份。
这里只负责呈现：读数、分位、统计一律取 lib_payload.card_models，不另算口径。
"""
from __future__ import annotations

import math
from collections import OrderedDict

from ..lib import evidence as EV
from ..pct import SIGNED_PE, fence
from .fmt import E, num, tip
from .icons import icon
from .lib_payload import DEFAULT, EXTREME_K

KEY = f"{DEFAULT[0]}_{DEFAULT[1]}"
AXIS_W = 412          # 排点时假设的轴宽（px）：约等于 1300 宽时的实际宽度（1440 宽时是 534），只用来决定要不要上下错开
DOT = 8               # 点的直径，两个点的圆心近于这个数就错开
MAX_NAMES = 4         # 总图每行每侧最多写几个名字；到极端的很多时（> MANY）减到 1 个，图不超过一屏
MANY = 24
LO_SPAN = 25          # 「这一档对平时」的小尺：左右各 25 个百分点，超出的停在边上


# ---------------------------------------------------------------------- 分组
def groups(cards: list[dict], l2: list[dict]):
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


def l1_var(idx: dict[str, int], l1: str) -> str:
    return f'style="--l1:var(--l1-{idx[l1]})"'


def fact_of(c: dict) -> dict:
    return c["facts"].get(KEY, {}) if not c["pending"] else {}


def na_text(c: dict) -> str:
    """不出读数的写哪种：待接入；初版里数据还在补抓的写「补抓中」。"""
    return "补抓中" if c["status"] == "fetching" else "待接入"


# ---------------------------------------------------------------------- 按极端程度排
def band(c: dict) -> int:
    """清单的分段：0 两端 5%；1 / 2 / 3 往中间；4 没有分位（取值类、累计值、待接入，以及最后读数太旧、没有当前档的）。"""
    k = fact_of(c).get("k")
    if c["pending"] or c["pos"] is None or k is None:
        return 4
    return {0: 0, 6: 0, 1: 1, 5: 1, 2: 2, 4: 2}.get(k, 3)


def edge_dist(pos: float) -> float:
    """离最近一端多远（0 = 就在端点，0.5 = 正中）。"""
    return min(pos, 1 - pos)


def by_extreme(cards: list[dict]) -> list[list[dict]]:
    """按「离两端多近」排成五段；同一指标的第二处紧跟在第一处后面。没有分位的一段：触发的在前，待接入在最后。"""
    at = {c["code"]: i for i, c in enumerate(cards)}
    first = lambda c: (at.get(c["src"], at[c["code"]]), c["reuse"], at[c["code"]])  # noqa: E731
    out: list[list[dict]] = [[] for _ in range(5)]
    for c in cards:
        out[band(c)].append(c)
    for cs in out[:4]:
        cs.sort(key=lambda c: (round(edge_dist(c["pos"]), 6), *first(c)))
    out[4].sort(key=lambda c: (c["pending"], fact_of(c).get("hot") != "hot", *first(c)))
    return out


def band_name(i: int) -> str:
    """段名直接取分档的档界（evidence.EDGES），不另写数字。"""
    e = [f"{x * 100:g}" for x in EV.EDGES]
    return [f"最低 {e[1]}% 或最高 {100 - float(e[6]):g}%", f"{e[1]}–{e[2]}% 或 {e[5]}–{e[6]}%", f"{e[2]}–{e[3]}% 或 {e[4]}–{e[5]}%",
            f"{e[3]}–{e[4]}%", "没有分位"][i]


# ---------------------------------------------------------------------- 总图
def lanes(xs: list[float], gap: float) -> list[int]:
    """横向位置从小到大的一串点，圆心近于 gap 的换到下一道；返回每个点在第几道。"""
    last: list[float] = []
    out = []
    for x in xs:
        for i, v in enumerate(last):
            if x - v >= gap:
                last[i] = x
                out.append(i)
                break
        else:
            last.append(x)
            out.append(len(last) - 1)
    return out


def short_names(cs: list[dict]) -> dict[str, str]:
    """总图上写的短名：去掉末尾的括号，前提是同一行里去掉后不重名（「成交量PCR（当日）」和「（5日均）」就都留着）。全名在提示和清单里。"""
    cut = {c["code"]: c["name"].split("（")[0].strip() if c["name"].endswith("）") else c["name"] for c in cs}
    n = [cut[c["code"]] for c in cs]
    return {c["code"]: cut[c["code"]] if n.count(cut[c["code"]]) == 1 and cut[c["code"]] else c["name"] for c in cs}


def dot_label(c: dict) -> str:
    if c["pending"]:
        t = na_text(c)
    else:
        t = c["value"] + ("" if c.get("pct") is None else f" · 分位 {num(c['pct'] * 100, 1)}%")
        if c.get("stale"):
            t += f" · 数据到 {c['stale']}"
    return f'{c["code"]} {c["name"]}：{t}' + (f'（同 {c["src"]}）' if c["reuse"] else "")


def _dot(c: dict, style: str = "") -> str:
    hot = fact_of(c).get("hot", "")
    cls = "pm-na" if c["pending"] else "pm-lab" if c["pos"] is None else ""
    cls += {"hot": " pm-hot", "thin": " pm-thin"}.get(hot, "") + (" pm-re" if c["reuse"] else "")
    return (f'<a class="pm-s {cls.strip()}" href="#lib/{E(c["code"])}" data-code="{E(c["code"])}"{style} aria-label="{E(dot_label(c))}"></a>')


def _name(c: dict, nm: str, side: str) -> str:
    """轴外的名字：低端写在轴左边（名字、分位），高端写在右边（分位、名字）；取值类触发时写它的取值。"""
    f = fact_of(c)
    v = f'<b>{num(c["pos"] * 100, 1) if c["pos"] is not None else E(c["value"])}</b>'
    n = ('<i class="pm-same">同</i>' if c["reuse"] else "") + f"<span>{E(nm)}</span>"
    cls = {"hot": " pm-hot", "thin": " pm-thin"}.get(f.get("hot", ""), "") + (" pm-re" if c["reuse"] else "")
    return f'<span class="pm-nm{cls}" data-for="{E(c["code"])}">{n + v if side == "lo" else v + n}</span>'


def _side(cs: list[dict], names: dict[str, str], side: str, cap: int) -> str:
    more = f'<span class="pm-more">另 {len(cs) - cap} 个</span>' if len(cs) > cap else ""
    return "".join(_name(c, names[c["code"]], side) for c in cs[:cap]) + more


def row_html(cs: list[dict], cap: int = MAX_NAMES) -> tuple[str, int]:
    """一个二级的一行：左侧名字、轴、右侧名字、行尾记号。返回（HTML，要几道）。"""
    pos = sorted((c for c in cs if not c["pending"] and c["pos"] is not None), key=lambda c: (c["pos"], c["reuse"], c["code"]))
    rest = [c for c in cs if c["pending"] or c["pos"] is None]
    xs = [c["pos"] * 100 for c in pos]
    ln = lanes(xs, DOT / AXIS_W * 100)
    k = max(ln, default=0) + 1
    dots = []
    for i, (c, x, j) in enumerate(zip(pos, xs, ln)):
        same = ""
        if c["reuse"]:   # 「同」写在点的空的一侧；两侧都挤着就不写，空心和提示里照样说明
            free = lambda a, b: all(not a < y < b for m, y in enumerate(xs) if m != i)  # noqa: E731
            same = " pm-sr" if x < 95 and free(x - .3, x + 4.4) else " pm-sl" if x > 5 and free(x - 4.4, x + .3) else ""
        st = f' style="left:{x:.2f}%' + (f';--y:{(j - (k - 1) / 2) * 6:g}px' if k > 1 else "") + '"'
        dots.append(_dot(c, st).replace('class="pm-s ', f'class="pm-s{same} ', 1))
    names = short_names(cs)
    ext = [c for c in pos if fact_of(c).get("k") in EXTREME_K]
    lo = [c for c in ext if fact_of(c)["k"] == min(EXTREME_K)]
    hi = [c for c in reversed(ext) if fact_of(c)["k"] == max(EXTREME_K)] + [c for c in rest if fact_of(c).get("hot")]
    return (f'<span class="pm-nl" aria-hidden="true">{_side(lo, names, "lo", cap)}</span><span class="pm-ax">{"".join(dots)}</span>'
            f'<span class="pm-nh" aria-hidden="true">{_side(hi, names, "hi", cap)}</span><span class="pm-nv">{"".join(_dot(c) for c in rest)}</span>'), k


def map_html(cards: list[dict], l2: list[dict], k: dict) -> str:
    """总图：一级分段、每个二级一行（同名的二级并成一行）。整张图只占一个 Tab 停留点（lib.js）。"""
    idx = l1_index(l2)
    tree: dict[str, OrderedDict] = OrderedDict()
    for g, cs in groups(cards, l2):
        tree.setdefault(g["l1"], OrderedDict()).setdefault(g["l2"], [g["code"], []])[1].extend(cs)
    n_ext = sum(1 for c in cards if fact_of(c).get("hot"))
    cap = 1 if n_ext > MANY else MAX_NAMES
    out = []
    for l1, rows in tree.items():
        rs = []
        for i, (name, (code, cs)) in enumerate(rows.items()):
            html, n = row_html(cs, cap)
            y = i - (len(rows) - 1) / 2   # 手机上一个一级只有一条，几个二级上下错开
            st = ";".join([f"--i:{y:g}"] * (y != 0) + [f"--k:{n}"] * (n > 2))
            rs.append(f'<div class="pm-r" data-g="{E(code)}"{f" style={st}" if st else ""}>'
                      f'<a class="pm-l2" href="#lib-g-{E(code)}" data-jump="{E(code)}" tabindex="-1">{E(name)}<i>{len(cs)}</i></a>{html}</div>')
        n1 = sum(len(cs) for _, cs in rows.values())
        out.append(f'<div class="pm-g" {l1_var(idx, l1)}><p class="pm-l1">{E(l1)}<i>{n1}</i></p><div class="pm-rs">{"".join(rs)}</div></div>')
    e = [x * 100 for x in EV.EDGES] + [100]
    ax = "".join(f'<i style="left:{x:g}%"{" class=pm-e" if j in (1, len(e) - 2) else ""}>{x:g}</i>' for j, x in enumerate(e))
    thin = any(fact_of(c).get("hot") == "thin" for c in cards)
    fetching = any(c["status"] == "fetching" for c in cards)
    lab, na, re_ = (any(p(c) for c in cards) for p in (lambda c: not c["pending"] and c["pos"] is None, lambda c: c["pending"], lambda c: c["reuse"]))
    lg = ['<span><i class="pm-s"></i>一个指标</span>', '<span><i class="pm-s pm-hot"></i>极端档</span>']
    lg += ['<span><i class="pm-s pm-thin"></i>样本少</span>'] if thin else []
    lg += ['<span><i class="pm-s pm-re"></i>同 = 与另一处是同一指标</span>'] if re_ else []
    lg += ['<span><i class="pm-s pm-lab"></i>取值类，无分位</span>'] if lab else []
    lg += [f'<span><i class="pm-s pm-na"></i>待接入{" · 补抓中" if fetching else ""}</span>'] if na else []
    return (f'<figure class="pm" aria-labelledby="pm-h"><figcaption id="pm-h" class="sr">总图：{len(cards)} 个指标各自的分位，按二级排列</figcaption>'
            f'<div class="pm-h" aria-hidden="true"><span class="pm-hl">低端 <b data-lo>{k["hot_lo"]}</b></span><span class="pm-axn">{ax}</span>'
            f'<span class="pm-hh">高端 <b data-hi>{k["hot_hi"]}</b></span><span class="pm-hv">无分位</span></div>'
            f'<div class="pm-b" role="group" aria-label="分位总图，{len(cards)} 个指标，方向键移动，Enter 打开">{"".join(out)}</div>'
            f'<p class="pm-lg" aria-hidden="true">{"".join(lg)}</p></figure>')


# ---------------------------------------------------------------------- 清单
def fact_text(f: dict, h: int, no_eval: bool = False) -> str:
    """一条短事实：「20日后涨 71% · 平时 53% · 6 次」。没有统计时写「—」，不做统计的写「不做统计」。"""
    if no_eval:
        return "不做统计"
    if not f or f.get("k") is None or f.get("win") is None:
        return "—"
    return f"{h}日后涨 {f['win']}% · 平时 {f['base']}% · {f['ep']} 次"


def pips(n: int) -> str:
    n = int(n or 0)
    # title：鼠标悬停也看得到星数（12-09 L14）；依据在详情「常规理解与历史证据」里
    return (f'<span class="pips" role="img" aria-label="证据 {n} 星（共 3 星）" title="证据 {n} 星（共 3 星）· 依据见详情">'
            + "".join(f'<i{" class=on" if i < n else ""}></i>' for i in range(3)) + "</span>")


def lolly(win: int, base: int) -> tuple[float, float, float]:
    """「这一档对平时」的小尺：中线是平时；返回（点、横线起点、横线长）占宽度的百分比。左右各 LO_SPAN 个百分点，超出停在边上。"""
    x = 50 + max(-LO_SPAN, min(LO_SPAN, win - base)) / LO_SPAN * 46
    return x, min(50, x), abs(x - 50)


def fact_html(f: dict, h: int, no_eval: bool = False) -> str:
    """清单里的上涨概率：小尺 + 这一档 / 平时 / 次数三个数。读屏听完整的一句。与 lib.js 的 factHtml 同一套写法。"""
    t = fact_text(f, h, no_eval)
    if no_eval or t == "—":
        return f'<span class="lc-f lc-f0" data-fact>{t}</span>'
    x, a, w = lolly(f["win"], f["base"])
    few = "" if (f["ep"] or 0) >= EV.MIN_EP else " few"
    return (f'<span class="lc-f{few}" data-fact title="{t}"><span class="sr">{t}</span><i class="lc-lo" aria-hidden="true" style="--x:{x:.1f}%;--a:{a:.1f}%;--w:{w:.1f}%"></i>'
            f'<span aria-hidden="true"><b>{f["win"]}</b><em>{f["base"]}</em><u>{f["ep"]} 次</u></span></span>')


def spark(vals: list, cut: bool = False) -> str:
    """近 250 个交易日的小线：一天一格的相对坐标路径，横向拉伸到列宽，线宽不跟着变（vector-effect）。缺数据处断开，不当 0 画。
    cut：读数会冲到几万又翻负的（微盘PE），超出 fence 的压在上下边上。"""
    v = [None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x) for x in vals]
    if cut and (w := fence(v)):
        v = [None if x is None else min(max(x, w[0]), w[1]) for x in v]
    ok = [x for x in v if x is not None]
    if len(ok) < 2:
        return '<svg class="lc-sp" viewBox="0 0 1 40" aria-hidden="true"></svg>'
    a, b = min(ok), max(ok)
    y = lambda x: 20 if b - a < 1e-12 else round(4 + (1 - (x - a) / (b - a)) * 32)  # noqa: E731
    d, run, prev = [], [], None
    for i, x in enumerate([*v, None]):
        if x is None:
            if prev is not None:
                d.append(("l" + " ".join(run)) if run else "h0")
            run, prev = [], None
        elif prev is None:
            prev = y(x)
            d.append(f"M{i} {prev}")
        else:
            q = y(x) - prev
            run.append(f"1{q}" if q < 0 else f"1 {q}")
            prev += q
    end = "" if v[-1] is None else f'<path class="e" d="M{len(v) - 1} {y(v[-1])}h0"/>'
    return f'<svg class="lc-sp" viewBox="0 0 {len(v) - 1} 40" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="{"".join(d)}"/>{end}</svg>'


def tags(card: dict, f: dict) -> str:
    """防误读标签：虚线框 = 要打折扣看（替代口径、部分覆盖、数据到、读数不同、方向存疑、样本少），实线框 = 说明。"""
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
    if f and f.get("win") is not None and (f.get("ep") or 0) < EV.MIN_EP:
        t.append('<span class="lb-t lb-tq" data-few>样本少</span>')
    return f'<span class="lc-tags">{"".join(t)}</span>'


def card_html(c: dict, l1: int, b: int) -> str:
    """清单的一行。开脚本时点一行就地展开详情；不开脚本时行下面有可展开的公式。"""
    code, f = c["code"], fact_of(c)
    attrs = (f'id="lib/{E(code)}" class="lc{" lc-pend" if c["pending"] else ""}{" is-hot" if c["hot"] == "hot" else ""}" '
             f'data-code="{E(code)}" data-src="{E(c["src"])}" data-g="{E(c["l2_code"])}" data-dim="{E(c["dim"])}" data-l1="{E(c["l1"])}" '
             f'data-st="{E(c["status"])}" data-reuse="{1 if c["reuse"] else 0}" data-b="{b}" style="--l1:var(--l1-{l1})"')
    head = (f'<span class="lc-t"><span class="lc-n">{E(c["name"])}</span>{tags(c, f)}</span>'
            f'<span class="lc-w"><span class="lc-g">{E(c["l2"])}</span><span class="lc-c">{E(code)}</span></span>')
    way = f'<span class="lb-td" title="{E(c["dir"])}">{E(c["dir"])}</span>'
    x = (f'<details class="lc-x"><summary>公式</summary><p class="fx">{E(c["formula"])}</p><p>{E(c["formula_text"])}</p></details>')
    if c["pending"]:
        miss = (c.get("note") or "").split("，")[0].split("；")[0]
        body = f'{head}<span class="lc-miss"><span class="tier tier-na">{na_text(c)}</span>{E(miss)}</span>{way}'
        return f'<li {attrs}><a class="lc-a" href="#lib/{E(code)}">{body}{icon("chevron", "ic lc-o")}</a>{x}</li>'
    if c["kind"] == "label" or c["unit"] == "label":
        val = f'<span class="tier-v" data-tier>{E(c["value"])}</span>'
    else:
        val = f'<b class="lc-v">{E(c["value"])}</b>'
    if c["pos"] is None:
        mid = '<span class="lc-p"></span><span class="lsc lsc-0"></span>'
    else:
        q = num(c["pos"] * 100, 1)
        # 三个读数本身就是 0–100% 的指标没有另算分位，直接按读数放（与总图、总览同一处理），悬停写明
        ptxt = f'<span class="sr">分位 </span>{q}' if c.get("pct") is not None else f'<span title="读数本身是 0–100%，直接按读数放">{q}</span>'
        mid = f'<span class="lc-p">{ptxt}</span><span class="lsc" aria-hidden="true"><i style="left:{min(max(c["pos"], 0), 1) * 100:.2f}%"></i></span>'
    body = (f'{head}{val}{mid}{spark(c["spark"], c["src"] in SIGNED_PE)}{fact_html(f, DEFAULT[1], c.get("no_eval"))}'
            f'{"<span class=pips></span>" if c.get("no_eval") else pips(f.get("stars"))}{way}')
    return f'<li {attrs}><a class="lc-a" href="#lib/{E(code)}">{body}{icon("chevron", "ic lc-o")}</a>{x}</li>'


def head_html() -> str:
    """清单的列名，吸在工具条下面。每行自己读得出是什么数，列名不再读一遍。"""
    e = [x * 100 for x in EV.EDGES] + [100]
    ax = "".join(f'<i style="left:{x:g}%">{x:g}</i>' for j, x in enumerate(e) if j in (0, 2, 3, 4, 5, len(e) - 1))
    return ('<div class="lh" aria-hidden="true"><span>指标</span><span class="lh-w"></span><span class="lh-r">读数</span><span class="lh-r">分位</span>'
            f'<span class="lh-ax">{ax}</span><span class="lh-sp">近 250 日<small>各自缩放</small></span><span class="lh-f"><i class="lh-fg"><span data-lh-h>{DEFAULT[1]}</span> 日后上涨 %</i>'
            '<i class="lh-lo">比平时</i><b>这一档</b><em>平时</em><u>次数</u></span><span class="lh-e">证据</span><span>方向</span></div>')


def band_count(cs: list[dict]) -> str:
    n, r = sum(1 for c in cs if not c["reuse"]), sum(1 for c in cs if c["reuse"])
    return f"{n} 个" + (f" + 复用 {r}" if r else "")


def grid_html(cards: list[dict], l2: list[dict]) -> str:
    """清单：先是按极端程度排好的五段（默认显示，145 行都在这里）；后面是按二级分的空组（一级 .lb-l1 > 二级 .lb-g），切到「按二级」时 lib.js 把行搬过去。"""
    idx = l1_index(l2)
    flat = []
    for i, cs in enumerate(by_extreme(cards)):
        if not cs:
            continue
        rows = "".join(card_html(c, idx[c["l1"]], i) for c in cs)
        flat.append(f'<div class="lb-bd" data-b="{i}" role="group" aria-labelledby="lb-bd-{i}"><h3 class="lb-bh" id="lb-bd-{i}">{band_name(i)}'
                    f'<span class="lb-bn" data-tot="{len(cs)}">{band_count(cs)}</span></h3><ol class="lb-cards" role="list">{rows}</ol></div>')
    by_l1: dict[str, list] = OrderedDict()
    for g, cs in groups(cards, l2):
        by_l1.setdefault(g["l1"], []).append((g, cs))
    out = []
    for l1, gs in by_l1.items():
        i, blocks = idx[l1], []
        for g, cs in gs:
            n_re = sum(1 for c in cs if c["reuse"])
            cnt = f'{len(cs)} 个' + (f'（复用 {n_re}）' if n_re else "")
            note = tip(E(g["note"]), f'{g["code"]} 框架备注') if g.get("note") else ""
            head = (f'<div class="lb-gh" id="lib-g-{E(g["code"])}" data-g="{E(g["code"])}" tabindex="-1">'
                    f'<p class="lb-gp sr">{E(g["dim"])} · {E(g["l1"])}</p>'
                    f'<h4 id="lgh-{E(g["code"])}">{E(g["l2"])}<span class="lb-gc">{E(g["code"])}</span></h4>{note}'
                    f'<p class="lb-gn" data-tot="{len(cs)}">{cnt}</p></div>')   # 筛选时 lib.js 改写成「剩几 / 共几 个」，不筛选时恢复原文
            blocks.append(f'<section class="lb-g" aria-labelledby="lgh-{E(g["code"])}" data-g="{E(g["code"])}">{head}<ol class="lb-cards" role="list"></ol></section>')
        n = sum(len(cs) for _, cs in gs)
        out.append(f'<section class="lb-l1" data-l1="{E(l1)}" {l1_var(idx, l1)} aria-labelledby="lb-l1-{i}">'
                   f'<h3 class="lb-l1h" id="lb-l1-{i}">{E(l1)}<span class="lb-l1n">{n} 个</span></h3>{"".join(blocks)}</section>')
    # 整张清单只占一个 Tab 停留点（lib.js 的 rove）：读屏进来时先听到怎么操作（L3）
    return (f'{head_html()}<div class="lb-grid" id="lib-grid" role="group" aria-label="指标清单" aria-describedby="lib-grid-h">'
            f'<div class="lb-flat">{"".join(flat)}</div>{"".join(out)}</div>'
            '<p id="lib-grid-h" class="sr">上下方向键换行，Enter 展开或收起详情，展开后左右方向键换上一个、下一个</p>')
