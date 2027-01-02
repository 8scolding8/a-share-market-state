"""02 历史时间线（第三版 2026-12-23）：过去每一天在哪一格。

- 上面是主图（和总览、超跌分级页同一个交互组件，docs/charts.js 的 mainChart）：工具条一行，勾选、图例、读数排成左侧一栏。
- 下面是「一年一行」的年历：横向是当年第几个交易日，一天一格，新年在上。静态 SVG 由这里生成，不开脚本也能读；
  docs/app.js 只加两件事：鼠标指着某天时换读数行，点某一年把主图切到那一年。
- 只画模型输出里的档位、确认和 override，不另算口径；行尾的涨跌是中证全指当年收盘对上一年收盘。
"""
from __future__ import annotations

import pandas as pd

from ..model import CIRCLED, neutral_name
from .charts import TEMP_NAME, TREND_NAME, n_wait, timeline_svg, yes
from .fmt import E, num, pct, ret_cls, table, tip
from .icons import icon, trend_mark
from .mainchart import frame, full_buttons, range_buttons, trigger_days

# ---------------------------------------------------------------------- 年历：一行的画法（纵向单位 = CSS 像素，横向单位 = 交易日）
LANE = 22                                   # 一行画面的高
BASE = 18                                   # 格子的底边
TALL = {2: 11, 1: 7, 0: 3}                  # 格子的高：上行 / 走平 / 下行（颜色之外的第二种提示）
HOT, COLD, SURE = (3, 3), (19, 3), (0, 2)   # 上沿的高温线、下沿的低温线、最上面的经确认线：(y, 高)
WORDS = {"恐慌": "pan", "过热": "hot"}


def runs(q, v) -> list[tuple[int, int, object]]:
    """位置连续、取值相同的日子并成一段：(起点, 天数, 值)；值为 None 的日子不成段。"""
    out = []
    for a, x in zip(q, v):
        if x is None:
            continue
        if out and out[-1][2] == x and out[-1][0] + out[-1][1] == a:
            out[-1] = (out[-1][0], out[-1][1] + 1, x)
        else:
            out.append((int(a), 1, x))
    return out


def _bars(segs, y: int, h: int) -> str:
    return "".join(f"M{a} {y}h{n}v{h}h-{n}z" for a, n, _ in segs)


def _cell(c: int, segs, sure=()) -> str:
    """第 c 格的几段日子：格子（高矮、深浅 = 趋势档），高温加上沿线、低温加下沿线；sure：其中经确认的几段，最上面再加一道白线。"""
    t, m = 2 - (c - 1) // 3, (c - 1) % 3
    edge = {2: ("hi", HOT), 0: ("lo", COLD)}.get(m)
    return (f'<g class="yc-c c{c}"><path class="yc-t{t}" d="{_bars(segs, BASE - TALL[t], TALL[t])}"/>'
            + (f'<path class="yc-{edge[0]}" d="{_bars(segs, *edge[1])}"/>' if edge else "")
            + (f'<path class="yc-ok" d="{_bars(sure, *SURE)}"/>' if sure else "") + "</g>")


def glyph(c: int, w: int = 14) -> str:
    """图例和行尾用的一小格：和年历同一种画法。"""
    return f'<svg class="yc-g" viewBox="0 0 {w} {LANE}" width="{w}" height="{LANE}" aria-hidden="true" focusable="false">{_cell(c, [(0, w, c)])}</svg>'


