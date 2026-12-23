"""01 市场总览（第三版，2026-12-23）：一屏答完三个问题——今天在哪一格、确认了吗；超跌到了几级；哪些指标到了极端。

版面从上到下：
1. 大字答案（实心写事实，空心写还没确认）、子项到平均分的距离、确认条件与预警；右边是状态平面（plane.py）。
2. 超跌几级（四级台阶）、哪些指标到了极端（两端放大的尺）。
3. 主图（中证全指 + 可勾选的各维指标，mainchart.py）。
4. 近 20 个交易日逐日记录、这一格历次停留多久。
所有数字取自模型输出、指标库和超跌分级的结果；哪一格、几级、几个极端都由数据决定，版面对九格都成立。
"""
from __future__ import annotations

import re

import numpy as np

from ..model import CIRCLED, SEMANTIC, TEMP_ITEMS, neutral_name, trend_sub_names
from .charts import TEMP_NAME, TREND_NAME, exit_line, yes
from .fmt import E, isnan, num, tip
from .icons import icon, trend_mark
from .logic import Leaf, kleene
from .plane import raw_cells

N_LOG = 20        # 逐日记录看几天（同状态平面的轨迹）
MAX_FLAG = 9      # 极端指标每一侧最多写几个名字，其余写「另 n 个」


def big(name: str) -> str:
    """大字里的间隔号换成正文字体的小点：标题字体的「·」和字一样粗，读起来像项目符号。"""
    return E(name).replace("·", '<span class="mid">·</span>')


# ---------------------------------------------------------------------- 1. 大字答案
def answer(ctx, status, run: int) -> tuple[str, str]:
    """(左边实心的格名, 右边的确认状态或语义名)。只有 ③ / ⑨ 写确认与否；其余格写语义名（模型直接给，不需要确认）。"""
    r, c = ctx.r, ctx.c
    kind, ptxt, sentence = status
    left = (f'<h3 class="an" id="ov-an"><span class="an-no">{CIRCLED[c - 1]}</span><span class="an-nm">{big(neutral_name(c))}</span></h3>')
    if kind == "wait":
        right = f'<p class="an an-cf is-wait">{E(ptxt)}</p>'
        sub = f"确认后为「{SEMANTIC[c]}」"
    elif c in (3, 9):   # 经确认：二次确认或 override
        right = '<p class="an an-cf">已确认</p>'
        sub = f"由{r['override']} override 判定为「{r['semantic']}」" if r["override"] else f"语义名「{SEMANTIC[c]}」"
    else:
        right = f'<p class="an an-sem"><span>{big(r["semantic"])}</span></p>'
        sub = "语义名"
    return left, right + f'<p class="an-sub">{E(sub)}{tip(E(sentence + "。"), "语义名的规则")}</p>'


def facts(ctx, *, run: int, n_cf, last_cf, pend: list[str], n_iv, n_iv_all, miss: list[str], conf: str) -> str:
    """答案下面的事实：连续几天、近 20 日经确认几天、过渡态、档位候选、置信度、数据。"""
    r, c, p = ctx.r, ctx.c, ctx.p
    band = num(p["confidence"]["transition_band"], 2)
    trans = E(r["direction"]) if r["transition"] and r["direction"] else "是" if r["transition"] else "否"
    n_all = len(TEMP_ITEMS)
    out = [("已连续", f"{run} <small>个交易日</small>", f"在 {CIRCLED[c - 1]}")]
    if c in (3, 9):   # 近 20 日没有经确认时，写这一格历史上最近一次经确认是哪天
        o = ctx.o
        old = o.index[(o["cell"].astype(int) == c) & o["confirmed"].map(yes).astype(bool)]
        note = f"最近一次 {last_cf.strftime('%m-%d')}" if last_cf is not None else f"上次 {old[-1].date()}" if len(old) else "历史上没有过"
        out.append((f"{CIRCLED[c - 1]} 近 20 日经确认", f"{n_cf} <small>天</small>", note))
    out.append(('<a class="term" href="#me-conf" data-def>过渡态</a>', trans, f"任一维距档界 ≤ {band}"))
    out.append(('<a class="term" href="#me-sw" data-def>档位候选</a>', "<br>".join(E(x) for x in pend) if pend else "无", "连续确认中的新档"))
    out.append(('<a class="term" href="#me-conf" data-def>置信度</a>', num(r["confidence"], 2), conf))
    data = f"{int(r['n_temp'])} / {n_all} <small>温度项</small>"
    note = ("缺数据：" + "、".join(miss)) if miss else "其余输入齐全"
    if n_iv is not None and n_iv < n_iv_all:
        note = f"期权 IV {n_iv} / {n_iv_all} 个品种 · " + note
    out.append(('<a class="term" href="#me-gap">数据</a>' + ('<span class="tag-q">低置信</span>' if r["low_conf"] else ""), data, E(note)))
    return '<dl class="fx-l">' + "".join(f'<div><dt>{a}</dt><dd{" class=fx-w" if len(re.sub("<[^>]+>", "", b)) > 10 else ""}>{b}</dd><dd class="fx-n">{n}</dd></div>' for a, b, n in out) + "</dl>"


