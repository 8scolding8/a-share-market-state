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
from .charts import TEMP_NAME, TREND_NAME, exit_line, trail_summary, yes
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
W, H = 440, 470
L, T, PW, PH = 40, 24, 346, 416   # 图面：左边档名、上边档名、右边和下边刻度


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


def _edges(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float, float, float]]:
    """一个框的四条边，各占 3 宽（线粗 1.5，两边各留一点）。"""
    e = 1.5
    return [(x0 - e, y0, x0 + e, y1), (x1 - e, y0, x1 + e, y1), (x0, y0 - e, x1, y0 + e), (x0, y1 - e, x1, y1 + e)]


def _off(b, ln) -> float:
    """字框离一条横线或竖线多远。"""
    return math.hypot(max(ln[0] - b[2], b[0] - ln[2], 0), max(ln[1] - b[3], b[1] - ln[3], 0))


def _dim(x0, y0, x1, y1, txt: str, dim: str, busy: list, frame: list) -> str:
    """尺寸线：两端各一道短横，数字写在线旁边。几个写法里挑不压别的字、不压圆圈、不出图面的第一个；都压就挑压得最少的。
    挑中的那个会被当前格的白框（frame）穿过时，改放离尺寸线最近、什么都不压的地方（用户 2026-12-30）。"""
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
    cost = lambda b, on: sum(_hit(b, o) for o in on) + 20 * inside(b)  # noqa: E731
    x, y, a = min(alt, key=lambda q: cost(_box(q[0], q[1], txt, q[2]), busy))
    if any(_hit(_box(x, y, txt, a), f) for f in frame):
        lo, hi, up, dn = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        if horiz:   # 圆圈的正下方、正上方
            alt += [(u, my + dy, v) for dy in (R + 14, -R - 4) for u, v in ((lo, "start"), (hi, "end"), (mx, "middle"))]
        else:       # 沿着竖线上下挪
            alt += [(mx + sx * 6, my + dy, "start" if sx > 0 else "end") for sx in (1, -1) for dy in (-12, 20, -28, 36)]
        x, y, a = min(alt, key=lambda q: (cost(_box(q[0], q[1], txt, q[2]), busy + frame), _off(_box(q[0], q[1], txt, q[2]), (lo, up, hi, dn))))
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


def off_cell_days(o: pd.DataFrame, p: dict) -> int:
    """当天分数直接落在的格，与判定的格不同的天数（换档要越过退出线并连续确认，所以会不同）。"""
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    return int((raw_cells(o, tb, mb) != o["cell"].astype(int).to_numpy()).sum())


def raw_cells(o: pd.DataFrame, tb, mb) -> np.ndarray:
    t, m = o["trend"].to_numpy(float), o["temp"].to_numpy(float)
    tl = np.where(t > tb[1], 2, np.where(t < tb[0], 0, 1))
    ml = np.where(m > mb[1], 2, np.where(m < mb[0], 0, 1))
    return (2 - tl) * 3 + ml + 1