def years(o: pd.DataFrame, cal: pd.DatetimeIndex, wa: pd.Series) -> tuple[list[dict], int]:
    """每年一条（旧年在前）和一年最多几个交易日。o：逐日结果（只含有格的日子）；cal：全部交易日（位置按它数，所以数据从年中开始的那年前面留空）；
    wa：中证全指收盘。涨跌 = 当年最后一个收盘 ÷ 上一年最后一个收盘 − 1；上一年没有数据时从当年第一个收盘算起（since）；
    最后一年还没到 12-31 时 till 是截止日。top：天数最多的一格，一样多时都列。"""
    end = o.index[-1]
    cal = cal[cal <= end]
    pos = pd.Series(range(len(cal)), index=cal)
    pos -= pos.groupby(cal.year).transform("first")
    wa = wa[wa.index <= end].dropna()
    trig = trigger_days(o["override"].to_numpy(object))
    out, first = [], 0
    for y, g in o.groupby(o.index.year):
        w, prev, n = wa[wa.index.year == y], wa[wa.index.year == y - 1], len(g)
        base = prev.iloc[-1] if len(prev) else w.iloc[0] if len(w) else None
        cells, days = g["cell"].astype(int), pos.reindex(g.index).astype(int).tolist()
        cnt = cells.value_counts()
        sure = [c if c in (3, 9) and yes(f) else None for c, f in zip(cells.tolist(), g["confirmed"])]
        out.append({"y": int(y), "first": first, "pos": days, "n": n, "date0": g.index[0], "cells": runs(days, cells.tolist()), "sure": runs(days, sure),
                    "cnt": {int(c): int(k) for c, k in cnt.items()}, "top": sorted(int(c) for c in cnt.index[cnt == cnt.max()]), "top_n": int(cnt.max()),
                    "trig": {k: [(days[i - first], int(cells.iloc[i - first])) for i in v if first <= i < first + n] for k, v in trig.items()},
                    "months": [int(pos[t]) for i, t in enumerate(cal[cal.year == y]) if i and t.month != cal[cal.year == y][i - 1].month],
                    "len": int((cal.year == y).sum()), "ret": None if base is None else float(w.iloc[-1] / base - 1) if len(w) else None,
                    "since": w.index[0] if len(w) and not len(prev) else None,
                    "till": end if y == end.year and end.strftime("%m-%d") < "12-31" else None})
        first += n
    return out, max(int(pos.max()) + 1, 1)


def _strip(r: dict, cols: int, whole: int) -> str:
    """一年的那一条。横向按 cols 个交易日拉满，纵向固定，所以三角放在外层、按百分比定位，不会被拉扁。没有数据的日子只画一条虚线。"""
    by = {}
    for s in r["cells"]:
        by.setdefault(s[2], []).append(s)
    have = runs(r["pos"], [1] * r["n"])
    gaps, at = [], 0
    for a, n, _ in have + [(whole, 0, 0)]:
        if a > at:
            gaps.append((at, a))
        at = max(at, a + n)
    body = ("".join(f'<path class="yc-gap" d="M{a} {BASE}H{b}"/>' for a, b in gaps) + "".join(_cell(c, by[c], [s for s in r["sure"] if s[2] == c]) for c in sorted(by))
            + (f'<path class="yc-mo" d="{"".join(f"M{m} {HOT[0]}V{LANE}" for m in r["months"])}"/>' if r["months"] else ""))
    tri = "".join(f'<use class="yc-c c{c}" href="#yc-{WORDS[k]}" x="{(i + .5) / cols * 100:.2f}%"/>' for k, v in r["trig"].items() for i, c in v)
    return (f'<svg class="yc-v" height="{LANE}" aria-hidden="true" focusable="false"><svg viewBox="0 0 {cols} {LANE}" width="100%" height="{LANE}" preserveAspectRatio="none">{body}</svg>'
            f'{tri}</svg>')


def _say(r: dict) -> str:
    """给读屏的一句：这一年各格的天数、触发和确认次数。"""
    return ("，".join(f"{CIRCLED[c - 1]} {r['cnt'][c]} 天" for c in sorted(r["cnt"])) + f"，恐慌 override 触发 {len(r['trig']['恐慌'])} 次，过热 override 触发 {len(r['trig']['过热'])} 次，"
            f"③ / ⑨ 经确认 {sum(n for _, n, _ in r['sure'])} 天")


