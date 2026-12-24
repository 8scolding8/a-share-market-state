"""主图（用户 12-10 要求）：中证全指是底图，各维指标可勾选「叠加」（画在走势图上）或「副图」（走势图下面单独一格），两个都能勾。

- 01 市场总览、02 历史时间线、超跌分级三页用同一个交互组件（docs/charts.js 的 mainChart），勾选框的标记由这里写进 HTML：
  页面上写着哪几项、默认勾了哪些，脚本就照着画（默认值只在这里定一处）。
- 叠加的画法：背景色给一个档位（市场状态各页 = 趋势档，用户 12-10 提议「趋势档作为背景颜色」；超跌分级页 = 超跌分级），
  其余档位是走势图下沿的细色带；恐慌 / 过热是触发那天（连续几天只标第一天）标在指数线上的三角；股债性价比用右轴 0–100%。
- 不开脚本、强制颜色或 ?static=1 时，01 页显示 static_svg() 画的静态图（近 750 个交易日：中证全指、趋势档背景、恐慌 / 过热触发点）；
  02 页、超跌分级页仍是各自原来的静态图。颜色只用 style.css 的令牌（mcs- 前缀）。
"""
from __future__ import annotations

import math

import numpy as np

from .charts import TREND_NAME
from .fmt import E, tip
from .icons import icon

# (键, 名字, 能叠加, 能做副图, 图例小样的类名)
ITEMS = (
    ("ew", "等权全A", True, False, "mc-sw-ew"),
    ("trend", "趋势档", True, True, "mc-sw-t"),
    ("temp", "温度档", True, True, "mc-sw-m"),
    ("evt", "恐慌 / 过热", True, True, "mc-sw-e"),
    ("ovs", "超跌分级", True, True, "mc-sw-o"),
    ("erp", "股债性价比", True, True, "mc-sw-r"),
    ("cell", "③ / ⑨", False, True, "mc-sw-c"),
)
# 叠加时各项画在哪里（勾选框旁 ⓘ 的说明）。用户 12-10：叠加的都画进走势图里，不在下面另放色带——
# 趋势档、超跌分级是走势图的背景色（两个都勾时超跌分级盖在上面），温度档给指数线上色（再加一层背景就分不清了）
WHERE_O = {"ew": "按区间起点与中证全指对齐的虚线", "trend": "走势图的背景色（上行 / 走平 / 下行）",
           "temp": "指数线按温度档上色（低温 / 常温 / 高温）", "ovs": "走势图的背景色（一级 / 二级 / 三级，同超跌分级页；和趋势档都勾时盖在上面）",
           "evt": "触发那天标在指数线上：▲ 恐慌在线下、尖朝上，▼ 过热在线上、尖朝下，连续几天只标第一天", "erp": "翠绿实线，按右轴 0–100% 读"}
WHERE_S = {"trend": "趋势分（−1 ~ +1）", "temp": "温度分（0 ~ 1）", "evt": "情绪与事件两行（含底部修复）", "cell": "在 ③ / ⑨ 的日子（实块 = 经确认）与所选格",
           "ovs": "每天进入极端分位的指标个数，底色是级别", "erp": "股债性价比（0–100%）"}


def controls(pid: str, keys, on: dict, bg: str = "", label: str = "走势图上显示哪些指标") -> str:
    """勾选框（开脚本、图表库加载成功后才出现）。keys：这一页有哪几项；on[key] = (叠加, 副图) 默认是否勾上（bg 已不用，留着参数兼容）。
    每项一组（role=group，组名是指标名），两个真正的复选框「叠加」「副图」；data-k / data-m 给脚本读。
    下面跟一行图例（{pid} 换成 -lg），由脚本按勾选列出：勾了哪些就列哪些（用户 12-10 要求）。"""
    out = []
    for k, name, can_o, can_s, sw in ITEMS:
        if k not in keys:
            continue
        o, s = on.get(k, (False, False))
        how = "；".join(x for x in ((f"叠加：{WHERE_O[k]}" if can_o else ""), (f"副图：{WHERE_S[k]}" if can_s else "")) if x)
        box = lambda m, txt, chk: (f'<label class="mc-c"><input type="checkbox" data-k="{k}" data-m="{m}"{" checked" if chk else ""}>'  # noqa: E731
                                   f'<span>{txt}</span></label>')
        out.append(f'<div class="mc-it" role="group" aria-labelledby="{pid}-{k}"><span class="mc-n" id="{pid}-{k}"><i class="mc-sw {sw}" aria-hidden="true"></i>{E(name)}</span>'
                   + (box("o", "叠加", o) if can_o else "") + (box("s", "副图", s) if can_s else "")
                   + tip(E(how + "。"), f"{name}怎么画") + "</div>")
    lg = pid[:-3] + "-lg" if pid.endswith("-ly") else pid + "-lg"
    return (f'<fieldset class="mc-ly ec-only" id="{pid}"><legend class="sr">{E(label)}</legend>{"".join(out)}</fieldset>'
            f'<p class="legend mch-lg ec-only" id="{lg}"></p>')