def _delta(now: float, prev: float, d: int = 2) -> str:
    """和上一交易日比（只写差多少，不着红绿：红绿只给收益）。"""
    if isnan(prev):
        return ""
    return f'<span class="sc3-d">比上一交易日 <b>{num(now - prev, d, True)}</b></span>'


def spread(ctx, dim: str) -> str:
    """子项到平均分的距离：每行一个点，横线连到平均分那条竖线。趋势分五项在 −1 ~ +1，温度分四项在 0 ~ 1。"""
    r, p, o = ctx.r, ctx.p, ctx.o
    tr = dim == "trend"
    lo, hi = (-1.0, 1.0) if tr else (0.0, 1.0)
    names = trend_sub_names(p) if tr else TEMP_ITEMS
    bands = p["trend" if tr else "temperature"]["bands"]
    lvl = int(r[f"{dim}_lvl"])
    v = float(r[dim])
    pos = lambda x: (min(max(x, lo), hi) - lo) / (hi - lo) * 100  # noqa: E731
    f = (lambda x: num(x, 2, True)) if tr else (lambda x: num(x, 2))
    m = pos(v)
    rows = []
    for k, name in names.items():
        x = float(r[k]) if r[k] is not None else float("nan")
        if isnan(x):
            rows.append(f'<li class="na"><span class="lo-n">{E(name)}</span><span class="lo-t"><i class="lo-na">缺数据</i></span><span class="lo-v">—</span></li>')
            continue
        q = pos(x)
        a, b = min(m, q), max(m, q)
        rows.append(f'<li><span class="lo-n">{E(name)}</span><span class="lo-t"><i class="lo-s" style="left:{a:.2f}%;width:{b - a:.2f}%"></i>'
                    f'<b class="lo-d" style="left:{q:.2f}%"></b></span><span class="lo-v">{f(x)}</span></li>')
    e = exit_line(p, dim, lvl)
    g1, g2 = pos(bands[0]), pos(bands[1])
    style = f"--g1:{g1:.2f}%;--g2:{g2:.2f}%;--m:{m:.2f}%" + (f";--e:{pos(e):.2f}%" if e is not None else "")
    ends = ("−1", "+1") if tr else ("0", "1")
    ax = "".join(f'<span style="left:{q:.2f}%">{t}</span>' for q, t in ((0, ends[0]), (g1, num(bands[0], 2, tr and bands[0] > 0)), (g2, num(bands[1], 2, tr and bands[1] > 0)), (100, ends[1])))
    lab, nm = ("趋势分", TREND_NAME) if tr else ("温度分", TEMP_NAME)
    mark = trend_mark(lvl) if tr else f'<i class="tp-d tp-{lvl}" aria-hidden="true"></i>'
    prev = float(o[dim].iloc[-2]) if len(o) > 1 else float("nan")
    return (f'<section class="sc3" aria-labelledby="ov-{dim}"><header><h3 id="ov-{dim}"><a href="#subitems-{dim}">{lab}</a></h3>'
            f'<b class="sc3-v">{f(v)}</b><span class="sc3-l">{mark}{nm[lvl]}</span>{_delta(v, prev)}</header>'
            f'<div class="lo{" lo-e" if e is not None else ""}" style="{style}"><ul>{"".join(rows)}</ul><div class="lo-ax" aria-hidden="true"><span class="lo-t">{ax}</span></div></div></section>')