def _row(r: dict, cols: int, whole: int, cur: str = "") -> str:
    chunks, k = [], r["first"]
    for a, n, _ in runs(r["pos"], [1] * r["n"]):
        chunks.append(f"{a},{k},{n}")   # 位置、全部历史里第几天、连续几天：脚本据此把鼠标位置换成日期
        k += n
    md = lambda t: t.strftime("%m-%d")  # noqa: E731
    lead = r["pos"][0] / cols * 100
    note = f'<span class="yc-na" style="width:{lead:.2f}%">{md(r["date0"])} 起</span>' if lead > 4 else ""
    span = ([f'{md(r["since"])} 起'] if r["since"] is not None else []) + ([f'至 {md(r["till"])}'] if r["till"] is not None else [])
    if lead > 4 and not span:   # 格子从年中开始、涨跌仍按全年算的那一年
        span = ["全年"]
    sub = f'<small>{" ".join(span)}</small>' if span else ""
    top = f'{"" if len(r["top"]) > 1 else glyph(r["top"][0])}<b>{"".join(CIRCLED[c - 1] for c in r["top"])}</b> {"各 " if len(r["top"]) > 1 else ""}{r["top_n"]} 天'
    return (f'<div class="yc-r" role="row" data-y="{r["y"]}" data-d="{";".join(chunks)}"><div class="yc-y" role="rowheader"><b>{r["y"]}</b></div>'
            f'<div class="yc-s" role="cell"><span class="sr">{E(_say(r))}</span>{_strip(r, cols, whole)}{note}{cur}</div>'
            f'<div class="yc-p" role="cell"><b class="{ret_cls(r["ret"], 5e-4)}">{pct(r["ret"], 1, True)}</b>{sub}</div><div class="yc-l" role="cell">{top}</div></div>')


