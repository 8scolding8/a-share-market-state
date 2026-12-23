"""03 依据与验证 · 状态矩阵（第三版，2026-12-23）：九格各占多少时间，之后怎么走。

版面从上到下：
1. 一排答案：待得最久和最少的格；20 日后均值前后两段都涨、都跌、方向相反、有一段持平的各是哪几格。
2. 九格矩阵（九格等大、同一横轴）：每格写占比（可切换成后段的收益或胜率）和前段 / 后段 20 日后收益的对开分布；
   格与格之间写互相切换的次数。右边是选中那一格的结论和前后段对照表。
3. 选中格的分布大图、按确认与否分开的分布、切出去向，通栏排在矩阵下面。
图都是生成器画好的静态 SVG，不开脚本时九格详情依次全部显示。
数字全部取自评估结果（ev）、模型的判定序列和 payload.distributions；切换次数的数法与 evaluate.transition_matrix 相同，只是取全部历史。
"""
from __future__ import annotations

import numpy as np

from ..model import CIRCLED, SEMANTIC, cell_levels, cell_no, label, neutral_name
from .charts import TEMP_NAME, TREND_NAME
from .fmt import E, isnan, num, pct, ret_cls, table, tip
from .icons import icon, trend_mark
from .overview import big
from .payload import distributions, override_transitions
from .views import REV_EPS, SMALL_TAG, TBD_ITEM, reversed_sign, run_length, small_groups, tbd, today_group_prefix, today_status, view_header

SEGS = ("前段", "后段")
SIGN_NAME = (("up", "两段都涨"), ("dn", "两段都跌"), ("rev", "前后段反向"), ("flat", "有一段持平"), ("na", "缺数据"))


# ---------------------------------------------------------------------- 只数模型已有的判定
def switches(o) -> tuple[np.ndarray, np.ndarray]:
    """(切换次数, 其中当天或前一天带 override 的次数)，9 × 9，行 = 切出格、列 = 切入格，全部历史。"""
    c = o["cell"].astype(int).to_numpy()
    ov = o["override"].fillna("").to_numpy() != ""
    n, k = np.zeros((9, 9), int), np.zeros((9, 9), int)
    for i in np.nonzero(c[1:] != c[:-1])[0] + 1:
        n[c[i - 1] - 1, c[i] - 1] += 1
        k[c[i - 1] - 1, c[i] - 1] += int(ov[i] or ov[i - 1])
    return n, k


def adjacent(a: int, b: int) -> bool:
    """两格在矩阵上共用一条边。"""
    (r0, k0), (r1, k1) = divmod(a - 1, 3), divmod(b - 1, 3)
    return abs(r0 - r1) + abs(k0 - k1) == 1


def both_signs(x, y) -> str:
    """前段、后段的均值合起来看：up 都涨、dn 都跌、rev 方向相反、flat 有一段持平、na 缺一段。「持平」的门槛同收益着色（REV_EPS）。"""
    if isnan(x) or isnan(y):
        return "na"
    if abs(x) < REV_EPS or abs(y) < REV_EPS:
        return "flat"
    return "rev" if reversed_sign(x, y) else "up" if x > 0 else "dn"


# ---------------------------------------------------------------------- 对开分布：上半一组、下半一组，横轴同为 20 日后收益
def _peak(h) -> float:
    n = sum(h)
    return max(h) / n if n else 0.0


def half_path(h, top: float, up: bool) -> str:
    """一组的台阶轮廓，横向一格一个单位，纵向 0 ~ 100（= top 的占比），沿零线闭合。一天都没有时返回空串。"""
    n = sum(h)
    idx = [i for i, v in enumerate(h) if v]
    if not n or not idx or top <= 0:
        return ""
    a, b = idx[0], idx[-1]
    s = -1 if up else 1
    p = [f"M{a} 0"] + [f"V{s * min(h[i] / n / top, 1) * 100:.1f}H{i + 1}" for i in range(a, b + 1)]
    return "".join(p) + "V0Z"


def bin_x(d: dict, v: float) -> float:
    """收益 v 在横轴上的位置（单位：格）。"""
    return min(max((v - d["lo"]) / d["step"], 0), d["n"])


