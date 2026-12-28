"""市场总览里和「选哪一天」无关的几块：超跌几级（四级台阶）、哪些指标到了极端（两端放大的尺）、历次停留的统计、复制结论的那段话。
首屏、日带和整页的拼法在 home.py，状态平面在 plane.py。
所有数字取自模型输出、指标库和超跌分级的结果；几级、几个极端都由数据决定，版面对任何一天都成立。
"""
from __future__ import annotations

from ..model import CIRCLED, neutral_name
from .fmt import E, isnan, num, tip
from .icons import icon
from .logic import Leaf, kleene

MAX_FLAG = 9      # 极端指标每一侧最多写几个名字，其余收在「另 n 个」里，点一下就地展开


def big(name: str) -> str:
    """大字里的间隔号换成正文字体的小点：标题字体的「·」和字一样粗，读起来像项目符号。"""
    return E(name).replace("·", '<span class="mid">·</span>')


# ---------------------------------------------------------------------- 超跌几级、哪些指标到了极端
def _delta(now: float, prev: float, d: int = 2) -> str:
    """和上一交易日比（只写差多少，不着红绿：红绿只给收益）。"""
    if isnan(prev):
        return ""
    return f'<span class="sc3-d">比上一交易日 <b>{num(now - prev, d, True)}</b></span>'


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

    def rest(cs, side):   # 标不下的几个：原生折叠，不开脚本也能点开
        li = "".join(f'<li><a href="#lib/{E(c["code"])}"><b>{num(c["pos"] * 100, 1)}</b><span>{E(c["name"])}</span>{note(c)}</a></li>' for c in cs[MAX_FLAG:])
        return f'<details class="hx-rest"><summary>{side}另 {len(cs) - MAX_FLAG} 个{icon("chevron", "ic hx-chev")}</summary><ul>{li}</ul></details>' if li else ""
    more = rest(lo, "低端") + rest(hi, "高端")
    ticks = "".join(f'<i style="left:{ruler_x(c["pos"]):.2f}%"{" class=on" if c in num_ else ""}></i>' for c in ind if c["kind"] != "label" and c["pos"] is not None)
    ax = "".join(f'<span style="left:{ruler_x(q):.2f}%">{t}</span>' for q, t in ((0, "0"), (.05, "5"), (.25, "25"), (.5, "50"), (.75, "75"), (.95, "95"), (1, "100")))
    body = (f'<ul class="fls" aria-label="低端 {len(lo)} 个">{flags(lo, "lo")}</ul><ul class="fls" aria-label="高端 {len(hi)} 个">{flags(hi, "hi")}</ul>'
            if num_ else '<p class="fl-0">没有指标到极端档</p>')
    extra = ""
    if lab or more:
        extra = ('<div class="fl-x">' + more + "".join(f'<a href="#lib/{E(c["code"])}">{E(c["name"])}<b>{E(str(c["value"]))}</b></a>' for c in lab) + "</div>")
    n = len(hot)
    return (f'<section class="b2-r" aria-labelledby="ov-ext"><header class="hd"><h3 id="ov-ext" class="st">哪些指标到了极端</h3>'
            f'<span class="hd-s"><b{" class=hot-n" if n else ""}>{n}</b> 个{f" · 来自 {grp} 组" if n else ""} · 共 {counts["n"]} 个独立指标{tip(E("分位在自己历史的最低 5% 或最高 5%，且历史上到过 3 次以上，才算极端档。同一个数在两处用到的只算一次。尺子头尾各 5% 放大了画。"), "极端档怎么算")}</span>'
            f'<a class="lk" href="#lib">三级指标{icon("arrow")}</a></header>'
            f'<div class="ru" style="--n:{rows}">{body}<div class="ru-b" aria-hidden="true">{ticks}</div><div class="ru-ax" aria-hidden="true">{ax}<em style="left:{(ruler_x(0) + ruler_x(.05)) / 2:.2f}%">放大</em><em style="left:{(ruler_x(.95) + ruler_x(1)) / 2:.2f}%">放大</em></div></div>{extra}</section>')


# ---------------------------------------------------------------------- 历次停留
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

