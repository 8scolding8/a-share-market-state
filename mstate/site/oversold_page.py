"""超跌分级页第三版的画法（2026-12-23）。口径、统计和旧图仍在 oversold_view.py，这里只把同一批数画出来：

1. answer / ladder：截止日到了几级（大字）和四级台阶，每级写框架原文标准、看板现在的算法、操作、今天满足与否。
2. matrix：参与的指标落在同一把分位尺上，一类一行；尺子低端放大（进 tail 分位的那一段占 ZONE 宽），
   行尾接着写这一类进了几个、够不够一级和二级，最下面一行是合计和三级。逐条条件表并在这里。
3. all_list：全部指标的分位，一个不少。
4. perf：各级之后 20 / 60 日的表现，点到「平时」的距离；不足 FEW 段的画空心。docs/oversold.js 的 perf() 写法相同，试算时用它重画。
个数、类别、门槛全部取自结果和配置；没有分位的指标单独列出，不当 0 画。
"""
from __future__ import annotations

import math

from .fmt import E, isnan, pct, ret_cls, tip
from .icons import icon

ZONE = 0.46    # 尺子上「进 tail 分位」那一段占的宽度
N_FLAG = 8     # 一类最多挂几个名字，其余写「另 n 个」（全部名字在下面的清单里）
FEW = 10       # 之后表现按满期的段数算平均：不足 10 段的画空心（我定，只管画法）
LANES = (0, -1, 1, -2, 2)


def rx(q: float, tail: float) -> float:
    """分位（0–1）在尺子上的位置（%）：0–tail 放大到 ZONE 宽，其余压在右边。"""
    q = min(max(float(q), 0.0), 1.0)
    return (q / tail * ZONE if q <= tail else ZONE + (q - tail) / (1 - tail) * (1 - ZONE)) * 100


def lanes(xs: list[float], gap: float = 2.3) -> list[int]:
    """挨得太近的点上下错开：xs 从小到大，gap 是同一排里两点的最小间距（%）。五排都挤满时放进最空的一排。"""
    last: dict[int, float] = {}
    out = []
    for x in xs:
        k = next((n for n in LANES if x - last.get(n, -99.0) >= gap), None)
        if k is None:
            k = min(LANES, key=lambda n: last[n])
        last[k] = x
        out.append(k)
    return out


def _readings(o) -> dict:
    """每类的指标和今天的分位（统一方向后，越小越超跌），从小到大；没有分位的排在最后，值为 None。"""
    u = o.U.iloc[-1]
    out = {}
    for c in o.cats:
        a = [(None if isnan(float(u[m["code"]])) else float(u[m["code"]]), m) for m in o.mem if m["cat"] == c]
        out[c] = sorted(a, key=lambda t: (t[0] is None, t[0] or 0.0))
    return out


# ---------------------------------------------------------------------- 1. 几级
def answer(o) -> str:
    """大字答案和这一级的操作（框架原文）。进了几个写在右边的尺子行尾，这里不重复。"""
    from .overview import big
    from .oversold_view import lv_name
    cfg = o.cfg
    lv = int(o.lv["level"].iloc[-1])
    act = next((x["action"] for x in cfg["frame"]["levels"] if int(x["level"]) == lv), None)
    return (f'<header class="ovs-ah"><h3 id="ovs-h-now" class="ovs-an{" on" if lv else ""}">{big(lv_name(cfg, lv) if lv else "未到一级")}<span class="sr">，截至 {E(o.asof)}</span></h3>'
            + (f"<p>框架原文的操作<b>{E(act)}</b></p>" if act else "") + "</header>")