def mirror(d: dict, up, dn, top_u: float, top_d: float, mean_u=None, mean_d=None, few_u=False, few_d=False, grid=()) -> str:
    """对开分布的 SVG（拉伸填满容器，线宽不跟着变）：上半空心、下半实心；样本少的一组虚线空心；零线一条，均值各一道短竖线。"""
    n = d["n"]
    s = [f'<line class="g" x1="{bin_x(d, g):.2f}" x2="{bin_x(d, g):.2f}" y1="-100" y2="100"/>' for g in grid]
    for h, top, is_up, few in ((dn, top_d, False, few_d), (up, top_u, True, few_u)):
        p = half_path(h, top, is_up)
        if p:
            s.append(f'<path class="{"u" if is_up else "b"}{" few" if few else ""}" d="{p}"/>')
    z = bin_x(d, 0.0)
    s.append(f'<line class="z" x1="{z:.2f}" x2="{z:.2f}" y1="-100" y2="100"/><line class="a" x1="0" x2="{n}" y1="0" y2="0"/>')
    for v, y in ((mean_u, -100), (mean_d, 100)):   # 均值画在外沿，不压住柱子；离零线多远一眼可比
        if not isnan(v):
            s.append(f'<line class="m" x1="{bin_x(d, v):.2f}" x2="{bin_x(d, v):.2f}" y1="{y * .55:g}" y2="{y}"/>')
    return f'<svg class="gx-s" viewBox="0 -100 {n} 200" preserveAspectRatio="none" aria-hidden="true" focusable="false">{"".join(s)}</svg>'


def x_ticks(d: dict, every: float) -> list[float]:
    """横轴刻度：every 的整数倍，落在范围里面的那些（两头留出半个字，不写在边上）。"""
    lo, hi = d["lo"], d["lo"] + d["n"] * d["step"]
    k = np.arange(np.ceil(lo / every), np.floor(hi / every) + 1)
    return [float(round(v * every, 6)) for v in k if lo + 0.04 <= v * every <= hi - 0.04]


def _tick_cls(v: float) -> str:
    """窄处少写几个刻度：o = 十的奇数倍，w = 正负二十。"""
    k = round(abs(v) * 10)
    return " class=o" if k % 2 else " class=w" if k == 2 else ""


def x_axis(d: dict, ticks) -> str:
    return "".join(f'<span style="left:{bin_x(d, v) / d["n"] * 100:.2f}%"{_tick_cls(v)}>{pct(v, 0, True)}</span>' for v in ticks)


# ---------------------------------------------------------------------- 1. 一排答案
def answer(share, days, a, b, tr, te) -> str:
    n = {c: int(days.get(c, 0)) for c in range(1, 10)}

    def most(v, name):
        cs = [c for c in n if n[c] == v]
        nm = f'<span class="gx-an-n">{big(neutral_name(cs[0]))}</span>' if len(cs) == 1 else ""
        return (f'<div><dt>{name}</dt><dd>{_dots(cs)}{nm}<b>{pct(float(share.get(cs[0], 0)), 0)}</b></dd></div>')
    grp: dict = {}
    for c in range(1, 10):
        grp.setdefault(both_signs(a[c]["mean20"], b[c]["mean20"]), []).append(c)
    why = (f"每格取 20 日后等权全A 的平均收益，前段 {tr[0][:7]} ~ {tr[1][:7]}、后段 {te[0][:7]} ~ {te[1][:7]} 各算一次，看两次的正负。"
           f"绝对值不到 {pct(REV_EPS, 2)} 算持平。只看方向，不看大小；下面写的是这一组里天数最少的那一段。")
    out = [most(max(n.values()), "待得最久"), most(min(n.values()), "待得最少")]
    first = True
    for k, name in SIGN_NAME:
        if k in grp:
            t = f'20 日后{name}{tip(E(why), "两段都涨、反向怎么算")}' if first else name
            # 归纳只看方向，样本多少写在下面：这一组里 20 日后收益天数最少的那一段
            m, c, s = min((int(x[c]["n20"]), c, s) for c in grp[k] for x, s in ((a, SEGS[0]), (b, SEGS[1])))
            out.append(f'<div class="gx-an-{k}"><dt>{t}</dt><dd>{_dots(grp[k])}</dd><dd class="gx-an-s">最少：{CIRCLED[c - 1]} {s} {m} 天</dd></div>')
            first = False
    return f'<dl class="gx-an" aria-label="九格的答案">{"".join(out)}</dl>'


def _dots(cs) -> str:
    return "".join(f'<a href="#grid-c{c}" title="{E(neutral_name(c))}">{CIRCLED[c - 1]}</a>' for c in cs)


