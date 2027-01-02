"""01 市场总览（第四版，2026-12-28 主人定「照完整稿做」）：在日带上选一天，首屏、侧栏的环、水位一起换成那一天。

近 20 个交易日每天的说法都在这里拼好：截止日那天直接写进页面（关掉脚本也读得到），其余各天写进 docs/home-data.js，
docs/home.js 只负责换上去。判定、确认条件、文字只有这一处写法，脚本里不重写任何判断。
按「站在那一天」算：每一天只用到那天为止的数据（make_ctx 截断），所以旧日子显示的就是当时的判定。
"""
from __future__ import annotations

import json
import math

import numpy as np

from ..model import CIRCLED, SEMANTIC, TEMP_ITEMS, neutral_name, trend_sub_names
from .charts import TEMP_NAME, TREND_NAME, n_wait, yes
from .fmt import E, isnan, num, pct, tip
from .icons import TREND_GLYPH, icon, trend_mark
from .logic import Leaf, kleene
from .overview import big, conclusion, stays
from .plane import gap, plane_base, plane_day, raw_cells
from . import tide

N_DAY = 20          # 日带有几天（同状态平面的轨迹）
WD = "一二三四五六日"
RING = {"trend": ("趋势分", TREND_NAME), "temp": ("温度分", TEMP_NAME)}


# ---------------------------------------------------------------------- 换档进度
def ring(k: int, on: int, inner: str) -> str:
    """换档环：一段 = 一天，满一圈就换档。"""
    r, c, g = 13, 15, 0.2 if k > 1 else 0.0
    out = []
    for i in range(k):
        a, b = (i / k) * 2 * math.pi - math.pi / 2 + g / 2, ((i + 1) / k) * 2 * math.pi - math.pi / 2 - g / 2
        d = f"M{c + r * math.cos(a):.2f} {c + r * math.sin(a):.2f}A{r} {r} 0 0 1 {c + r * math.cos(b):.2f} {c + r * math.sin(b):.2f}"
        out.append(f'<path class="t" d="{d}"/><path class="v{" on" if i < on else ""}" d="{d}"/>')
    return (f'<svg class="hx-ring{" go" if on else ""}" viewBox="0 0 30 30" fill="none" stroke-width="2.4" stroke-linecap="round" aria-hidden="true" focusable="false">'
            f'{"".join(out)}{inner}</svg>')


def due(ctx) -> str:
    """两维各离换档几天。数的是「离开当前档」的连续天数（trend_cnt），不是连续待在候选档的天数：中间可以先指向走平、再指向下行。"""
    r, p, out = ctx.r, ctx.p, []
    for dim, key in (("trend", "trend"), ("temp", "temperature")):
        lab, nm = RING[dim]
        lvl, n, k = int(r[f"{dim}_lvl"]), int(r[f"{dim}_cnt"]), int(p[key]["confirm_days"])
        cand = int(r[f"{dim}_cand"]) if n else lvl
        _, dist, is_exit = gap(p, dim, float(r[dim]), lvl)
        to = f"指向{nm[cand]}" if n else f"离{'退出线' if is_exit else '档界'} {num(dist, 3)}"
        inner = (f'<use href="#i-{TREND_GLYPH[cand]}" x="9" y="9" width="12" height="12"/>' if dim == "trend" else f'<circle class="hx-m{cand}" cx="15" cy="15" r="4.5"/>')
        out.append(f'<li><a href="#me-sw" data-tip="离开{nm[lvl]} {n} / {k} 天" data-tipv="{to}">{ring(k, n, inner)}<span class="sr">{lab}：</span>'
                   f'<span class="hx-dn">离开{nm[lvl]}<small>{to}</small></span><span class="hx-dc"><b>{n}</b> <small>/ {k} 天</small></span></a></li>')
    return "".join(out)


# ---------------------------------------------------------------------- 答案、事实、条件
def answer(ctx, status) -> dict:
    """no 格号、nm 格名（已转义）、cf 右边那几个字、k 画法：wait 空心、ok 实心、plain 语义名。"""
    c, kind = ctx.c, status[0]
    cf = {"wait": "未确认", "ok": "已确认"}.get(kind) or big(ctx.r["semantic"])
    return {"no": CIRCLED[c - 1], "nm": big(neutral_name(c)), "cf": cf, "k": kind}


