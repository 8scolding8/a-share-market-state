"""状态平面（01 市场总览的主角）：横轴温度分 0 ~ 1、纵轴趋势分 −1 ~ +1，按真实比例画全部九格。

- 底色是历史疏密：全部交易日的（温度分, 趋势分）先分箱、再做高斯平滑（四边按镜像补，免得边上被抹淡），
  取「最密的 30% / 50% / 65% / 80% / 95% 的日子」五条等值线，填同一种蓝的五级深浅。
- 今天的位置、近 20 日轨迹、到退出线（或最近的档界）的尺寸线、换档缓冲带都由当天的模型输出算出；九格都适用，不为某一格写死。
- 位置按当天分数画，格里的百分比按判定（连续 K 日越线才换档），两者可以不同格，图下写明有多少天不同。
颜色只用 style.css 的令牌（sp- 前缀），这里不写色值。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..model import CIRCLED, cell_no, neutral_name
from .charts import TEMP_NAME, TREND_NAME, _flat, exit_line, trail_summary, yes
from .fmt import E, num, pct, tip

MASS = (0.95, 0.80, 0.65, 0.50, 0.30)   # 五级深浅各圈住最密的多少日子，从外到里
GRID = 56                               # 分箱数（每一维）
SIGMA = 2.3                             # 平滑半径（格），约为整个值域的 4%


# ---------------------------------------------------------------------- 疏密
def density(temp, trend, n: int = GRID, sigma: float = SIGMA) -> np.ndarray:
    """(n × n) 的疏密，行 = 趋势分从低到高，列 = 温度分从低到高，总和为 1。缺数的日子不计。"""
    m, t = np.asarray(temp, float), np.asarray(trend, float)
    ok = ~(np.isnan(m) | np.isnan(t))
    h, _, _ = np.histogram2d(np.clip(t[ok], -1, 1), np.clip(m[ok], 0, 1), bins=n, range=[[-1, 1], [0, 1]])
    r = int(math.ceil(3 * sigma))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()

    def blur(a):
        p = np.pad(a, ((0, 0), (r, r)), mode="symmetric")
        return np.apply_along_axis(lambda v: np.convolve(v, k, mode="valid"), 1, p)
    h = blur(blur(h).T).T
    s = h.sum()
    return h / s if s > 0 else h


def mass_levels(d: np.ndarray, mass=MASS) -> list[float]:
    """圈住最密的 q 比例日子的等值线高度，从低（外圈）到高（里圈）。"""
    v = np.sort(d.ravel())[::-1]
    c = np.cumsum(v)
    return [float(v[min(int(np.searchsorted(c, q)), len(v) - 1)]) for q in mass]


def contours(d: np.ndarray, level: float) -> list[list[tuple[float, float]]]:
    """等值线（行进方格法），坐标归一到 0 ~ 1（x = 温度分方向，y = 趋势分方向），每条都闭合。
    网格外先照边补一圈、再补一圈 0：碰到边的等值线在图外闭合，画的时候被裁掉，边上不会多出一道线。"""
    n = d.shape[0]
    a = np.pad(np.pad(d, 1, mode="edge"), 1, mode="constant")
    pos = lambda i: (i - 2 + 0.5) / n  # noqa: E731
    link: dict = {}

    def cross(p, q):
        """格边 p–q 与等值线的交点（键用格边本身，相邻两格算出的是同一个点）。"""
        (r0, c0), (r1, c1) = sorted((p, q))
        v0, v1 = a[r0, c0], a[r1, c1]
        f = (level - v0) / (v1 - v0)
        return ((r0, c0), (r1, c1)), (pos(c0 + (c1 - c0) * f), pos(r0 + (r1 - r0) * f))
    pts = {}
    N = a.shape[0]
    up = a > level
    for r in range(N - 1):
        row = up[r:r + 2]
        for c in np.nonzero((row[:, :-1].sum(0) + row[:, 1:].sum(0)) % 4)[0]:
            cs = [(r, c), (r, c + 1), (r + 1, c + 1), (r + 1, c)]
            f = [bool(up[x]) for x in cs]
            ent, ext = [], []   # 沿格边走一圈，高处始终在左手边：由低到高是进、由高到低是出
            for i in range(4):
                p, q = cs[i], cs[(i + 1) % 4]
                if f[i] != f[(i + 1) % 4]:
                    k, xy = cross(p, q)
                    pts[k] = xy
                    (ent if f[(i + 1) % 4] else ext).append((i, k))
            if len(ent) == 1:
                link[ext[0][1]] = ent[0][1]
            else:   # 鞍点：按四角平均决定两块高处连不连
                mid = sum(a[x] for x in cs) / 4 > level
                for i, k in ext:
                    j = [(e - i) % 4 for e, _ in ent]
                    w = (min if mid else max)(range(2), key=lambda z: j[z])
                    link[k] = ent[w][1]
    out, seen = [], set()
    for s in link:
        if s in seen:
            continue
        ring, k = [], s
        while k not in seen and k in link:
            seen.add(k)
            ring.append(pts[k])
            k = link[k]
        if len(ring) > 5:
            out.append(ring)
    return out


# ---------------------------------------------------------------------- 画图
W, H = 440, 486
L, T, PW, PH = 40, 24, 346, 416   # 图面：左边档名、上边档名、右边和下边刻度与读数牌


def _x(m: float) -> float:
    return L + m * PW


def _y(t: float) -> float:
    return T + (1 - (t + 1) / 2) * PH


def _paths(o: pd.DataFrame) -> str:
    d = density(o["temp"], o["trend"])
    out = []
    for i, lv in enumerate(mass_levels(d), 1):
        p = "".join("M" + "L".join(f"{_x(x):.1f} {_y(2 * y - 1):.1f}" for x, y in ring) + "Z" for ring in contours(d, lv))
        out.append(f'<path class="sp-d{i}" d="{p}"/>')
    return "".join(out)


R = 11   # 截止日外圈的半径


def _box(x: float, y: float, txt: str, anchor: str = "start") -> tuple[float, float, float, float]:
    """一段字大约占的框（左、上、右、下）。按窄屏放大后的字号估，宽屏只会更松。"""
    w = sum(15 if ord(c) > 0x2000 else 7.8 for c in txt)
    a = x - (w if anchor == "end" else w / 2 if anchor == "middle" else 0)
    return a, y - 12, a + w, y + 2


def _hit(a, b) -> float:
    """两个框叠住的面积。"""
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def _dim(x0, y0, x1, y1, txt: str, dim: str, busy: list) -> str:
    """尺寸线：两端各一道短横，数字写在线旁边。几个写法里挑不压别的字、不压圆圈、不出图面的第一个；都压就挑压得最少的。"""
    horiz = dim == "temp"
    if math.hypot(x1 - x0, y1 - y0) < 3:
        return ""
    cap = 3.5
    ends = "".join(f'M{x:.1f} {y - cap:.1f}v{2 * cap}' if horiz else f'M{x - cap:.1f} {y:.1f}h{2 * cap}' for x, y in ((x0, y0), (x1, y1)))
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    if horiz:
        far = (x1 + 6, "start") if x1 > x0 else (x1 - 6, "end")
        alt = [(mx, my - 6, "middle"), (mx, my + 15, "middle"), (far[0], my + 4, far[1]), (far[0], my - 6, far[1]), (far[0], my + 15, far[1])]
    else:
        end = y1 + 15 if y1 > y0 else y1 - 6
        alt = [(mx + 6, my + 4, "start"), (mx - 6, my + 4, "end"), (x1, end, "middle"), (x1 + 6, end, "start"), (x1 - 6, end, "end")]
    alt += [(x0 + sx * (R + 5), y0 + dy, "start" if sx > 0 else "end") for sx in (1, -1) for dy in (4, 19, -11)]
    inside = lambda b: max(0, L - b[0]) + max(0, b[2] - L - PW) + max(0, T - b[1]) + max(0, b[3] - T - PH)
    cost = [sum(_hit(_box(x, y, txt, a), o) for o in busy) + 20 * inside(_box(x, y, txt, a)) for x, y, a in alt]
    x, y, a = alt[cost.index(min(cost))]
    busy.append(_box(x, y, txt, a))
    anc = "" if a == "start" else f' text-anchor="{a}"'
    return f'<path class="sp-dm" d="M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}{ends}"/><text class="sp-dt" x="{x:.1f}" y="{y:.1f}"{anc}>{txt}</text>'


def gap(p: dict, dim: str, v: float, lvl: int) -> tuple[float, float, bool]:
    """(目标线, 离它多远, 是不是退出线)：低 / 高、下行 / 上行档看退出线；中间档没有单独的退出线，看近的那条档界。"""
    e = exit_line(p, dim, lvl)
    if e is not None:
        return float(e), abs(v - e), True
    lo, hi = p["trend" if dim == "trend" else "temperature"]["bands"]
    b = lo if v - lo <= hi - v else hi
    return float(b), abs(v - b), False


def _plate(x, y, w, txt, side: str) -> str:
    """轴上的读数牌：墨底白字，尖头指着刻度。"""
    h = 20
    if side == "r":
        d = f"M{x:.1f} {y:.1f}l5 -5v-{h / 2 - 5:.0f}h{w}v{h}h-{w}v-{h / 2 - 5:.0f}z"
        tx, ty = x + 5 + w / 2, y + 4.5
    else:
        d = f"M{x:.1f} {y:.1f}l5 5h{w / 2 - 5:.1f}v{h}h-{w}v-{h}h{w / 2 - 5:.1f}z"
        tx, ty = x, y + 5 + h / 2 + 4.5
    return f'<path class="sp-pl" d="{d}"/><text class="sp-pt" x="{tx:.1f}" y="{ty:.1f}" text-anchor="middle">{txt}</text>'


def off_cell_days(o: pd.DataFrame, p: dict) -> int:
    """当天分数直接落在的格，与判定的格不同的天数（换档要越过退出线并连续确认，所以会不同）。"""
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    return int((raw_cells(o, tb, mb) != o["cell"].astype(int).to_numpy()).sum())


def raw_cells(o: pd.DataFrame, tb, mb) -> np.ndarray:
    t, m = o["trend"].to_numpy(float), o["temp"].to_numpy(float)
    tl = np.where(t > tb[1], 2, np.where(t < tb[0], 0, 1))
    ml = np.where(m > mb[1], 2, np.where(m < mb[0], 0, 1))
    return (2 - tl) * 3 + ml + 1


def state_plane(o: pd.DataFrame, p: dict, wait: bool, n_trail: int = 20) -> str:
    """整张图加图下说明。wait：截止日在 ③ / ⑨ 且未确认。"""
    last, d = o.iloc[-1], o.index[-1]
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tl, ml, c = int(last["trend_lvl"]), int(last["temp_lvl"]), int(last["cell"])
    base = cell_no(tl, ml)
    v_t, v_m = float(last["trend"]), float(last["temp"])
    clt, clm = min(max(v_t, -1), 1), min(max(v_m, 0), 1)
    tx = {0: (-1.0, tb[0]), 1: (tb[0], tb[1]), 2: (tb[1], 1.0)}
    mx = {0: (0.0, mb[0]), 1: (mb[0], mb[1]), 2: (mb[1], 1.0)}
    share = o["cell"].value_counts(normalize=True)
    s = [f'<rect class="sp-bg" x="{L}" y="{T}" width="{PW}" height="{PH}"/>',
         f'<g clip-path="url(#sp-clip)" aria-hidden="true">{_paths(o)}<path class="sp-dots" id="sp-dots" d=""/></g>']
    # 换档缓冲带：退出线到进入线之间，进了这一档以后分数落在这里还不会换档
    e_m, e_t = exit_line(p, "temp", ml), exit_line(p, "trend", tl)
    y0, y1 = _y(tx[tl][1]), _y(tx[tl][0])
    x0, x1 = _x(mx[ml][0]), _x(mx[ml][1])
    buf = ""
    if e_m is not None:
        a, b = sorted((_x(e_m), _x(mx[ml][0] if ml == 2 else mx[ml][1])))
        buf += f'<rect class="sp-buf" x="{a:.1f}" y="{y0:.1f}" width="{b - a:.1f}" height="{y1 - y0:.1f}"/>'
        buf += f'<line class="sp-ex" x1="{_x(e_m):.1f}" x2="{_x(e_m):.1f}" y1="{y0:.1f}" y2="{y1:.1f}"/>'
    if e_t is not None:
        a, b = sorted((_y(e_t), _y(tx[tl][0] if tl == 2 else tx[tl][1])))
        buf += f'<rect class="sp-buf" x="{x0:.1f}" y="{a:.1f}" width="{x1 - x0:.1f}" height="{b - a:.1f}"/>'
        buf += f'<line class="sp-ex" x1="{x0:.1f}" x2="{x1:.1f}" y1="{_y(e_t):.1f}" y2="{_y(e_t):.1f}"/>'
    s.append(f'<g aria-hidden="true">{buf}')
    for b in mb:
        s.append(f'<line class="sp-bd" x1="{_x(b):.1f}" x2="{_x(b):.1f}" y1="{T}" y2="{T + PH}"/>')
    for b in tb:
        s.append(f'<line class="sp-bd" x1="{L}" x2="{L + PW}" y1="{_y(b):.1f}" y2="{_y(b):.1f}"/>')
    s.append("</g>")
    px, py = _x(clm), _y(clt)
    ring_box = (px - R - 1, py - R - 1, px + R + 1, py + R + 1)
    g_m, dist_m, ex_m = gap(p, "temp", v_m, ml)
    g_t, dist_t, ex_t = gap(p, "trend", v_t, tl)
    lines = [(min(px, _x(g_m)), py - 1, max(px, _x(g_m)), py + 1), (px - 1, min(py, _y(g_t)), px + 1, max(py, _y(g_t)))]
    busy = [ring_box, *lines]   # 已经占着的地方，尺寸线的数字要绕开
    # 九格：编号、占比；整格是到状态矩阵那一格的链接
    for t_ in (2, 1, 0):
        for m_ in (0, 1, 2):
            k = cell_no(t_, m_)
            cx, cy = _x(mx[m_][0]), _y(tx[t_][1])
            cw, ch = _x(mx[m_][1]) - cx, _y(tx[t_][0]) - cy
            on = " now" if k == c else ""
            # 换档缓冲带伸进隔壁那一格：那一格的编号或占比让开退出线，不和虚线叠在一起
            dy, sx = 18, cx + cw - 7
            if e_t is not None and m_ == ml and t_ == (1 if tl != 1 else -1):
                dy = 18 + (max(0.0, _y(e_t) - cy) if tl == 2 else 0)
            if e_m is not None and t_ == tl and m_ == 1 and ml == 2:
                sx = min(sx, _x(e_m) - 6)
            pc = pct(float(share.get(k, 0)), 0)
            near = cx <= px <= cx + cw and cy - 1 <= py < cy + 34   # 截止日贴着这一格的上边：圆圈和尺寸线都会压到字
            if near or any(_hit(_box(cx + 8, cy + dy, CIRCLED[k - 1]), q) or _hit(_box(sx, cy + dy, pc, "end"), q) for q in (ring_box, lines[0])):
                dy = ch - 8   # 字挪到格子下边
            # 竖的尺寸线从字中间穿过：占比让到线的左边，编号让到线的右边
            if _hit(_box(sx, cy + dy, pc, "end"), lines[1]) and px - 5 - len(pc) * 8 > cx + 26:
                sx = px - 5
            nx = px + 5 if _hit(_box(cx + 8, cy + dy, CIRCLED[k - 1]), lines[1]) else cx + 8
            busy += [_box(nx, cy + dy, CIRCLED[k - 1]), _box(sx, cy + dy, pc, "end")]
            say = f"{CIRCLED[k - 1]} {neutral_name(k)}，历史占比 {pct(float(share.get(k, 0)), 0)}" + ("，截止日所在格" + ("，未确认" if wait else "") if k == c else "")
            s.append(f'<a class="sp-a{on}" href="#grid-c{k}"><title>{E(say)}</title><rect class="sp-c" x="{cx + .5:.1f}" y="{cy + .5:.1f}" width="{cw - 1:.1f}" height="{ch - 1:.1f}"/>'
                     f'<g aria-hidden="true"><text class="sp-no" x="{nx:.1f}" y="{cy + dy:.1f}">{CIRCLED[k - 1]}</text>'
                     f'<text class="sp-sh" x="{sx:.1f}" y="{cy + dy:.1f}" text-anchor="end">{pc}</text></g></a>')
    # 近 20 日轨迹：按天直线相连，不平滑；③ / ⑨ 的经确认日实心、未确认空心，其余格小点
    tr = o.tail(n_trail)
    tv, mv = tr["trend"].astype(float).clip(-1, 1), tr["temp"].astype(float).clip(0, 1)
    pts = [(_x(a), _y(b)) for a, b in zip(mv, tv)]
    s.append('<g class="sp-tr" aria-hidden="true">')
    seg = []
    for i in range(1, len(pts)):   # 越近越深：每一小段自己的透明度
        (a, b), (e, f) = pts[i - 1], pts[i]
        seg.append(f'<path class="sp-ln" style="opacity:{0.25 + 0.6 * i / max(len(pts) - 1, 1):.2f}" d="M{a:.1f} {b:.1f}L{e:.1f} {f:.1f}"/>')
    s += seg
    for i, ((a, b), (_, r)) in enumerate(zip(pts[:-1], tr.iloc[:-1].iterrows())):
        k = int(r["cell"])
        cls, rad = ("sp-dt0", 1.6) if k not in (3, 9) else ("sp-dt1", 2.6) if yes(r["confirmed"]) else ("sp-dt2", 2.6)
        s.append(f'<circle class="{cls}" style="opacity:{0.45 + 0.55 * i / max(len(pts) - 1, 1):.2f}" cx="{a:.1f}" cy="{b:.1f}" r="{rad}"/>')
    s.append("</g>")
    # 尺寸线：从今天的位置量到退出线（中间档量到近的档界）
    s.append('<g aria-hidden="true">' + _dim(px, py, _x(g_m), py, num(dist_m, 3), "temp", busy) + _dim(px, py, px, _y(g_t), num(dist_t, 3), "trend", busy) + "</g>")
    # 截止日：实心墨点；未确认时外圈虚线，经确认时外圈实线
    ring = "sp-rg wait" if wait else "sp-rg"
    s.append(f'<g aria-hidden="true"><circle class="{ring}" cx="{px:.1f}" cy="{py:.1f}" r="{R}"/><circle class="sp-now" cx="{px:.1f}" cy="{py:.1f}" r="5"/>'
             f'<g id="sp-hv" class="sp-hv" visibility="hidden"><path d="M-9 0h18M0 -9v18"/><circle r="5"/></g></g>')
    # 档名与刻度；读数牌占着的刻度不再写
    ax = []
    for k in (2, 1, 0):
        yy = (_y(tx[k][0]) + _y(tx[k][1])) / 2
        if px - R < L - 4 and abs(yy - py) < R + 14:   # 圆圈伸出左边：档名让到圆圈上面或下面
            yy = py + (R + 18) * (1 if yy >= py else -1)
        ax.append(f'<g class="sp-bn{" now" if k == tl else ""}"><text x="{L - 8}" y="{yy + 1:.1f}" text-anchor="end">{TREND_NAME[k]}</text>'
                  f'<use class="tg tc-{k}" href="#i-{ {2: "t-up", 1: "t-flat", 0: "t-down"}[k] }" x="{L - 26:.0f}" y="{yy + 5:.1f}" width="12" height="12"/></g>')
    for k in (0, 1, 2):
        xx = (_x(mx[k][0]) + _x(mx[k][1])) / 2
        if py - R < T - 4 and abs(xx - px) < R + 18:   # 圆圈伸出上边：档名让到圆圈左边或右边
            xx = px + (R + 20) * (1 if xx >= px else -1)
        ax.append(f'<g class="sp-bn{" now" if k == ml else ""}"><text x="{xx:.1f}" y="{T - 8}" text-anchor="middle">{TEMP_NAME[k]}</text></g>')
    for v in (1.0, tb[1], tb[0], -1.0):
        if abs(_y(v) - py) > 17:
            ax.append(f'<text class="sp-ax" x="{L + PW + 7}" y="{min(max(_y(v), T + 5), T + PH - 1) + 4:.1f}">{num(v, 0 if abs(v) == 1 else 2, v > 0)}</text>')
    for v in (0.0, mb[0], mb[1], 1.0):
        if abs(_x(v) - px) > 34:
            anc = "start" if v == 0 else "end" if v == 1 else "middle"
            ax.append(f'<text class="sp-ax" x="{_x(v):.1f}" y="{T + PH + 17}" text-anchor="{anc}">{num(v, 0 if v in (0, 1) else 2)}</text>')
    off = min(max(px + R + 1 - L - PW, 0), 6), max(py + R + 1 - T - PH, 0)   # 圆圈伸出右边、下边：读数牌往外让
    ax.append(_plate(L + PW + 1 + off[0], py, 42, num(v_t, 2, True), "r") + _plate(min(max(px, L + 22), L + PW - 22), T + PH + 1 + off[1], 42, num(v_m, 2), "b"))
    cap = f'x="{L + PW}" text-anchor="end"' if off[1] and px < L + 80 else f'x="{L}"'
    ax.append(f'<text class="sp-cap" x="{W - 2}" y="{T - (8 if py > T + 14 else 14)}" text-anchor="end">趋势分</text><text class="sp-cap" {cap} y="{T + PH + 38}">温度分</text>')
    s.append('<g aria-hidden="true">' + "".join(ax) + "</g>")
    _, full = trail_summary(tr, tv, mv, e_m, ml, base)
    where = f"{'退出线' if ex_m else '档界'} {num(g_m, 2)} 差 {num(dist_m, 3)}，趋势分离{'退出线' if ex_t else '档界'} {num(g_t, 2, g_t > 0)} 差 {num(dist_t, 3)}"
    desc = (f"状态平面：横轴温度分 0 到 1，纵轴趋势分 −1 到 +1。截止日 {d.date()} 温度分 {num(v_m, 2)}、趋势分 {num(v_t, 2, True)}，"
            f"判定在 {CIRCLED[c - 1]} {neutral_name(c)}{'，未确认' if wait else ''}；温度分离{where}。{full}底色分五级，越往里历史上待过的日子越多。")
    svg = (f'<svg class="sp" viewBox="0 0 {W} {H}" role="group" aria-labelledby="ov-plane" aria-describedby="sp-desc" data-l="{L}" data-t="{T}" data-w="{PW}" data-h="{PH}">'
           '<defs><clipPath id="sp-clip"><rect x="' + f'{L}" y="{T}" width="{PW}" height="{PH}"/></clipPath>'
           '<pattern id="sp-hat" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line class="sp-hl" x1="0" x2="0" y1="0" y2="5"/></pattern></defs>'
           + "".join(s) + "</svg>")
    n, nd = len(o), off_cell_days(o, p)
    k_t, k_m = p["trend"]["confirm_days"], p["temperature"]["confirm_days"]
    why = (f"图上的位置按当天分数画，格里的百分比按判定数。判定要越过退出线并连续确认（趋势 {k_t} 天、温度 {k_m} 天）才换档，"
           f"所以 {n} 个交易日里有 {nd} 天（{pct(nd / n, 0)}）分数已经落到别的格、判定还没换。斜纹是换档缓冲带：进了这一档以后，分数落在这里也不换档。"
           f"底色五级深浅从外到里，各圈住最密的 {'、'.join(pct(q, 0) for q in MASS)} 的日子。")
    sw = "".join(f'<i class="sp-k{i}"></i>' for i in range(1, len(MASS) + 1))
    flat = ""
    if _flat(tv, 2.0) and not _flat(mv, 1.0):
        flat = f'<span>近 {len(tr)} 日趋势分都在 {num(float(tv.iloc[-1]), 2, True)}</span>'
    elif _flat(mv, 1.0) and not _flat(tv, 2.0):
        flat = f'<span>近 {len(tr)} 日温度分都在 {num(float(mv.iloc[-1]), 2)}</span>'
    return (f'<figure class="sp-fig">{svg}<figcaption><span class="sp-key">待过的日子 少<span class="sp-ks" aria-hidden="true">{sw}</span>多</span>'
            f'<span class="sp-key"><i class="sp-kl"></i>近 {len(tr)} 个交易日</span>{flat}'
            f'<span class="sp-key">位置 = 当天分数 · 占比 = 按判定，{pct(nd / n, 0)} 的日子两者不同格{tip(E(why), "位置和占比怎么算")}</span></figcaption>'
            f'<p id="sp-desc" class="sr">{E(desc)}</p></figure>')