# ---------------------------------------------------------------------- 2. 九格矩阵
def _arrow(n: int, mx: int, way: str) -> str:
    """一支箭头，线宽随次数变；0 次只留一条细虚线。way：r / l / d / u。"""
    long, wide = (30, 14) if way in "rl" else (20, 14)
    m = wide / 2
    if n <= 0 or mx <= 0:
        pts, cls = [(0, m), (long, m)], ' class="no"'
    else:
        w = (1.2 + 5 * n / mx) / 2
        h, g = min(w + 3, m), 6
        pts, cls = [(0, m - w), (long - g, m - w), (long - g, m - h), (long, m), (long - g, m + h), (long - g, m + w), (0, m + w)], ""
    if way in "lu":
        pts = [(long - x, y) for x, y in pts]
    if way in "du":
        pts = [(y, x) for x, y in pts]
    vb = f"0 0 {long} {wide}" if way in "rl" else f"0 0 {wide} {long}"
    d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + ("" if cls else "Z")
    return f'<svg class="gx-ar gx-ar-{way}" viewBox="{vb}" aria-hidden="true" focusable="false"><path{cls} d="{d}"/></svg>'


def door(n, mx: int, a: int, b: int) -> str:
    """相邻两格之间：来回各多少次。a 在左（上），b 在右（下）。读屏在详情的「切出去向」里读同一组数，这里不重复。"""
    x, y = int(n[a - 1, b - 1]), int(n[b - 1, a - 1])
    flat = b - a == 1
    (r0, k0) = divmod(a - 1, 3)
    pos = f"--r:{2 + 2 * r0};--c:{3 + 2 * k0}" if flat else f"--r:{3 + 2 * r0};--c:{2 + 2 * k0}"
    f, g = ("r", "l") if flat else ("d", "u")
    t = f"{CIRCLED[a - 1]} → {CIRCLED[b - 1]} {x} 次 · {CIRCLED[b - 1]} → {CIRCLED[a - 1]} {y} 次（全部历史）"
    return (f'<span class="gx-dr gx-{"v" if flat else "h"}" data-a="{a}" data-b="{b}" style="{pos}" title="{t}" aria-hidden="true">'
            f'<b{"" if x else " class=no"}>{x}</b>{_arrow(x, mx, f)}{_arrow(y, mx, g)}<b{"" if y else " class=no"}>{y}</b></span>')


def jumps(n) -> str:
    """不相邻的两格之间直接跳过去的次数：合计，再列最多的几对（来回合在一起）。"""
    pairs = {(a, b): int(n[a - 1, b - 1] + n[b - 1, a - 1]) for a in range(1, 10) for b in range(a + 1, 10) if not adjacent(a, b)}
    tot, far = int(n.sum()), sum(pairs.values())
    top = [kv for kv in sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0])) if kv[1]][:3]
    rest = far - sum(v for _, v in top)
    li = "".join(f"<li>{CIRCLED[a - 1]} ⇄ {CIRCLED[b - 1]}<b>{v}</b></li>" for (a, b), v in top) + (f"<li>其余<b>{rest}</b></li>" if rest else "")
    why = ("格与格之间的数字是互相切换的次数：箭头指向切入的那一格，线越粗次数越多。按模型每天的判定数，相邻两天的格不同算一次，取全部历史。"
           "趋势档或温度档一天之内可以跨过中间一档，override 也会直接改格，所以有不相邻的两格直接切换。"
           "选中格的「切出去向」把每个去向都列出来，前段和后段另外各数一次。")
    return (f'<div class="gx-jp"><p>切换 <b>{tot}</b> 次<span class="gx-jp-s">全部历史</span>{tip(E(why), "切换次数怎么数")}</p>'
            f'<p>相邻 <b>{tot - far}</b></p><p>不相邻 <b>{far}</b></p>' + (f'<ul aria-label="不相邻的切换">{li}</ul>' if far else "") + "</div>")