def ladder(o) -> str:
    """四级台阶：越往下越深，每级往右错一格；今天那一级点亮。级名后面是原文的操作，下面两行是原文标准和看板现在的算法（带标签）。"""
    from .oversold_view import applied_cell, lv_name
    from .views import state_mark
    cfg = o.cfg
    last = o.lv.iloc[-1]
    lv = int(last["level"])
    here = '<span class="sr">，今天在这一级</span>'
    li = [f'<li class="ovs-s{" now" if lv == 0 else ""}" style="--i:0"><i aria-hidden="true">0</i><div><p class="ovs-s-h"><b>未到一级{here if lv == 0 else ""}</b></p></div></li>']
    for x in cfg["frame"]["levels"]:
        n = int(x["level"])
        li.append(f'<li class="ovs-s{" now hot" if n == lv else ""}" style="--i:{n}"><i aria-hidden="true">{n}</i><div>'
                  f'<p class="ovs-s-h"><b>{E(lv_name(cfg, n))}{here if n == lv else ""}</b><span class="sr">，框架原文的操作：</span><span>{E(x["action"])}</span>{state_mark(bool(last[f"l{n}"]))}</p>'
                  f'<dl><div><dt>原文</dt><dd>{E(x["rule"])}</dd></div><div><dt>看板</dt><dd>{applied_cell(cfg, n)}</dd></div></dl></div></li>')
    return f'<ol class="ovs-ld" aria-label="超跌分级：框架原文与看板算法">{"".join(li)}</ol>'


# ---------------------------------------------------------------------- 2. 一把分位尺 + 逐条条件
def _dot(m: dict, v: float, x: float, lane: int, lib_codes) -> str:
    """没进门槛的点：安静的小圆点，指着或聚焦时写名字和分位。提示只落在点那一条里（往上错的点写在下沿，其余写在上沿），不盖住上面写出的名字。"""
    side = "l" if x < 34 else "r" if x > 66 else "c"
    body = f'<span class="ovs-tt ovs-tt-{side}{" ovs-tt-b" if lane < 0 else ""}">{E(m["code"])} {E(m["name"])} <b>{pct(v, 1)}</b></span>'
    a = f'class="ovs-dot" style="left:{x:.2f}%;--y:{lane}"'
    return f'<a href="#lib/{E(m["code"])}" {a}>{body}</a>' if m["code"] in lib_codes else f'<span {a}>{body}</span>'


def _row_plot(rows: list, tail: float, ext: float, lib_codes) -> str:
    ok = [(v, m) for v, m in rows if v is not None]
    na = [m for v, m in rows if v is None]
    hot = [(v, m) for v, m in ok if v <= tail + 1e-12]
    xs = [rx(v, tail) for v, _ in ok]
    ln = lanes(xs)
    n = min(len(hot), N_FLAG)
    fl, dots = [], []
    for i, ((v, m), x, k) in enumerate(zip(ok, xs, ln)):
        if i >= len(hot):
            dots.append(_dot(m, v, x, k, lib_codes))
            continue
        ring = " ex" if v <= ext + 1e-12 else ""
        dots.append(f'<i class="ovs-dot hot{ring}" style="left:{x:.2f}%;--y:{k}" aria-hidden="true"></i>')
        if i < N_FLAG:
            body = f'<b>{pct(v, 1)}</b><span>{E(m["name"])}</span>'
            tag = f'<a href="#lib/{E(m["code"])}">{body}</a>' if m["code"] in lib_codes else f"<span class=\"ovs-fa\">{body}</span>"
            fl.append(f'<li class="ovs-fl" style="left:{x:.2f}%;--r:{i};--y:{k}">{tag}</li>')
    more = ([f"另 {len(hot) - N_FLAG} 个见下面的清单"] if len(hot) > N_FLAG else [])
    rest = "".join(f"<span>{E(t)}</span>" for t in more) + (
        f'<span><span class="tag-q">缺数据</span>{E("、".join(m["name"] for m in na))}</span>' if na else "")
    return (f'<div class="ovs-r" style="--n:{n}">' + (f'<ul>{"".join(fl)}</ul>' if fl else "") + f'<div class="ovs-r-b">{"".join(dots)}</div></div>'
            + (f'<p class="ovs-r-x">{rest}</p>' if rest else ""))


def _ok(v: bool) -> str:
    """每类够不够：只留图形，文字给读屏；合计那一行才写字。"""
    return f'<span class="cs cs-{"ok" if v else "no"}" title="{"满足" if v else "不满足"}">{icon("check" if v else "x")}<span class="sr">{"满足" if v else "不满足"}</span></span>'