def facts(ctx, *, run: int, n_cf, last_cf, miss: list[str], n_iv, n_iv_all: int, cd: dict) -> str:
    r, c, p = ctx.r, ctx.c, ctx.p
    out = [("已连续", f'<span id="hx-run">{run}</span> <small>个交易日</small>', f"在 {CIRCLED[c - 1]}")]
    if c in (3, 9):   # 近 20 日没有经确认时，写这一格历史上最近一次经确认是哪天
        o = ctx.o
        old = o.index[(o["cell"].astype(int) == c) & o["confirmed"].map(yes).astype(bool)]
        note = f"最近一次 {last_cf.strftime('%m-%d')}" if last_cf is not None else f"上次 {old[-1].date()}" if len(old) else "历史上没有过"
        if yes(r["confirmed"]) and (k := n_wait(o.tail(N_DAY))):   # 截止日已确认时大字不写「未确认」，轨迹上的空心点要在这里说明
            note = f"另有 {k} 天未确认"
        out.append((f"近 {N_DAY} 日经确认", f"{n_cf} <small>天</small>", note))
    out.append(('<a class="term" href="#me-conf" data-def>过渡态</a>', E(r["direction"]) if r["transition"] and r["direction"] else "是" if r["transition"] else "否",
                f"离档界 ≤ {num(p['confidence']['transition_band'], 2)}"))
    out.append((f'<a class="term" href="#me-conf" data-def>置信度</a><button type="button" class="ti" popovertarget="hx-tip-conf" aria-label="置信度怎么算">{icon("info")}</button>',
                f'<span id="hx-conf">{num(r["confidence"], 2)}</span>', f"{cd['dim']}距档界 {num(cd['d'], 3)}"))
    note = f"缺数据：{'、'.join(miss)}" if miss else "输入齐全"
    if n_iv is not None and n_iv < n_iv_all:
        note = f"期权 IV {n_iv} / {n_iv_all} 个品种 · " + note
    out.append(('<a class="term" href="#me-gap">数据</a>' + ('<span class="tag-q">低置信</span>' if r["low_conf"] else ""),
                f"{int(r['n_temp'])} / {len(TEMP_ITEMS)} <small>温度项</small>", E(note)))
    return "".join(f'<div><dt>{a}</dt><dd>{b}</dd><dd class="n">{n}</dd></div>' for a, b, n in out)


def _seg(k: int, n: int) -> str:
    return f'<span class="hx-seg" aria-hidden="true">{"<i class=on></i>" * k}{"<i></i>" * (n - k)}</span>'


def _cond(g, group_result, tbd) -> str:
    its = [x for x in g["node"].items if not (isinstance(x, Leaf) and x.skip)]
    ok = sum(1 for x in its if kleene(x) is True)
    cls, word = group_result(g)
    word, _, extra = word.partition("（")
    return (f'<div class="hx-cd {cls}"><a href="#cg-{g["key"]}">{E(g["title"].replace("开始条件", ""))}</a>{tbd(g["key"])}<span class="q">{_seg(ok, len(its))}</span>'
            f'<b>{ok} / {len(its)}</b><span class="r">{E(word)}{"<small>含缺数据</small>" if "缺数据" in extra else ""}</span></div>')


def _leaf(x: Leaf) -> str:
    """一条条件：名字、尺子（满足的一侧铺底、虚线是门槛、点是当前值，满足时实心）、当前值、门槛。"""
    q, svg = x.rule, ""
    if q is not None:
        at = lambda v: min(max((v - q.lo) / (q.hi - q.lo) * 100, 0), 100)  # noqa: E731
        t = at(q.thr)
        svg = (f'<s style="left:{t if q.above else 0:.1f}%;width:{100 - t if q.above else t:.1f}%"></s><u style="left:{t:.1f}%"></u>'
               f'<i{" class=ok" if x.ok else ""} style="left:{at(q.now[0]):.1f}%"></i>')
    return (f'<div class="hx-lf"><span>{E(x.label.split("（")[0].split("：")[-1])}</span><span class="hx-rl" aria-hidden="true">{svg}</span>'
            f'<b>{E(x.value)}</b><small>需 {E(x.need)}</small></div>')