def cell_html(ctx, c: int, x: dict) -> str:
    """一格：编号、中性名、语义名、最大的那个数（随指标切换）、对开分布、防误读标签、占比细条。"""
    a, b, d, sh, dy = x["a"][c], x["b"][c], x["d"], float(x["share"].get(c, 0)), int(x["days"].get(c, 0))
    st, cur = x["st"], c == ctx.c
    m20, a20, w20, m5 = b["mean20"], a["mean20"], b["win20"], b["mean5"]
    rev = reversed_sign(a20, m20)
    cf = c in (3, 9)
    aria = (f"{label(c)}，" + (f"语义名须经方案 3.3 二次确认（确认后为「{SEMANTIC[c]}」）" if cf else f"语义名「{SEMANTIC[c]}」")
            + f"，历史占比 {pct(sh, 0)}（{dy} 天），后段之后 20 日 {pct(m20, 1, True)}" + ("（样本含经确认日）" if cf else "")
            + f"，前段 {pct(a20, 1, True)}" + ("，前后段方向相反" if rev else "")
            + ("，截止日所在格" + (f"，{st}" if st else "") if cur else ""))
    badge = (f'<span class="tag-now{" is-wait" if st == "未确认" else ""}"><span>截止日</span>' + (f'<span class="tn-st">{E(st)}</span>' if st else "") + "</span>") if cur else ""
    sem = (f'<span class="tag-q">须确认</span><span class="sem-cond">{E(SEMANTIC[c])}</span>' if cf else E(SEMANTIC[c]))
    mv = "".join(f'<span class="mv mv-{k}"><b{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{v}</b><span class="d">{t}</span></span>' for k, v, cls, t in (
        ("share", pct(sh, 0), "", f"{dy} 天"),
        ("m20", pct(m20, 1, True), ret_cls(m20, REV_EPS), "后段 20 日后"),
        ("w20", pct(w20, 0), "", "后段 20 日胜率"),
        ("m5", pct(m5, 1, True), ret_cls(m5, REV_EPS), "后段 5 日后")))
    h = d["cells"][str(c)]
    svg = mirror(d, h["前段"], h["后段"], x["top"], x["top"], a20, m20, grid=x["grid"])
    lab = "".join(f'<span class="gx-l{k}">{s}<b{f" class={chr(34)}{ret_cls(v, REV_EPS)}{chr(34)}" if ret_cls(v, REV_EPS) else ""}>{pct(v, 1, True)}</b></span>'
                  for k, s, v in (("u", "前段", a20), ("d", "后段", m20)))
    tags = ('<span class="tag-q">前后段反向</span>' if rev else "") + ('<span class="tag-q">样本含经确认日</span>' if cf else "")
    r, k = divmod(c - 1, 3)
    now = f' now{" wait" if st == "未确认" else ""}' if cur else ""
    return (f'<button type="button" class="mc{now}" id="grid-c{c}" data-cell="{c}" role="radio" aria-controls="mx-detail" style="--r:{2 + 2 * r};--c:{2 + 2 * k}" '
            f'aria-checked="{"true" if cur else "false"}" tabindex="{0 if cur else -1}" aria-label="{E(aria)}">{badge}'
            f'<span class="mc-top"><span class="mc-no">{CIRCLED[c - 1]}</span><span class="mc-nm">{E(neutral_name(c))}</span></span>'
            f'<span class="mc-sem">{sem}</span><span class="mc-st">{mv}</span>'
            f'<span class="gx-d">{svg}{lab}</span><span class="gx-tg">{tags}</span>'
            f'<span class="mc-bar" aria-hidden="true"><i style="width:{sh / x["smax"] * 100:.0f}%"></i></span></button>')


def matrix(ctx, x: dict) -> str:
    """九格、行头列头、格间的切换次数、最下面一行共用的横轴。"""
    tl0, ml0 = cell_levels(ctx.c)
    out = ['<span class="gx-cr" aria-hidden="true"></span>']
    for m in (0, 1, 2):
        out.append(f'<span class="mx-ch{" now" if m == ml0 else ""}" style="--r:1;--c:{2 + 2 * m}"><span class="bl"><i class="tp-d tp-{m}" aria-hidden="true"></i>{TEMP_NAME[m]}</span>'
                   f'<span class="mx-rg">{x["mrange"][m]}</span></span>')
    for t in (2, 1, 0):
        r = 2 + 2 * (2 - t)
        out.append(f'<span class="mx-rh{" now" if t == tl0 else ""}" style="--r:{r};--c:1"><span class="bl">{trend_mark(t)}{TREND_NAME[t]}</span><span class="mx-rg">{x["trange"][t]}</span></span>')
        for m in (0, 1, 2):
            c = cell_no(t, m)
            out.append(cell_html(ctx, c, x))
            if m < 2:
                out.append(door(x["n"], x["nmx"], c, c + 1))
        if t:
            out += [door(x["n"], x["nmx"], c, c + 3) for c in (cell_no(t, m) for m in (0, 1, 2))]
    ax = x_axis(x["d"], x["grid"] + [0.0])
    out += [f'<span class="gx-ax" style="--r:7;--c:{2 + 2 * m}" aria-hidden="true">{ax}</span>' for m in (0, 1, 2)]
    return f'<div class="mx" role="radiogroup" aria-label="3×3 状态矩阵，选一格看详情">{"".join(out)}</div>'