def runs(v) -> list[tuple[int, int, int]]:
    """同一取值连续的日子并成一段：(起, 止, 值)；缺失（NaN）不成段。"""
    out, i, n = [], 0, len(v)
    while i < n:
        x = v[i]
        if x != x:
            i += 1
            continue
        j = i
        while j + 1 < n and v[j + 1] == x:
            j += 1
        out.append((i, j, int(x)))
        i = j + 1
    return out


def trigger_days(ov) -> dict:
    """恐慌 / 过热 override 的触发点：连续几天只算第一天。ov：逐日的 "恐慌" / "过热" / 空。docs/charts.js 的 starts() 相同。"""
    a = [str(x) if x == x and x else "" for x in ov]
    return {k: [i for i in range(len(a)) if a[i] == k and (i == 0 or a[i - 1] != k)] for k in ("恐慌", "过热")}


def _ticks(lo: float, hi: float) -> list[int]:
    for step in (200, 500, 1000, 2000, 5000):
        a = math.ceil(lo / step) * step
        t = list(range(int(a), int(hi) + 1, step))
        if len(t) <= 5:
            return t
    return []


def static_svg(ctx, n: int = 750) -> str:
    """不开脚本时 01 页的主图：近 n 个交易日的中证全指（对数刻度）、趋势档背景、恐慌 / 过热触发点。"""
    o = ctx.o.tail(n)
    wa = ctx.ind["WA"].reindex(o.index).to_numpy(float)
    W, H, L, R, T, B = 960, 250, 56, 948, 12, 222
    m = len(o)
    x = lambda i: L + (i / (m - 1) if m > 1 else 0) * (R - L)  # noqa: E731
    ok = wa[~np.isnan(wa)]
    lo, hi = float(ok.min()) * 0.97, float(ok.max()) * 1.03
    l0, l1 = math.log(lo), math.log(hi)
    y = lambda v: T + (1 - (math.log(v) - l0) / (l1 - l0)) * (B - T)  # noqa: E731
    dx = (R - L) / max(m - 1, 1)
    bg = "".join(f'<rect class="mcs-t{k}" x="{x(a) - dx / 2:.1f}" y="{T}" width="{max(x(b) - x(a) + dx, 1.0):.1f}" height="{B - T}"/>'
                 for a, b, k in runs(o["trend_lvl"].to_numpy(float)))
    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(wa) if v == v)
    yt = "".join(f'<line class="mcs-g" x1="{L}" x2="{R}" y1="{y(t):.1f}" y2="{y(t):.1f}"/><text class="mcs-yl" x="{L - 6}" y="{y(t) + 4:.1f}">{t}</text>'
                 for t in _ticks(lo, hi))
    trig = trigger_days(o["override"].to_numpy(object))
    # 触发点（用户 12-10）：恐慌 ▲ 在线下、尖朝上指着低点；过热 ▼ 在线上、尖朝下指着高点；放大并用各自的颜色（--ev-pan / --ev-hot）
    tri = "".join(f'<path class="mcs-pan" d="M{x(i) - 6:.1f} {y(wa[i]) + 17:.1f}h12l-6 -11z"/>' for i in trig["恐慌"] if wa[i] == wa[i]) + \
        "".join(f'<path class="mcs-hot" d="M{x(i) - 6:.1f} {y(wa[i]) - 17:.1f}h12l-6 11z"/>' for i in trig["过热"] if wa[i] == wa[i])
    yrs = o.index.year.to_numpy()
    xt = "".join(f'<line class="mcs-g" x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{B}" y2="{B + 5}"/><text class="mcs-xl" x="{x(i):.1f}" y="{B + 18}">{yrs[i]}</text>'
                 for i in range(1, m) if yrs[i] != yrs[i - 1])
    tn = {k: int((o["trend_lvl"] == k).sum()) for k in (2, 1, 0)}
    aria = (f"{o.index[0].date()} 至 {o.index[-1].date()} 的中证全指（对数刻度），底色是趋势档（上行 {tn[2]} 天、走平 {tn[1]} 天、下行 {tn[0]} 天），"
            f"三角是恐慌（{len(trig['恐慌'])} 次）和过热（{len(trig['过热'])} 次）override 触发的那天。")
    return (f'<svg class="mcs" viewBox="0 0 {W} {H}" role="img" aria-label="{E(aria)}">'
            f'<g>{bg}</g>{yt}<line class="mcs-ax" x1="{L}" x2="{R}" y1="{B}" y2="{B}"/>'
            f'<polyline class="mcs-px" points="{pts}"/>{tri}{xt}'
            f'<text class="mcs-pn" x="{L + 6}" y="{T + 14}">中证全指（对数刻度）</text></svg>')