def plane_day(o: pd.DataFrame, p: dict, wait: bool, share=None) -> dict:
    """截止到 o 最后一天，图上跟着日子变的部分：点的位置、换档缓冲带、九格的字和刻度（要让开圆圈）、到退出线的尺寸线、读屏的一段话。
    首页日带每一天各取一份（home.day_models）。wait：那天在 ③ / ⑨ 且未确认；share：格里写的占比，不给就按 o 算（看旧日子时仍写到截止日的占比）。"""
    last, d = o.iloc[-1], o.index[-1]
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tl, ml, c = int(last["trend_lvl"]), int(last["temp_lvl"]), int(last["cell"])
    base = cell_no(tl, ml)
    v_t, v_m = float(last["trend"]), float(last["temp"])
    tx = {0: (-1.0, tb[0]), 1: (tb[0], tb[1]), 2: (tb[1], 1.0)}
    mx = {0: (0.0, mb[0]), 1: (mb[0], mb[1]), 2: (mb[1], 1.0)}
    share = o["cell"].value_counts(normalize=True) if share is None else share
    # 换档缓冲带：退出线到进入线之间，进了这一档以后分数落在这里还不会换档
    e_m, e_t = exit_line(p, "temp", ml), exit_line(p, "trend", tl)
    y0, y1 = _y(tx[tl][1]), _y(tx[tl][0])
    x0, x1 = _x(mx[ml][0]), _x(mx[ml][1])
    buf = ""
    if e_m is not None:
        a, b = sorted((_x(e_m), _x(mx[ml][0] if ml == 2 else mx[ml][1])))
        buf += f'<rect class="sp-buf" x="{a:.1f}" y="{y0:.1f}" width="{b - a:.1f}" height="{y1 - y0:.1f}"/><path class="sp-ex" d="M{_x(e_m):.1f} {y0:.1f}V{y1:.1f}"/>'
    if e_t is not None:
        a, b = sorted((_y(e_t), _y(tx[tl][0] if tl == 2 else tx[tl][1])))
        buf += f'<rect class="sp-buf" x="{x0:.1f}" y="{a:.1f}" width="{x1 - x0:.1f}" height="{b - a:.1f}"/><path class="sp-ex" d="M{x0:.1f} {_y(e_t):.1f}H{x1:.1f}"/>'
    px, py = _x(min(max(v_m, 0), 1)), _y(min(max(v_t, -1), 1))
    ring_box = (px - R - 1, py - R - 1, px + R + 1, py + R + 1)
    g_m, dist_m, ex_m = gap(p, "temp", v_m, ml)
    g_t, dist_t, ex_t = gap(p, "trend", v_t, tl)
    lines = [(min(px, _x(g_m)), py - 1, max(px, _x(g_m)), py + 1), (px - 1, min(py, _y(g_t)), px + 1, max(py, _y(g_t)))]
    busy = [ring_box, *lines]   # 已经占着的地方，尺寸线的数字要绕开
    s = []
    for t_ in (2, 1, 0):
        for m_ in (0, 1, 2):
            k = cell_no(t_, m_)
            cx, cy = _x(mx[m_][0]), _y(tx[t_][1])
            cw, ch = _x(mx[m_][1]) - cx, _y(tx[t_][0]) - cy
            # 换档缓冲带伸进隔壁那一格：那一格的编号或占比让开退出线，不和虚线叠在一起
            dy, sx = 18, cx + cw - 7
            if e_t is not None and m_ == ml and t_ == (1 if tl != 1 else -1):
                dy = 18 + (max(0.0, _y(e_t) - cy) if tl == 2 else 0)
            if e_m is not None and t_ == tl and m_ == 1 and ml == 2:
                sx = min(sx, _x(e_m) - 6)
            pc = pct(float(share.get(k, 0)), 0)
            near = cx <= px <= cx + cw and cy - 1 <= py < cy + 34   # 那天贴着这一格的上边：圆圈和尺寸线都会压到字
            if near or any(_hit(_box(cx + 8, cy + dy, CIRCLED[k - 1]), q) or _hit(_box(sx, cy + dy, pc, "end"), q) for q in (ring_box, lines[0])):
                dy = ch - 8   # 字挪到格子下边
            # 竖的尺寸线从字中间穿过：占比让到线的左边，编号让到线的右边
            if _hit(_box(sx, cy + dy, pc, "end"), lines[1]) and px - 5 - len(pc) * 8 > cx + 26:
                sx = px - 5
            nx = px + 5 if _hit(_box(cx + 8, cy + dy, CIRCLED[k - 1]), lines[1]) else cx + 8
            busy += [_box(nx, cy + dy, CIRCLED[k - 1]), _box(sx, cy + dy, pc, "end")]
            on = " on" if k == c else ""
            s.append(f'<text class="sp-no{on}" x="{nx:.1f}" y="{cy + dy:.1f}">{CIRCLED[k - 1]}</text><text class="sp-sh{on}" x="{sx:.1f}" y="{cy + dy:.1f}" text-anchor="end">{pc}</text>')
    # 尺寸线：从那天的位置量到退出线（中间档量到近的档界）
    r, q = divmod(c - 1, 3)   # 当前格的白框按判定画，不一定是分数落在的那一格
    now = _edges(_x(mx[q][0]), _y(tx[2 - r][1]), _x(mx[q][1]), _y(tx[2 - r][0]))
    dims = _dim(px, py, _x(g_m), py, num(dist_m, 3), "temp", busy, now) + _dim(px, py, px, _y(g_t), num(dist_t, 3), "trend", busy, now)
    for k in (2, 1, 0):
        yy = (_y(tx[k][0]) + _y(tx[k][1])) / 2
        if px - R < L - 4 and abs(yy - py) < R + 14:   # 圆圈伸出左边：档名让到圆圈上面或下面
            yy = py + (R + 18) * (1 if yy >= py else -1)
        s.append(f'<g class="sp-bn{" now" if k == tl else ""}"><text x="{L - 8}" y="{yy + 1:.1f}" text-anchor="end">{TREND_NAME[k]}</text>'
                 f'<use class="tg tc-{k}" href="#i-{ {2: "t-up", 1: "t-flat", 0: "t-down"}[k] }" x="{L - 26:.0f}" y="{yy + 5:.1f}" width="12" height="12"/></g>')
    for k in (0, 1, 2):
        xx = (_x(mx[k][0]) + _x(mx[k][1])) / 2
        if py - R < T - 4 and abs(xx - px) < R + 18:   # 圆圈伸出上边：档名让到圆圈左边或右边
            xx = px + (R + 20) * (1 if xx >= px else -1)
        s.append(f'<g class="sp-bn{" now" if k == ml else ""}"><text x="{xx:.1f}" y="{T - 8}" text-anchor="middle">{TEMP_NAME[k]}</text></g>')
    def tick(x, y, txt, anc):   # 刻度：圆圈伸出图边压到它时不写
        if not _hit(_box(x, y, txt, anc), ring_box):
            s.append(f'<text class="sp-ax" x="{x:.1f}" y="{y:.1f}"{"" if anc == "start" else f" text-anchor={chr(34)}{anc}{chr(34)}"}>{txt}</text>')
    for v in (1.0, tb[1], tb[0], -1.0):
        tick(L + PW + 7, min(max(_y(v), T + 5), T + PH - 1) + 4, num(v, 0 if abs(v) == 1 else 2, v > 0), "start")
    for v in (0.0, mb[0], mb[1], 1.0):
        tick(_x(v), T + PH + 17, num(v, 0 if v in (0, 1) else 2), "start" if v == 0 else "end" if v == 1 else "middle")
    # 轴名：圆圈伸出右上角、右下角时往外让一行
    s.append(f'<text class="sp-cap" x="{W - 2}" y="{T - (8 if py > T + 14 or px < L + PW - 40 else 15)}" text-anchor="end">趋势分</text>'
             f'<text class="sp-cap" x="{W - 2}" y="{T + PH + 17}" text-anchor="end">温度分</text>')
    tr = o.tail(20)
    _, full = trail_summary(tr, tr["trend"].astype(float).clip(-1, 1), tr["temp"].astype(float).clip(0, 1), e_m, ml, base)
    where = f"{'退出线' if ex_m else '档界'} {num(g_m, 2)} 差 {num(dist_m, 3)}，趋势分离{'退出线' if ex_t else '档界'} {num(g_t, 2, g_t > 0)} 差 {num(dist_t, 3)}"
    desc = (f"状态平面：横轴温度分 0 到 1，纵轴趋势分 −1 到 +1。{d.date()} 温度分 {num(v_m, 2)}、趋势分 {num(v_t, 2, True)}，"
            f"判定在 {CIRCLED[c - 1]} {neutral_name(c)}{'，未确认' if wait else ''}；温度分离{where}。{full}底色越亮，历史上待过的日子越多。")
    return {"x": round(px, 1), "y": round(py, 1), "wait": wait, "buf": buf, "lab": "".join(s), "dims": dims, "desc": desc}