def _leaf_rows(node) -> str:
    out = []
    for x in node.items:
        if isinstance(x, Leaf) and not x.skip:
            out.append(f'<li><span>{E(x.label.split("（")[0].split("：")[-1])}</span><b>{E(x.value)}</b><span class="cd-n">需 {E(x.need)}</span></li>')
    return f'<ul class="cd-lf">{"".join(out)}</ul>' if out else ""


def conditions(ctx, groups, group_result, tbd) -> str:
    """确认条件与 override：每组满足几条、结论；③ / ⑨ 那一侧的二次确认把每条的当前值和门槛也写出来。"""
    c = ctx.c
    rel = [g for g in groups if g["kind"] == "confirm" and g["target"] == c and g["applies"]]
    own = [g for g in groups if g["kind"] == "override" and g["target"] == c]
    rel += own + [g for g in groups if g["kind"] == "override" and g not in own]
    rel += [g for g in groups if g["key"] == "repair" and g["applies"]]
    out = []
    for g in rel:
        its = [x for x in g["node"].items if not (isinstance(x, Leaf) and x.skip)]
        n_ok = sum(1 for x in its if kleene(x) is True)
        cls, word = group_result(g)
        word, _, extra = word.partition("（")
        out.append(f'<li class="cd cd-{cls}"><div class="cd-h"><span><a href="#cg-{g["key"]}">{E(g["title"].replace("开始条件", ""))}</a>{tbd(g["key"])}</span>'
                   f'<b>{n_ok} / {len(its)}</b><span class="cd-r">{E(word)}{"<small>含缺数据</small>" if "缺数据" in extra else ""}</span></div>'
                   + (_leaf_rows(g["node"]) if g["kind"] == "confirm" else "") + "</li>")
    return f'<ul class="cds">{"".join(out)}</ul>'


def warnings_html(ctx, warns, warn_link, warn_value) -> str:
    if not warns:
        return '<p class="wn0"><span>关键预警</span>无</p>'
    li = "".join(f'<li>{icon("alert")}{warn_link(w)}' + (f'<b>{E(warn_value(ctx, w))}</b>' if warn_value(ctx, w) else "") + "</li>" for w in warns)
    return f'<div class="wn1"><h3 class="st">关键预警</h3><ul>{li}</ul></div>'


# ---------------------------------------------------------------------- 2. 超跌几级、哪些指标到了极端
def ladder(oversold) -> str:
    """四级台阶：未到、一级、二级、三级。当前那一级点亮；每级右边写条件和截止日满足与否。"""
    from .oversold_view import _tp, cond_short, lv_name
    cfg = oversold.cfg
    last = oversold.lv.iloc[-1]
    lv = int(last["level"])
    k5, k1 = oversold.k[cfg["tail"]].iloc[-1], int(oversold.n_ext().iloc[-1])
    li = [f'<li class="ld{" now" if lv == 0 else ""}" style="--i:0"><i>0</i><b>未到一级</b><span></span></li>']
    for n in (1, 2, 3):
        ok = bool(last[f"l{n}"])
        li.append(f'<li class="ld{" now" if n == lv else ""}{" ok" if ok and n != lv else ""}" style="--i:{n}"><i>{n}</i><b>{E(lv_name(cfg, n))}</b>'
                  f'<span>{E(cond_short(cfg, n))}<em>{"满足" if ok else "不满足"}</em></span></li>')
    cats = []
    for c in oversold.cats:
        nm = sum(m["cat"] == c for m in oversold.mem)
        k = int(k5[c])
        cats.append(f'<div><dt>{E(cfg["categories"][c])}</dt><dd><span class="sq" aria-hidden="true">{"<i class=on></i>" * k}{"<i></i>" * (nm - k)}</span><b>{k} / {nm}</b></dd></div>')
    head = lv_name(cfg, lv) if lv else "未到一级"
    act = next((x.get("action", "") for x in cfg["frame"]["levels"] if int(x["level"]) == lv), "") if lv else ""
    return (f'<section class="b2-l" aria-labelledby="ov-ovs"><header class="hd"><h3 id="ov-ovs" class="st">超跌几级</h3><a class="lk" href="#oversold">超跌分级{icon("arrow")}</a></header>'
            f'<p class="ld-v{" on" if lv else ""}"><span>{big(head)}</span>' + (f'<small>框架原文的操作：{E(act)}</small>' if act else "") + "</p>"
            f'<ol class="lds">{"".join(li)}</ol>'
            f'<dl class="ld-c"><div class="ld-ch"><dt>进入 {_tp(cfg["tail"])} 分位</dt><dd>进入 {_tp(cfg["extreme_tail"])} 分位 <b>{k1}</b> 个</dd></div>{"".join(cats)}</dl></section>')


