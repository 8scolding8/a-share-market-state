"""图形组件：时间线 SVG、状态平面 SVG、刻度条、共用坐标的条形、迷你矩阵、前后段哑铃图。

颜色一律走 CSS 类（style.css 的设计令牌），这里不写色值：
  趋势档 f-t0/1/2（下行 / 走平 / 上行），温度档 f-m0/1/2（低温 / 常温 / 高温），收益 up / dn（涨红跌绿）。
档界、退出阈值、确认天数、前后段分界都取方案参数 p，不写死。
"""
from __future__ import annotations

import math
import re

import pandas as pd

from ..model import CIRCLED, cell_no, label, neutral_name
from .fmt import E, isnan, num, pct, ret_cls

TREND_NAME = {2: "上行", 1: "走平", 0: "下行"}
TEMP_NAME = {0: "低温", 1: "常温", 2: "高温"}


def yes(v) -> bool:
    """模型输出里的三值布尔（True / False / 缺失）：只有确实为真才算。"""
    return v is not None and v == v and bool(v)


def exit_line(p: dict, dim: str, lvl: int):
    """当前档的退出阈值（方案 5.1）：离开当前档要越过这条线并连续确认 K 日。中间档没有单独的退出线（越过进入阈值即可）。"""
    if dim == "trend":
        e = p["trend"]["exit"]
        return {0: e["down"], 2: e["up"]}.get(lvl)
    e = p["temperature"]["exit"]
    return {0: e["low"], 2: e["high"]}.get(lvl)