def conds(ctx, status, groups, group_result, tbd, warns, warn_href, warn_value) -> tuple[bool, str]:
    """(只有一栏吗, HTML)。左栏：③ / ⑨ 的二次确认和每条门槛；右栏：override、底部修复、关键预警、复制结论。"""
    c, r, kind = ctx.c, ctx.r, status[0]
    left = ""
    for g in groups:
        if g["kind"] == "confirm" and g["target"] == c and g["applies"]:
            left += _cond(g, group_result, tbd) + "".join(_leaf(x) for x in g["node"].items if isinstance(x, Leaf) and not x.skip)
    if c in (3, 9):
        say = f"确认后为「{SEMANTIC[c]}」" if kind == "wait" else f"由{r['override']} override 判定为「{r['semantic']}」" if r["override"] else f"语义名「{SEMANTIC[c]}」"
        left += f'<div class="hx-cd"><span class="hx-sem">{E(say)}</span><button type="button" class="ti" popovertarget="hx-tip-sem" aria-label="语义名的规则">{icon("info")}</button></div>'
    own = [g for g in groups if g["kind"] == "override" and g["target"] == c]
    right = "".join(_cond(g, group_result, tbd) for g in own + [g for g in groups if g["kind"] == "override" and g not in own] + [g for g in groups if g["key"] == "repair" and g["applies"]])
    w = "".join(f'<a href="{warn_href(x)}">{E(x.split("（")[0])}{(" " + E(warn_value(ctx, x))) if warn_value(ctx, x) else ""}</a>' for x in warns)
    right += f'<div class="hx-wn"><span>关键预警</span>{w or "<b>无</b>"}</div>'
    right += (f'<div class="hx-cd hx-cpl"><button type="button" class="hx-cp" id="hx-cp"><span class="hx-swap" aria-hidden="true">{icon("copy")}{icon("check")}</span><span>复制结论</span></button></div>')
    return not left, (f"<div>{left}</div>" if left else "") + f"<div>{right}</div>"


# ---------------------------------------------------------------------- 两个分数
def score(ctx, dim: str) -> dict:
    """平均分、档、比前一日、每一项的值和位置。位置是图上的百分比，由这里算好，脚本只往上写。"""
    r, p, o = ctx.r, ctx.p, ctx.o
    tr = dim == "trend"
    lo, hi = (-1.0, 1.0) if tr else (0.0, 1.0)
    pos = lambda x: round((min(max(x, lo), hi) - lo) / (hi - lo) * 100, 2)  # noqa: E731
    f = lambda x: num(x, 2, tr)  # noqa: E731
    lvl, v = int(r[f"{dim}_lvl"]), float(r[dim])
    mark = trend_mark(lvl) if tr else f'<i class="tp-d tp-{lvl}" aria-hidden="true"></i>'
    vals = [float(r[k]) if r[k] is not None else float("nan") for k in (trend_sub_names(p) if tr else TEMP_ITEMS)]
    prev = float(o[dim].iloc[-2]) if len(o) > 1 else float("nan")
    return {"v": f(v), "m": pos(v), "l": mark + RING[dim][1][lvl], "d": num(v - prev, 2, True),
            "q": [None if isnan(x) else pos(x) for x in vals], "t": ["—" if isnan(x) else f(x) for x in vals]}


def score_html(ctx, dim: str, s: dict) -> str:
    p, tr = ctx.p, dim == "trend"
    a, b = p["trend" if tr else "temperature"]["bands"]
    lo, hi = (-1.0, 1.0) if tr else (0.0, 1.0)
    pos = lambda x: (x - lo) / (hi - lo) * 100  # noqa: E731
    k = "t" if tr else "m"
    rows = "".join(f'<li{" class=na" if q is None else ""}><span>{E(n)}</span><span class="hx-lt" style="--q:{0 if q is None else q}"><s></s><i></i></span><b>{t}</b></li>'
                   for n, q, t in zip((trend_sub_names(p) if tr else TEMP_ITEMS).values(), s["q"], s["t"]))
    ax = "".join(f'<em style="left:{pos(x):.2f}%">{t}</em>' for x, t in ((lo, num(lo, 0)), (a, num(a, 2, tr)), (b, num(b, 2, tr)), (hi, num(hi, 0, tr))))
    return (f'<section class="hx-sc" aria-labelledby="hx-{k}"><header><h3 id="hx-{k}"><a href="#subitems-{dim}">{RING[dim][0]}</a></h3><b class="hx-v" id="hx-{k}v">{s["v"]}</b>'
            f'<span class="hx-lv" id="hx-{k}l">{s["l"]}</span><span class="hx-dl">比前一日 <b id="hx-{k}d">{s["d"]}</b></span></header>'
            f'<div class="hx-lo" id="hx-{k}r" style="--m:{s["m"]};--g1:{pos(a):.2f}%;--g2:{pos(b):.2f}%"><ul>{rows}</ul><div class="hx-ax" aria-hidden="true"><span></span><span>{ax}</span></div></div></section>')