def matrix(o, lib_codes=()) -> str:
    """一类一行：分位尺 → 进了几个 → 一级、二级各够不够；最后一行是合计和三级。"""
    from .oversold_view import CN_NUM, _tp
    from .views import state_mark
    cfg = o.cfg
    tail, ext = cfg["tail"], cfg["extreme_tail"]
    t5, t1 = _tp(tail), _tp(ext)
    k5, k1 = o.k[tail].iloc[-1], o.k[ext].iloc[-1]
    l2c = set(cfg["level2_cats"])
    n2 = f"{CN_NUM.get(len(l2c), len(l2c))}类"
    last = o.lv.iloc[-1]
    rd = _readings(o)
    tr = []
    for c in o.cats:
        l2 = _ok(int(k5[c]) >= 1) if c in l2c else '<span class="ovs-skip">不参与</span>'
        tr.append(f'<tr><th scope="row">{E(cfg["categories"][c])}<span class="ovs-c" translate="no">{E(c)}</span></th>'
                  f'<td class="ovs-rt">{_row_plot(rd[c], tail, ext, lib_codes)}</td>'
                  f'<td class="ovs-k" data-l="进 {t5}"><b{" class=on" if int(k5[c]) else ""}>{int(k5[c])}</b> / {len(rd[c])}</td>'
                  f'<td class="ovs-k" data-l="进 {t1}"><b{" class=on" if int(k1[c]) else ""}>{int(k1[c])}</b></td>'
                  f'<td class="ovs-j" data-l="一级">{_ok(int(k5[c]) >= cfg["level1_min"])}</td><td class="ovs-j" data-l="二级">{l2}</td></tr>')
    n1, x = int(k1.sum()), cfg["level3_min"]
    sq = "<i class=on></i>" * min(n1, x) + "<i></i>" * max(x - n1, 0)
    l3 = (f'<div class="ovs-l3"><b>三级</b><span>进 {t1} 合计</span><span class="sq" aria-hidden="true">{sq}</span><b>{n1} / {x}</b>'
          f'{state_mark(bool(last["l3"]))}<span class="tag-q">右侧确认暂缓</span></div>')
    foot = (f'<tr class="ovs-tot"><th scope="row">合计{tip(E(f"一级任一类满足即可，二级要{n2}都满足；右侧确认暂缓，不参与判定。"), "一级、二级、三级怎么算满足")}</th><td class="ovs-rt">{l3}</td>'
            f'<td class="ovs-k" data-l="进 {t5}"><b>{int(k5.sum())}</b> / {len(o.mem)}</td><td class="ovs-k" data-l="进 {t1}"><b>{n1}</b></td>'
            f'<td class="ovs-j" data-l="一级">{state_mark(bool(last["l1"]))}</td><td class="ovs-j" data-l="二级">{state_mark(bool(last["l2"]))}</td></tr>')
    ticks = [(0.0, "0"), (ext, t1), (tail, t5)] + [(q, f"{q * 100:g}") for q in (.25, .5, .75)] + [(1.0, "100%")]
    ax = "".join(f'<span{" class=g" if q in (ext, tail) else ""} style="left:{rx(q, tail):.2f}%">{t}</span>' for q, t in ticks) + f'<em style="left:{(rx(ext, tail) + rx(tail, tail)) / 2:.2f}%">放大</em>'
    head = (f'<tr><th scope="col">类别</th><th scope="col" class="ovs-rt"><span class="sr">统一方向后的分位，越靠左越超跌</span><div class="ovs-ax" aria-hidden="true">{ax}</div></th>'
            f'<th scope="col" class="ovs-k">进 {t5}</th><th scope="col" class="ovs-k">进 {t1}</th>'
            f'<th scope="col" class="ovs-j">一级<small>任一类 ≥ {cfg["level1_min"]}</small></th><th scope="col" class="ovs-j">二级<small>{n2}各 ≥ 1</small></th></tr>')
    st = f"--g1:{rx(ext, tail):.2f}%;--g5:{rx(tail, tail):.2f}%"
    return f'<table class="ovs-mx" style="{st}" aria-label="今天的逐条条件"><thead>{head}</thead><tbody>{"".join(tr)}{foot}</tbody></table>'