SEG = ((0.0, 0.05, 0.0, 0.19), (0.05, 0.95, 0.19, 0.81), (0.95, 1.0, 0.81, 1.0))   # 两端放大的尺：头尾各 5% 占 19% 宽


def ruler_x(q: float) -> float:
    for a, b, u, w in SEG:
        if q <= b or b == 1.0:
            return (u + (min(max(q, a), b) - a) / (b - a) * (w - u)) * 100
    return 100.0


def extremes(cards, key: str, counts: dict, asof: str) -> str:
    """到了极端档的指标：低端从左往右排、高端从右往左排，名字挂在各自的刻度上。复用的行不重复计。"""
    ind = [c for c in cards if not c["reuse"] and not c["pending"]]
    f = lambda c: c["facts"].get(key, {})  # noqa: E731
    hot = [c for c in ind if f(c).get("hot") == "hot"]
    num_ = [c for c in hot if c["kind"] != "label" and c["pos"] is not None]
    lab = [c for c in hot if c not in num_]
    lo = sorted((c for c in num_ if f(c).get("k") == 0), key=lambda c: (c["pos"], c["code"]))
    hi = sorted((c for c in num_ if f(c).get("k") != 0), key=lambda c: (-c["pos"], c["code"]))
    grp = len({c["l2"] for c in hot})

    def note(c):
        t = ""
        if c["status"] in ("substitute", "partial"):
            t += f'<span class="tag-q">{E(c["status_cn"])}</span>'
        if c.get("stale"):
            t += f'<span class="tag-q">数据到 {E(str(c["stale"]))}</span>'
        return t

    # 同一行左右两边都有名字时，中间的空当按两边名字的长短分，谁也不压谁（超出的收成省略号，全名在提示里）
    wid = lambda c: sum(1.0 if ord(ch) > 0x2E7F else 0.55 for ch in c["name"]) + 4 + (5 if note(c) else 0)  # noqa: E731

    def room(i, side) -> float:
        a, b = (lo[i] if i < len(lo) else None), (hi[i] if i < len(hi) else None)
        xa, xb = (ruler_x(a["pos"]) if a else 0.0), (ruler_x(b["pos"]) if b else 100.0)
        if a and b:
            t = max(xb - xa, 0) * wid(a) / (wid(a) + wid(b))
            return t if side == "lo" else max(xb - xa, 0) - t
        return xb - xa

    def flags(cs, side):
        out = []
        for i, c in enumerate(cs[:MAX_FLAG]):
            x = ruler_x(c["pos"])
            st = f"left:{x:.2f}%" if side == "lo" else f"right:{100 - x:.2f}%"
            out.append(f'<li class="fl fl-{side}" style="{st};--r:{i};--mw:{room(i, side):.0f}"><a href="#lib/{E(c["code"])}" title="{E(c["name"])}"><b>{num(c["pos"] * 100, 1)}</b><span>{E(c["name"])}</span>{note(c)}</a></li>')
        return "".join(out)
    rows = max(min(max(len(lo), len(hi)), MAX_FLAG), 4)
    more = [f"低端另 {len(lo) - MAX_FLAG} 个" if len(lo) > MAX_FLAG else "", f"高端另 {len(hi) - MAX_FLAG} 个" if len(hi) > MAX_FLAG else ""]
    more = [x for x in more if x]
    ticks = "".join(f'<i style="left:{ruler_x(c["pos"]):.2f}%"{" class=on" if c in num_ else ""}></i>' for c in ind if c["kind"] != "label" and c["pos"] is not None)
    ax = "".join(f'<span style="left:{ruler_x(q):.2f}%">{t}</span>' for q, t in ((0, "0"), (.05, "5"), (.25, "25"), (.5, "50"), (.75, "75"), (.95, "95"), (1, "100")))
    body = (f'<ul class="fls" aria-label="低端 {len(lo)} 个">{flags(lo, "lo")}</ul><ul class="fls" aria-label="高端 {len(hi)} 个">{flags(hi, "hi")}</ul>'
            if num_ else '<p class="fl-0">没有指标到极端档</p>')
    extra = ""
    if lab or more:
        extra = ('<p class="fl-x">' + "".join(f"<span>{E(x)}</span>" for x in more)
                 + "".join(f'<a href="#lib/{E(c["code"])}">{E(c["name"])}<b>{E(str(c["value"]))}</b></a>' for c in lab) + "</p>")
    n = len(hot)
    return (f'<section class="b2-r" aria-labelledby="ov-ext"><header class="hd"><h3 id="ov-ext" class="st">哪些指标到了极端</h3>'
            f'<span class="hd-s"><b{" class=hot-n" if n else ""}>{n}</b> 个{f" · 来自 {grp} 组" if n else ""} · 共 {counts["n"]} 个独立指标{tip(E("分位在自己历史的最低 5% 或最高 5%，且历史上到过 3 次以上，才算极端档。同一个数在两处用到的只算一次。尺子头尾各 5% 放大了画。"), "极端档怎么算")}</span>'
            f'<a class="lk" href="#lib">三级指标{icon("arrow")}</a></header>'
            f'<div class="ru" style="--n:{rows}">{body}<div class="ru-b" aria-hidden="true">{ticks}</div><div class="ru-ax" aria-hidden="true">{ax}<em style="left:{(ruler_x(0) + ruler_x(.05)) / 2:.2f}%">放大</em><em style="left:{(ruler_x(.95) + ruler_x(1)) / 2:.2f}%">放大</em></div></div>{extra}</section>')