# ---------------------------------------------------------------------- 日带
def tape(days: list[dict]) -> str:
    """近 20 日，一天一列。整条是一个滑块（docs/home.js 加上角色和键盘），读屏由滑块的取值念每一天；没有脚本时各行照样看得见。"""
    n = len(days)

    def row(name, cells, cls="", note=""):
        return f'<span class="hx-rh{cls}">{name}{f"<small>{note}</small>" if note else ""}</span>' + "".join(cells)
    head, dec, raw, tr, tm, side, chg = [], [], [], [], [], [], []
    mark = ["" if i == n - 1 or (i < n - 2 and (i == 0 or WD.index(d["wd"]) <= WD.index(days[i - 1]["wd"]))) else " lo" for i, d in enumerate(days)]   # 只写每周第一天和截止日，免得挤
    nxt = n - 1
    for i in range(n - 2, -1, -1):   # 手机上一列只有 11–15px，离后一个日期不到 3 列的不写（nr）；更窄的屏上，截止日旁边的两列由样式表再收
        if not mark[i]:
            mark[i], nxt = (" nr", nxt) if nxt - i < 3 else ("", i)
    for i, d in enumerate(days):
        now = " on" if i == n - 1 else ""
        head.append(f'<span class="hx-c dt{mark[i]}{now}" data-i="{i}">{d["d"][5:]}</span>')
        fs, ls = i == 0 or days[i - 1]["c"] != d["c"], i == n - 1 or days[i + 1]["c"] != d["c"]
        dec.append(f'<span class="hx-c jd {({"wait": "wt", "ok": "ed"}).get(d["k"], "pl")}{" fs" if fs else ""}{" ls" if ls else ""}">{d["no"]}</span>')
        same = d["raw"] == d["c"]
        raw.append(f'<span class="hx-c hx-x{" sm" if same else ""}">{"·" if same else CIRCLED[d["raw"] - 1]}</span>')
        v = d["trend"]
        tr.append(f'<span class="hx-bar z{now}" data-i="{i}"><i class="{"dn" if v < 0 else "up"}{" mn" if abs(v) < 0.1 else ""}" style="--h:{max(abs(v) * 50, 2):.1f}%"></i></span>')
        tm.append(f'<span class="hx-bar m hx-x{now}" data-i="{i}"><i style="--h:{d["temp"] * 100:.1f}%"></i></span>')
        hot = isnan(d["heat"]) or isnan(d["panic"])
        side.append('<span class="hx-c hx-x hx-na"></span>' if hot else f'<span class="hx-c hx-x{" sm" if d["heat"] >= d["panic"] else ""}">{"热" if d["heat"] >= d["panic"] else "恐"}</span>')
        z = d["chg"]
        zero = isnan(z) or abs(z * 100) < 0.005
        chg.append(f'<span class="hx-c hx-x hx-chg{"" if zero else " up" if z > 0 else " dn"}">{num(None if isnan(z) else z * 100, 2, True)}</span>')
    body = (row("", head) + row("判定", dec) + row("分数落点", raw, " hx-x") + row("趋势分", tr, "", "−1 ~ +1") + row("温度分", tm, " hx-x", "0 ~ 1")
            + row("情绪取自", side, " hx-x") + row("中证全指", chg, " hx-x hx-chg", "涨跌 %"))
    diff = sum(d["raw"] != d["c"] for d in days)
    why = tip(E("判定要越过退出线并连续确认才换档，所以分数先到、判定后到。落点一行写的是当天分数直接落在哪一格，只作对照，不是判定。"), "判定和落点为什么会不同")
    return (f'<section class="hx-tape" id="hx-tape" aria-labelledby="hx-tape-t" style="--n:{n}"><header><h3 id="hx-tape-t" class="st">近 {n} 个交易日</h3><span class="hx-s">{diff} 天分数落点与判定不同格</span>{why}'
            f'<div class="hx-step"><button type="button" class="hx-back" id="hx-back" hidden>回到 {days[-1]["d"][5:]}</button>'
            f'<button type="button" class="hx-ib" id="hx-prev" aria-label="前一个交易日">{icon("chevron", "ic flip")}</button><output id="hx-day">{days[-1]["d"][5:]} 周{days[-1]["wd"]}</output>'
            f'<button type="button" class="hx-ib" id="hx-next" aria-label="后一个交易日" aria-disabled="true">{icon("chevron")}</button>'
            f'<button type="button" class="hx-more" id="hx-more" aria-expanded="false" aria-controls="hx-grid"><span>逐日明细</span>{icon("chevron", "ic hx-chev")}</button></div></header>'
            f'<div class="hx-grid" id="hx-grid" style="--i:{n - 1}"><i class="hx-hov"></i><i class="hx-slab"></i>{body}</div></section>')