def legend(x: dict, tr, te) -> str:
    st = x["st"]
    sw = ('<svg class="gx-k" viewBox="0 0 18 10" aria-hidden="true" focusable="false"><path class="{}" d="M1 9V6H5V2H9V1H13V5H17V9Z"/></svg>')
    box = f'<i class="gx-kb{" wait" if st == "未确认" else ""}"></i>截止日' + (f"，{E(st)}" if st else "")
    t20 = f"处在该格时，之后 20 个交易日等权全A 的收益，每 {pct(x['d']['step'], 0)} 一格，两段各自按占比画，九格同一把横尺、同一个纵轴，上限 {pct(x["top"], 0)}。短竖线是均值，长竖线是 0。红涨绿跌只写在数字上。"
    rev = f"前段（{tr[0][:7]} ~ {tr[1][:7]}）与后段（{te[0][:7]} ~ {te[1][:7]}）的 20 日后均值方向相反，两段都超过 ±{pct(REV_EPS, 2)}。"
    inc = "③ ⑨ 的后段里既有未确认的日子，也有经确认的日子，两种合在一起算。按确认与否分开的数在选中格的详情里。"
    return ('<div class="gx-lg">'
            f'<span>{sw.format("u")}前段 {tr[0][:7]} ~ {tr[1][:7]}</span><span>{sw.format("b")}后段 {te[0][:7]} ~ {te[1][:7]}</span>'
            f'<span><i class="gx-km"></i>20 日后均值 · 纵轴上限 {pct(x["top"], 0)}{tip(E(t20), "格里的分布怎么看")}</span>'
            f'<span>{box}</span><span><span class="mc-bar" aria-hidden="true"><i></i></span>历史占比（相对占比最大的格）</span>'
            f'<span><span class="tag-q">前后段反向</span>{tip(E(rev), "前后段反向是什么")}</span>'
            f'<span><span class="tag-q">样本含经确认日</span>{tip(E(inc), "样本含经确认日是什么")}</span></div>')


# ---------------------------------------------------------------------- 3. 选中的一格
def verdict(ctx, c: int, x: dict, asof) -> str:
    """右栏：格名、语义名、范围、截止日状态、前后段对照表。"""
    a, b, tr, te, st = x["a"][c], x["b"][c], x["tr"], x["te"], x["st"]
    tl, ml = cell_levels(c)
    cf = c in (3, 9)
    if cf:
        rule = f"经方案 3.3 二次确认或 override 后，才用语义名「{SEMANTIC[c]}」。"
        sem = f'<p class="md-sem"><span class="tag-q">须确认</span>语义名「{E(SEMANTIC[c])}」{tip(E(rule), "语义名什么时候生效")}</p>'
    else:
        sem = f'<p class="md-sem">语义名「{E(SEMANTIC[c])}」</p>'
    if c == ctx.c:
        run = run_length(ctx.o, c)
        cfk = "pan_aux" if c == 9 else "hot_cf"
        wait = st == "未确认"
        long = (f"截止日 {asof} 在此格，已连续 {run} 个交易日" + (f"；{E(st)}" + ("，按中性名显示" if wait else "") if st else "")
                + (f'。没有 override 时的确认口径<a class="lk" href="#tbd-{TBD_ITEM[cfk]}">待经理确认（第 {TBD_ITEM[cfk]} 条）</a>。' if wait else "。"))
        now = (f'<p class="md-now"><span class="gx-nw">截止日 {asof} · 连续 {run} 个交易日</span>' + (f'<span class="md-st{"" if wait else " is-ok"}">{E(st)}</span>' if st else "")
               + (tbd(cfk) if wait else "") + tip(long, "截止日这一格的状态") + "</p>")
    else:
        now = f'<p class="md-back"><a class="lk" href="#grid-c{ctx.c}">{icon("arrow")}回到截止日格 {CIRCLED[ctx.c - 1]}</a></p>'
    rows = [["天数", (str(a["days"]), ""), (str(b["days"]), "")]]
    rows += [[nm, (pct(a[k], 2, True), ret_cls(a[k])), (pct(b[k], 2, True), ret_cls(b[k]))] for nm, k in (("5 日后均值", "mean5"), ("20 日后均值", "mean20"))]
    rows.append(["20 日胜率", (pct(a["win20"], 0), ""), (pct(b["win20"], 0), "")])
    t = table(["", f"前段\n{tr[0][:7]} ~ {tr[1][:7]}", f"后段\n{te[0][:7]} ~ {te[1][:7]}"], rows, num_cols=(1, 2), cls="gx-t gx-tv", first_sticky=False,
              label=f"{CIRCLED[c - 1]} 前段与后段对照", blank_head="指标")
    tags = '<span class="tag-q">前后段反向</span>' if reversed_sign(a["mean20"], b["mean20"]) else ""
    if cf:
        inc = f"上表后段的 {b['days']} 天里含经确认的日子。确认与否分开看「按确认与否分开」一栏，那里是全样本口径，与上表的前后段口径不同。"
        tags += f'<span class="tag-q">后段含经确认日</span>{tip(E(inc), "后段含经确认日")}'
    return (f'<div class="md-a"><div class="gx-v1"><h3 id="md-h{c}" class="md-h"><span class="mc-no">{CIRCLED[c - 1]}</span><span>{big(neutral_name(c))}</span></h3>{sem}'
            f'<dl class="gx-f"><div><dt>历史占比</dt><dd>{pct(float(x["share"].get(c, 0)), 0)}<small>{int(x["days"].get(c, 0))} 天</small></dd></div>'
            f'<div><dt>趋势分</dt><dd>{trend_mark(tl)}{TREND_NAME[tl]}<small>{x["trange"][tl]}</small></dd></div>'
            f'<div><dt>温度分</dt><dd><i class="tp-d tp-{ml}" aria-hidden="true"></i>{TEMP_NAME[ml]}<small>{x["mrange"][ml]}</small></dd></div></dl>'
            f'{now}<p class="md-tl ec-only"><a class="lk" href="#timeline" data-tl-cell="{c}">{icon("arrow")}在时间线上标出这一格的日子</a></p></div><div class="gx-v2"><h4 class="md-h4">之后的等权全A 收益<span class="st-s">日度重叠，只作参考</span></h4>{t}'
            + (f'<p class="md-tag">{tags}</p>' if tags else "") + "</div></div>")