# ---------------------------------------------------------------------- 4. 逐日记录、历次停留
def log20(ctx) -> str:
    """近 20 个交易日：判定的格、当天分数落点的格、两维得分、情绪取自哪一侧。左旧右新，一天一列。"""
    o, p = ctx.o.tail(N_LOG), ctx.p
    raw = raw_cells(o, p["trend"]["bands"], p["temperature"]["bands"])
    cell = o["cell"].astype(int).to_numpy()
    n = len(o)
    days = [t.strftime("%m-%d") for t in o.index]
    head = "".join(f'<th scope="col"{" class=now" if i == n - 1 else ""}><span class="{"" if i in (0, n - 1) or (i < n - 2 and o.index[i].weekday() < o.index[i - 1].weekday()) else "lg-hid"}">{d}</span></th>' for i, d in enumerate(days))

    def tr(name, cells, note=""):
        return f'<tr><th scope="row">{name}{note}</th>{"".join(cells)}</tr>'
    dec = []
    for i, k in enumerate(cell):
        cf = k in (3, 9) and yes(o["confirmed"].iloc[i])
        wait = k in (3, 9) and not cf
        first = i == 0 or cell[i - 1] != k
        last = i == n - 1 or cell[i + 1] != k
        cls = " ".join(x for x in ("jd", "ed" if cf else "wt" if wait else "", "fs" if first else "", "ls" if last else "", "now" if i == n - 1 else "") if x)
        say = "经确认" if cf else "未确认" if wait else ""
        dec.append(f'<td class="{cls}"><b title="{days[i]} {CIRCLED[k - 1]} {E(neutral_name(k))}{"，" + say if say else ""}">{CIRCLED[k - 1]}</b>{f"<span class=sr>{say}</span>" if say else ""}</td>')
    # 落点与判定同格时只留一个点，不同格才写编号：一眼看出差在哪几天
    rw = [f'<td class="df">{CIRCLED[raw[i] - 1]}</td>' if raw[i] != cell[i] else '<td class="sm"><span aria-hidden="true">·</span><span class="sr">同判定</span></td>' for i in range(n)]

    def bars(col, lo, hi, sign):
        out = []
        for i, v in enumerate(o[col].astype(float)):
            if isnan(v):
                out.append('<td class="br na"><span class="sr">缺数据</span></td>')
                continue
            base = 0.0 if sign else lo
            a, b = sorted(((max(min(v, hi), lo) - lo) / (hi - lo) * 100, (base - lo) / (hi - lo) * 100))
            out.append(f'<td class="br{" sg" if sign else ""}"><i style="bottom:{a:.1f}%;height:{max(b - a, 1.5):.1f}%" title="{days[i]} {num(v, 2, sign)}"></i><span class="sr">{num(v, 2, sign)}</span></td>')
        return out
    side = []
    for i, (h, q) in enumerate(zip(o["heat"].astype(float), o["panic"].astype(float))):
        if isnan(h) or isnan(q):
            side.append('<td class="na"><span class="sr">缺数据</span></td>')
        else:
            side.append(f'<td class="sd {"h" if h >= q else "p"}" title="{days[i]} 热合成 {num(h, 2)} · 恐慌合成 {num(q, 2)}">{"热" if h >= q else "恐"}</td>')
    diff = int((raw != cell).sum())
    return (f'<section class="b4-l" aria-labelledby="ov-log"><header class="hd"><h3 id="ov-log" class="st">近 {n} 个交易日逐日记录</h3>'
            f'<span class="hd-s">{diff} 天分数落点与判定不同格{tip(E("判定要越过退出线并连续确认才换档，所以分数先到、判定后到。落点一行写的是当天分数直接落在哪一格，只作对照，不是判定。"), "判定和落点为什么会不同")}</span></header>'
            '<div class="lg2-x" tabindex="0" role="region" aria-label="逐日记录表"><table class="lg2"><thead><tr><th scope="col"><span class="sr">项目</span></th>' + head + "</tr></thead><tbody>"
            + tr("判定", dec) + tr("分数落点", rw) + tr("趋势分", bars("trend", -1.0, 1.0, True), "<small>−1 ~ +1</small>") + tr("温度分", bars("temp", 0.0, 1.0, False), "<small>0 ~ 1</small>") + tr("情绪取自", side)
            + "</tbody></table></div></section>")