# ---------------------------------------------------------------------- 历次停留
def stay_html(ctx) -> str:
    c = ctx.c
    s = stays(ctx.o, c)
    cur, done = s["cur"], s["done"]
    n = cur["n"]
    head = f'<h3 id="hx-stay-t" class="st">{CIRCLED[c - 1]} 历次停留多久</h3>'
    if not done:
        return f'<section class="hx-stay" aria-labelledby="hx-stay-t"><header class="hd">{head}</header><p class="note">历史上还没有结束过的一段</p></section>'
    mx = max(x["n"] for x in s["runs"])
    reach = sum(1 for x in done if x["n"] >= n)
    med = float(np.median([x["n"] for x in done]))
    m = num(med, 0 if med.is_integer() else 1)

    def bar(x):
        cls = "cur" if x is cur else "ge" if x["n"] >= n else ""
        then = "，还没结束" if x is cur else f"，之后去 {CIRCLED[x['to'] - 1]}"
        return f'<i{f" class={cls}" if cls else ""} style="height:{x["n"] / mx * 100:.1f}%" title="{x["a"].date()} 起 {x["n"]} 天{then}"></i>'
    to = "".join(f'<span>{"结束后去了" if i == 0 else ""}</span><a href="#grid-c{k}">{CIRCLED[k - 1]}</a><i style="--w:{v / len(done) * 100:.1f}%"></i><b>{v}<span class="sr"> 次</span></b>' for i, (k, v) in enumerate(s["to"]))
    say = f"{CIRCLED[c - 1]} 从早到晚 {len(done)} 段已结束，{reach} 段到过第 {n} 天，最长 {mx} 天，中位 {m} 天；这一次到第 {n} 天，还没结束"
    y = n / mx * 100
    return (f'<section class="hx-stay" aria-labelledby="hx-stay-t"><header class="hd">{head}<span class="hd-s">已结束 {len(done)} 段</span></header><div class="hx-sg"><div>'
            f'<div class="hx-stb" role="img" aria-label="{say}">{"".join(bar(x) for x in s["runs"])}<u style="bottom:{y:.1f}%"><b>第 {n} 天</b></u>{f"<em>{mx} 天</em>" if y < 84 else ""}</div>'
            f'<p class="hx-stx" aria-hidden="true"><span>{s["runs"][0]["a"].year} 年起，一柱一段</span><span>这一次</span></p></div>'
            f'<div><dl class="hx-stf"><div><dt>到过第 {n} 天</dt><dd>{reach} <small>段</small></dd></div><div><dt>中位</dt><dd>{m} <small>天</small></dd></div><div><dt>最长</dt><dd>{mx} <small>天</small></dd></div></dl>'
            f'<div class="hx-sto">{to}</div></div></div></section>')


