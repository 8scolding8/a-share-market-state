"""图形组件：时间线 SVG、状态平面 SVG、刻度条、共用坐标的条形、迷你矩阵、前后段哑铃图。

颜色一律走 CSS 类（style.css 的设计令牌），这里不写色值：
  趋势档 f-t0/1/2（下行 / 走平 / 上行），温度档 f-m0/1/2（低温 / 常温 / 高温），收益 up / dn（涨红跌绿）。
"""
from __future__ import annotations

import math

import pandas as pd

from ..model import CIRCLED, label, neutral_name
from .fmt import E, isnan, num, pct, ret_cls

TREND_NAME = {2: "上行", 1: "走平", 0: "下行"}
TEMP_NAME = {0: "低温", 1: "常温", 2: "高温"}


# ---------------------------------------------------------------------- 时间线
def timeline_svg(out: pd.DataFrame, ind: pd.DataFrame, title_id: str) -> str:
    """同一时间轴上的六个面板：指数、趋势档、温度档、事件、趋势分、温度分。"""
    o = out.dropna(subset=["cell"])
    n = len(o)
    W, L, R = 980, 58, 84
    pw = W - L - R
    x = lambda i: L + (i + 0.5) * pw / n  # noqa: E731
    parts = []
    y0 = 22
    # 1. 指数（同一纵轴：起点 = 100）
    wa = ind["WA"].reindex(o.index)
    ew = ind["EW"].reindex(o.index)
    wa_i, ew_i = wa / wa.iloc[0] * 100, ew / ew.iloc[0] * 100
    lo = float(min(wa_i.min(), ew_i.min()))
    hi = float(max(wa_i.max(), ew_i.max()))
    lo, hi = math.floor(lo / 10) * 10, math.ceil(hi / 10) * 10
    h1 = 160
    ys = lambda v: y0 + h1 - (v - lo) / (hi - lo) * h1  # noqa: E731
    step = 20 if hi - lo <= 120 else 50
    for v in range(int(lo), int(hi) + 1, step):
        parts.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{ys(v):.1f}" y2="{ys(v):.1f}"/>'
                     f'<text class="ax" x="{L - 8}" y="{ys(v) + 4:.1f}" text-anchor="end">{v}</text>')
    for s, cls, name in ((ew_i, "l-ew", "等权全A"), (wa_i, "l-wa", "加权全A")):
        pts = " ".join(f"{x(i):.1f},{ys(v):.1f}" for i, v in enumerate(s.to_numpy()) if not math.isnan(v))
        parts.append(f'<polyline class="{cls}" points="{pts}"/>')
    # 末端直接标注，两条线挨得近时错开
    ya, ye = ys(wa_i.iloc[-1]), ys(ew_i.iloc[-1])
    if abs(ya - ye) < 13:
        mid = (ya + ye) / 2
        ya, ye = (mid - 7, mid + 7) if ya <= ye else (mid + 7, mid - 7)
    parts.append(f'<text class="dl dl-wa" x="{W - R + 6}" y="{ya + 4:.1f}">加权全A</text>')
    parts.append(f'<text class="dl" x="{W - R + 6}" y="{ye + 4:.1f}">等权全A</text>')
    parts.append(f'<text class="pt" x="{L}" y="{y0 - 8}">指数　<tspan class="pu">起点 = 100</tspan></text>')
    y = y0 + h1 + 26
    # 2. 两条档位色带
    rb = 12
    parts.append(f'<text class="pt" x="{L}" y="{y - 8}">档位与事件</text>')
    for key, pre, names, lab in (("trend_lvl", "f-t", TREND_NAME, "趋势档"), ("temp_lvl", "f-m", TEMP_NAME, "温度档")):
        v = o[key].astype(int).to_numpy()
        start = 0
        for i in range(1, n + 1):
            if i == n or v[i] != v[start]:
                x1 = L + start * pw / n
                x2 = L + i * pw / n
                parts.append(f'<rect class="{pre}{v[start]}" x="{x1:.2f}" y="{y}" width="{max(x2 - x1, 0.6):.2f}" height="{rb}">'
                             f'<title>{lab} {names[v[start]]}：{o.index[start].date()} ~ {o.index[i - 1].date()}</title></rect>')
                start = i
        parts.append(f'<text class="ax" x="{L - 8}" y="{y + 10}" text-anchor="end">{lab}</text>')
        y += rb + 4
    # 事件：override 与底部修复（形状区分：▼ 恐慌、▲ 过热、● 底部修复）
    ev_y = y + 3
    for i, (t, r) in enumerate(o.iterrows()):
        cx = x(i)
        if r["override"] == "恐慌":
            parts.append(f'<path class="ev ev-pan" d="M{cx - 3.5:.1f} {ev_y}h7l-3.5 7z"><title>{t.date()} 恐慌 override</title></path>')
        elif r["override"] == "过热":
            parts.append(f'<path class="ev ev-hot" d="M{cx - 3.5:.1f} {ev_y + 7}h7l-3.5 -7z"><title>{t.date()} 过热 override</title></path>')
        elif r["repair"]:
            parts.append(f'<circle class="ev ev-rep" cx="{cx:.1f}" cy="{ev_y + 3.5}" r="2.6"><title>{t.date()} 底部修复</title></circle>')
    parts.append(f'<text class="ax" x="{L - 8}" y="{ev_y + 7}" text-anchor="end">事件</text>')
    y = ev_y + 40
    # 3. 趋势分、温度分（档位区间淡底色 + 右侧档名）
    zones = {
        "trend": [(-1, -0.33, "zt-0", "下行"), (-0.33, 0.33, "", "走平"), (0.33, 1, "zt-2", "上行")],
        "temp": [(0, 0.33, "zm-0", "低温"), (0.33, 0.66, "", "常温"), (0.66, 1, "zm-2", "高温")],
    }
    for key, rng, bands, lab, unit in (("trend", (-1, 1), (-0.33, 0.33), "趋势分", "−1 ~ +1，±0.33 分档"),
                                       ("temp", (0, 1), (0.33, 0.66), "温度分", "0 ~ 1，0.33 / 0.66 分档")):
        h = 96
        yv = lambda v, y=y, h=h, rng=rng: y + h - (v - rng[0]) / (rng[1] - rng[0]) * h  # noqa: E731
        for a, b_, zc, name in zones[key]:
            if zc:
                parts.append(f'<rect class="{zc}" x="{L}" y="{yv(b_):.1f}" width="{pw}" height="{yv(a) - yv(b_):.1f}"/>')
            parts.append(f'<text class="zl" x="{W - R + 6}" y="{(yv(a) + yv(b_)) / 2 + 4:.1f}">{name}</text>')
        for b in (rng[0], *bands, rng[1]):
            parts.append(f'<line class="{"band" if b in bands else "grid"}" x1="{L}" x2="{W - R}" y1="{yv(b):.1f}" y2="{yv(b):.1f}"/>'
                         f'<text class="ax" x="{L - 8}" y="{yv(b) + 4:.1f}" text-anchor="end">{num(b, 2, b < 0 or (rng[0] < 0 and b > 0)) if b in bands else num(b, 0, rng[0] < 0 and b > 0)}</text>')
        pts = " ".join(f"{x(i):.1f},{yv(v):.1f}" for i, v in enumerate(o[key].to_numpy()) if not math.isnan(v))
        parts.append(f'<polyline class="l-score" points="{pts}"/>')
        parts.append(f'<text class="pt" x="{L}" y="{y - 8}">{lab}　<tspan class="pu">{unit}</tspan></text>')
        y += h + 34
    # 时间刻度：长区间按年，短区间（约一年）按月
    years, months = o.index.year, o.index.month
    short = n <= 320
    nxt = next((i for i in range(1, n) if years[i] != years[i - 1]), n)
    first_ok = nxt * pw / n > 52  # 起点离下一年太近时不标起点年份（年份字宽约 30）
    y_axis = y - 20
    parts.append(f'<line class="axis" x1="{L}" x2="{W - R}" y1="{y_axis:.1f}" y2="{y_axis:.1f}"/>')
    for i in range(n):
        new_y = i > 0 and years[i] != years[i - 1]
        new_m = i > 0 and months[i] != months[i - 1]
        xi = L + i * pw / n
        if new_y or (short and new_m):
            parts.append(f'<line class="{"yr" if new_y else "mo"}" x1="{xi:.1f}" x2="{xi:.1f}" y1="{y0}" y2="{y_axis + (4 if new_y else 2):.1f}"/>')
        if (i == 0 and first_ok) or new_y:
            parts.append(f'<text class="ax yl" x="{xi + 3:.1f}" y="{y_axis + 15:.1f}">{years[i]}</text>')
        elif short and new_m and n - i > 8 and i > 12:
            parts.append(f'<text class="ax" x="{xi + 3:.1f}" y="{y_axis + 15:.1f}">{months[i]}月</text>')
    H = y_axis + 22
    plot = f'data-l="{L}" data-r="{W - R}" data-n="{n}"'
    return (f'<svg class="tl" viewBox="0 0 {W} {H:.0f}" role="img" aria-labelledby="{title_id}" {plot}>'
            + "".join(parts)
            + f'<line class="xh" x1="0" x2="0" y1="{y0}" y2="{y_axis:.1f}" visibility="hidden"/>'
            + f'<rect class="hit" x="{L}" y="{y0}" width="{pw}" height="{y_axis - y0:.1f}" fill="transparent"/></svg>')


