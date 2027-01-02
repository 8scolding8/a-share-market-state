"""图形组件：时间线 SVG、状态平面 SVG、刻度条、共用坐标的条形、迷你矩阵。

颜色一律走 CSS 类（style.css 的设计令牌），这里不写色值：
  趋势档 f-t0/1/2（下行 / 走平 / 上行），温度档 f-m0/1/2（低温 / 常温 / 高温），收益 up / dn（涨红跌绿）。
档界、退出阈值、确认天数、前后段分界都取方案参数 p，不写死。
"""
from __future__ import annotations

import math
import re

import pandas as pd

from ..model import CIRCLED
from .fmt import E, isnan, num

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
    step = next((s for s in (20, 50, 100, 200, 500, 1000) if (hi - lo) / s <= 7), 2000)   # 刻度不超过 7 格，长区间里数字不挤在一起
    for v in range(math.ceil(lo / step) * step, int(hi) + 1, step):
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
    parts.append(f'<text class="dl dl-wa" x="{W - R + 6}" y="{ya + 4:.1f}">中证全指</text>')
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


def n_wait(o: pd.DataFrame) -> int:
    """③ / ⑨ 里没经确认的天数。其他七格没有确认这回事，不算。"""
    return int((o["cell"].isin((3, 9)) & ~o["confirmed"].map(yes).astype(bool)).sum())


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
        full += f"；其中 {n_cf} 天经确认（实心点）" + (f"，{n_wait(tr)} 天未确认（空心点）" if n_wait(tr) else "")
    return s + "。", full + "。"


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