# ---------------------------------------------------------------------- 逐日
def day_models(full, oversold=None, hot: int | None = None, lib=None) -> list[dict]:
    """近 20 日，每天一份。full 是截止日的 Ctx；每一天按「只有到那天的数据」重取，再调和截止日同一套函数。
    lib：三级指标库，侧栏的水位（w）和股债性价比（q）从里面取；没有时水位只剩站上 20 日线。"""
    from ..model import _near
    from .views import (IV_CODES, confirm_groups, group_result, iv_avail, make_ctx, missing_inputs, recent_confirms, run_length, semantic_status, tbd,
                        uses_iv, warn_href, warn_value)
    p, idx = full.p, full.o.index
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    wa = full.ind["WA"].reindex(idx)
    share = full.o["cell"].value_counts(normalize=True)
    days = []
    for t in idx[-N_DAY:]:
        last = t == idx[-1]
        cx = full if last else make_ctx(full.out.loc[:t], full.ind.loc[:t], full.pct.loc[:t], full.ev, full.info, p)
        r, c = cx.r, cx.c
        status, run, groups = semantic_status(cx), run_length(cx.o, c), confirm_groups(cx)
        n_cf, last_cf = recent_confirms(cx, N_DAY) if c in (3, 9) else (None, None)
        warns = [w for w in (r["warnings"] or "").split("；") if w]
        (dx, bx), (dy, by) = _near(float(r["trend"]), tuple(tb)), _near(float(r["temp"]), tuple(mb))
        cd = {"dim": "趋势分" if dx <= dy else "温度分", "d": min(dx, dy)}
        one, cond = conds(cx, status, groups, group_result, tbd, warns, warn_href, warn_value)
        i = idx.get_loc(t)
        br = float(r["breadth20"])
        a = answer(cx, status)
        say = f"{t.date()} {a['no']} {neutral_name(c)}{'，' + status[1] if status[0] != 'plain' else ''}，趋势分 {num(r['trend'], 2, True)}，温度分 {num(r['temp'], 2)}"
        chg = float(wa.iloc[i] / wa.iloc[i - 1] - 1) if i else float("nan")
        days.append({
            "d": str(t.date()), "wd": WD[t.weekday()], "c": c, **a, "tl": int(r["trend_lvl"]), "ml": int(r["temp_lvl"]), "run": str(run), "conf": num(r["confidence"], 2),
            "raw": int(raw_cells(cx.o.tail(1), tb, mb)[0]), "trend": float(r["trend"]), "temp": float(r["temp"]), "heat": float(r["heat"]), "panic": float(r["panic"]), "chg": chg,
            "facts": facts(cx, run=run, n_cf=n_cf, last_cf=last_cf, miss=missing_inputs(cx), n_iv=len(iv_avail(cx)) if uses_iv(cx) else None, n_iv_all=len(IV_CODES), cd=cd),
            "one": one, "conds": cond, "due": due(cx), "t": score(cx, "trend"), "m": score(cx, "temp"), "br": None if isnan(br) else br,
            "w": tide.day_levels(lib, t, None if isnan(br) else br, last), "q": tide.day_erp(lib, t),
            "plane": plane_day(cx.o, p, status[0] == "wait", share),
            "tip": [f"两维各看离最近的档界多远：趋势分距 {num(bx, 2, bx > 0)} 差 {num(dx, 3)}，温度分距 {num(by, 2)} 差 {num(dy, 3)}。取近的那个（{cd['dim']}）÷ {num(p['confidence']['scale'], 2)}。不是概率，换档看退出线。",
                    status[2] + "。"],
            "say": say, "sayv": say + f"，中证全指 {num(None if isnan(chg) else chg * 100, 2, True)}%" + (f"，站上 20 日线 {pct(br)}" if not isnan(br) else ""),
            "copy": conclusion(cx, status, groups, run, oversold if last else None, hot if last else None),   # 超跌分级和三级指标只有截止日的读数
            "miss": [n for k, n in TEMP_ITEMS.items() if isnan(float(r[k]) if r[k] is not None else None)], "n_temp": int(r["n_temp"]),
        })
    return days