def static_legend() -> str:
    sw = "".join(f'<span class="lg"><i class="sw mch-bt{k}"></i>{TREND_NAME[k]}</span>' for k in (2, 1, 0))
    return (f'<p class="legend mc-sl"><span class="lg-g"><span class="lg-k">背景 · 趋势档</span>{sw}</span>'
            '<span class="lg-g"><span class="lg-k">触发点（连续几天只标第一天）</span><span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-pan" d="M1 8h8l-4-7z"/></svg>恐慌 override（线下）</span>'
            '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-hot" d="M1 2h8l-4 7z"/></svg>过热 override（线上）</span></span>'
            '<span class="lg-g"><span class="lg-k">走势图</span><span class="lg"><i class="ln"></i>中证全指（对数刻度）</span></span></p>')


def full_buttons(target: str, name: str = "走势图") -> str:
    """「放大」按钮（用户 12-24 要求）：把 id 是 target 的那一块放大到屏幕的 3/4，再点、按 Esc 或点图外面关掉（docs/app.js）；图表库没加载时不出现。
    「选指标」只在放大时出现：勾选框平时收着，把地方让给图，点了才在图旁边打开。"""
    return (f'<span class="fsb-g ec-only"><button type="button" class="fsb fs-only" data-side aria-expanded="false">选指标</button>'
            f'<button type="button" class="fsb" data-full="{target}">{icon("expand")}<span class="fsb-t">放大</span><span class="sr">：{E(name)}</span></button></span>')


def frame(pid: str, keys, on: dict, bg: str, ranges: str | None, read: str, static: str = "", help_text: str = "", side: bool = False) -> str:
    """主图的整块：区间按钮、勾选框、读数、图（脚本画）和静态图（不开脚本时）。
    ranges 给 None 时不出区间按钮（页面自己把它放进标题行）；side：勾选、图例、读数合成一栏，宽屏时排在图左边（总览）。"""
    ctl = controls(f"{pid}-ly", keys, on, bg)
    rd = f'<div id="{pid}-read" class="tlx-read mc-read ec-only">{read}</div>'
    bar = "" if ranges is None else f'<div class="mch-bar ec-only" id="{pid}-bar">{ranges}</div>'   # 不叫 mc-bar：矩阵格里已有 .mc-bar（3px 的小条）
    box = f'<div class="mc-box ec-only"><div id="{pid}-chart" class="tlx-chart mc-chart"></div></div>'
    return (bar + (f'<div class="mc-grid"><div class="mc-side ec-only">{ctl}{rd}</div>{box}</div>' if side else ctl + rd + box)
            + (f'<p id="{pid}-help" class="sr">{help_text}</p>' if help_text else "")
            + (f'<figure class="mc-static fig">{static}</figure>{static_legend()}' if static else ""))


# 时间段（用户 12-10：要能自定义，也要有今年以来、近 1 年、3 年、5 年、10 年可直接选）：近 N 年 = 截止日往前推 N 个日历年之后的交易日，
# 今年以来 = 截止日所在年份的交易日（同超跌分级页的区间，docs/charts.js 的 range() 与 docs/oversold.js 的 winStart() 相同）
RANGES = (("all", "全部"), ("10y", "近 10 年"), ("5y", "近 5 年"), ("3y", "近 3 年"), ("1y", "近 1 年"), ("ytd", "今年以来"))


def custom_range(pid: str, d0: str, d1: str) -> str:
    """自定义时间段：起止两个日期框（开脚本后可用；休市日落到最近的交易日，少于 21 个交易日时放宽到 21 个）。值始终是当前所画的区间。"""
    box = lambda k, t: (f'<label class="mc-d"><span>{t}</span><input type="date" id="{pid}-{k}" min="{d0}" max="{d1}" '  # noqa: E731
                        f'aria-describedby="{pid}-cu-h"></label>')
    return (f'<span class="mc-cu" role="group" aria-label="自定义时间段">{box("d0", "从")}{box("d1", "到")}</span>'
            f'<span id="{pid}-cu-h" class="sr">改起止日期就换成这一段；休市日落到最近的交易日，少于 21 个交易日时放宽到 21 个</span>')


def range_buttons(pid: str = "", d0: str = "", d1: str = "", keys=RANGES) -> str:
    return ('<div class="seg" role="group" aria-label="时间范围">'
            + "".join(f'<button type="button" data-r="{k}" aria-pressed="false">{E(t)}</button>' for k, t in keys) + "</div>"
            + (custom_range(pid, d0, d1) if pid else ""))