def _half_lab(cls: str, name: str, sub: str, n, mean, median, few=False) -> str:
    return (f'<div class="gx-hl gx-hl-{cls}"><p class="gx-hl-n"><b>{name}</b>{SMALL_TAG if few else ""}{f"<span>{sub}</span>" if sub else ""}</p>'
            f'<p><span>均值</span><b class="{ret_cls(mean)}">{pct(mean, 2, True)}</b></p>'
            + (f'<p><span>中位数</span><b class="{ret_cls(median)}">{pct(median, 2, True)}</b></p>' if median is not False else "")
            + f'<p><span>有 20 日后收益</span><b>{n} 天</b></p></div>')


def big_dist(d: dict, up, dn, names, labs, tops, means, few=(False, False), say: str = "", ids=("", "")) -> str:
    """分布大图：左边两组各自的读数，右边对开分布；指到哪一格，旁边写这一格的范围和两组各占多少（app.js）。"""
    ticks = x_ticks(d, .1)
    lo, st = round(d["lo"] * 100), round(d["step"] * 100)
    ys = "".join(f'<span style="top:{q}%">{pct(t, 0)}</span>' for q, t in ((0, tops[0]), (100, tops[1])))
    csv = lambda h: ",".join(map(str, h))  # noqa: E731
    return (f'<div class="gx-b" data-lo="{lo}" data-st="{st}" data-u="{csv(up)}" data-d="{csv(dn)}" data-nu="{names[0]}" data-nd="{names[1]}">'
            f'{labs[0]}{labs[1]}<div class="gx-pl" role="img" aria-labelledby="{ids[0]}" aria-describedby="{ids[1]}">'
            f'{mirror(d, up, dn, tops[0], tops[1], means[0], means[1], few[0], few[1], grid=[t for t in ticks if t])}<i class="gx-cur" hidden></i><span class="gx-rd" aria-hidden="true" hidden></span><span class="gx-y" aria-hidden="true">{ys}</span></div>'
            f'<div class="gx-ax" aria-hidden="true">{x_axis(d, ticks)}</div><p class="sr" id="{ids[1]}">{E(say)}</p></div>')


def _round_top(v: float) -> float:
    return max(0.1, float(np.ceil(round(v * 10, 6))) / 10)