def matrix_section(o, lib_codes=()) -> str:
    from .oversold_view import _tp
    cfg = o.cfg
    k = int(o.k[cfg["tail"]].iloc[-1].sum())
    t5, t1 = _tp(cfg["tail"]), _tp(cfg["extreme_tail"])
    long = (f"每个指标先统一方向，越小越超跌。尺子最左边 0–{t5} 放大了画；进 {t5} 的点是洋红，进 {t1} 的再加一圈。"
            "其余的点指着看名字，点一下去三级指标页。")
    return (f'<section class="ovs-top-r" aria-labelledby="ovs-h-ck"><header class="hd"><h3 id="ovs-h-ck" class="st">哪些指标进了最超跌的 {t5}</h3>'
            f'<span class="hd-s"><b class="{"hot-n" if k else ""}">{k}</b> 个 · 共 {len(o.mem)} 个{tip(E(long), "这把尺子怎么读")}</span></header>{matrix(o, lib_codes)}</section>')


# ---------------------------------------------------------------------- 3. 全部指标
def all_list(o, lib_codes=()) -> str:
    """全部指标的分位（按类，从小到大）和不计入的指标。开着放在尺子下面；窄屏由脚本先收起。"""
    from .oversold_view import _tp
    cfg = o.cfg
    tail, ext = cfg["tail"], cfg["extreme_tail"]

    def li(v, m):
        cls = "" if v is None else "t1" if v <= ext + 1e-12 else "t5" if v <= tail + 1e-12 else ""
        nm = f'<span class="ovs-c">{E(m["code"])}</span><span>{E(m["name"])}</span>'
        a = f'<a href="#lib/{E(m["code"])}">{nm}</a>' if m["code"] in lib_codes else f'<span class="ovs-na">{nm}</span>'
        return f'<li{f" class={cls}" if cls else ""}>{a}<b>{"—" if v is None else pct(v, 1)}</b>{"<span class=tag-q>缺数据</span>" if v is None else ""}</li>'
    out = []
    for c, rows in _readings(o).items():
        k = sum(1 for v, _ in rows if v is not None and v <= tail + 1e-12)
        out.append(f'<div class="ovs-cat{" wide" if len(rows) > 8 else ""}"><h4>{E(cfg["categories"][c])}<span class="ovs-c" translate="no">{E(c)}</span>'
                   f'<span class="ovs-ck">{k} / {len(rows)} 进 {_tp(tail)}</span></h4><ul>{"".join(li(v, m) for v, m in rows)}</ul></div>')
    if o.skip:
        why = "".join(f'<span class="tl">{E(s["code"])} {E(s["name"])}：{E(s["why"])}</span>' for s in o.skip)
        out.append(f'<div class="ovs-cat"><h4>不计入{tip(why, "这几个指标为什么不计入")}<span class="ovs-ck"><span class="tag-q">待经理确认</span></span></h4><ul>'
                   + "".join(f'<li><span class="ovs-na"><span class="ovs-c">{E(s["code"])}</span><span>{E(s["name"])}</span></span></li>' for s in o.skip) + "</ul></div>")
    return (f'<details class="ovs-all" id="ovs-all" open><summary>{icon("chevron")}<h3 class="st">全部指标</h3>'
            f'<span class="hd-s"><b>{len(o.mem)}</b> 个 · 统一方向后的分位从小到大 · 洋红<span class="fc-o">（下划线）</span> = 进 {_tp(tail)} · 加圈 = 进 {_tp(ext)}</span></summary>'
            f'<div class="ovs-cats">{"".join(out)}</div></details>')


# ---------------------------------------------------------------------- 4. 各级之后的表现（docs/oversold.js 的 nice / lolli / perf 写法相同）
def nice(vals) -> tuple[int, int]:
    """收益横轴的两头（整数百分点）：含 0，按 5（跨度大时 10）个百分点取整。"""
    lo, hi = min([0.0, *vals]) * 100, max([0.0, *vals]) * 100
    s = 5 if hi - lo <= 40 else 10
    a, b = math.floor(lo / s + 1e-9) * s, math.ceil(hi / s - 1e-9) * s
    return a, (b if b > a else a + s)