# ---------------------------------------------------------------------- 时间线
def timeline_svg(out: pd.DataFrame, ind: pd.DataFrame, title_id: str, p: dict) -> str:
    """同一时间轴上的面板：指数、趋势档、温度档、事件、③ / ⑨ 确认、趋势分、温度分。"""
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
    for s, cls in ((ew_i, "l-ew"), (wa_i, "l-wa")):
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
    # 前段 / 后段分界（方案第八章的样本划分）
    split = pd.Timestamp(p["validation"]["test"][0])
    i_split = int((o.index < split).sum())
    y = y0 + h1 + 26
    # 2. 两条档位色带（色带放进 aria-hidden 的组里，读屏不逐段朗读）
    rb = 12
    parts.append(f'<text class="pt" x="{L}" y="{y - 8}">档位与事件</text>')
    bands = []
    for key, pre, names, lab in (("trend_lvl", "f-t", TREND_NAME, "趋势档"), ("temp_lvl", "f-m", TEMP_NAME, "温度档")):
        v = o[key].astype(int).to_numpy()
        start = 0
        for i in range(1, n + 1):
            if i == n or v[i] != v[start]:
                x1 = L + start * pw / n
                x2 = L + i * pw / n
                bands.append(f'<rect class="{pre}{v[start]}" x="{x1:.2f}" y="{y}" width="{max(x2 - x1, 0.6):.2f}" height="{rb}">'
                             f'<title>{lab} {names[v[start]]}：{o.index[start].date()} ~ {o.index[i - 1].date()}</title></rect>')
                start = i
        parts.append(f'<text class="ax" x="{L - 8}" y="{y + 10}" text-anchor="end">{lab}</text>')
        y += rb + 4
    parts.append('<g aria-hidden="true">' + "".join(bands) + "</g>")
    # 事件：override 与底部修复（形状区分：▲ 恐慌、▼ 过热、○ 底部修复；用户 12-10 定恐慌尖朝上、过热尖朝下，颜色见 style.css 的 --ev-pan / --ev-hot）
    ev_y = y + 3
    marks = []
    for i, (t, r) in enumerate(o.iterrows()):
        cx = x(i)
        if r["override"] == "恐慌":
            marks.append(f'<path class="ev ev-pan" d="M{cx - 3.5:.1f} {ev_y + 7}h7l-3.5 -7z"><title>{t.date()} 恐慌 override</title></path>')
        elif r["override"] == "过热":
            marks.append(f'<path class="ev ev-hot" d="M{cx - 3.5:.1f} {ev_y}h7l-3.5 7z"><title>{t.date()} 过热 override</title></path>')
        elif r["repair"]:
            marks.append(f'<circle class="ev ev-rep" cx="{cx:.1f}" cy="{ev_y + 3.5}" r="2.6"><title>{t.date()} 底部修复</title></circle>')
    parts.append(f'<text class="ax" x="{L - 8}" y="{ev_y + 7}" text-anchor="end">事件</text>')
    # ③ / ⑨ 经二次确认（未经 override）的交易日：短竖线
    cf_y = ev_y + 14
    for i, (t, r) in enumerate(o.iterrows()):
        if yes(r["confirmed"]) and not r["override"] and int(r["cell"]) in (3, 9):
            marks.append(f'<rect class="ev-cf" x="{x(i) - 0.9:.1f}" y="{cf_y}" width="1.8" height="8">'
                         f'<title>{t.date()} {CIRCLED[int(r["cell"]) - 1]} 经二次确认：{E(str(r["semantic"]))}</title></rect>')
    parts.append('<g aria-hidden="true">' + "".join(marks) + "</g>")
    parts.append(f'<text class="ax" x="{L - 8}" y="{cf_y + 8}" text-anchor="end">确认</text>')
    # 截止日的确认状态单独标在右侧留白里。全历史视图下一个交易日不到半个像素宽：截止日前几天如果经确认，
    # 竖线会贴在右缘，看上去像「截止日已确认」。这里把截止日当天的状态用实心 / 空心圈加文字写明（规则同状态平面和确认条）。
    lc = int(o["cell"].iloc[-1])
    if lc in (3, 9):
        ovr = bool(o["override"].iloc[-1])
        done = ovr or yes(o["confirmed"].iloc[-1])
        st = "override" if ovr else "经确认" if done else "未确认"
        parts.append(f'<g class="cf-end"><title>截止日 {o.index[-1].date()} 在 {CIRCLED[lc - 1]}，{st}</title>'
                     f'<circle class="{"on" if done else "off"}" cx="{W - R + 10}" cy="{cf_y + 4}" r="3.5"/>'
                     f'<text class="dl" x="{W - R + 18}" y="{cf_y + 8}">截止日</text>'
                     f'<text class="dl dl-wa" x="{W - R + 18}" y="{cf_y + 21}">{st}</text></g>')
    y = cf_y + 44
    # 3. 趋势分、温度分（档位区间淡底色 + 右侧档名 + 截止日数值）
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    zones = {
        "trend": [(-1, tb[0], "zt-0", "下行"), (tb[0], tb[1], "", "走平"), (tb[1], 1, "zt-2", "上行")],
        "temp": [(0, mb[0], "zm-0", "低温"), (mb[0], mb[1], "", "常温"), (mb[1], 1, "zm-2", "高温")],
    }
    for key, rng, bnd, lab, unit, sign in (
            ("trend", (-1, 1), tuple(tb), "趋势分", f"−1 ~ +1，{num(tb[1], 2)} 分档", True),
            ("temp", (0, 1), tuple(mb), "温度分", f"0 ~ 1，{num(mb[0], 2)} / {num(mb[1], 2)} 分档", False)):
        h = 96
        yv = lambda v, y=y, h=h, rng=rng: y + h - (v - rng[0]) / (rng[1] - rng[0]) * h  # noqa: E731
        for a, b_, zc, name in zones[key]:
            if zc:
                parts.append(f'<rect class="{zc}" x="{L}" y="{yv(b_):.1f}" width="{pw}" height="{yv(a) - yv(b_):.1f}"/>')
            parts.append(f'<text class="zl" x="{W - R + 6}" y="{(yv(a) + yv(b_)) / 2 + 4:.1f}">{name}</text>')
        for b in (rng[0], *bnd, rng[1]):
            txt = num(b, 2, sign and b > 0) if b in bnd else num(b, 0, sign and b > 0)
            parts.append(f'<line class="{"band" if b in bnd else "grid"}" x1="{L}" x2="{W - R}" y1="{yv(b):.1f}" y2="{yv(b):.1f}"/>'
                         f'<text class="ax" x="{L - 8}" y="{yv(b) + 4:.1f}" text-anchor="end">{txt}</text>')
        vals = o[key].to_numpy()
        pts = " ".join(f"{x(i):.1f},{yv(v):.1f}" for i, v in enumerate(vals) if not math.isnan(v))
        parts.append(f'<polyline class="l-score" points="{pts}"/>')
        last = float(vals[-1])
        parts.append(f'<circle class="l-end" cx="{x(n - 1):.1f}" cy="{yv(last):.1f}" r="3"/>')
        parts.append(f'<text class="pt" x="{L}" y="{y - 8}">{lab}　<tspan class="pu">{unit}</tspan></text>'
                     f'<text class="pe" x="{W - R}" y="{y - 8}" text-anchor="end">{o.index[-1].strftime("%m-%d")}　<tspan class="pe-v">{num(last, 2, sign)}</tspan></text>')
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
    if 0 < i_split < n:
        xs_ = L + i_split * pw / n
        parts.append(f'<line class="split" x1="{xs_:.1f}" x2="{xs_:.1f}" y1="{y0 - 4}" y2="{y_axis:.1f}"/>'
                     f'<text class="sl" x="{xs_ - 4:.1f}" y="{y0 + 10}" text-anchor="end">前段</text>'
                     f'<text class="sl" x="{xs_ + 4:.1f}" y="{y0 + 10}">后段</text>')
    H = y_axis + 22
    plot = f'data-l="{L}" data-r="{W - R}" data-n="{n}"'
    body = "".join(parts)
    # 冻结的左栏：面板标题、纵轴刻度和行名另画一份，窄屏横滑时贴在左边（只是复制的标注，读屏忽略）
    gut = "".join(re.findall(rf'<text class="(?:ax|pt)" x="(?:{L - 8}|{L})"[^>]*>.*?</text>', body))
    gutter = (f'<svg class="tl-gut" viewBox="0 0 {L} {H:.0f}" style="width:{L / W * 100:.3f}%" aria-hidden="true" focusable="false">'
              f'<rect class="gut-bg" x="0" y="0" width="{L}" height="{H:.0f}"/>{gut}</svg>')
    return (gutter + f'<svg class="tl" viewBox="0 0 {W} {H:.0f}" role="img" aria-labelledby="{title_id}" {plot}>'
            + body
            + f'<line class="xh" x1="0" x2="0" y1="{y0}" y2="{y_axis:.1f}" visibility="hidden"/>'
            + f'<rect class="hit" x="{L}" y="{y0}" width="{pw}" height="{y_axis - y0:.1f}" fill="transparent"/></svg>')


# ---------------------------------------------------------------------- 状态平面（放大到截止日所在格附近）
def _flat(v: pd.Series, dom_span: float) -> bool:
    """这段时间里这一维几乎没动（极差不到值域的 0.5%）。"""
    return float(v.max() - v.min()) < 0.005 * dom_span