def stays(o, c: int) -> dict:
    """这一格的历次停留（只数模型已有的判定）：每段天数、起止、之后去了哪；最后一段是截止日所在的这段（还没结束）。"""
    cell = o["cell"].astype(int).to_numpy()
    out, i, n = [], 0, len(cell)
    while i < n:
        j = i
        while j + 1 < n and cell[j + 1] == cell[i]:
            j += 1
        if cell[i] == c:
            out.append({"n": j - i + 1, "a": o.index[i], "b": o.index[j], "to": int(cell[j + 1]) if j + 1 < n else None})
        i = j + 1
    cur = out[-1] if out and out[-1]["to"] is None else None
    done = [x for x in out if x["to"] is not None]
    to: dict = {}
    for x in done:
        to[x["to"]] = to.get(x["to"], 0) + 1
    return {"runs": out, "done": done, "cur": cur, "to": sorted(to.items(), key=lambda kv: (-kv[1], kv[0]))}


def stay_html(ctx) -> str:
    c = ctx.c
    s = stays(ctx.o, c)
    cur, done = s["cur"], s["done"]
    n = cur["n"]
    if not done:
        return (f'<section class="b4-r" aria-labelledby="ov-stay"><header class="hd"><h3 id="ov-stay" class="st">{CIRCLED[c - 1]} 历次停留多久</h3></header><p class="note">历史上还没有结束过的一段</p></section>')
    mx = max(x["n"] for x in s["runs"])
    reach = sum(1 for x in done if x["n"] >= n)
    med = float(np.median([x["n"] for x in done]))
    hgt = lambda v: v / mx * 100  # noqa: E731  高度就是天数（从 0 起）；短段看不清时读下面的三个数
    def bar(x):
        cls = "cur" if x is cur else "ge" if x["n"] >= n else ""
        then = "，还没结束" if x is cur else f"，之后去 {CIRCLED[x['to'] - 1]}"
        return f'<i class="{cls}" style="height:{hgt(x["n"]):.1f}%" title="{x["a"].date()} 起 {x["n"]} 天{then}"></i>'
    bars = "".join(bar(x) for x in s["runs"])
    to = "".join(f'<li><a href="#grid-c{k}">{CIRCLED[k - 1]}</a><i style="--w:{v / len(done) * 100:.1f}%"></i><b>{v}</b></li>' for k, v in s["to"])
    return (f'<section class="b4-r" aria-labelledby="ov-stay"><header class="hd"><h3 id="ov-stay" class="st">{CIRCLED[c - 1]} 历次停留多久</h3><span class="hd-s">已结束 {len(done)} 段</span></header>'
            f'<div class="sy"><div class="sy-p" role="img" aria-label="{CIRCLED[c - 1]} 从早到晚 {len(done)} 段已结束，{reach} 段到过第 {n} 天，最长 {mx} 天，中位 {num(med, 0 if med.is_integer() else 1)} 天；这一次到第 {n} 天，还没结束">'
            f'<div class="sy-b" style="--n:{len(s["runs"])}">{bars}</div><span class="sy-l" style="bottom:{hgt(n):.1f}%"><b>第 {n} 天</b></span><span class="sy-mx">{mx} 天</span></div><p class="sy-x" aria-hidden="true"><span>{s["runs"][0]["a"].year} 年起，一柱一段</span><span>这一次</span></p>'
            f'<dl class="sy-f"><div><dt>到过第 {n} 天</dt><dd>{reach} <small>段</small></dd></div><div><dt>中位</dt><dd>{num(med, 0 if med.is_integer() else 1)} <small>天</small></dd></div><div><dt>最长</dt><dd>{mx} <small>天</small></dd></div></dl>'
            f'<div class="sy-t"><span>结束后去了<small>（次）</small></span><ul>{to}</ul></div></div></section>')