def dist_panel(c: int, x: dict) -> str:
    a, b, d = x["a"][c], x["b"][c], x["d"]
    h = d["cells"][str(c)]
    top = _round_top(max(_peak(h["前段"]), _peak(h["后段"])))
    labs = (_half_lab("u", "前段", f"{x['tr'][0][:7]} ~ {x['tr'][1][:7]}", a["n20"], a["mean20"], a["median20"]),
            _half_lab("d", "后段", f"{x['te'][0][:7]} ~ {x['te'][1][:7]}", b["n20"], b["mean20"], b["median20"]))
    say = (f"前段 {a['n20']} 天，中位数 {pct(a['median20'], 2, True)}，均值 {pct(a['mean20'], 2, True)}。"
           f"后段 {b['n20']} 天，中位数 {pct(b['median20'], 2, True)}，均值 {pct(b['mean20'], 2, True)}。")
    return (f'<section class="gx-p gx-p1"><header class="hd"><h4 class="st" id="dist-h{c}">{CIRCLED[c - 1]} 20 日后收益的分布</h4>'
            f'<span class="hd-s">两段各自按占比画，每格 {round(d["step"] * 100)} 个百分点</span></header>'
            + big_dist(d, h["前段"], h["后段"], SEGS, labs, (top, top), (a["mean20"], b["mean20"]), say=say, ids=(f"dist-h{c}", f"dist-s{c}")) + "</section>")


def confirm_panel(ctx, c: int, x: dict) -> str:
    """③ / ⑨：经确认和未确认两组的表和分布（全样本）。样本少的一组虚线空心；两组同一个纵轴上限。"""
    d, tg = x["d"], today_group_prefix(ctx)
    mark = CIRCLED[c - 1]
    rows, g_of = [], {}
    for g in ctx.ev["semantic"]:
        if not g["group"].startswith(mark):
            continue
        few = g["group"] in x["small"]
        nm = E(g["group"].replace(mark + " ", ""))
        key = "经确认" if nm.startswith("经确认") else "未确认"
        g_of[key] = (g, few)
        if c == ctx.c and tg and g["group"].startswith(tg):
            nm += '<span class="tag-today">截止日属此组</span>'
        if few:
            nm += SMALL_TAG
        fw = " few" if few else ""
        rows.append([nm, (str(g["days"]), fw), (str(g.get("episodes", "")), fw), (pct(g["mean20"], 2, True), ret_cls(g["mean20"]) + fw), (pct(g["win20"], 0), fw)])
    t = table(["分组", "天数", "段数", "20 日后", "胜率"], rows, num_cols=(1, 2, 3, 4), cls="gx-t", first_sticky=False, label=f"{mark} 按 3.3 确认与否（全样本）")
    h, gn = d["groups"][str(c)], d["group_n"][str(c)]
    m = {k: (g_of[k][0]["mean20"] if k in g_of else None) for k in ("未确认", "经确认")}
    few = {k: bool(k in g_of and g_of[k][1]) for k in m}
    tops = (_round_top(max(_peak(h[k]) for k in m)),) * 2   # 上下两半同一个上限，柱高可以直接比
    labs = tuple(_half_lab(k, n, "", gn[n], m[n], False, few[n]) for k, n in (("u", "未确认"), ("d", "经确认")))
    say = "，".join(f"{n} {gn[n]} 天，均值 {pct(m[n], 2, True)}" for n in ("未确认", "经确认")) + "。"
    return (f'<section class="gx-p gx-p2"><header class="hd"><h4 class="st" id="distg-h{c}">{mark} 按确认与否分开</h4><span class="hd-s">按方案 3.3，全样本</span></header>{t}'
            + big_dist(d, h["未确认"], h["经确认"], ("未确认", "经确认"), labs, tops, (m["未确认"], m["经确认"]), (few["未确认"], few["经确认"]), say, (f"distg-h{c}", f"distg-s{c}"))
            + "</section>")