def trail_summary(tr: pd.DataFrame, tv: pd.Series, mv: pd.Series, ex_m, ml: int, base: int) -> tuple[str, str]:
    """近 n 日轨迹的文字摘要，只陈述数据：(图下一句短的, 读屏标签一句完整的，带句号)。"""
    first, d, k, last = tr.index[0], tr.index[-1], len(tr), tr.iloc[-1]
    cells = tr["cell"].astype(int)
    stay = "都在 " + CIRCLED[base - 1] if (cells == cells.iloc[-1]).all() else "经过 " + "、".join(CIRCLED[c - 1] for c in dict.fromkeys(cells))

    def rng(v, sign=False):
        a_, b_ = num(float(v.min()), 2, sign), num(float(v.max()), 2, sign)
        return a_ if a_ == b_ else f"{a_} ~ {b_}"
    j = int(mv.to_numpy().argmin()) if ml == 2 else int(mv.to_numpy().argmax())
    n_cf = int(sum(1 for _, r in tr.iterrows() if yes(r["confirmed"]) and int(r["cell"]) in (3, 9)))
    span = f"{first.strftime('%m-%d')} ~ {d.strftime('%m-%d')}"
    s = f"{span} {stay}；温度分 {rng(mv)}，趋势分 {rng(tv, True)}"
    full = f"{span} 共 {k} 个交易日{stay}；温度分 {rng(mv)}，趋势分 {rng(tv, True)}"
    if ex_m is not None:
        s += f"；离温度退出线 {num(ex_m, 2)} 最近：{tr.index[j].strftime('%m-%d')}（{num(float(mv.iloc[j]), 2)}）"
        full += f"；离温度退出线 {num(ex_m, 2)} 最近的一天是 {tr.index[j].strftime('%m-%d')}（{num(float(mv.iloc[j]), 2)}）"
    if int(last["cell"]) in (3, 9):  # 确认天数由下方的确认条直观给出，可见摘要不再重复；读屏版保留
        full += f"；其中 {n_cf} 天经确认（实心点），其余未确认（空心点）"
    return s + "。", full + "。"