# ---------------------------------------------------------------------- 复制结论
def conclusion(ctx, status, groups, run: int, oversold, hot: int | None) -> str:
    """一段能直接发出去的结论：带着「未确认」「口径待确认」这些标签，不加判断。"""
    r, c = ctx.r, ctx.c
    kind, ptxt, _ = status
    st = "" if kind == "plain" else f"（{ptxt}）"
    out = [f"A股全市场状态，截至 {ctx.t.date()}：{CIRCLED[c - 1]} {neutral_name(c)}{st}，已连续 {run} 个交易日。",
           f"趋势分 {num(r['trend'], 2, True)}，温度分 {num(r['temp'], 2)}。"]
    if kind == "wait":
        g = next(x for x in groups if x["kind"] == "confirm" and x["target"] == c)
        its = [x for x in g["node"].items if not (isinstance(x, Leaf) and x.skip)]
        out.append(f"{g['title']}满足 {sum(1 for x in its if kleene(x) is True)}/{len(its)}（这条口径待经理确认）。")
    if oversold is not None:
        from .oversold_view import lv_name
        lv = int(oversold.lv["level"].iloc[-1])
        out.append(f"超跌分级：{lv_name(oversold.cfg, lv) if lv else '未到一级'}。")
    if hot is not None:
        out.append(f"到极端档的三级指标 {hot} 个。")
    return "".join(out)