def leave_panel(c: int, x: dict) -> str:
    """切出去向：全部历史、前段、后段各多少次。全部历史那一列与矩阵格间的箭头是同一组数，条的长度按它画。"""
    i = c - 1
    cols = [("全部历史", x["n"], x["nk"]), ("前段", x["tm"]["前段"], x["ovt"]["前段"]), ("后段", x["tm"]["后段"], x["ovt"]["后段"])]
    row = [np.asarray(m[i], float).astype(int) for _, m, _ in cols]
    tot = [int(r.sum()) for r in row]
    head = f'<header class="hd"><h4 class="st">{CIRCLED[i]} 切出去向</h4><span class="hd-s">转移矩阵</span></header>'
    if not tot[0]:
        return f'<section class="gx-p gx-p3">{head}<p class="md-n">无切出</p></section>'
    order = sorted((j for j in range(9) if row[0][j]), key=lambda j: (-row[0][j], j))
    body = "".join(
        f'<tr><th scope="row"><a href="#grid-c{j + 1}">{CIRCLED[j]}</a>{"" if adjacent(c, j + 1) else "<small>不相邻</small>"}</th>'
        f'<td class="gx-br" style="--w:{row[0][j] / row[0].max():.3f}"><b>{row[0][j]}</b></td>' + "".join(f"<td>{r[j] or 0}</td>" for r in row[1:]) + "</tr>" for j in order)
    nov = [int(np.sum(k[i])) for _, _, k in cols]
    why = f"全部历史 {tot[0]} 次切出里有 {nov[0]} 次、前段 {nov[1]} 次、后段 {nov[2]} 次，切换当天或前一天有 override。前段和后段之外的年份只算在全部历史里。"
    foot = ('<tr><th scope="row">共</th>' + "".join(f"<td>{v} 次</td>" for v in tot) + "</tr>"
            + (f'<tr><th scope="row">override 相关{tip(E(why), "override 相关是什么意思")}</th>' + "".join(f"<td>{v} 次</td>" for v in nov) + "</tr>" if any(nov) else ""))
    return (f'<section class="gx-p gx-p3">{head}<table class="gx-lv" aria-label="{CIRCLED[i]} 切出去向，次数"><thead><tr><th scope="col">切入</th>'
            + "".join(f'<th scope="col">{s}</th>' for s, _, _ in cols) + f"</tr></thead><tbody>{body}</tbody><tfoot>{foot}</tfoot></table></section>")


def page(ctx, asof) -> str:
    o, ev, p = ctx.o, ctx.ev, ctx.p
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    share, days = o["cell"].value_counts(normalize=True), o["cell"].value_counts()
    d = distributions(ctx)
    n, nk = switches(o)
    x = {
        "a": {r["cell"]: r for r in ev["cells"]["前段"]}, "b": {r["cell"]: r for r in ev["cells"]["后段"]}, "tr": ev["train"], "te": ev["test"],
        "share": share, "days": days, "smax": float(share.max()) if len(share) else 1.0, "st": today_status(ctx),
        "trange": {2: f"&gt; {num(tb[1], 2, True)}", 1: f"{num(tb[0], 2, True)} ~ {num(tb[1], 2, True)}", 0: f"&lt; {num(tb[0], 2, True)}"},
        "mrange": {0: f"&lt; {num(mb[0], 2)}", 1: f"{num(mb[0], 2)} ~ {num(mb[1], 2)}", 2: f"&gt; {num(mb[1], 2)}"},
        "d": d, "top": max(_peak(d["cells"][str(c)][s]) for c in range(1, 10) for s in SEGS), "grid": [t for t in x_ticks(d, .2) if t],
        "n": n, "nk": nk, "nmx": max(int(n[a - 1, b - 1]) for a in range(1, 10) for b in range(1, 10) if adjacent(a, b)),
        "tm": ev["transition"], "ovt": override_transitions(ctx), "small": small_groups(ev["semantic"]),
    }
    seg = "".join(f'<button type="button" data-metric="{k}" aria-pressed="{"true" if k == "share" else "false"}">{t}</button>'
                  for k, t in (("share", "历史占比"), ("m20", "20 日后均值"), ("w20", "20 日胜率"), ("m5", "5 日后均值")))
    det = "".join(f'<section class="md{" now" if c == ctx.c else ""}" data-cell="{c}" aria-labelledby="md-h{c}">{verdict(ctx, c, x, asof)}'
                  f'<div class="md-b{" gx-3" if c in (3, 9) else ""}">{dist_panel(c, x)}{confirm_panel(ctx, c, x) if c in (3, 9) else ""}{leave_panel(c, x)}</div></section>' for c in range(1, 10))
    return ('<section id="grid" class="view" aria-labelledby="h-grid" data-title="状态矩阵">' + view_header("grid", "", "状态矩阵", "", asof)
            + answer(share, days, x["a"], x["b"], x["tr"], x["te"])
            + '<div class="mx-layout"><div class="mx-col">'
              f'<div class="mx-tools" hidden><div class="seg mx-metric" role="group" aria-label="格里最大的那个数">{seg}</div></div>'
            + matrix(ctx, x) + jumps(n) + "</div>" + legend(x, x["tr"], x["te"]) + f'<div class="mx-detail" id="mx-detail">{det}</div></div></section>')


__all__ = ["adjacent", "bin_x", "both_signs", "half_path", "page", "switches"]