def track_svg(tr: pd.DataFrame, p: dict, dim: str, aria_text: str) -> str:
    """一维逐日轨迹：横轴是这 n 个交易日，纵轴是还在动的那一维（温度分或趋势分）。
    当前档着色深一级，画档界（实线）和当前档的退出线（虚线），点的实心 / 空心规则与状态平面相同。"""
    W, H = 280, 140  # 视图盒接近面板实际宽度（约 270–300px），图里的字基本按原大显示；高度给下面的「情绪」一行让出位置
    L, T, R, B = 44, 10, 14, 18
    pw, ph = W - L - R, H - T - B
    key = "temperature" if dim == "temp" else "trend"
    bands = p[key]["bands"]
    dom = (0.0, 1.0) if dim == "temp" else (-1.0, 1.0)
    sign = dim == "trend"
    vals = tr[dim].astype(float).clip(*dom)
    lvl = int(tr.iloc[-1][f"{dim}_lvl"])
    zone = {0: (dom[0], bands[0]), 1: (bands[0], bands[1]), 2: (bands[1], dom[1])}
    ex = exit_line(p, dim, lvl)
    pad = 0.04 * (dom[1] - dom[0])
    lo = min([float(vals.min()), zone[lvl][0]] + ([ex] if ex is not None else [])) - pad
    hi = max([float(vals.max()), zone[lvl][1]] + ([ex] if ex is not None else [])) + pad
    lo, hi = max(lo, dom[0] - pad / 2), min(hi, dom[1] + pad / 2)
    k = len(tr)
    X = lambda i: L + (i + 0.5) / k * pw  # noqa: E731
    Y = lambda v: T + (1 - (v - lo) / (hi - lo)) * ph  # noqa: E731
    cy = lambda v: min(max(v, lo), hi)  # noqa: E731
    parts = [f'<rect class="pl-bg" x="{L}" y="{T}" width="{pw}" height="{ph}"/>']
    for z, (a, b) in zone.items():  # 当前档着色深一级，其他档只画底色
        a, b = cy(a), cy(b)
        if b - a > 1e-9:
            parts.append(f'<rect class="pl-cell{" now" if z == lvl else ""}" x="{L}" y="{Y(b):.1f}" width="{pw}" height="{Y(a) - Y(b):.1f}"/>')
    ticks = []
    for b in bands:
        if lo < b < hi:
            parts.append(f'<line class="pl-bd" x1="{L}" x2="{L + pw}" y1="{Y(b):.1f}" y2="{Y(b):.1f}"/>')
            ticks.append((b, False))
    if ex is not None and lo < ex < hi:
        parts.append(f'<line class="pl-ex" x1="{L}" x2="{L + pw}" y1="{Y(ex):.1f}" y2="{Y(ex):.1f}"/>')
        ticks.append((ex, True))
        # 「退出线」直接标在线上（不占图例）：放在离数据点远的一端、线的外侧（当前档在线的哪一边，字就写在另一边）
        k5 = max(1, len(vals) // 4)
        left_gap, right_gap = float((vals.iloc[:k5] - ex).abs().min()), float((vals.iloc[-k5:] - ex).abs().min())
        outside_below = float(vals.iloc[-1]) >= ex
        ty = Y(ex) + 11 if outside_below and Y(ex) + 13 < T + ph else Y(ex) - 4
        parts.append(f'<text class="pl-ax ex" x="{L + 5 if left_gap >= right_gap else L + pw - 5}" y="{ty:.1f}" '
                     f'text-anchor="{"start" if left_gap >= right_gap else "end"}">退出线</text>')
    for d_ in dom:
        if lo <= d_ <= hi:
            ticks.append((d_, False))
    for v, is_ex in sorted(ticks):
        parts.append(f'<text class="pl-ax{" ex" if is_ex else ""}" x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{num(v, 2, sign and v > 0)}</text>')
    zname = (TEMP_NAME if dim == "temp" else TREND_NAME)[lvl]
    parts.append(f'<text class="pl-no now" x="{L + 6}" y="{Y(cy(zone[lvl][1])) + 15:.1f}">{zname}档</text>')
    # 横轴：首尾日期，中间写轴名
    for i, anchor, x in ((0, "start", L), (k - 1, "end", L + pw)):
        parts.append(f'<text class="pl-ax" x="{x:.1f}" y="{T + ph + 14}" text-anchor="{anchor}">{tr.index[i].strftime("%m-%d")}</text>')
    parts.append(f'<text class="pl-cap" x="{L + pw / 2:.1f}" y="{T + ph + 14}" text-anchor="middle">横轴 交易日 · 纵轴 {"温度分" if dim == "temp" else "趋势分"}</text>')
    pts = [(X(i), Y(float(v))) for i, v in enumerate(vals)]
    parts.append('<polyline class="pl-trail" points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + '"/>')
    rows = list(tr.iterrows())
    for (a, b), (_, row) in zip(pts[:-1], rows[:-1]):
        hollow = int(row["cell"]) in (3, 9) and not yes(row["confirmed"])
        parts.append(f'<circle class="pl-dot{" open" if hollow else ""}" cx="{a:.1f}" cy="{b:.1f}" r="3"/>')
    a, b = pts[-1]
    last = tr.iloc[-1]
    hollow = int(last["cell"]) in (3, 9) and not yes(last["confirmed"])
    ly = b - 10 if b > T + 24 else b + 18
    parts.append(f'<circle class="pl-now{" open" if hollow else ""}" cx="{a:.1f}" cy="{b:.1f}" r="5"/>'
                 f'<text class="pl-lab" x="{a - 8:.1f}" y="{ly:.1f}" text-anchor="end">{tr.index[-1].strftime("%m-%d")} {num(float(vals.iloc[-1]), 2, sign)}</text>')
    aria = f"状态轨迹，只画{'温度分' if dim == 'temp' else '趋势分'}：" + aria_text
    return f'<svg class="plane track" viewBox="0 0 {W} {H}" role="img" aria-label="{E(aria)}">' + "".join(parts) + "</svg>"


def plane_svg(o: pd.DataFrame, p: dict, n_trail: int = 20) -> tuple[str, str, str, str]:
    """横轴温度分，纵轴趋势分（上行在上），与矩阵同向。视野放大到截止日档位所在格附近，
    画出档界（实线）、当前档的退出线（虚线）和最近 n_trail 个交易日的轨迹；③ / ⑨ 的经确认日用实心点，未确认用空心点。
    某一维在这 n_trail 日里没动（例如趋势分一直顶在 −1.00），平面会压成一条线：这时改画另一维的逐日轨迹（track_svg）。
    返回 (svg, 一句话文字摘要, 标题, 副标题)。"""
    W, H = 320, 252
    L, T, R, B = 50, 10, 12, 32
    pw, ph = W - L - R, H - T - B
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    last = o.iloc[-1]
    tl, ml = int(last["trend_lvl"]), int(last["temp_lvl"])
    base = cell_no(tl, ml)
    tx = {0: (-1.0, tb[0]), 1: (tb[0], tb[1]), 2: (tb[1], 1.0)}
    mx = {0: (0.0, mb[0]), 1: (mb[0], mb[1]), 2: (mb[1], 1.0)}
    ex_t, ex_m = exit_line(p, "trend", tl), exit_line(p, "temp", ml)
    tr = o.tail(n_trail)
    tv, mv = tr["trend"].astype(float).clip(-1, 1), tr["temp"].astype(float).clip(0, 1)
    s, full = trail_summary(tr, tv, mv, ex_m, ml, base)
    flat_t, flat_m = _flat(tv, 2.0), _flat(mv, 1.0)
    if flat_t != flat_m:  # 恰好一维没动：画另一维的逐日轨迹
        dim = "temp" if flat_t else "trend"
        still = f"趋势分都在 {num(float(tv.iloc[-1]), 2, True)}" if flat_t else f"温度分都在 {num(float(mv.iloc[-1]), 2)}"
        svg = track_svg(tr, p, dim, f"{still}，" + full)
        return svg, s, "状态轨迹", f"近 {len(tr)} 个交易日 · {still}，只画{'温度分' if flat_t else '趋势分'}"

    def window(cell_rng, ex, vals, dom, pad, span):
        a = min([cell_rng[0], float(vals.min())] + ([ex] if ex is not None else [])) - pad
        b = max([cell_rng[1], float(vals.max())] + ([ex] if ex is not None else [])) + pad
        if b - a < span:
            c = (a + b) / 2
            a, b = c - span / 2, c + span / 2
        return max(a, dom[0] - pad * 0.6), min(b, dom[1] + pad * 0.6)

    x0, x1 = window(mx[ml], ex_m, mv, (0.0, 1.0), 0.05, 0.34)
    y0, y1 = window(tx[tl], ex_t, tv, (-1.0, 1.0), 0.08, 0.6)
    X = lambda v: L + (v - x0) / (x1 - x0) * pw  # noqa: E731
    Y = lambda v: T + (1 - (v - y0) / (y1 - y0)) * ph  # noqa: E731
    clipx = lambda v: min(max(v, x0), x1)  # noqa: E731
    clipy = lambda v: min(max(v, y0), y1)  # noqa: E731
    parts = [f'<rect class="pl-bg" x="{L}" y="{T}" width="{pw}" height="{ph}"/>']
    # 视野里能看到的格（裁到视野内）
    for t_ in (2, 1, 0):
        for m_ in (0, 1, 2):
            ax0, ax1 = clipx(mx[m_][0]), clipx(mx[m_][1])
            ay0, ay1 = clipy(tx[t_][0]), clipy(tx[t_][1])
            if ax1 - ax0 <= 1e-9 or ay1 - ay0 <= 1e-9:
                continue
            c = cell_no(t_, m_)
            rx, ry, rw, rh = X(ax0), Y(ay1), X(ax1) - X(ax0), Y(ay0) - Y(ay1)
            parts.append(f'<rect class="pl-cell{" now" if c == base else ""}" x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}"/>')
            if rw > 26 and rh > 20:
                parts.append(f'<text class="pl-no{" now" if c == base else ""}" x="{rx + 6:.1f}" y="{ry + 15:.1f}">{CIRCLED[c - 1]} {label(c).split(" ", 1)[1]}</text>'
                             if c == base and rw > 92 else
                             f'<text class="pl-no" x="{rx + 6:.1f}" y="{ry + 15:.1f}">{CIRCLED[c - 1]}</text>')
    # 档界（实线）与退出线（虚线），坐标轴上标数值
    xt, yt = [], []
    for b in mb:
        if x0 < b < x1:
            parts.append(f'<line class="pl-bd" x1="{X(b):.1f}" x2="{X(b):.1f}" y1="{T}" y2="{T + ph}"/>')
            xt.append((b, ""))
    for b in tb:
        if y0 < b < y1:
            parts.append(f'<line class="pl-bd" x1="{L}" x2="{L + pw}" y1="{Y(b):.1f}" y2="{Y(b):.1f}"/>')
            yt.append((b, ""))
    if ex_m is not None and x0 < ex_m < x1:
        parts.append(f'<line class="pl-ex" x1="{X(ex_m):.1f}" x2="{X(ex_m):.1f}" y1="{T}" y2="{T + ph}"/>')
        xt.append((ex_m, "退出"))
    if ex_t is not None and y0 < ex_t < y1:
        parts.append(f'<line class="pl-ex" x1="{L}" x2="{L + pw}" y1="{Y(ex_t):.1f}" y2="{Y(ex_t):.1f}"/>')
        yt.append((ex_t, "退出"))
    for d in (0.0, 1.0):
        if x0 <= d <= x1:
            xt.append((d, ""))
    for d in (-1.0, 1.0):
        if y0 <= d <= y1:
            yt.append((d, ""))
    for v, tag in sorted(xt):
        cls = "pl-ax ex" if tag else "pl-ax"
        parts.append(f'<text class="{cls}" x="{X(v):.1f}" y="{T + ph + 14}" text-anchor="middle">{num(v, 2)}</text>')
    for v, tag in sorted(yt):
        cls = "pl-ax ex" if tag else "pl-ax"
        parts.append(f'<text class="{cls}" x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{num(v, 2, v > 0)}</text>')  # 退出线数值加粗，图例说明虚线
    parts.append(f'<text class="pl-cap" x="{L + pw / 2:.1f}" y="{H - 3}" text-anchor="middle">横轴 温度分 · 纵轴 趋势分</text>')
    # 轨迹
    pts = [(X(m), Y(t)) for t, m in zip(tv, mv)]
    parts.append('<polyline class="pl-trail" points="' + " ".join(f"{a:.1f},{b:.1f}" for a, b in pts) + '"/>')
    k = len(pts)
    rows = list(tr.iterrows())
    for i, ((a, b), (d, row)) in enumerate(zip(pts[:-1], rows[:-1])):
        cf = yes(row["confirmed"]) and int(row["cell"]) in (3, 9)
        hollow = int(row["cell"]) in (3, 9) and not cf
        op = 0.35 + 0.65 * i / max(k - 2, 1)
        parts.append(f'<circle class="pl-dot{" open" if hollow else ""}" cx="{a:.1f}" cy="{b:.1f}" r="3" style="opacity:{op:.2f}"/>')
    a, b = pts[-1]
    d = tr.index[-1]
    lx, anchor = (a - 10, "end") if a > L + pw * 0.6 else (a + 10, "start")
    ly = b - 9 if b > T + 24 else b + 17
    now_hollow = int(last["cell"]) in (3, 9) and not yes(last["confirmed"])
    parts.append(f'<circle class="pl-now{" open" if now_hollow else ""}" cx="{a:.1f}" cy="{b:.1f}" r="5.5"/>'
                 f'<text class="pl-lab" x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}">{d.strftime("%m-%d")}</text>')
    aria = f"状态平面，放大到 {label(base)} 附近：" + full
    return (f'<svg class="plane" viewBox="0 0 {W} {H}" role="img" aria-label="{E(aria)}">' + "".join(parts) + "</svg>", s,
            "状态平面", f"近 {len(tr)} 个交易日 · 放大到 {CIRCLED[base - 1]} 附近")


def confirm_strip(o: pd.DataFrame, n_trail: int = 20) -> str:
    """近 n_trail 个交易日的确认条：一天一个点，左旧右新。规则与状态平面相同：③ / ⑨ 经确认实心、未确认空心，其他格画小点。
    只在截止日落在 ③ / ⑨ 时有意义，其余返回空串。"""
    last = o.iloc[-1]
    if int(last["cell"]) not in (3, 9):
        return ""
    tr = o.tail(n_trail)
    dots, on, off, out = [], [], 0, 0
    for t, r in tr.iterrows():
        d = t.strftime("%m-%d")
        if int(r["cell"]) not in (3, 9):
            cls, st = "pk-d out", f"在 {CIRCLED[int(r['cell']) - 1]}"
            out += 1
        elif yes(r["confirmed"]):
            cls, st = "pk-d", "经确认"
            on.append(d)
        else:
            cls, st = "pk-d open", "未确认"
            off += 1
        dots.append(f'<i class="{cls}" title="{d} {st}"></i>')
    lab = (f"近 {len(tr)} 个交易日的确认情况，左旧右新：{len(on)} 天经确认" + (f"（{'、'.join(on)}）" if on else "")
           + f"，{off} 天未确认" + (f"，{out} 天在其他格" if out else "") + "。")
    return (f'<span class="cf-strip" role="img" aria-label="{E(lab)}"><span class="cf-k" aria-hidden="true">确认</span>'
            f'<span class="cf-ds" aria-hidden="true">{"".join(dots)}</span>'
            f'<span class="cf-n" aria-hidden="true">{len(on)} / {len(tr)}</span></span>')


def senti_strip(o: pd.DataFrame, n_trail: int = 20) -> str:
    """近 n_trail 个交易日，情绪极端度取自哪一侧（方案 3.1：情绪极端度 = 热合成、恐慌合成中较大的一个）。
    一天一格，左旧右新，和确认条逐日对齐：热合成较高，方块在中线上方；恐慌合成较高，方块在中线下方。
    两侧同一种墨色，只用上下位置区分，不用 ▲ ▼（那是趋势档和 override 事件的记号）。只陈述两个合成的大小，不作解读。"""
    tr = o.tail(n_trail)
    marks, hot, pan = [], 0, 0
    for t, r in tr.iterrows():
        d, h, q = t.strftime("%m-%d"), float(r["heat"]), float(r["panic"])
        if math.isnan(h) or math.isnan(q):
            marks.append(f'<i class="sk-d na" title="{d} 无数据"></i>')
            continue
        side = "h" if h >= q else "p"
        hot, pan = hot + (side == "h"), pan + (side == "p")
        marks.append(f'<i class="sk-d {side}" title="{d} 热合成 {num(h, 2)} · 恐慌合成 {num(q, 2)}"></i>')
    last = tr.iloc[-1]
    lab = (f"近 {len(tr)} 个交易日情绪极端度取自哪一侧，左旧右新：热合成较高 {hot} 天，恐慌合成较高 {pan} 天；"
           f"截止日热合成 {num(float(last['heat']), 2)}、恐慌合成 {num(float(last['panic']), 2)}。")
    return (f'<span class="cf-strip sk-strip" role="img" aria-label="{E(lab)}"><span class="cf-k" aria-hidden="true">情绪</span>'
            f'<span class="cf-ds" aria-hidden="true">{"".join(marks)}</span>'
            f'<span class="cf-n" aria-hidden="true"><i class="sk-d h"></i>{hot}<i class="sk-d p"></i>{pan}</span></span>')


def spark_svg(vals, thr=None, w: int = 96, h: int = 22, aria: str = "", lo=None, hi=None, cls: str = "") -> str:
    """迷你走势线：一条折线、末点、可选的门槛 / 档界虚线（thr 可以是一个数或几个数）。数字都在旁边的文字里，这里只画形状。"""
    v = [float(x) for x in vals]
    ok = [x for x in v if not math.isnan(x)]
    if len(ok) < 2:
        return ""
    thrs = [] if thr is None else ([float(t) for t in thr] if isinstance(thr, (list, tuple)) else [float(thr)])
    a = min(ok + thrs) if lo is None else lo
    b = max(ok + thrs) if hi is None else hi
    if b - a < 1e-12:
        a, b = a - 1, b + 1
    pad = 3
    X = lambda i: pad + i / (len(v) - 1) * (w - 2 * pad)  # noqa: E731
    Y = lambda x: pad + (1 - (min(max(x, a), b) - a) / (b - a)) * (h - 2 * pad)  # noqa: E731
    segs, cur = [], []
    for i, x in enumerate(v):  # 缺数据处断开，不连线
        if math.isnan(x):
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(f"{X(i):.1f},{Y(x):.1f}")
    if cur:
        segs.append(cur)
    body = "".join(f'<polyline class="sp-l" points="{" ".join(g)}"/>' for g in segs if len(g) > 1)
    body = "".join(f'<line class="sp-t" x1="{pad}" x2="{w - pad}" y1="{Y(t):.1f}" y2="{Y(t):.1f}"/>' for t in thrs) + body
    if not math.isnan(v[-1]):
        body += f'<circle class="sp-e" cx="{X(len(v) - 1):.1f}" cy="{Y(v[-1]):.1f}" r="2.2"/>'
    acc = f'role="img" aria-label="{E(aria)}"' if aria else 'aria-hidden="true" focusable="false"'
    return f'<svg class="spark{" " + cls if cls else ""}" viewBox="0 0 {w} {h}" width="{w}" height="{h}" {acc}>{body}</svg>'


# ---------------------------------------------------------------------- 刻度条
def scale(lo, hi, v, zones, ticks, sign=False, exits=(), tick_note=None) -> str:
    """横向刻度条：zones = [(起, 止, class)]，ticks = 档界（下方标值）；exits = 当前档的退出线（上方标“退出”）。
    数值和档名另行用文字给出，颜色只作辅助。"""
    pos = lambda u: (u - lo) / (hi - lo) * 100  # noqa: E731
    z = "".join(f'<i class="sc-z {c}" style="left:{pos(a):.2f}%;width:{pos(b) - pos(a):.2f}%"></i>' for a, b, c in zones)
    tk = "".join(f'<i class="sc-t" style="left:{pos(u):.2f}%"></i>' for u in ticks)
    ex = "".join(f'<i class="sc-x" style="left:{pos(u):.2f}%"></i>' for u in exits)
    mk = "" if isnan(v) else f'<b class="sc-m" style="left:{min(max(pos(v), 0), 100):.2f}%"></b>'
    # tick_note 放在 lo 处时左对齐（12-09 复核 A：「过渡区」原来居中在 0.15 处、正好压在大号读数下面，会被读成「现在在过渡区」）
    n0 = ' class="sc-n0"' if tick_note and tick_note[0] <= lo else ""
    up = ("".join(f'<span style="left:{pos(u):.2f}%">退出 {num(u, 2, sign and u > 0)}</span>' for u in exits)
          + (f'<span{n0} style="left:{pos(tick_note[0]):.2f}%">{E(tick_note[1])}</span>' if tick_note else ""))
    lab = "".join(f'<span style="left:{pos(u):.2f}%">{num(u, 0 if u in (lo, hi) else 2, sign and u > 0)}</span>' for u in (lo, *ticks, hi))
    return (f'<div class="sc" aria-hidden="true"><div class="sc-u">{up}</div>'
            f'<div class="sc-tr"><span class="sc-zs">{z}</span>{tk}{ex}{mk}</div><div class="sc-l">{lab}</div></div>')


def trend_scale(v, lvl, p) -> str:
    tb = p["trend"]["bands"]
    e = exit_line(p, "trend", lvl)
    return scale(-1, 1, v, [(-1, tb[0], "z-t0"), (tb[0], tb[1], "z-t1"), (tb[1], 1, "z-t2")], tuple(tb), sign=True,
                 exits=() if e is None else (e,))


def temp_scale(v, lvl, p) -> str:
    mb = p["temperature"]["bands"]
    e = exit_line(p, "temp", lvl)
    return scale(0, 1, v, [(0, mb[0], "z-m0"), (mb[0], mb[1], "z-m1"), (mb[1], 1, "z-m2")], tuple(mb),
                 exits=() if e is None else (e,))


# ---------------------------------------------------------------------- 共用坐标的条形（指标拆解）
def dv_bar(v) -> str:
    """−1…+1 发散条，中线为 0；档界参考线由 CSS 按 guide_style 给的位置贯穿各行。正值用上行色、负值用下行色。"""
    if isnan(v):
        return '<span class="dv na"><span>无数据</span></span>'
    w = abs(v) * 50
    left = 50 if v >= 0 else 50 - w
    return f'<span class="dv" aria-hidden="true"><i class="{"pos" if v >= 0 else "neg"}" style="left:{left:.2f}%;width:{w:.2f}%"></i></span>'


def pv_bar(v, bands, missing_text="无数据") -> str:
    """0…100% 分位条，按温度档界（params 的 temperature.bands）分三阶；档界参考线由 CSS 贯穿各行。缺失显示斜纹 + 文字。"""
    if isnan(v):
        return f'<span class="pv na"><span>{E(missing_text)}</span></span>'
    lo, hi = bands
    lvl = 2 if v > hi else (0 if v < lo else 1)
    return f'<span class="pv" aria-hidden="true"><i class="m{lvl}" style="width:{min(max(v, 0), 1) * 100:.2f}%"></i></span>'


def guide_pos(kind: str, bands) -> tuple[float, float]:
    """两道档界在条上的位置（%）：发散条 −1…+1 映射到 0…100%，分位条 0…1 直接乘 100。"""
    return tuple((b + 1) / 2 * 100 if kind == "dv" else b * 100 for b in bands)


def guide_style(kind: str, bands) -> str:
    """给 .b-list 的行内变量，CSS 用它画贯穿各行的档界参考线。"""
    g1, g2 = guide_pos(kind, bands)
    return f"--g1:{g1:.2f}%;--g2:{g2:.2f}%"


def axis_ticks(kind: str, bands) -> str:
    """共用坐标的刻度行；档界刻度取 params 的档界。"""
    g1, g2 = guide_pos(kind, bands)
    if kind == "dv":
        ticks = [(0, "−1"), (g1, num(bands[0], 2, True)), (50, "0"), (g2, num(bands[1], 2, True)), (100, "+1")]
    else:
        ticks = [(0, "0%"), (g1, pct(bands[0], 0)), (g2, pct(bands[1], 0)), (100, "100%")]
    return '<span class="axt" aria-hidden="true">' + "".join(f'<span style="left:{p:g}%">{t}</span>' for p, t in ticks) + "</span>"


# ---------------------------------------------------------------------- 迷你矩阵（总览）
def mini_matrix(o: pd.DataFrame, wait: bool = False) -> str:
    """wait：截止日格是 ③ / ⑨ 且未确认，截止日格改用虚线框，读屏标签加「未确认」。"""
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
            now = (" now wait" if wait else " now") if cur else ""
            # 读屏名称由内容生成：可见的「⑨」「13%」之间和之后补只给读屏的文字（不用 aria-label，免得与可见文字不一致）
            tail = ("，截止日所在格" + ("，未确认" if wait else "")) if cur else ""
            cells.append(f'<a class="mm-cell{now}" href="#grid-c{c}">'
                         f'<span class="mm-no">{CIRCLED[c - 1]}</span><span class="sr"> {E(neutral_name(c))}，历史占比</span>'
                         f'<span class="mm-sh">{pct(sh, 0)}</span>{f"<span class={chr(34)}sr{chr(34)}>{tail}</span>" if tail else ""}</a>')
        rows.append(f'<span class="mm-r">{trend_mark(tl)}{TREND_NAME[tl]}</span>' + "".join(cells))
    return f'<div class="mm">{head}{"".join(rows)}</div>'


# ---------------------------------------------------------------------- 前后段哑铃图（模型验证）
def dumbbell_rows(ev: dict):
    a = {r["cell"]: r for r in ev["cells"]["前段"]}
    b = {r["cell"]: r for r in ev["cells"]["后段"]}
    ba = {r["state"]: r for r in ev["base"]["前段"]}
    bb = {r["state"]: r for r in ev["base"]["后段"]}
    rows = [(c, label(c), a[c]["mean20"], b[c]["mean20"], a[c]["days"], b[c]["days"], False) for c in range(1, 10)]
    rows += [(None, f"基准：{k}", ba[k]["mean20"], bb[k]["mean20"], ba[k]["days"], bb[k]["days"], True) for k in ("60日线上", "60日线下")]
    return rows


def dumbbell_summary(ev: dict) -> str:
    """哑铃图的文字摘要：只陈述数据。"""
    rows = [r for r in dumbbell_rows(ev) if not r[6] and not (isnan(r[2]) or isnan(r[3]))]
    flip = [r for r in rows if (r[2] > 0) != (r[3] > 0) and abs(r[2]) >= 5e-4 and abs(r[3]) >= 5e-4]
    hi = max(rows, key=lambda r: r[3])
    lo = min(rows, key=lambda r: r[3])
    inc = lambda r: "（样本含经确认日）" if r[0] in (3, 9) else " "  # noqa: E731  ③ ⑨ 的数含经 3.3 确认的日子，口径与状态矩阵格内一致
    return (f"九格中 {len(flip)} 格前段与后段的收益方向相反"
            + (f"（{'、'.join(CIRCLED[r[0] - 1] for r in flip)}）" if flip else "")
            + f"；后段最高 {CIRCLED[hi[0] - 1]}{inc(hi)}{pct(hi[3], 2, True)}，最低 {CIRCLED[lo[0] - 1]}{inc(lo)}{pct(lo[3], 2, True)}。")


def dumbbell_svg(ev: dict, compact: bool = False, today: int | None = None) -> str:
    """各格（及两个基准）之后 20 日等权全A 平均收益：前段（空心）→ 后段（实心）。每行可用键盘聚焦，读出两段数值与天数。
    compact：手机版，窄画布、不画右侧数值列（数值在下面的表里），整张图不用横向滚动。"""
    rows = dumbbell_rows(ev)
    vals = [v for r in rows for v in (r[2], r[3]) if not isnan(v)]
    m = max(0.01, max(abs(v) for v in vals))
    m = math.ceil(m * 100) / 100
    W, L, R, rh, T = (360, 116, 12, 26, 14) if compact else (760, 232, 170, 26, 26)  # 宽版行名留够「⑨ 下行·高温（截止日）样本含确认日」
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
    for i, (c, name, va, vb, da, db, base) in enumerate(rows):
        yc = T + rh * i + rh / 2
        g = []
        if base and not rows[i - 1][6]:
            parts.append(f'<line class="sep" x1="8" x2="{W - 8}" y1="{T + rh * i:.1f}" y2="{T + rh * i:.1f}"/>')
        is_today = c is not None and c == today
        g.append(f'<rect class="db-row" x="2" y="{T + rh * i + 1:.1f}" width="{W - 4}" height="{rh - 2}" rx="4"/>')
        g.append(f'<text class="rl{" base" if base else ""}{" now" if is_today else ""}" x="{L - 12}" y="{yc + 4:.1f}" text-anchor="end">'
                 f'{E(name)}{"（截止日）" if is_today and not compact else ""}'
                 + ('<tspan class="rl-x" dx="4">样本含确认日</tspan>' if c in (3, 9) and not compact else "") + "</text>")
        if not (isnan(va) or isnan(vb)):
            g.append(f'<line class="db-l" x1="{X(va):.1f}" x2="{X(vb):.1f}" y1="{yc:.1f}" y2="{yc:.1f}"/>')
        if not isnan(va):
            g.append(f'<circle class="db-a" cx="{X(va):.1f}" cy="{yc:.1f}" r="4.5"/>')
        if not isnan(vb):
            g.append(f'<circle class="db-b" cx="{X(vb):.1f}" cy="{yc:.1f}" r="4.5"/>')
        if not compact:
            g.append(f'<text class="v {ret_cls(va)}" x="{W - R + 12}" y="{yc + 4:.1f}">{pct(va, 2, True)}</text>'
                     f'<text class="v {ret_cls(vb)}" x="{W - 8}" y="{yc + 4:.1f}" text-anchor="end">{pct(vb, 2, True)}</text>')
        tip = (f"{name}{'，截止日所在格' if is_today else ''}{'，样本含经确认日' if c in (3, 9) else ''}："
               f"前段 {pct(va, 2, True)}（{da} 天），后段 {pct(vb, 2, True)}（{db} 天）")
        parts.append(f'<g class="db-g" tabindex="0" role="img" aria-label="{E(tip)}"><title>{E(tip)}</title>{"".join(g)}</g>')
    return (f'<svg class="db {"db-c" if compact else "db-w"}" viewBox="0 0 {W} {H}" role="group" aria-labelledby="db-t" aria-describedby="db-s">'
            + "".join(parts) + "</svg>")