def lolli(v, ref, a: float, b: float, few: bool) -> str:
    """一行：点在 v，横线拉到「平时」ref 那条竖线；few 画空心。a、b 是横轴两头。"""
    p = lambda q: (min(max(q, a), b) - a) / (b - a) * 100  # noqa: E731
    z = f"--z:{p(0.0):.1f}%"
    if ref is not None:
        z += f";--m:{p(ref):.1f}%"
    if v is None:
        return f'<span class="ovs-lt" style="{z}"></span>'
    s = f'<i style="left:{min(p(v), p(ref)):.1f}%;width:{abs(p(v) - p(ref)):.1f}%"></i>' if ref is not None else ""
    return f'<span class="ovs-lt" style="{z}">{s}<b' + (' class="few"' if few else "") + f' style="left:{p(v):.1f}%"></b></span>'


def perf(rows: list, base: dict, hs: list, few: int = FEW) -> str:
    """rows：[(级别名, 条件, {持有期: {mean, win, n}})]；base：{持有期: {mean, win}}。
    一个持有期一块，两格：平均涨跌、上涨概率，都和「平时」那条竖线比；宽屏两块并排，级别名只在第一块写。没有满期的段时只写「—」，不画点。"""
    vals = [r[2][h]["mean"] for r in rows for h in hs if r[2][h]["n"]] + [base[h]["mean"] for h in hs if base[h]["n"]]
    a, b = nice(vals)
    out = []
    for h in hs:
        d0 = base[h]
        m0, w0 = (d0["mean"] * 100, d0["win"] * 100) if d0["n"] else (None, None)

        def top(t, x, v):   # 格名，「平时」写在它那条竖线的正上方
            return (f'<div class="ovs-pc"><b>{t}</b><span class="ovs-pr">'
                    + ("" if x is None else f'<span class="ovs-pb" style="left:{min(max(x, 14), 86):.1f}%">平时 {v}</span>') + "</span></div>")

        def ax(ts):   # 离 0 太近的那一头标 ovs-nr：窄屏上不写，免得两个数叠在一起
            return '<div class="ovs-pc"><span class="ovs-pr">' + "".join("<span" + (' class="ovs-nr"' if nr else "") + f' style="left:{x:.1f}%">{t}</span>' for x, t, nr in ts) + "</span></div>"
        body = ""
        for name, cond, by in rows:
            d = by[h]
            ok, thin = bool(d["n"]), d["n"] < few
            c = ret_cls(d["mean"], 5e-4) if ok else ""
            body += (f'<div class="ovs-pw"><div class="ovs-pn0"><b>{E(name)}</b><small>{E(cond)}</small></div>'
                     f'<div class="ovs-pc">{lolli(d["mean"] * 100 if ok else None, m0, a, b, thin)}<span class="ovs-pv{" " + c if c else ""}">{pct(d["mean"], 1, True) if ok else "—"}</span></div>'
                     f'<div class="ovs-pc">{lolli(d["win"] * 100 if ok else None, w0, 0, 100, thin)}<span class="ovs-pv">{pct(d["win"], 0) if ok else "—"}<small>{d["n"]} 段</small></span></div></div>')
        x0 = lambda t: (t - a) / (b - a) * 100  # noqa: E731
        out.append(f'<div class="ovs-ph"><div class="ovs-pw ovs-pt"><div class="ovs-pn0"></div>'
                   + top(f"之后 {h} 日 · 平均", None if m0 is None else x0(m0), pct(d0["mean"], 1, True)) + top("上涨概率", w0, pct(d0["win"], 0)) + f"</div>{body}"
                   + '<div class="ovs-pw ovs-pa"><div class="ovs-pn0"></div>' + ax([(x0(t), pct(t / 100, 0, True), t != 0 and abs(x0(t) - x0(0)) < 30) for t in sorted({a, 0, b})]) + ax([(t, f"{t}%", False) for t in (0, 50, 100)]) + "</div></div>")
    return (f'<div class="ovs-pf" role="img" aria-label="各级之后 {" 日、".join(str(h) for h in hs)} 日的平均涨跌和上涨概率，与平时对照，数字同下表">{"".join(out)}</div>')


def perf_section(o, tgt: str, w: dict) -> str:
    from .oversold_view import cond_short, lv_name
    cfg = o.cfg
    hs = [cfg["horizons"][0], cfg["horizons"][-1]]
    pick = lambda by: {h: by[f"{tgt}{h}"] for h in hs}  # noqa: E731
    return perf([(lv_name(cfg, k), cond_short(cfg, k), pick(w["st"][k]["by"])) for k in (1, 2, 3)], pick(w["base"]), hs)