def plane_base(o: pd.DataFrame, p: dict, n_trail: int, day: dict, wait: bool) -> str:
    """整张图加图下说明。底图、九格链接、轨迹是固定的；day（plane_day 的结果）是一开始显示的那一天。
    轨迹画满 n_trail 天，每一小段写着自己是第几天（--j），选到第几天（--i）就只露出那天以前的，由样式表算。"""
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    c = int(o["cell"].iloc[-1])
    share = o["cell"].value_counts(normalize=True)
    ys, xs = (1.0, tb[1], tb[0], -1.0), (0.0, mb[0], mb[1], 1.0)
    cells = ""
    for k in range(1, 10):   # 整格是到状态矩阵那一格的链接
        r, q = divmod(k - 1, 3)
        cx, cy = _x(xs[q]), _y(ys[r])
        cells += (f'<a class="sp-a{" now" if k == c else ""}" data-c="{k}" href="#grid-c{k}"><title>{CIRCLED[k - 1]} {neutral_name(k)}，历史占比 {pct(float(share.get(k, 0)), 0)}</title>'
                  f'<rect class="sp-c" x="{cx + .5:.1f}" y="{cy + .5:.1f}" width="{_x(xs[q + 1]) - cx - 1:.1f}" height="{_y(ys[r + 1]) - cy - 1:.1f}"/></a>')
    bd = "".join(f'<path class="sp-bd" d="M{_x(b):.1f} {T}v{PH}"/>' for b in mb) + "".join(f'<path class="sp-bd" d="M{L} {_y(b):.1f}h{PW}"/>' for b in tb)
    # 近 n 日轨迹：按天直线相连，不平滑；③ / ⑨ 的经确认日实心、未确认空心，其余格小点
    tr = o.tail(n_trail)
    pts = [(_x(a), _y(b)) for a, b in zip(tr["temp"].astype(float).clip(0, 1), tr["trend"].astype(float).clip(-1, 1))]
    trail = "".join(f'<path class="sp-ln" style="--j:{i}" d="M{a:.1f} {b:.1f}L{e:.1f} {f:.1f}"/>' for i, ((a, b), (e, f)) in enumerate(zip(pts, pts[1:]), 1))
    for i, ((a, b), (_, r)) in enumerate(zip(pts[:-1], tr.iloc[:-1].iterrows())):
        k = int(r["cell"])
        cls, rad = ("sp-dt0", 1.6) if k not in (3, 9) else ("sp-dt1", 2.6) if yes(r["confirmed"]) else ("sp-dt2", 2.6)
        trail += f'<circle class="{cls}" style="--j:{i + 1}" cx="{a:.1f}" cy="{b:.1f}" r="{rad}"/>'
    at = f"translate({day['x']}px,{day['y']}px)"
    svg = (f'<svg class="sp hx-plane" viewBox="0 0 {W} {H}" role="group" aria-label="状态平面" aria-describedby="hx-pd" data-l="{L}" data-t="{T}" data-w="{PW}" data-h="{PH}">'
           f'<defs><clipPath id="sp-clip"><rect x="{L}" y="{T}" width="{PW}" height="{PH}" rx="3"/></clipPath>'
           '<pattern id="sp-hat" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line class="sp-hl" x1="0" x2="0" y1="0" y2="5"/></pattern></defs>'
           f'<rect class="sp-bg" x="{L}" y="{T}" width="{PW}" height="{PH}" rx="3"/><g clip-path="url(#sp-clip)" aria-hidden="true">{_paths(o)}<path class="sp-dots" id="sp-dots" d=""/><g id="hx-buf">{day["buf"]}</g></g>'
           f'<g aria-hidden="true">{bd}</g>{cells}<g class="hx-lab" id="hx-lab" aria-hidden="true">{day["lab"]}</g>'
           f'<g class="hx-trail" id="hx-trail" aria-hidden="true" style="--i:{len(pts) - 1}">{trail}</g><g class="hx-lab" id="hx-dims" aria-hidden="true">{day["dims"]}</g>'
           f'<g id="hx-dot" class="hx-ptg" aria-hidden="true" style="transform:{at}"><circle class="sp-rg{" wait" if wait else ""}" r="{R}"/><circle class="sp-now" r="5"/></g>'
           '<g id="sp-hv" class="sp-hv" visibility="hidden" aria-hidden="true"><path d="M-9 0h18M0 -9v18"/><circle r="5"/></g></svg>')
    n, nd = len(o), off_cell_days(o, p)
    k_t, k_m = p["trend"]["confirm_days"], p["temperature"]["confirm_days"]
    why = (f"图上的位置按当天分数画，格里的百分比按判定数。判定要越过退出线并连续确认（趋势 {k_t} 天、温度 {k_m} 天）才换档，"
           f"所以 {n} 个交易日里有 {nd} 天（{pct(nd / n, 0)}）分数已经落到别的格、判定还没换。斜纹是换档缓冲带：进了这一档以后，分数落在这里也不换档。"
           f"底色五级深浅从外到里，各圈住最密的 {'、'.join(pct(q, 0) for q in MASS)} 的日子。")
    sw = "".join(f'<i class="sp-k{i}"></i>' for i in range(1, len(MASS) + 1))
    return (svg + f'<p class="hx-key"><span>待过的日子 少<span class="sp-ks" aria-hidden="true">{sw}</span>多</span><span>位置 = 当天分数</span>'
            f'<span>占比 = 按判定{tip(E(why), "位置和占比怎么算")}</span></p>')


def state_plane(o: pd.DataFrame, p: dict, wait: bool, n_trail: int = 20) -> str:
    """整张图，显示 o 的最后一天。wait：那天在 ③ / ⑨ 且未确认。"""
    return plane_base(o, p, n_trail, plane_day(o, p, wait), wait)