def asset(days: list[dict], typeset) -> str:
    """docs/home-data.js：脚本换日子时要用的那几样。HTML 片段和写进页面的同一份；同样的图上文字只存一次。"""
    labs: list[str] = []
    out, tw = [], tide.asset(days)
    for d, sd in zip(days, tw["days"]):
        pl = d["plane"]
        lab = pl["lab"]
        if lab not in labs:
            labs.append(lab)
        out.append({**{k: d[k] for k in ("d", "wd", "c", "no", "k", "tl", "ml", "run", "conf", "one", "tip", "say", "sayv", "copy", "br", "t", "m")},
                    "nm": d["nm"], "cf": d["cf"], "facts": typeset(d["facts"]), "conds": typeset(d["conds"]), "due": typeset(d["due"]),
                    "p": {**{k: pl[k] for k in ("x", "y", "buf", "dims", "desc")}, "lab": labs.index(lab)}, **sd})
    txt = json.dumps({"days": out, "labs": labs, "tide": tw["tide"], "win": tide.WIN}, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("</", "<\\/")
    return f"window.MSHome={txt};\n"


# ---------------------------------------------------------------------- 整页
def note_partial(d: dict) -> str:
    """截止日的温度分少了项：生成时就写在页面上，和更新状态的提醒条各写各的。"""
    if not d["miss"]:
        return ""
    return (f'<div class="hx-note" id="hx-note-p">{icon("alert")}<p><b>能看，温度分少{"一两三"[min(len(d["miss"]), 3) - 1]}项</b> <span>{E("、".join(d["miss"]))}没有读数 · 按其余 {d["n_temp"]} 项算</span></p></div>')


# 窄屏上日带排在答案下面。读到这里就挪，赶在第一次画出来之前，页面不跳；之后转屏、改窗口宽度由 home.js 接着管
TAPE_UP = ('<span id="hx-slot" hidden></span><script>if(matchMedia("screen and (max-width:960px)").matches)'
           'document.getElementById("hx-ans").after(document.getElementById("hx-tape"))</script>')


def view_home(ctx, days: list[dict], header: str, b2: str, chart: str) -> str:
    """days：day_models 的结果；header：读屏用的页头；b2：超跌几级和极端指标；chart：主图。"""
    d = days[-1]
    wait = d["k"] == "wait"
    fig = (f'<figure class="hx-p"><figcaption class="sr" id="hx-pd">{E(d["plane"]["desc"])}</figcaption>{plane_base(ctx.o, ctx.p, N_DAY, d["plane"], wait)}</figure>')
    return (f'<section id="today" class="view is-active" aria-labelledby="h-today" data-title="市场总览">{header}'
            f'<div class="hx-h"><p class="hx-qs" id="hx-qs">今天在哪一格，确认了吗？</p><a class="hx-hp" href="#help" data-guide>{icon("help")}怎么看</a></div>'
            f'<div class="hx-note" id="hx-note" hidden></div>{note_partial(d)}'
            f'<div class="hx-hero"><div class="hx-l"><div class="hx-ans" id="hx-ans"><h3 class="hx-an"><span id="hx-no">{d["no"]}</span><span id="hx-nm">{d["nm"]}</span></h3>'
            f'<p class="hx-cf is-{d["k"]}" id="hx-cf">{d["cf"]}</p></div>'
            f'<dl class="hx-facts" id="hx-facts">{d["facts"]}</dl>'
            f'<div class="hx-due-m"><p class="hx-gh">换档进度<button type="button" class="ti" popovertarget="hx-tip-sw" aria-label="换档进度怎么数">{icon("info")}</button></p><ul class="hx-due" id="hx-due-m">{d["due"]}</ul>'
            f'{tide.erp_phone(d)}{water_row(d)}</div>'
            f'<div class="hx-conds{" one" if d["one"] else ""}" id="hx-conds">{d["conds"]}</div>'
            f'<div class="hx-scs">{score_html(ctx, "trend", d["t"])}{score_html(ctx, "temp", d["m"])}</div></div>{fig}</div>'
            f'{tape(days)}{TAPE_UP}<p class="hx-asof" id="hx-asof" hidden>以下仍是 {d["d"][5:]} 的读数</p>'
            + (f'<div class="hx-b2">{b2}</div>' if b2 else "") + chart + stay_html(ctx)
            + f'<span class="tpi" id="hx-tip-conf" popover>{E(d["tip"][0])}</span><span class="tpi" id="hx-tip-sem" popover>{E(d["tip"][1])}</span></section>')


def water_row(d: dict) -> str:
    """手机上的水位：侧栏收起来以后，这个数放进正文。"""
    if d["br"] is None:
        return ""
    return f'<div class="hx-mt" id="hx-mt" style="--w:{d["br"]:.4f}"><i aria-hidden="true"></i><span>站上 20 日线</span><b>{num(d["br"] * 100, 1)}<small>%</small></b></div>'