def _month_labels(rows: list[dict], cols: int) -> str:
    """月份标在各年换月位置的中位数上（各年换月差一两天，行里的竖缝才是准的）。只用全年都有交易日历的年份。"""
    full = [r["months"] for r in rows if len(r["months"]) == 11]
    if not full:
        return ""
    at = [0] + [sorted(x[m] for x in full)[len(full) // 2] for m in range(11)]
    return "".join(f'<span style="left:{a / cols * 100:.2f}%">{m + 1}月</span>' for m, a in enumerate(at))


def day_line(ctx) -> str:
    """年历上方读数行的初始内容（截止日）。结构与 docs/app.js 的 ycDay() 相同。"""
    r, nm = ctx.r, neutral_name(ctx.c)
    sem = str(r["semantic"])
    rest = sem[len(nm):] if sem.startswith(nm) else f" {sem}"
    return (f'<b>{ctx.t.date()}</b> <b>{CIRCLED[ctx.c - 1]} {E(nm)}{E(rest)}</b><span>趋势分 <b>{num(r["trend"], 2, True)}</b></span><span>温度分 <b>{num(r["temp"], 2)}</b></span>')


def legend() -> str:
    tri = lambda k: f'<svg class="yc-g" viewBox="-6 0 12 {LANE}" width="12" height="{LANE}" aria-hidden="true"><use href="#yc-{WORDS[k]}"/></svg>'  # noqa: E731
    ln = lambda cls, y, h: f'<svg class="yc-g" viewBox="0 0 14 {LANE}" width="14" height="{LANE}" aria-hidden="true"><path class="yc-gh" d="{_bars([(0, 14, 0)], BASE - TALL[2], TALL[2])}"/><path class="{cls}" d="{_bars([(0, 14, 0)], y, h)}"/></svg>'  # noqa: E731
    trend = "".join(f'<span class="yc-k"><svg class="yc-g" viewBox="0 0 14 {LANE}" width="14" height="{LANE}" aria-hidden="true"><path class="yc-t{t}" d="{_bars([(0, 14, 0)], BASE - TALL[t], TALL[t])}"/></svg>'
                    f'{trend_mark(t)}{TREND_NAME[t]}</span>' for t in (2, 1, 0))
    cells = "".join(f'<span class="yc-k c{c}" data-c="{c}">{glyph(c)}{CIRCLED[c - 1]}</span>' for c in range(1, 10))
    return (f'<div class="yc-lg"><p><span class="yc-kn">格子</span>{cells}</p>'
            f'<p><span class="yc-kn">高矮</span>{trend}</p>'
            f'<p><span class="yc-kn">边线</span><span class="yc-k">{ln("yc-hi", *HOT)}上沿 = {TEMP_NAME[2]}</span><span class="yc-k">{ln("yc-lo", *COLD)}下沿 = {TEMP_NAME[0]}</span>'
            f'<span class="yc-k">{ln("yc-ok", *SURE)}③ / ⑨ 经确认</span></p>'
            f'<p><span class="yc-kn">触发</span><span class="yc-k">{tri("恐慌")}恐慌 override</span><span class="yc-k">{tri("过热")}过热 override</span></p></div>')


YC_TIP = ("一行一年，横向是当年第几个交易日，一天一格，竖缝是换月。格子越高越亮，趋势档越高；上沿有杏橙线是高温，下沿有蓝紫线是低温，都没有是常温。"
          "三角标在触发那天，连续几天只标第一天。虚线是没有数据或还没到的日子。涨跌 = 中证全指当年最后一个收盘 ÷ 上一年最后一个收盘 − 1。"
          "最久一格是当年天数最多的那一格，不要求连续。")


def almanac(ctx) -> str:
    """一年一行的年历。"""
    rows, cols = years(ctx.o, ctx.out.index, ctx.ind["WA"])
    last = rows[-1]
    whole = lambda r: cols if r is last and r["till"] is not None else r["len"]  # noqa: E731
    defs = ('<svg class="yc-df" width="0" height="0" aria-hidden="true" focusable="false"><defs><path id="yc-pan" class="yc-pan" d="M-4.5 16h9L0 8z"/>'
            '<path id="yc-hot" class="yc-hot" d="M-4.5 8h9L0 16z"/></defs></svg>')
    cur = f'<i class="yc-cur" style="left:{(last["pos"][-1] + .5) / cols * 100:.2f}%" aria-hidden="true"></i>'   # 正在看的那天，起初是截止日
    body = "".join(_row(r, cols, whole(r), cur if r is last else "") for r in reversed(rows))   # 新年在上：先看到今年
    return (f'<section class="yc" id="tl-years" aria-labelledby="yc-h" data-cols="{cols}">{defs}<header class="yc-hd"><h3 class="st" id="yc-h">一年一行</h3>{tip(E(YC_TIP), "年历怎么看")}'
            f'<p class="yc-rd" id="yc-rd">{day_line(ctx)}</p></header>{legend()}'
            f'<div class="yc-t" role="table" aria-label="每年一行，每天在哪一格"><div class="yc-r yc-th" role="row"><span role="columnheader"><span class="sr">年份</span></span>'
            f'<span class="yc-ms" role="columnheader"><span class="sr">每个交易日</span><span aria-hidden="true">{_month_labels(rows, cols)}</span></span>'
            f'<span role="columnheader">中证全指</span><span role="columnheader">最久一格</span></div>{body}</div></section>')


# ---------------------------------------------------------------------- 主图：读数、文字摘要
def _counts(o: pd.DataFrame) -> tuple[str, str]:
    """事件天数一句、各档天数一句：三处文字摘要共用。"""
    ov = o["override"].fillna("")
    cf = (o["confirmed"].map(yes) & (ov == "") & o["cell"].isin([3, 9])).sum()
    t, m = o["trend_lvl"].astype(int).value_counts(), o["temp_lvl"].astype(int).value_counts()
    return (f"恐慌 override {int((ov == '恐慌').sum())} 天，过热 override {int((ov == '过热').sum())} 天，"
            f"③ / ⑨ 经二次确认（不含 override）{int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。",
            f"趋势 上行 {int(t.get(2, 0))} / 走平 {int(t.get(1, 0))} / 下行 {int(t.get(0, 0))} 天，"
            f"温度 低温 {int(m.get(0, 0))} / 常温 {int(m.get(1, 0))} / 高温 {int(m.get(2, 0))} 天。")


def _ends(o: pd.DataFrame, ind: pd.DataFrame, d: int | None = None) -> str:
    """以区间起点 = 100 的两个指数终值。d：先按几位小数取整（交互图用页面内嵌的一位小数，两处要逐字相同）。"""
    v = []
    for k in ("WA", "EW"):
        s = ind[k].reindex(o.index).dropna()
        a, b = float(s.iloc[0]), float(s.iloc[-1])
        v.append(num((round(b, d) / round(a, d) if d is not None else b / a) * 100, 1))
    return f"中证全指到 {v[0]}，等权全A 到 {v[1]}。"


def timeline_summary_1y(ctx) -> str:
    """近 250 个交易日那张静态图的文字摘要。只陈述数据。"""
    o = ctx.o.tail(250)
    a, b = _counts(o)
    return f"近 {len(o)} 个交易日：{o.index[0].date()} ~ {o.index[-1].date()}。以窗口起点 = 100 计，{_ends(o, ctx.ind)}{a}{b}"


def timeline_summary(ctx) -> str:
    """全部历史那张静态图的文字摘要：区间、指数终值、事件天数，近 250 日各档天数。"""
    o = ctx.o
    return (f"{o.index[0].date()} ~ {o.index[-1].date()} 共 {len(o)} 个交易日。以起点 = 100 计，{_ends(o, ctx.ind)}{_counts(o)[0]}"
            f"近 250 个交易日：{_counts(o.tail(250))[1]}")


def window_summary(o: pd.DataFrame, ind: pd.DataFrame) -> str:
    """交互图「当前区间」的文字摘要。句式和取数与 docs/charts.js 的 summary() 完全相同（指数用页面内嵌的一位小数值）。"""
    a, b = _counts(o)
    return f"当前区间：{o.index[0].date()} ~ {o.index[-1].date()} 共 {len(o)} 个交易日。以区间起点 = 100 计，{_ends(o, ind, 1)}{a}{b}"


def readout_html(ctx) -> str:
    """主图读数的初始内容（截止日），01 和 02 共用。结构与 docs/charts.js 的 readout() 相同。"""
    r, o, ind = ctx.r, ctx.o, ctx.ind
    wa = [round(float(v), 1) for v in ind["WA"].reindex(o.index)]
    ew = [round(float(v), 1) for v in ind["EW"].reindex(o.index)]
    sem = r["semantic"] + (f"（过渡方向 {r['direction']}）" if r["direction"] else "")
    rows = [("趋势分", num(r["trend"], 2, True)), ("温度分", num(r["temp"], 2)), ("置信度", num(r["confidence"], 2)),
            ("热 / 恐慌合成", f"{num(r['heat'], 2)} / {num(r['panic'], 2)}"),
            ("中证全指", f"{num(wa[-1], 1)}（区间起点 = 100：{num(wa[-1] / wa[0] * 100, 1)}）"),
            ("等权全A", f"{num(ew[-1], 1)}（区间起点 = 100：{num(ew[-1] / ew[0] * 100, 1)}）")]

    def dd(v):   # 括号里的「区间起点 = 100」另起一层小字，窄栏里可以折到下一行
        a, sep, b = v.partition("（")
        return E(a) + (f"<small>{E(sep + b)}</small>" if sep else "")
    return (f'<div class="rd-h"><b>{ctx.t.date()}  {CIRCLED[ctx.c - 1]} {E(neutral_name(ctx.c))}</b><span class="rd-s">{E(sem)}</span></div>'
            '<dl class="rd-l">' + "".join(f"<div><dt>{E(k)}</dt><dd>{dd(v)}</dd></div>" for k, v in rows) + "</dl>")


# 主图的操作说明（12-09：不常驻页面，进图旁的 ⓘ 提示；读屏从图的 aria-describedby 读到）
TLX_OPS = ('<span class="tl h-m">鼠标移到图上看每日读数，点一下固定某天，再点或按 Esc 解除。拖动平移；Ctrl + 滚轮缩放；拖底部滑块选区间。</span>'
           '<span class="tl h-t">轻点图上某一天固定读数，再点一下解除。左右拖动平移；双指缩放；拖底部滑块选区间。</span>'
           '<span class="tl h-k">键盘聚焦图后：← → 逐日，Shift + ← → 每次 20 日，Home / End 到两端，+ / − 缩放，0 重置，Enter 固定，Esc 解除，[ ] 上一个 / 下一个事件。</span>'
           '<span class="tl">勾选框管每一项画不画：「叠加」画在走势图上，「副图」画在走势图下面单独一格，两个都能勾。</span>')


def _toolbar(d0: str, d1: str) -> str:
    """两组：看哪一段（时间段、起止日期）、去哪一天和怎么看。宽屏排成一行，放不下时正好两行。"""
    return f"""<div id="tlx-bar" class="tlx-bar ec-only">
    <div class="tlx-g tlx-g1">{range_buttons("tlx", d0, d1)}{full_buttons("timeline")}</div>
    <div class="tlx-g tlx-g2">
      <div class="seg" role="group" aria-label="事件跳转">
        <button type="button" data-ev="-1">{icon("chevron", "ic flip")}上一个事件</button>
        <button type="button" data-ev="1">下一个事件{icon("chevron")}</button>
      </div>
      <label class="tlx-date"><span>跳到日期</span><input type="date" id="tlx-date" min="{d0}" max="{d1}" aria-describedby="tlx-date-h"></label>
      <span id="tlx-date-h" class="sr">选一天后固定到那一天；休市日落到之后的第一个交易日</span>
      <div class="seg" role="group" aria-label="图层与缩放">
        <button type="button" data-layer="hp" aria-pressed="false">热 / 恐慌合成</button>
        <button type="button" data-act="box" aria-pressed="false">框选放大</button>
        <button type="button" data-act="reset">重置</button>
      </div>
      {tip(TLX_OPS, "时间线怎么操作")}
    </div>
  </div>"""


def _static(ctx) -> str:
    """不开脚本、强制颜色、?static=1 或图表库加载失败时看的两张静态图：区间页签、图例、文字摘要、图。交互图出来后整块不显示。"""
    out, ind, o, p = ctx.out, ctx.ind, ctx.o, ctx.p
    svg_all = timeline_svg(out, ind, "tl-all-t", p)
    svg_1y = timeline_svg(out.loc[o.tail(250).index[0]:], ind, "tl-1y-t", p)
    ic = lambda d, cls, el="path": f'<svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><{el} class="{cls}" {d}/></svg>'  # noqa: E731
    grp = lambda name, items: f'<span class="lg-g"><span class="lg-k">{name}</span>' + "".join(f'<span class="lg">{x}</span>' for x in items) + "</span>"  # noqa: E731
    lg = (grp("趋势档", [f'<i class="sw f-t{k}"></i>{trend_mark(k)}{TREND_NAME[k]}' for k in (2, 1, 0)])
          + grp("温度档", [f'<i class="sw f-m{k}"></i>{TEMP_NAME[k]}' for k in (0, 1, 2)])
          + grp("事件", [ic('d="M1 8h8l-4-7z"', "ev-pan") + "恐慌 override", ic('d="M1 2h8l-4 7z"', "ev-hot") + "过热 override",
                       ic('cx="5" cy="5" r="3"', "ev-rep", "circle") + "底部修复",
                       ic('x="4" y="1" width="2" height="8"', "ev-cf", "rect") + "③ / ⑨ 经二次确认（不含 override）"])
          + grp("指数", ['<i class="ln wa"></i>中证全指', '<i class="ln ew"></i>等权全A']))
    return f"""<div class="tl-st">
    <div class="toolbar"><div class="seg" role="tablist" aria-label="时间范围" hidden>
      <button role="tab" id="tab-all" aria-selected="true" aria-controls="tl-all" tabindex="0">全部 · {o.index[0].year} 年起</button>
      <button role="tab" id="tab-1y" aria-selected="false" aria-controls="tl-1y" tabindex="-1">近 250 个交易日</button>
    </div><p class="legend">{lg}</p></div>
    <p id="tl-sum" class="fig-sum" data-for="tl-all">全部历史：{E(timeline_summary(ctx))}</p>
    <p id="tl-sum-1y" class="fig-sum js-hide" data-for="tl-1y">{E(timeline_summary_1y(ctx))}</p>
    <div class="tl-wrap">
      <figure id="tl-all" role="tabpanel" aria-labelledby="tab-all" class="fig"><figcaption id="tl-all-t" class="sr">全部历史的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_all}</figure>
      <figure id="tl-1y" role="tabpanel" aria-labelledby="tab-1y" class="fig js-hide"><figcaption id="tl-1y-t" class="sr">近 250 个交易日的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_1y}</figure>
      <div class="tip" aria-hidden="true" hidden></div>
    </div>
    <p id="tl-help" class="note">{icon("info")}鼠标移到图上或手指轻点看每日读数；键盘聚焦图后用 ← → 逐日移动，Shift + ← → 每次 20 日，Home / End 到两端。手机上可横向滑动。</p>
  </div>"""


def _folds(ctx) -> str:
    o, ind = ctx.o, ctx.ind
    rows = [[str(t.date()), E(r["cell_name"]), E(r["semantic"]), (num(r["trend"], 2, True), ""), (num(r["temp"], 2), ""),
             (num(r["confidence"], 2), ""), E(r["direction"] or "")] for t, r in o.tail(20).iloc[::-1].iterrows()]
    wait = n_wait(o.tail(20))   # 表是收起的，「未确认」要在标题行看得见：截止日离开 ③ ⑨ 以后，这一页别处就没有这三个字了
    note = f'<span class="st-s">③ / ⑨ 未确认 {wait} 天</span>' if wait else ""
    return f"""<details class="disc ec-only" id="tl-sumd"><summary>{icon("chevron")}文字摘要<span class="st-s">当前区间</span></summary>
  <p id="tl-sum-x" class="fig-sum"><span class="w-all">{E(window_summary(o, ind))}</span><span class="w-1y">{E(window_summary(o.tail(250), ind))}</span></p></details>
  <details class="disc"><summary>{icon("chevron")}表格视图：最近 {len(rows)} 个交易日{note}</summary>
  {table(["日期", "网格", "语义状态", "趋势分", "温度分", "置信度", "过渡方向"], rows, num_cols=(3, 4, 5), label=f"最近 {len(rows)} 个交易日")}
  </details>"""


def page(ctx, header: str, keys) -> str:
    """02 整页。header：共用页头；keys：主图能勾的项（没有超跌分级的结果时少两项）。"""
    o = ctx.o
    # 默认勾选（我定，与改版前画的内容对应）：等权全A、趋势档背景、恐慌 / 过热触发点叠加，温度分、③ / ⑨ 作副图
    on = {"ew": (True, False), "trend": (True, False), "temp": (False, True), "evt": (True, False), "cell": (False, True)}
    return (f'<section id="timeline" class="view" aria-labelledby="h-timeline" data-title="历史时间线">{header}'
            f'\n  {_toolbar(str(o.index[0].date()), str(o.index[-1].date()))}\n  <p id="tlx-cell" class="tlx-cell" hidden></p>'
            f'\n  <div id="tlx" class="tlx">{frame("tlx", keys, on, "trend", None, readout_html(ctx), help_text=TLX_OPS, side=True)}</div>'
            f'\n  {_static(ctx)}\n  {almanac(ctx)}\n  {_folds(ctx)}\n</section>')