# ---------------------------------------------------------------------- 状态平面
def plane_svg(o: pd.DataFrame, n_trail: int = 20) -> str:
    """横轴温度分（左低温 → 右高温），纵轴趋势分（上行在上），与矩阵同向。画最近 n_trail 个交易日的轨迹。"""
    W, H = 320, 268
    L, T, R, B = 46, 8, 8, 40
    pw, ph = W - L - R, H - T - B
    pad = 8
    X = lambda v: L + pad + v * (pw - 2 * pad)  # noqa: E731
    Y = lambda v: T + pad + (1 - (v + 1) / 2) * (ph - 2 * pad)  # noqa: E731
    xs = [L, X(0.33), X(0.66), L + pw]
    ys = [T, Y(0.33), Y(-0.33), T + ph]
    cur = int(o["cell"].iloc[-1])
    parts = []
    for ri, tl in enumerate((2, 1, 0)):
        for ci, ml in enumerate((0, 1, 2)):
            c = (2 - tl) * 3 + ml + 1
            x1, x2, y1, y2 = xs[ci], xs[ci + 1], ys[ri], ys[ri + 1]
            parts.append(f'<rect class="pl-cell{" now" if c == cur else ""}" x="{x1:.1f}" y="{y1:.1f}" width="{x2 - x1:.1f}" height="{y2 - y1:.1f}">'
                         f'<title>{label(c)}</title></rect>'
                         f'<text class="pl-no" x="{x1 + 5:.1f}" y="{y1 + 14:.1f}">{CIRCLED[c - 1]}</text>')
    for ri, tl in enumerate((2, 1, 0)):
        parts.append(f'<rect class="f-t{tl}" x="{L - 7}" y="{ys[ri] + 1:.1f}" width="3" height="{ys[ri + 1] - ys[ri] - 2:.1f}" rx="1"/>'
                     f'<text class="pl-ax" x="{L - 12}" y="{(ys[ri] + ys[ri + 1]) / 2 + 4:.1f}" text-anchor="end">{TREND_NAME[tl]}</text>')
    for ci, ml in enumerate((0, 1, 2)):
        parts.append(f'<rect class="f-m{ml}" x="{xs[ci] + 1:.1f}" y="{T + ph + 4}" width="{xs[ci + 1] - xs[ci] - 2:.1f}" height="3" rx="1"/>'
                     f'<text class="pl-ax" x="{(xs[ci] + xs[ci + 1]) / 2:.1f}" y="{T + ph + 20}" text-anchor="middle">{TEMP_NAME[ml]}</text>')
    parts.append(f'<text class="pl-cap" x="{L + pw / 2:.1f}" y="{H - 4}" text-anchor="middle">横轴 温度分 · 纵轴 趋势分</text>')
    tr = o.tail(n_trail)
    pts = [(X(min(max(m, 0), 1)), Y(min(max(t, -1), 1))) for t, m in zip(tr["trend"], tr["temp"])]
    parts.append('<polyline class="pl-trail" points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + '"/>')
    k = len(pts)
    for i, ((a, b), (d, row)) in enumerate(zip(pts[:-1], list(tr.iterrows())[:-1])):
        op = 0.25 + 0.55 * i / max(k - 2, 1)
        parts.append(f'<circle class="pl-dot" cx="{a:.1f}" cy="{b:.1f}" r="2.6" fill-opacity="{op:.2f}">'
                     f'<title>{d.date()} {CIRCLED[int(row["cell"]) - 1]} 趋势分 {num(row["trend"], 2, True)} 温度分 {num(row["temp"], 2)}</title></circle>')
    a, b = pts[-1]
    d = tr.index[-1]
    lx, anchor = (a - 9, "end") if a > L + pw * 0.62 else (a + 9, "start")
    ly = b - 8 if b > T + 24 else b + 16
    parts.append(f'<circle class="pl-now" cx="{a:.1f}" cy="{b:.1f}" r="5"><title>{d.date()}（数据截止日）</title></circle>'
                 f'<text class="pl-lab" x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}">{d.strftime("%m-%d")}</text>')
    first = tr.index[0]
    return (f'<svg class="plane" viewBox="0 0 {W} {H}" role="img" aria-label="状态平面：最近 {k} 个交易日（{first.date()} ~ {d.date()}）的趋势分与温度分轨迹，截止日在 {label(cur)}">'
            + "".join(parts) + "</svg>")


# ---------------------------------------------------------------------- 刻度条
def scale(lo, hi, v, zones, ticks, sign=False) -> str:
    """横向刻度条：zones = [(起, 止, class)]，ticks = 档界；下方刻度值。数值和档名另行用文字给出，颜色只作辅助。"""
    pos = lambda u: (u - lo) / (hi - lo) * 100  # noqa: E731
    z = "".join(f'<i class="sc-z {c}" style="left:{pos(a):.2f}%;width:{pos(b) - pos(a):.2f}%"></i>' for a, b, c in zones)
    tk = "".join(f'<i class="sc-t" style="left:{pos(u):.2f}%"></i>' for u in ticks)
    mk = "" if isnan(v) else f'<b class="sc-m" style="left:{min(max(pos(v), 0), 100):.2f}%"></b>'
    lab = "".join(f'<span style="left:{pos(u):.2f}%">{num(u, 0 if u in (lo, hi) else 2, sign and u > 0)}</span>' for u in (lo, *ticks, hi))
    return f'<div class="sc" aria-hidden="true"><div class="sc-tr"><span class="sc-zs">{z}</span>{tk}{mk}</div><div class="sc-l">{lab}</div></div>'


def trend_scale(v) -> str:
    return scale(-1, 1, v, [(-1, -0.33, "z-t0"), (-0.33, 0.33, "z-t1"), (0.33, 1, "z-t2")], (-0.33, 0.33), sign=True)


def temp_scale(v) -> str:
    return scale(0, 1, v, [(0, 0.33, "z-m0"), (0.33, 0.66, "z-m1"), (0.66, 1, "z-m2")], (0.33, 0.66))


# ---------------------------------------------------------------------- 共用坐标的条形（指标拆解）
def dv_bar(v) -> str:
    """−1…+1 发散条，中线为 0，±0.33 为档界（由 CSS 画贯穿各行的参考线）。正值用上行色、负值用下行色。"""
    if isnan(v):
        return '<span class="dv na"><span>无数据</span></span>'
    w = abs(v) * 50
    left = 50 if v >= 0 else 50 - w
    return f'<span class="dv" aria-hidden="true"><i class="{"pos" if v >= 0 else "neg"}" style="left:{left:.2f}%;width:{w:.2f}%"></i></span>'


def pv_bar(v, missing_text="无数据") -> str:
    """0…100% 分位条；33% / 66% 两道档界由 CSS 画贯穿各行的参考线；按所在档分三阶。缺失显示斜纹 + 文字。"""
    if isnan(v):
        return f'<span class="pv na"><span>{E(missing_text)}</span></span>'
    lvl = 2 if v > 0.66 else (0 if v < 0.33 else 1)
    return f'<span class="pv" aria-hidden="true"><i class="m{lvl}" style="width:{min(max(v, 0), 1) * 100:.2f}%"></i></span>'


def axis_ticks(kind: str) -> str:
    """共用坐标的刻度行。"""
    if kind == "dv":
        ticks = [(0, "−1"), (33.5, "−0.33"), (50, "0"), (66.5, "+0.33"), (100, "+1")]
    else:
        ticks = [(0, "0%"), (33, "33%"), (66, "66%"), (100, "100%")]
    return '<span class="axt" aria-hidden="true">' + "".join(f'<span style="left:{p}%">{t}</span>' for p, t in ticks) + "</span>"


# ---------------------------------------------------------------------- 迷你矩阵（总览）
def mini_matrix(o: pd.DataFrame) -> str:
    today = int(o["cell"].iloc[-1])
    share = o["cell"].value_counts(normalize=True)
    from .icons import temp_mark, trend_mark
    head = '<span class="mm-c"></span>' + "".join(f'<span class="mm-h">{temp_mark(m)}{TEMP_NAME[m]}</span>' for m in (0, 1, 2))
    rows = []
    for tl in (2, 1, 0):
        cells = []
        for ml in (0, 1, 2):
            c = (2 - tl) * 3 + ml + 1
            sh = float(share.get(c, 0))
            cur = c == today
            cells.append(f'<a class="mm-cell{" now" if cur else ""}" href="#grid-c{c}" aria-label="{label(c)}，历史占比 {pct(sh, 0)}{"，截止日所在格" if cur else ""}">'
                         f'<span class="mm-no">{CIRCLED[c - 1]}</span><span class="mm-sh">{pct(sh, 0)}</span></a>')
        rows.append(f'<span class="mm-r">{trend_mark(tl)}{TREND_NAME[tl]}</span>' + "".join(cells))
    return f'<div class="mm">{head}{"".join(rows)}</div>'


# ---------------------------------------------------------------------- 前后段哑铃图（模型验证）
def dumbbell_svg(ev: dict, compact: bool = False) -> str:
    """各格（及两个基准）之后 20 日等权全A 平均收益：前段（空心）→ 后段（实心）。
    compact：手机版，窄画布、不画右侧数值列（数值在下面的表里），整张图不用横向滚动。"""
    a = {r["cell"]: r for r in ev["cells"]["前段"]}
    b = {r["cell"]: r for r in ev["cells"]["后段"]}
    ba = {r["state"]: r for r in ev["base"]["前段"]}
    bb = {r["state"]: r for r in ev["base"]["后段"]}
    rows = [(label(c), a[c]["mean20"], b[c]["mean20"], a[c]["days"], b[c]["days"], False) for c in range(1, 10)]
    rows += [(f"基准：{k}", ba[k]["mean20"], bb[k]["mean20"], ba[k]["days"], bb[k]["days"], True) for k in ("60日线上", "60日线下")]
    vals = [v for r in rows for v in (r[1], r[2]) if not isnan(v)]
    m = max(0.01, max(abs(v) for v in vals))
    m = math.ceil(m * 100) / 100
    W, L, R, rh, T = (360, 108, 12, 24, 14) if compact else (760, 132, 170, 26, 26)
    H = T + rh * len(rows) + 44  # 刻度值一行、轴标题一行
    pw = W - L - R
    X = lambda v: L + (v + m) / (2 * m) * pw  # noqa: E731
    parts = []
    step = 0.01 if m <= 0.04 else 0.02
    k = -m
    while k <= m + 1e-9:
        parts.append(f'<line class="{"axis0" if abs(k) < 1e-9 else "grid"}" x1="{X(k):.1f}" x2="{X(k):.1f}" y1="{T - 6}" y2="{T + rh * len(rows)}"/>'
                     f'<text class="ax" x="{X(k):.1f}" y="{T + rh * len(rows) + 16}" text-anchor="middle">{pct(k, 0, True)}</text>')
        k += step
    parts.append(f'<text class="pu" x="{L + pw / 2:.1f}" y="{H - 4}" text-anchor="middle">之后 20 个交易日等权全A 平均收益</text>')
    if not compact:
        parts.append(f'<text class="hd" x="{W - R + 12}" y="{T - 10}">前段</text><text class="hd" x="{W - 8}" y="{T - 10}" text-anchor="end">后段</text>')
    for i, (name, va, vb, da, db, base) in enumerate(rows):
        yc = T + rh * i + rh / 2
        if base and not rows[i - 1][5]:
            parts.append(f'<line class="sep" x1="8" x2="{W - 8}" y1="{T + rh * i:.1f}" y2="{T + rh * i:.1f}"/>')
        parts.append(f'<text class="rl{" base" if base else ""}" x="{L - 12}" y="{yc + 4:.1f}" text-anchor="end">{E(name)}</text>')
        if not (isnan(va) or isnan(vb)):
            parts.append(f'<line class="db-l" x1="{X(va):.1f}" x2="{X(vb):.1f}" y1="{yc:.1f}" y2="{yc:.1f}"/>')
        tip = f"{name}：前段 {pct(va, 2, True)}（{da} 天）→ 后段 {pct(vb, 2, True)}（{db} 天）"
        if not isnan(va):
            parts.append(f'<circle class="db-a" cx="{X(va):.1f}" cy="{yc:.1f}" r="4.5"><title>{E(tip)}</title></circle>')
        if not isnan(vb):
            parts.append(f'<circle class="db-b" cx="{X(vb):.1f}" cy="{yc:.1f}" r="4.5"><title>{E(tip)}</title></circle>')
        if not compact:
            parts.append(f'<text class="v {ret_cls(va)}" x="{W - R + 12}" y="{yc + 4:.1f}">{pct(va, 2, True)}</text>'
                         f'<text class="v {ret_cls(vb)}" x="{W - 8}" y="{yc + 4:.1f}" text-anchor="end">{pct(vb, 2, True)}</text>')
    return (f'<svg class="db {"db-c" if compact else "db-w"}" viewBox="0 0 {W} {H}" role="img" aria-labelledby="db-t">' + "".join(parts) + "</svg>")
