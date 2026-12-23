"""03 · 模型验证、03 · 方法与数据、「怎么看」导览（第三版，2026-12-23）。

模型验证：最上面一排是答案（每个大数字旁边写它的对照），下面每个检验一块，图画在表里：
一行一个名字，横轴写在表头，圈 = 前段、点 = 后段、中间连线，数字紧挨着图。前段 / 后段的记号同时写在列头上，就是图例。
图由生成器画成网页元素，不靠脚本；关掉脚本、放大字、强制颜色都在。
方法与数据：左边吸顶目录，右边正文；趋势分、温度分、状态切换、置信度旁边放一把尺：档界、退出线和截止日读数。

所有数字取自评估结果（ev）、模型输出、参数和数据说明，不写死；没有值写「—」，图上不画点。
只摆对照，不下「好 / 不好」的判断。
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

from ..inputs import PCT_WINDOWS
from ..model import CIRCLED, IV_CODES, ORIGINAL_TREND, TEMP_ITEMS, label, trend_spec, trend_sub_names
from ..pct import min_valid
from .charts import TEMP_NAME, TREND_NAME
from .fmt import E, isnan, num, p_value, pct, ret_cls, table, tip
from .icons import icon, trend_mark
from .payload import override_transitions
from .views import (BASIS, GOAL, MA_WHY, REPO_URL, REV_EPS, SMALL_TAG, STATE, VIEW_Q, Ctx, _src_panel, _src_wa, conf_note, reversed_sign, sections,
                    small_groups, today_group_prefix, today_status, trend_rule, uses_iv, view_header, wa_start, years)

SEGS = ("前段", "后段")
KA, KB = '<i class="vx-k a"></i>前段', '<i class="vx-k b"></i>后段'   # 列头兼图例：空心 = 前段，实心 = 后段


# ---------------------------------------------------------------------- 横轴与点
@dataclass(frozen=True)
class Axis:
    lo: float
    hi: float
    ticks: tuple

    def x(self, v: float) -> float:
        """值在横轴上的位置（0–100）。"""
        return (min(max(float(v), self.lo), self.hi) - self.lo) / (self.hi - self.lo) * 100


def axis(vals, n: int = 5, zero: bool = True) -> Axis:
    """按数据定横轴：刻度取 1 / 2 / 2.5 / 5 的整倍数，两端落在刻度上；zero：一定带上 0。没有值时给 0–1。"""
    vs = [float(v) for v in vals if not isnan(v)]
    if zero:
        vs.append(0.0)
    if not vs or max(vs) - min(vs) < 1e-12:
        a = vs[0] if vs else 0.0
        return Axis(a, a + 1.0, (a, a + 1.0))
    a, b = min(vs), max(vs)
    raw = (b - a) / n
    k = 10.0 ** math.floor(math.log10(raw))
    step = next(m * k for m in (1, 2, 2.5, 5, 10) if m * k >= raw * (1 - 1e-9))
    i, j = math.floor(a / step + 1e-9), math.ceil(b / step - 1e-9)
    return Axis(round(i * step, 10), round(j * step, 10), tuple(round(t * step, 10) for t in range(i, j + 1)))


def _dec(ax: Axis, scale: float = 1) -> int:
    """刻度要写几位小数（最多 4 位）。"""
    return next((d for d in range(4) if all(abs(round(t * scale, d) - t * scale) < 1e-6 for t in ax.ticks)), 4)


def f_pct(ax: Axis):
    d = _dec(ax, 100)
    return lambda v: "0" if abs(v) < 1e-12 else pct(v, d, True)


def f_num(ax: Axis, sign: bool = False):
    d = _dec(ax)
    return lambda v: "0" if abs(v) < 1e-12 else num(v, d, sign)


def _dot(ax: Axis, v, cls: str) -> str:
    return "" if isnan(v) else f'<b class="vx-d {cls}" style="left:{ax.x(v):.2f}%"></b>'


def _line(ax: Axis, a, b, cls: str = "") -> str:
    if isnan(a) or isnan(b):
        return ""
    x, y = sorted((ax.x(a), ax.x(b)))
    return f'<i class="vx-ln{" " + cls if cls else ""}" style="left:{x:.2f}%;width:{y - x:.2f}%"></i>'


def pair(ax: Axis, a, b, cls: str = "") -> str:
    """前段（空心）→ 后段（实心）。没有值的那一端不画点，也不连线。"""
    return _line(ax, a, b, cls) + _dot(ax, a, "a") + _dot(ax, b, "b")


def stick(ax: Axis, v, cls: str = "b") -> str:
    """从零线拉到一个点。"""
    return _line(ax, 0.0, v, "few" if "few" in cls else "") + _dot(ax, v, cls)


def _odd(ax: Axis) -> set:
    """横轴窄的时候不写的刻度：离零线（没有零线时离左端）奇数格的那些。刻度不多时都写。"""
    if len(ax.ticks) < 6:
        return set()
    z = next((i for i, t in enumerate(ax.ticks) if abs(t) < 1e-12), 0)
    return {t for i, t in enumerate(ax.ticks) if (i - z) % 2}


def _grid(ax: Axis) -> str:
    """竖格线写成背景：零线亮一点。"""
    return ",".join(f"linear-gradient(var({'--guide-2' if abs(t) < 1e-12 else '--guide'}) 0 0) {ax.x(t):.2f}% 0/1px 100% no-repeat" for t in ax.ticks)


def xtable(first: str, groups, rows, name: str, cls: str = "", minw: int = 0) -> str:
    """带图的表。groups：[(组名, [列, …])]，列是列头文字，或 (Axis, 刻度写法)——图画在这一列里，表头写刻度。
    rows：[(行名, [格, …], 行的类)]，格是文字、(文字, 类)、(文字, 类, 跨几列)，画图列是点和线的标记；格写 None 的是分组行。"""
    axes, g1, g2, n = [], [], [], 1
    for title, cols in groups:
        g1.append(f'<th scope="colgroup" colspan="{len(cols)}">{title}</th>' if len(cols) > 1 else f'<th scope="col" rowspan="2" class="num">{title}</th>')
        for c in cols:
            n += 1
            if isinstance(c, tuple):
                (ax, f), odd = c, _odd(c[0])
                g2.append(f'<td class="vx-ax" aria-hidden="true"><span>{"".join(f"<i{' class=o' if t in odd else ''} style=left:{ax.x(t):.2f}%>{f(t)}</i>" for t in ax.ticks)}</span></td>')
                axes.append(ax)
            elif len(cols) > 1:
                g2.append(f'<th scope="col" class="num">{c}</th>')
    kinds = [isinstance(c, tuple) for _, cols in groups for c in cols]
    body = []
    for nm, cells, rc in rows:
        if cells is None:
            body.append(f'<tr class="vx-gr"><th scope="rowgroup" colspan="{n}">{nm}</th></tr>')
            continue
        k, tds = 0, []
        for is_ax, c in zip(kinds, cells):
            if is_ax:
                tds.append(f'<td class="vx-x x{k}" aria-hidden="true"><span class="vx-t">{c}</span></td>')
                k += 1
            else:
                t, e, span = (*c, "", 0)[:3] if isinstance(c, tuple) else (c, "", 0)
                tds.append(f'<td class="num{" " + e if e else ""}{" nil" if t == "—" else ""}"{f" colspan={chr(34)}{span}{chr(34)}" if span else ""}>{t}</td>')
        body.append(f'<tr{f" class={chr(34)}{rc}{chr(34)}" if rc else ""}><th scope="row">{nm}</th>{"".join(tds)}</tr>')
    st = ";".join(f"--g{i}:{_grid(ax)}" for i, ax in enumerate(axes)) + (f";--mw:{minw}px" if minw else "")
    return (f'<div class="vx-w" tabindex="0" role="region" aria-label="{E(name)}"><table class="vx-tb{" " + cls if cls else ""}" style="{st}">'
            f'<thead><tr><th scope="col" rowspan="2">{first}</th>{"".join(g1)}</tr><tr>{"".join(g2)}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def _ret(v, d: int = 2, extra: str = ""):
    return (pct(v, d, True), (ret_cls(v) + extra).strip())


def _by(rows, key):
    return {r[key]: r for r in rows}


def _sec(sid: str, title: str, body: str, sub: str = "", cls: str = "") -> str:
    return (f'<section class="vx-s{" " + cls if cls else ""}" aria-labelledby="{sid}"><header class="hd"><h3 id="{sid}" class="st">{title}</h3>{sub}</header>{body}</section>')


# ---------------------------------------------------------------------- 1. 答案：四个数字和各自的对照
def answers(ctx: Ctx) -> str:
    """③ 或 ⑨ 之后 20 日收益（确认与否两组并列）、样本外秩相关对基准、每年切换次数、过渡态占比。
    大的是要看的数，旁边小一号的是它的对照；样本少的靠标签和虚线圈说明。截止日不在 ③ ⑨ 时第一项看 ⑨。"""
    ev, p = ctx.ev, ctx.p
    small, tg = small_groups(ev["semantic"]), today_group_prefix(ctx)
    out = []

    def one(v, d, name, note="", cls="", tags=""):
        return (f'<div class="vx-n{" " + cls if cls else ""}"><dt>{name}{tags}</dt><dd class="vx-v {d}">{v}</dd>'
                + (f'<dd class="vx-c">{note}</dd>' if note else "") + "</div>")

    def ruler(ax, marks, f):
        ends = "".join(f'<i style="left:{ax.x(t):.2f}%">{f(t)}</i>' for t in dict.fromkeys((ax.lo, 0.0, ax.hi)) if ax.lo <= t <= ax.hi)
        return f'<div class="vx-r" aria-hidden="true"><span class="vx-t" style="background:{_grid(ax)}">{marks}</span><span class="vx-rx">{ends}</span></div>'

    def cell(title, body, rul, why=""):
        out.append(f'<section class="vx-a"><h3 class="vx-l">{title}{why}</h3><dl class="vx-p">{body}</dl>{rul}</section>')

    gc = ctx.c if ctx.c in (3, 9) else 9
    ch = CIRCLED[gc - 1]
    grp = sorted((g for g in ev["semantic"] if g["group"].startswith(ch)), key=lambda g: not (bool(tg) and g["group"].startswith(tg)))   # 截止日所属组在前
    if grp:
        body = ""
        for g in grp:
            mine, few = bool(tg) and g["group"].startswith(tg), g["group"] in small
            body += one(pct(g["mean20"], 1, True), ret_cls(g["mean20"], REV_EPS), E(g["group"].replace(ch + " ", "")),
                        f'{g.get("episodes", "—")} 段 · {g["days"]} 天 · 胜率 {pct(g["win20"], 0)}', "few" if few else "",
                        ('<span class="tag-today">截止日属此组</span>' if mine else "") + (SMALL_TAG if few else ""))
        ax = axis([g["mean20"] for g in grp], 3)
        nf = [g["group"].replace(ch + " ", "").split("（")[0] for g in grp if g["group"] in small]
        why = "按方案 3.3 确认与否分两组，全样本。日度重叠计算，" + (f"{'、'.join(nf)}一组样本少，" if nf else "") + "只作参考。"
        cell(f"{ch} 之后 20 日的等权全A 平均收益", body, ruler(ax, _line(ax, grp[0]["mean20"], grp[-1]["mean20"]) + "".join(_dot(ax, g["mean20"], "b few" if g["group"] in small else "b") for g in grp), f_pct(ax)),
             tip(E(why), "这两个数怎么算"))
    ic = ev["oos_ic"]["20"]
    a, b = ic["ic_model"], ic["ic_base"]
    gap = "" if isnan(a) or isnan(b) else f"九格{'高于' if a > b else '低于'}基准 {num(abs(a - b), 3)}" if abs(a - b) >= 5e-4 else "九格与基准持平"
    ax = axis([a, b], 3)
    cell("样本外 20 日秩相关",
         one(num(a, 3, True), "", "九格", f"后段 {ic['n']} 天") + one(num(b, 3, True), "", "基准：单用 60 日线", gap, "ref"),
         ruler(ax, _line(ax, a, b) + _dot(ax, b, "b base") + _dot(ax, a, "b"), f_num(ax, True)))
    stab = list(ev["stability"].values())
    if stab:
        a, b = stab[0]["全段"]["per_year"], stab[-1]["全段"]["per_year"]
        ax = axis([a, b], 3)
        cell("每年切换次数", one(num(a, 1), "", "原方案", "全段") + one(num(b, 1), "", "不用阈值带和连续确认", "", "ref"),
             ruler(ax, _line(ax, a, b) + _dot(ax, b, "b base") + _dot(ax, a, "b"), f_num(ax)))
    ts = ev["coverage"]["transition_share"]
    ax = Axis(0.0, 1.0, (0.0, 0.5, 1.0))
    cell("过渡态占比", one(pct(ts, 0), "", "全部交易日里", f"任一维距档界 ≤ {num(p['confidence']['transition_band'], 2)}"),
         ruler(ax, stick(ax, ts), lambda v: pct(v, 0)))
    return f'<div class="vx-as">{"".join(out)}</div>'


# ---------------------------------------------------------------------- 2. 各格之后的收益：前段 vs 后段
def cells_block(ctx: Ctx) -> str:
    ev = ctx.ev
    a, b = _by(ev["cells"]["前段"], "cell"), _by(ev["cells"]["后段"], "cell")
    ba, bb = _by(ev["base"]["前段"], "state"), _by(ev["base"]["后段"], "state")
    data = [(c, a[c], b[c]) for c in range(1, 10)] + [(k, ba[k], bb[k]) for k in ("60日线上", "60日线下")]
    ax = [axis([v for _, x, y in data for v in (x[m], y[m])], 7 if m == "mean20" else 4) for m in ("mean20", "mean5")]
    st = today_status(ctx)
    rows, flip = [], []
    for c, x, y in data:
        base = isinstance(c, str)
        rv = not base and reversed_sign(x["mean20"], y["mean20"])
        if rv:
            flip.append(CIRCLED[c - 1])
        # ③ ⑨ 两行的数含经 3.3 确认的日子：行名旁写明，免得把它读成「未确认日的表现」。截止日标记带上它自己的确认状态
        nm = f"基准：等权全A {c}" if base else (E(label(c)) + (f'<span class="tag-today{" is-wait" if st == "未确认" else ""}">截止日{" · " + E(st) if st else ""}</span>' if c == ctx.c else "")
                                              + ('<span class="vx-i">样本含经确认日</span>' if c in (3, 9) else ""))
        v = lambda m: "base" if base else ret_cls(m)  # noqa: E731
        rows.append((nm, [pair(ax[0], x["mean20"], y["mean20"], "rv" if rv else ""), (pct(x["mean20"], 2, True), v(x["mean20"])), (pct(y["mean20"], 2, True), v(y["mean20"])),
                          pct(x["win20"], 0), pct(y["win20"], 0),
                          pair(ax[1], x["mean5"], y["mean5"]), (pct(x["mean5"], 2, True), v(x["mean5"])), (pct(y["mean5"], 2, True), v(y["mean5"])),
                          str(x["days"]), str(y["days"])], "base sep" if c == "60日线上" else "base" if base else "now" if c == ctx.c else ""))
    ok = [(c, y["mean20"]) for c, x, y in data if not isinstance(c, str) and not isnan(y["mean20"])]
    s = f'<b>{len(flip)}</b> 格前段与后段方向相反' + (f"（{'、'.join(flip)}）" if flip else "")
    if ok:
        hi, lo = max(ok, key=lambda r: r[1]), min(ok, key=lambda r: r[1])
        s += f" · 后段最高 {CIRCLED[hi[0] - 1]} {pct(hi[1], 2, True)}，最低 {CIRCLED[lo[0] - 1]} {pct(lo[1], 2, True)}"
    tr, te = ev["train"], ev["test"]
    lg = (f'<p class="vx-lg"><span>{KA} {tr[0][:7]} ~ {tr[1][:7]}</span><span>{KB} {te[0][:7]} ~ {te[1][:7]}</span><span><i class="vx-kl"></i>加重的线 = 20 日方向相反</span>'
          f'<span><span class="tag-q">③ ⑨ 含经确认日</span>{tip(E("③ ⑨ 两行的样本里含经确认的日子；确认与否分开看，见下方「③ ⑨ 确认与否」。"), "③ ⑨ 两行的口径")}</span></p>')
    t = xtable("网格", [("20 日后平均收益", [(ax[0], f_pct(ax[0])), KA, KB]), ("20 日胜率", [KA, KB]), ("5 日后平均收益", [(ax[1], f_pct(ax[1])), KA, KB]), ("天数", [KA, KB])],
               rows, "各格之后 20 日和 5 日的等权全A 平均收益", "vx-cells", 860)
    return _sec("db-t", "前段 vs 后段：各格之后的收益", f'{lg}<div id="ev-cells">{t}</div>', f'<span class="hd-s" id="db-s">等权全A · {s}</span>')


# ---------------------------------------------------------------------- 3. 增量信息、样本外、确认与否、切换稳定性
def info_block(ctx: Ctx) -> str:
    inf = ctx.ev["info"]
    pick = {"九格": lambda d: (d["eta2_model"], d["p_model"]), "基准：单用 60 日线": lambda d: (d["eta2_base"], d["p_base"]),
            "九格｜60日线上": lambda d: (d["within_base"]["60日线上"]["eta2"], None), "九格｜60日线下": lambda d: (d["within_base"]["60日线下"]["eta2"], None)}
    ax = axis([f(inf[s][h])[0] for f in pick.values() for s in SEGS for h in ("20", "5")], 4)
    rows = []
    for h in ("20", "5"):
        rows.append((f"{h} 日后收益", None, "gr"))
        for nm, f in pick.items():
            (x, px), (y, py) = f(inf["前段"][h]), f(inf["后段"][h])
            q = lambda v: "" if v is None else p_value(v)  # noqa: E731  60 日线同一侧内部的两行评估报告不列 p
            rows.append((nm, [pair(ax, x, y), num(x, 3), num(y, 3), q(px), q(py)], "base" if nm.startswith("基准") else ""))
    why = "η² = 组间平方和 ÷ 总平方和，表示分组能解释多少未来收益差异；组越多 η² 天然越大，所以另看“60 日线同一侧内部”九格还能解释多少（「九格｜60日线上」「九格｜60日线下」两行）。p 为 Kruskal–Wallis 检验。"
    t = xtable("分组", [("η²", [(ax, f_num(ax)), KA, KB]), ("p 值", [KA, KB])], rows, "η² 与 p 值：九格和单用 60 日线", "vx-half")
    return _sec("ev-info", "增量信息：九格 vs 单用 60 日线", t, f'<span class="hd-s">分组能解释多少收益差异{tip(E(why), "η² 与 p 的含义")}</span>')


def oos_block(ctx: Ctx) -> str:
    ic = ctx.ev["oos_ic"]
    hs = sorted(ic, key=int, reverse=True)
    ax = axis([ic[h][k] for h in hs for k in ("ic_model", "ic_base")], 4)
    rows = []
    for h in hs:
        rows.append((f"{h} 日后收益", None, "gr"))
        rows += [(nm, [stick(ax, ic[h][k]), num(ic[h][k], 3, True), str(ic[h]["n"])], "base" if k == "ic_base" else "")
                 for nm, k in (("九格", "ic_model"), ("基准：单用 60 日线", "ic_base"))]
    t = xtable("分组", [("秩相关", [(ax, f_num(ax, True)), KB]), ("后段天数", [""])], rows, "样本外秩相关：九格和单用 60 日线", "vx-half")
    why = "把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。"
    return _sec("ev-ic", "样本外：九格 vs 单用 60 日线", t, f'<span class="hd-s">前段均值作预测{tip(E(why), "样本外怎么检验")}</span>')


def sem_block(ctx: Ctx) -> str:
    ev, cov = ctx.ev, ctx.ev["coverage"]
    sem, small, tg = ev["semantic"], small_groups(ev["semantic"]), today_group_prefix(ctx)
    ba, bb = _by(ev["base"]["前段"], "state"), _by(ev["base"]["后段"], "state")
    ax = axis([g["mean20"] for g in sem] + [r["mean20"] for d in (ba, bb) for r in d.values()], 5)
    rows = []
    for g in sem:
        few = g["group"] in small
        f = " few" if few else ""
        a, _, b = g["group"].partition("（")
        mine = bool(tg) and g["group"].startswith(tg)
        nm = (E(a) + (f'<span class="vx-i">{E(b.rstrip("）"))}</span>' if b else "") + ('<span class="tag-today">截止日属此组</span>' if mine else "") + (SMALL_TAG if few else ""))
        rows.append((nm, [stick(ax, g["mean20"], "b few" if few else "b"), _ret(g["mean20"], 2, f), (pct(g["win20"], 0), f.strip()), _ret(g["mean5"], 2, f),
                          (str(g["days"]), f.strip()), (str(g.get("episodes", "—")), f.strip())], "now" if mine else ""))
    # 基准分前段、后段，没有「全样本」一列：两个数并排写，占满右边几格
    for i, k in enumerate(("60日线上", "60日线下")):
        x, y = ba[k]["mean20"], bb[k]["mean20"]
        rows.append((f"基准：{k}", [pair(ax, x, y), (f"<span>{KA} {pct(x, 2, True)}</span><span>{KB} {pct(y, 2, True)}</span>", "vx-two", 5)], "base" if i else "base sep"))
    t = xtable("分组", [("20 日后平均收益", [(ax, f_pct(ax)), "全样本"]), ("胜率", [""]), ("5 日后", [""]), ("天数", [""]), ("段数", [""])], rows,
               "③ ⑨ 确认与否、底部修复之后的收益", "vx-half")
    reps = ev["repairs"]
    rep = ("".join(f"<span>底部修复 {r['start']} ~ {r['end'] or '进行中'} · {E(str(r['outcome']).removeprefix('底部修复：'))}</span>" for r in reps)
           if reps else "<span>底部修复没有触发过</span>")
    note = (f'<p class="vx-f">{rep}<span>全段 override：过热 {cov["override_hot"]} 天，恐慌 {cov["override_panic"]} 天</span></p>')
    return _sec("ev-sem", "③ ⑨ 确认与否、底部修复", t + note, '<span class="hd-s"><i class="vx-k few"></i>虚线 = 样本少</span>')


def stab_block(ctx: Ctx) -> str:
    ev = ctx.ev
    st = ev["stability"]
    ax = axis([v[s]["per_year"] for v in st.values() for s in SEGS], 3)
    af = axis([v[s]["flip_back_5d"] for v in st.values() for s in SEGS], 3)
    rows = []
    for k, v in st.items():
        x, y, z = v["前段"], v["后段"], v["全段"]
        a, _, b = k.partition("（")
        rows.append((E(a) + (f'<span class="vx-i">{E(b.rstrip("）"))}</span>' if b else ""),
                     [pair(ax, x["per_year"], y["per_year"]), num(x["per_year"], 1), num(y["per_year"], 1), num(z["per_year"], 1),
                      pair(af, x["flip_back_5d"], y["flip_back_5d"]), str(x["flip_back_5d"]), str(y["flip_back_5d"]), str(z["flip_back_5d"]),
                      num(z["mean_days"], 1), num(z["median_days"], 0)], ""))
    t = xtable("做法", [("每年切换次数", [(ax, f_num(ax)), KA, KB, "全段"]), ("5 日内切回（累计）", [(af, f_num(af)), KA, KB, "全段"]), ("全段持续天数", ["平均", "中位"])],
               rows, "切换稳定性：四种做法", "vx-half vx-stab")
    # 「5 日内切回次数」是区间累计数，两段长度差很多：写明各段多长（年数按评估同一口径：交易日 ÷ 244）
    n_a, n_b = sum(r["days"] for r in ev["cells"]["前段"]), sum(r["days"] for r in ev["cells"]["后段"])
    note = (f'<p class="vx-f"><span>切回是区间累计次数，不是每年次数</span><span>前段 {n_a} 个交易日（约 {num(n_a / 244, 1)} 年） · 后段 {n_b} 个交易日（约 {num(n_b / 244, 1)} 年） · 全段 {E(ev["first"])} 起</span></p>')
    why = "「5 日内切回」是切出去 5 个交易日内又切回原格的次数（区间累计）。持续天数按全段算，单位是交易日。"
    return _sec("ev-st", "切换稳定性", t + note, f'<span class="hd-s">多久换一次格{tip(E(why), "表头怎么读")}</span>')


# ---------------------------------------------------------------------- 4. 趋势分均线长度对照（经理 12-09 通知；常数寻优是修改建议，待经理确认）
def trend_block(ctx: Ctx) -> str:
    """趋势分改 20 日线前后对照。评估里没有对照时不出。"""
    t = ctx.ev.get("trend")
    if not t or not t.get("variants"):
        return ""
    w, vs, n = t["window"], t["variants"], t["spec"]["ma"]

    def lag(v, kind):
        s = v["lag"][kind]
        if not s["n"]:
            return None, "—"
        m = s["median"]
        med = "—" if m is None else f"{num(m, 0 if float(m).is_integer() else 1)} 天"   # 偶数个时中位数可能是 x.5，不四舍五入成整数
        return m, f'{med}<small>{s["n"]} 次里 {s["n"] - s["missed"]} 次</small>'
    TAG = {"cur": '<span class="tag-today">现行</span>', "best": '<span class="tag-q">修改建议</span>'}
    ax = axis([v[s]["eta2_20"] for v in vs for s in SEGS], 4)
    al = axis([lag(v, k)[0] for v in vs for k in ("底", "顶")], 4)
    rows = []
    for v in vs:
        a, b, (l0, t0), (l1, t1) = v["前段"], v["后段"], lag(v, "底"), lag(v, "顶")
        rows.append((E(v["name"]) + TAG.get(v["key"], ""),
                     [pair(ax, a["eta2_20"], b["eta2_20"]), num(a["eta2_20"], 3), num(b["eta2_20"], 3), num(v["ic20"], 3, True), num(b["sw"], 1), str(b["flip"]), _ret(b["spread20"]),
                      _dot(al, l0, "tri vx-up") + _dot(al, l1, "tri vx-dn"), (t0, "vx-lag"), (t1, "vx-lag")], "now" if v["key"] == "cur" else ""))
    main = xtable("做法", [("η²（20 日）", [(ax, f_num(ax)), KA, KB]), (KB, ["秩相关", "每年切换", "5 日切回", "上行−下行"]),
                         ("换档滞后（交易日，中位数）", [(al, f_num(al)), '<i class="vx-k tri vx-up"></i>底 → 上行档', '<i class="vx-k tri vx-dn"></i>顶 → 下行档'])],
                  rows, "趋势分三种做法对照", "vx-trend", 900)
    by = {v["key"]: _by(v["lags"], "date") for v in vs}   # 每个顶和底：各组过几个交易日进入对应方向
    t_rows = []
    for x in t["turns"]:
        es = [by[v["key"]].get(x["date"]) for v in vs]
        t_rows.append([x["date"], x["kind"], *[("—" if e is None else "没进" if e["enter"] is None else str(e["enter"]), "") for e in es]])
    k = math.ceil(len(t_rows) / 2)   # 四十来行，分成前后两半并排放
    t_turn = "".join(table(["日期", "顶 / 底", *[v["name"] for v in vs]], half, num_cols=tuple(range(2, 2 + len(vs))), cls="dense",
                           label=f"每个顶和底之后几个交易日进入对应方向（{half[0][0]} ~ {half[-1][0]}）") for half in (t_rows[:k], t_rows[k:]) if half)
    sr, t_sr = t.get("search"), ""
    if sr and sr.get("top"):
        s_rows = [[pct(g["ma_dev"], 1), (pct(g["slope"], 1), ""), (pct(g["breadth_scale"], 0), ""), (pct(g["mom_scale"], 0), ""),
                   (num(g["前段"]["eta2_20"], 3), ""), (num(g["前段"]["sw"], 1), ""), (num(g["后段"]["eta2_20"], 3), ""), (num(g["后段"]["sw"], 1), ""), (num(g["ic20"], 3, True), ""),
                   "前段最优" if i == 0 else "原文常数" if g["is_original"] else ""] for i, g in enumerate(sr["top"])]
        t_sr = (f'<div><h4 class="st st-4"><span>映射常数：前段 η² 最高的 {len(sr["top"])} 组</span><span class="st-s">共 {sr["n"]} 组 · 前段每年切换不多于原文常数（{num(sr["base_sw_train"], 1)} 次）的 {sr["n_ok"]} 组</span></h4>'
                + table(["均线偏离", "斜率", "占比", "动量", "η²·前", "每年切换·前", "η²·后", "每年切换·后", "秩相关·后", "备注"], s_rows, num_cols=tuple(range(9)), cls="dense", label="映射常数寻优") + "</div>")
    why = (MA_WHY + f" 三组都从 {w['start']} 起算（{ORIGINAL_TREND['ma']} 日版本要到这天才有判断），前段 {w['train'][0]} ~ {w['train'][1]}，"
           f"后段 {w['test'][0]} ~ {w['test'][1]}。η² 和秩相关都按 20 日后的等权全A 收益。"
           f"顶和底：加权全A 从上一个极值反向走了 {pct(t['turn_thr'], 0)} 以上，就把那个极值记为顶或底（事后才知道，只用来量滞后）；"
           "「底 → 上行档」是底之后过几个交易日趋势档才进入上行（中位数），到下一个顶之前都没进入的不计入中位数。"
           "「上行−下行」是趋势在上行档的日子与在下行档的日子，之后 20 日等权全A 平均收益之差。每年切换和 5 日切回按九格算（同上方切换稳定性）。"
           "映射常数照第八章只在前段挑：前段 20 日 η² 最高、且前段每年切换不多于原文常数，后段只用来看结果，没有上线。")
    more = (f'<details class="disc" id="eval-ma-more"><summary>{icon("chevron")}每个顶和底的滞后、映射常数寻优<span class="st-s">{len(t["turns"])} 个顶和底</span></summary>'
            f'<div class="vx-3">{t_turn}{t_sr}</div></details>')
    sub = (f'<span class="tag-q">待经理确认</span><span class="hd-s">三组同一区间 {w["start"]} 起 · 顶和底 = 加权全A 反向走 {pct(t["turn_thr"], 0)} 的拐点{tip(E(why), "这张表怎么来的")}</span>')
    return _sec("ev-ma", f"趋势分 {n} 日线 vs {ORIGINAL_TREND['ma']} 日线（方案原文）", main + more, sub)


# ---------------------------------------------------------------------- 5. 前段定参、后段验证
def scatter(s: dict) -> str:
    """每组参数一个点：横轴每年切换次数，纵轴 η²（20 日）。空心 = 前段；只有原参数和前段最优两组在后段验证过，连到实心点。"""
    o, b, te = s["orig_train"], s["best"], s["test"]
    two = [("方案原参数", (o["sw"], o["eta2"]), (te["orig"]["sw"], te["orig"]["eta2"]), "o")]
    if not s.get("best_is_original"):
        two.append(("前段最优", (b["sw_train"], b["eta2_train"]), (te["best"]["sw"], te["best"]["eta2"]), "p"))
    pts = [(g["sw_train"], g["eta2_train"], g) for g in s["grid"]]
    ax = axis([x for x, _, _ in pts] + [q[0] for _, a, z, _ in two for q in (a, z)], 5, zero=False)
    ay = axis([y for _, y, _ in pts] + [q[1] for _, a, z, _ in two for q in (a, z)], 5)
    at = lambda q: f"left:{ax.x(q[0]):.2f}%;bottom:{ay.x(q[1]):.2f}%"  # noqa: E731
    fy, fx = f_num(ay), f_num(ax)
    side = lambda q: " r" if ax.x(q[0]) > 55 else ""  # noqa: E731  右半边的点，悬停说明往左放
    dots = "".join(f'<b class="vx-d a dim{side((x, y))}" style="{at((x, y))}" data-t="阈值带 ×{num(g["g"], 2)} · 映射常数 ×{num(g["m"], 2)} · K {int(g["kt"])}/{int(g["km"])} · η² {num(y, 3)} · 每年 {num(x, 1)} 次"></b>'
                   for x, y, g in pts if not (isnan(x) or isnan(y)))
    seg, lab = "", ""
    for nm, a, z, k in two:
        if any(isnan(v) for v in (*a, *z)):
            continue
        seg += f'<line x1="{ax.x(a[0]):.2f}" y1="{100 - ay.x(a[1]):.2f}" x2="{ax.x(z[0]):.2f}" y2="{100 - ay.x(z[1]):.2f}"/>'
        dots += f'<b class="vx-d a{side(a)}" style="{at(a)}" data-t="{nm} 前段 · η² {num(a[1], 3)} · 每年 {num(a[0], 1)} 次"></b><b class="vx-d b{side(z)}" style="{at(z)}" data-t="{nm} 后段 · η² {num(z[1], 3)} · 每年 {num(z[0], 1)} 次"></b>'
        r = " r" if ay.x(z[1]) < 12 else ""   # 名字写在点的下面；点贴着横轴时写在旁边
        lab += f'<span class="vx-sl{r}" style="{at(z)}">{nm}</span>'
    gx = "".join(f'<i class="v" style="left:{ax.x(t):.2f}%"><em>{fx(t)}</em></i>' for t in ax.ticks)
    gy = "".join(f'<i class="h" style="bottom:{ay.x(t):.2f}%"><em>{fy(t)}</em></i>' for t in ay.ticks)
    return (f'<figure class="vx-sc" aria-hidden="true"><figcaption><span>纵轴 η²（20 日）</span><span>{KA}</span><span>{KB}</span></figcaption>'
            f'<div class="vx-sp">{gx}{gy}<svg viewBox="0 0 100 100" preserveAspectRatio="none" focusable="false">{seg}</svg>{dots}{lab}</div><p>横轴 每年切换次数</p></figure>')


def sens_block(ctx: Ctx) -> str:
    s, ev, p = ctx.ev.get("sensitivity"), ctx.ev, ctx.p
    if not s:
        return ""
    b, o, te, tr = s["best"], s["orig_train"], s["test"], ev["train"]
    same = lambda g: all(abs(float(g[k]) - float(b[k])) < 1e-9 for k in ("g", "m", "kt", "km"))  # noqa: E731
    kt, km = int(p["trend"]["confirm_days"]), int(p["temperature"]["confirm_days"])
    is_orig = lambda g: float(g["g"]) == 1.0 and float(g["m"]) == 1.0 and int(g["kt"]) == kt and int(g["km"]) == km  # noqa: E731

    def row(g, e, sw, z, note, cls=""):
        return [f'×{num(g["g"], 2)}', (f'×{num(g["m"], 2)}', cls), (f'{int(g["kt"])} / {int(g["km"])}', cls), (num(e, 3), cls), (num(sw, 1), cls),
                (num(z["eta2"], 3) if z else "", cls), (num(z["sw"], 1) if z else "", cls), note]
    orig = {"g": 1.0, "m": 1.0, "kt": kt, "km": km}
    rows = [row(orig, o["eta2"], o["sw"], te["orig"], "方案原参数" + ("，也是前段最优" if s.get("best_is_original") else ""), "hi")]
    if not s.get("best_is_original"):
        rows.append(row(b, b["eta2_train"], b["sw_train"], te["best"], "前段最优", "hi"))
    rows += [row(g, g["eta2_train"], g["sw_train"], None, "") for g in s["grid"] if not same(g) and not is_orig(g)]
    t = table(["阈值带", "映射常数", "K 趋势 / 温度", "前段 η²", "前段每年切换", "后段 η²", "后段每年切换", "备注"], rows, num_cols=(1, 2, 3, 4, 5, 6), cls="dense",
              label=f"方案原参数和保存下来的 {len(s['grid'])} 组参数")
    why = (f"在前段（{tr[0]} ~ {tr[1]}）对阈值带宽度（×0.5 / ×1 / ×1.5）、映射常数（×0.75 / ×1 / ×1.25）、确认天数（趋势 3/5/8、温度 2/3/5）共 {s['n_grid']} 组做网格，"
           f"目标是前段 20 日 η² 最大、且每年切换次数不多于原参数。前段最优：阈值带 ×{num(b['g'], 2)}、映射常数 ×{num(b['m'], 2)}、"
           f"K = {int(b['kt'])}/{int(b['km'])}，前段 η² {num(b['eta2_train'], 3)}（原参数 {num(o['eta2'], 3)}）。")
    sub = f'<span class="hd-s">网格 {s["n_grid"]} 组，保存了前段 η² 最高的 {len(s["grid"])} 组 · 后段只验证两组{tip(E(why), "怎么定参")}</span>'
    return (f'<section class="vx-s" id="eval-sens" aria-labelledby="ev-sens"><header class="hd"><h3 id="ev-sens" class="st">前段定参、后段验证</h3>{sub}</header>'
            f'<div class="vx-2 vx-wf">{scatter(s)}{t}</div></section>')


# ---------------------------------------------------------------------- 6. 折叠：转移矩阵、关键时点
def _matrix(m, title, ov=None) -> str:
    """转移矩阵表。ov 是同样大小的矩阵：每个格子里，切换当天或前一天带 override 的次数（标一个小点，并写进提示）。
    每格同时带上行占比（data-p），页面上可以在「次数 / 行占比」之间切换。"""
    mx = max(max(r) for r in m) or 1
    head = "".join(f'<th scope="col">{CIRCLED[j]}</th>' for j in range(9))
    rows = []
    for i in range(9):
        tds, tot = [], sum(m[i])
        for j in range(9):
            v = m[i][j]
            a = 0 if v == 0 else 10 + 55 * v / mx  # 底色深浅（%），只随次数变
            k = ov[i][j] if ov else 0
            share = f"{v / tot * 100:.0f}%" if v and tot else ""
            say = f"{CIRCLED[i]} → {CIRCLED[j]}：{v} 次" + (f"，占该格切出的 {share}" if share else "") + (f"；其中 {k} 次切换当天或前一天有 override" if k else "")
            tds.append(f'<td style="--a:{a:.0f}%" title="{say}" data-n="{v or ""}" data-p="{share}"{" data-o" if k else ""}>{v or ""}'
                       + (f'<span class="sr">，其中 {k} 次与 override 有关</span>' if k else "") + "</td>")
        rows.append(f'<tr><th scope="row">{CIRCLED[i]}</th>{"".join(tds)}</tr>')
    return (f'<div class="tw" tabindex="0" role="region" aria-label="{title}转移矩阵"><table class="tm"><caption>{title}</caption>'
            f'<thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def folds(ctx: Ctx) -> str:
    ev = ctx.ev
    m1, m2 = ev["transition"]["前段"], ev["transition"]["后段"]
    ovt = override_transitions(ctx)   # 与 override 跨格有关的切换（切换当天或前一天带 override）：逐格列出「几次里有几次」
    parts = []
    for seg, mm in (("前段", m1), ("后段", m2)):
        hit = [f"{CIRCLED[i]} → {CIRCLED[j]} {mm[i][j]} 次里 {ovt[seg][i][j]} 次" for i in range(9) for j in range(9) if ovt[seg][i][j]]
        parts.append(f"{seg}：" + ("、".join(hit) if hit else "没有"))
    ovt_note = "切换当天或前一天带 override 的切换（override 跨格生效，当天直接记为 ③ / ⑨，次日可能又回到原格）。" + "；".join(parts) + "。"
    kd = []
    for k in ev["key_dates"]:
        if k.get("cell") is None:
            kd.append([k["date"], E(k["note"]), "—", E(k["semantic"]), ("", ""), ("", ""), ""])
        else:   # 日期可以直接跳到时间线上那一天（交互图会固定这一天；静态图时就是普通的视图跳转）
            kd.append([f'<a class="lk-d" href="#timeline" data-tl-date="{k["date"]}">{k["date"]}</a>', E(k["note"]), E(k["name"]), E(k["semantic"]), (num(k["trend"], 2, True), ""),
                       (num(k["temp"], 2), ""), E("；".join(x for x in [k.get("pending", ""), k.get("direction", "")] if x))])
    t_kd = table(["日期", "事件", "网格", "语义状态", "趋势分", "温度分", "待确认 / 过渡"], kd, num_cols=(4, 5), label="关键时点", cls="dense")
    n = [sum(map(sum, m)) for m in (m1, m2)]
    return f"""
  <details class="disc" id="eval-mx"><summary>{icon("chevron")}转移矩阵：从哪一格换到哪一格<span class="st-s">切换事件 前段 {n[0]} 次 · 后段 {n[1]} 次</span></summary>
    <div class="toolbar tm-tools" hidden><div class="seg" role="group" aria-label="矩阵里显示的数">
      <button type="button" data-tm="n" aria-pressed="true">次数</button><button type="button" data-tm="p" aria-pressed="false">行占比</button></div>
      <p class="legend"><span class="lg">行 = 切出格，列 = 切入格</span><span class="lg"><i class="tm-dot"></i>其中有切换当天或前一天带 override 的次数</span></p></div>
    <div class="vx-2">{_matrix(m1, "前段", ovt["前段"])}{_matrix(m2, "后段", ovt["后段"])}</div>
    <p class="note">{E(ovt_note)}</p>
    <p class="note">前后两段都有 ≥ 5 次切出的格，行分布的总变差距离平均 {num(ev['transition']['drift']['mean_tvd'], 2)}（0 = 相同，1 = 完全不同）。</p>
  </details>
  <details class="disc" id="eval-dates"><summary>{icon("chevron")}关键时点<span class="st-s">{len(kd)} 个有名字的日子当天在哪一格</span></summary>{t_kd}</details>"""


def eval_page(ctx: Ctx, asof) -> str:
    ev = ctx.ev
    tr, te = ev["train"], ev["test"]
    # 解读须知：原文一字不改，收进折叠（12-09 精简）
    read_li = (f"<li>有效区间 {E(ev['first'])} ~ {E(ev['last'])}（分位要有效值满 40% 窗口才出数，加权全A 数据 {wa_start(ctx).year} 年起，所以 {E(ev['first'][:7])} 前没有判断）。"
               f"前段 {tr[0]} ~ {tr[1]}，后段 {te[0]} ~ {te[1]}。</li>"
               "<li>未来收益用等权全A（自建），按日重叠计算，p 值偏乐观，只作参考。</li>"
               "<li>样本外检验：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。</li>")
    return ('<section id="eval" class="view" aria-labelledby="h-eval" data-title="模型验证">' + view_header("eval", "", "模型验证", "", asof) + "\n" + answers(ctx)
            + f'<details class="disc" id="eval-read"><summary>{icon("chevron")}解读须知<span class="st-s">有效区间 {E(ev["first"])} ~ {E(ev["last"])} · p 值偏乐观</span></summary><ul>{read_li}</ul></details>'
            + cells_block(ctx)
            + f'<div class="vx-cols"><div>{info_block(ctx)}{oos_block(ctx)}</div><div>{sem_block(ctx)}{stab_block(ctx)}</div></div>'
            + trend_block(ctx) + sens_block(ctx) + f'<div class="vx-s vx-fs">{folds(ctx)}</div></section>')


# ====================================================================== 方法与数据
def gauge(name: str, lo: float, hi: float, v, cuts, zones, *, sign=False, bufs=(), exits=(), state="", now=None, note="") -> str:
    """一把尺：档界（竖线，数写在下面）、每一段的名字、截止日读数（白色读数牌）。
    bufs：斜纹段（进入线和退出线之间，或过渡态）；exits：退出线（虚线，数写在上面）；now：截止日所在的那一段。没有读数时不画读数牌，写「缺数据」。"""
    x = lambda q: (min(max(float(q), lo), hi) - lo) / (hi - lo) * 100  # noqa: E731
    f = lambda q: num(q, 2, sign and q > 0) if q not in (lo, hi) else num(q, 0, sign and q > 0)  # noqa: E731
    edge = (lo, *cuts, hi)
    zs = "".join(f'<span class="me-z{" now" if i == now else ""}" style="left:{x(edge[i]):.2f}%;width:{x(edge[i + 1]) - x(edge[i]):.2f}%">{z}</span>' for i, z in enumerate(zones))
    bf = "".join(f'<i class="me-bf" style="left:{x(a):.2f}%;width:{x(b) - x(a):.2f}%"></i>' for a, b in bufs)
    ex = "".join(f'<i class="me-ex" style="left:{x(e):.2f}%"><em>{f(e)}</em></i>' for e in exits)
    ct = "".join(f'<i class="me-ct" style="left:{x(c):.2f}%"></i>' for c in cuts)
    at = "" if isnan(v) else " l" if x(v) < 5 else " r" if x(v) > 95 else ""   # 贴着两端时读数牌往里放，尖角仍对着读数
    pl = "" if isnan(v) else f'<b class="me-dt" style="left:{x(v):.2f}%"></b>' if exits else f'<b class="me-v{at}" style="left:{x(v):.2f}%">{num(v, 2, sign)}</b>'   # 有退出线时上面写退出线的数，读数只画点
    ax = "".join(f'<span style="left:{x(c):.2f}%">{f(c)}</span>' for c in edge)
    say = f"{name} 截止日 {num(v, 2, sign)}{('，' + state) if state else ''}；档界 {'、'.join(num(c, 2, sign and c > 0) for c in cuts)}" + (f"；退出线 {'、'.join(num(e, 2, sign and e > 0) for e in exits)}" if exits else "")
    cap = f'<figcaption><span>{E(name)}</span>{"<em>缺数据</em>" if isnan(v) else ""}{note}</figcaption>'
    return f'<figure class="me-g">{cap}<div role="img" aria-label="{E(say)}"><div class="me-ru">{zs}{bf}{ct}{ex}{pl}</div><div class="me-ax">{ax}</div></div></figure>'


def _keep(s: str) -> str:
    """正文里不拆行的两样：比较号和它后面的数，日期。"""
    return re.sub(r"(?<![A-Za-z\d-])(?:\d{4}-)?\d\d-\d\d(?![A-Za-z\d-])", r'<span class="nw">\g<0></span>', re.sub(r"(&gt;|&lt;|[≤≥]) (?=[−+\d])", "\\1\u00a0", s))


def rulers(ctx: Ctx) -> dict:
    """规则旁边的四把尺：读数和所在的档取模型输出，档界和退出线取参数。"""
    r, p = ctx.r, ctx.p
    t, m = float(r["trend"]), float(r["temp"])
    tl, ml = int(r["trend_lvl"]), int(r["temp_lvl"])
    tb, mb, tx, mx, cf = p["trend"]["bands"], p["temperature"]["bands"], p["trend"]["exit"], p["temperature"]["exit"], p["confidence"]
    tz = [f"{trend_mark(k)}{TREND_NAME[k]}" for k in (0, 1, 2)]
    mz = [TEMP_NAME[k] for k in (0, 1, 2)]
    c, cut = float(r["confidence"]), cf["transition_band"] / cf["scale"]
    return {
        "trend": gauge("趋势分", -1, 1, t, tb, tz, sign=True, state=TREND_NAME[tl], now=tl),
        "temp": gauge("温度分", 0, 1, m, mb, mz, state=TEMP_NAME[ml], now=ml),
        # 进入线在下、退出线在上，中间斜纹：分数在斜纹里时档位不变
        "sw": gauge("趋势档：实线进入，虚线退出", -1, 1, t, tb, ["", "", ""], sign=True, bufs=((tb[0], tx["down"]), (tx["up"], tb[1])), exits=(tx["down"], tx["up"]), state=TREND_NAME[tl], now=tl)
        + gauge("温度档：实线进入，虚线退出", 0, 1, m, mb, ["", "", ""], bufs=((mb[0], mx["low"]), (mx["high"], mb[1])), exits=(mx["low"], mx["high"]), state=TEMP_NAME[ml], now=ml),
        "conf": gauge("置信度", 0, 1, c, (cut,), ["过渡态", ""], bufs=((0, cut),), state="过渡态" if r["transition"] else "不是过渡态", now=0 if r["transition"] else 1,
                      note=f'<span class="me-n">{conf_note(ctx)}</span>'),
    }


def method_page(ctx: Ctx, asof) -> str:
    info, ev, p = ctx.info, ctx.ev, ctx.p
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tx, mx = p["trend"]["exit"], p["temperature"]["exit"]
    cf, br, ov = p["confidence"], p["bottom_repair"], p["override"]
    W = PCT_WINDOWS
    wa_last, panel_end = str(info.get("wa_last", "")), str(info.get("panel_end", ""))
    wa_first = wa_start(ctx)
    on_iv = uses_iv(ctx)
    n_dv = len(TEMP_ITEMS) if on_iv else len(TEMP_ITEMS) - 1
    temp_rule = ("RV、IV、相关性、情绪极端度四项分位可用项等权（3.1；IV 分位 = 300ETF、50ETF、500ETF 期权 30 日平值 IV 三者已出分位的等权平均）"
                 if on_iv else "RV、相关性、情绪极端度三项分位等权（IV 暂未接入，按方案缺项规则用其余项）")
    repair_iv = f"、IV 分位均值连续 {br['iv_fall_days']} 日下降" if on_iv else ""
    rollback_iv = f" 或 IV 分位 &gt; {pct(br['rollback_iv'], 0)}" if on_iv else ""
    tbd_iv = (f"IV 分位均值“连续 {br['iv_fall_days']} 日下降”取连续 {br['iv_fall_days']} 个交易日每天都比前一天低，缺数据按不满足。" if on_iv
              else "IV 连降条件因无 IV 数据跳过（标在数据质量里），否则底部修复永远不会触发。")
    gap_iv = "" if on_iv else f"<li>期权 IV（MS-15-01/02/04）暂未接入（2026-12-02 决定暂不使用），温度分按其余 {n_dv} 项。</li>"
    pe_first = ctx.ind["MS-27-01"].first_valid_index()
    pe_ps = ev["coverage"].get("pe_pct_start")
    pe_start = E(str(pe_ps or "—"))
    # 缺口只在真的截短了判定区间时才列（用户 12-09 要求用 tushare 补历史后，PE 分位、前段长度都不再缺）
    gap_pe = ("" if pe_ps and pe_ps <= ev["first"] else
              f"<li>全A PE（MS-27-01）{pe_first.date() if pe_first is not None else '—'} 起有数值；PE 分位窗口 {W['MS-27-01']} 日、要满 {min_valid(W['MS-27-01'])} 个有效日，"
              f"{pe_start} 起才有，此前过热 override 不可能触发。</li>"
              if info.get("lib_cols") and "MS-27-01" in info["lib_cols"] else
              f"<li>个股总市值、归母净利润没有，全A PE 用中证全指官方滚动市盈率代替；PE 分位要满 {min_valid(W['MS-27-01'])} 个有效日，{pe_start} 起才有，此前过热 override 不可能触发。</li>")
    sn, (_, _, mom) = trend_sub_names(p), trend_spec(p)
    gap_wa = (f"<li>加权全A 只有 {wa_first.year} 年起的数据，所以 {max(mom)} 日动量的 5 年分位 {E(ev['first'][:7])} 才满足 40% 门槛，前段只有约 {num(years(ev['train']), 1)} 年。</li>"
              if ev["train"][0] > p["validation"]["train"][0] else "")
    gaps = gap_iv + gap_pe + gap_wa or (
        f"<li>无。加权全A {E(str(wa_first))} 起有数据，{max(mom)} 日动量的 5 年分位满 40% 有效日后状态 {E(ev['first'])} 起才有；"
        f"前段 {E(ev['train'][0])} ~ {E(ev['train'][1])} 完整，全A PE 分位 {pe_start} 起已有。</li>")
    hist = info.get("hist") or {}
    bn = int(br.get("slope_ma", 60))
    lag = (f'<p class="note">{icon("info")}个股日线到 {E(panel_end)}，但趋势分里的加权均线位置、{sn["t_slope"]}和{sn["t_mom"]}都用到加权全A，'
           f"它的数据只到 {E(wa_last)}；趋势分要五项齐全才出数，所以状态截至 {E(str(asof))}。</p>" if wa_last and panel_end and wa_last < panel_end else "")
    nw = lambda a, b: f'<span class="me-d">{E(str(a))}\u00a0~ {E(str(b))}</span>'  # noqa: E731
    src = [["加权全A（WA）", "中证全指 000985 日线，" + _src_wa(info) + (f"；{E(hist['bars_000985_before'])} 以前 tushare（与中证指数公司官网逐日对账）" if hist.get("bars_000985_before") else ""), nw(wa_first, wa_last)],
           ["个股日线（EW、广度、相关性、涨跌停、换手率）", _src_panel(info) + (f"；{E(hist['seam'])} 以前 tushare 不复权日线 + 交易所前收盘" if hist.get("seam") else ""), nw(info.get("panel_start", ""), panel_end)],
           ["全A PE（MS-27-01）", E(info.get("pe_source", "")), "按公布日"], ["破净率（OS-04-03）", E(info.get("pb_source", "")), "按公布日"],
           ['ST 状态（<var class="v">U</var><sup>L</sup> 股票池）', E(info.get("st_source", "")), ""],
           (["国家队 ETF 份额（OS-07/08）", E(info["etf_source"]) + "：" + E("、".join(info.get("etf_used", []))), "沪深两所全部历史份额"] if info.get("etf_source") else
            ["国家队 ETF 份额（OS-07/08）", "上交所每日份额：" + E("、".join(info.get("etf_used", []))), "深交所 3 只没有历史"])]
    if on_iv:
        iv = [s for s in (ctx.ind[c].dropna() for c in IV_CODES if c in ctx.ind) if len(s)]
        if iv:
            src.append(["期权 IV（MS-15-01/02/04）", E(info.get("iv_source", "")), nw(min(s.index[0] for s in iv).date(), max(s.index[-1] for s in iv).date())])
    g = rulers(ctx)
    U = '<var class="v">U</var>'
    rules = [  # (锚点, 名字, 正文, 旁边的尺)。锚点里的整段文字会被别的页就地弹出来（app.js 的 data-def），所以名字写在正文开头
        ("me-ind", "指标口径", f'：一律按 P0-1 三级指标与符号说明（WA = 中证全指；EW = {U}<sub>t</sub> 等权日收益累乘；{U}<sub>t</sub> 剔除停牌、上市不足 60 个交易日；{U}<sup>L</sup><sub>t</sub> 再剔除 ST 和退市整理期；'
         f'Pct 为“≤ 当日值”的占比，有效值不足窗口 40% 不出数；分位窗口 {W["MS-10-01"]} 日，换手率 {W["MS-18-01"]} 日，PE {W["MS-27-01"]} 日）。', ""),
        ("me-trend", "趋势分", f"：五项 clip 子打分等权（2.1），&gt; {num(tb[1], 2, True)} 上行，&lt; {num(tb[0], 2, True)} 下行；{trend_rule(p)}。", g["trend"]),
        ("me-temp", "温度分", f"：{temp_rule}，&lt; {num(mb[0], 2)} 低温，&gt; {num(mb[1], 2)} 高温。", g["temp"]),
        ("me-sw", "状态切换", f'：阈值带（上行退出 &lt; {num(tx["up"], 2, True)}、下行退出 &gt; {num(tx["down"], 2, True)}、高温退出 &lt; {num(mx["high"], 2)}、低温退出 &gt; {num(mx["low"], 2)}）'
         f'+ 连续确认（趋势 {p["trend"]["confirm_days"]} 日、温度 {p["temperature"]["confirm_days"]} 日，中途回到当前档清零）。', g["sw"]),
        ("me-conf", "置信度", f' = min(两维距最近档边界 ÷ {num(cf["scale"], 2)})，截到 [0, 1]；任一维距边界 ≤ {num(cf["transition_band"], 2)} 标过渡态并给出方向。', g["conf"]),
        ("me-fix", "底部修复", f'：趋势在下行档、近 {br["hot_lookback"]} 日到过 ⑨，且同时满足站上20日线占比 &gt; {pct(br["breadth20_min"], 0)}、RV 分位 {br["rv_days"]} 日内从 &gt; {pct(br["rv_from"], 0)} 回落到 &lt; {pct(br["rv_to"], 0)}、'
         f'MIN(EW,5) 抬高、两条 {bn} 日线斜率仍 &lt; 0{repair_iv}；趋势分 ≥ {num(tb[0], 2, True)} 且 {bn} 日线斜率均值 ≥ 0 时直接升为走平档；站上20日线占比跌回 &lt; {pct(br["rollback_breadth20"], 0)}{rollback_iv} 回退。', "")]
    tbds = [
        f'③ 未触发过热 override 时，语义名“过热冲顶”需同时满足点位高位代理（距250日高点回撤 &gt; {pct(ov["high_dd"], 0, True)}）和全A PE 分位 &gt; {pct(ov["hot_pe_pct"], 0)}；⑨ 未触发恐慌 override 时，'
        f'需满足恐慌辅助确认（破净率分位 &gt; {pct(ov["aux_pb_pct"], 0)} 且 {ov["aux_pb_days"]} 日升 &gt; {num(ov["aux_pb_rise"] * 100, 0)} 个百分点）。',
        "override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。",
        f'底部修复的“⑨ 向 ④/⑤ 转换”：要求近 {br["hot_lookback"]} 个交易日内到过 ⑨；RV“≤ {br["rv_days"]} 日内回落”取前 {br["rv_days"]} 日最高分位 &gt; {pct(br["rv_from"], 0)} 且当日 &lt; {pct(br["rv_to"], 0)}；{tbd_iv}',
        "过渡方向：取离边界更近的维度；分数已越界但档位未切换时，方向指向分数所在的档。",
        "个股均线占比：均线用后复权价，窗口内有效价不少于 75% 才算。",
        "退市整理期按摘牌前最后 15 个交易日近似。"]
    links = [(f"{REPO_URL}/blob/main/docs/评估报告.md", "评估报告", "详细数字"), (f"{REPO_URL}/blob/main/docs/口径核对.md", "口径核对", "指标实现与旧系统 v0.3、与按 P0-1 公式独立复算的对照"),
             (REPO_URL, "代码与复现步骤", "原始数据不在仓库里")]
    secs = [("me-rules", "规则", '<div class="me-rs">' + "".join(f'<div class="me-r"><p id="{i}"><b>{n}</b>{_keep(b)}</p>{f"<div class=me-x>{x}</div>" if x else ""}</div>' for i, n, b, x in rules) + "</div>", "公式、阈值和截止日读数"),
            ("me-src", "数据来源与截止日", table(["数据", "来源", "区间 / 说明"], [[a, _keep(b), _keep(c)] for a, b, c in src], labelledby="me-src") + lag, f"截至 {asof}"),
            ("me-tbd", "方案没写明、按以下口径落地（待经理确认）", '<ol class="me-tb">' + "".join(f'<li id="tbd-{i}">{_keep(t)}</li>' for i, t in enumerate(tbds, 1)) + "</ol>", f"{len(tbds)} 条"),
            ("me-gap", "已知缺口", f'<ul class="me-ul">{_keep(gaps)}</ul>', ""),
            ("me-links", "报告与代码", '<ul class="me-ul me-lk">' + "".join(f'<li><a class="lk" href="{u}">{a}{icon("external")}</a><span>{b}</span></li>' for u, a, b in links) + "</ul>"
             + '<p class="me-ft">按《A股全市场状态全覆盖择时体系优化方案（v3.1）》与 P0-1 三级指标口径计算。仅为研究用的状态描述，不构成投资建议。</p>', "")]
    short = {"me-tbd": "待经理确认的口径"}
    sec = lambda i, t, b, s: f'<section class="me-s" aria-labelledby="{i}"><header class="hd"><h3 id="{i}" class="st">{t}</h3>{f"<span class=hd-s>{s}</span>" if s else ""}</header>{b}</section>'  # noqa: E731
    nav = "".join(f'<li><a href="#{i}">{short.get(i, t)}</a>' + ("<ol>" + "".join(f'<li><a href="#{a}">{n}</a></li>' for a, n, _, _ in rules) + "</ol>" if i == "me-rules" else "") + "</li>" for i, t, _, _ in secs)
    return ('<section id="method" class="view" aria-labelledby="h-method" data-title="方法与数据">' + view_header("method", "", "方法与数据", "", asof) + "\n"
            + f'<div class="me"><nav class="me-nav" aria-label="本页目录"><ol>{nav}</ol></nav><div class="me-b">{"".join(sec(*x) for x in secs[:3])}<div class="me-2">{"".join(sec(*x) for x in secs[3:])}</div></div></div></section>')


# ====================================================================== 「怎么看」导览
def guide(views) -> str:
    """「怎么看」导览（用户 12-09 选：点「怎么看」打开一屏导览，平时不占地方）。views：build_site 排好的页序 (id, 编号, 标题, 短名, 图标)。
    不开脚本时作为正文最前面的一段显示（style.css）。内容只有定位、三步看法、每页的问题和颜色的意思，不含任何数字。
    九页的问题排两栏：左栏是看结论的页（01、02、超跌分级、三级指标、低频信号），右栏是 03 依据与验证的四页。"""
    n = {v[0]: v[2] for v in views}
    look = "、".join(n[k] for k in ("oversold", "lib") if k in n)
    steps = [("先看 01 总览", "今天在哪一格，确认了没有。")]
    if look:
        # 12-09 复核 A：导航角标「1」「28」没有单位 → 导览里写明它们是什么
        steps.append((f"再看 {look}", "超跌到了几级、几个指标到了极端：顶栏这两项旁边的数字就是，洋红 = 需要注意。"))
    steps.append(("要追根据", f"进 02 历史时间线和 03 {BASIS[2]}；点 ⓘ 看口径，点开一行看详情。"))

    def link(v):
        return f'<li><a href="#{v[0]}"><span class="g-n">{v[1]}</span><b>{E(v[2])}</b><span class="g-q">{E(VIEW_Q.get(v[0], ""))}</span></a></li>'
    state, basis, rest = [], [], []
    for pid, _, _, items in sections(views):
        for it in items:
            if it[0] == "group":
                basis += [link(v) for v in it[2]]
            else:
                (state if pid == STATE[0] else rest).append(link(it))
    cols = (f'<div><p class="g-h">{E(STATE[1])}</p><ul>{"".join(state)}</ul>{f"<ul class=g-rest>{chr(10).join(rest)}</ul>" if rest else ""}</div>'
            f'<div><p class="g-h"><span class="g-n">{BASIS[1]}</span>{E(BASIS[2])}</p><ul>{"".join(basis)}</ul></div>')
    keys = (('<i class="g-sw g-t2"></i>珊瑚 / <i class="g-sw g-t0"></i>青', "趋势上行 / 下行"), ('<i class="g-sw g-hot"></i>洋红', "需要注意"),
            ('<i class="g-sw g-heat"></i>暖色 / <i class="g-sw g-cold"></i>冷色', "高温、过热 / 低温"), ('<i class="g-sw g-dash"></i>空心 · 虚线', "未确认、样本少或缺数据"), ('<b class="up">红</b> / <b class="dn">绿</b>', "涨 / 跌"))
    # id 用 help：地址 #help 直达（发给经理的链接可以带上）；不开脚本时 #help 跳到正文最前面这一段
    return ('<dialog class="guide" id="help" aria-labelledby="guide-t" closedby="any">'
            f'<form method="dialog" class="guide-x"><button type="submit" class="ib" aria-label="关闭（Esc）">{icon("close")}</button></form>'
            '<h2 id="guide-t">怎么看这个看板</h2>'
            f'<p class="g-goal">{E(GOAL)}</p>'
            '<p class="g-who"><b>经理</b>看结论，一分钟；<b>研究员</b>点开提示、折叠和「方法与数据」页核对口径。只陈述状态和证据，不给买卖建议。</p>'
            '<ol class="g-steps">' + "".join(f"<li><b>{E(a)}</b><span>{E(b)}</span></li>" for a, b in steps) + "</ol>"
            f'<div class="g-pages">{cols}</div>'
            '<ul class="g-keys">' + "".join(f"<li><span>{a}</span>{E(b)}</li>" for a, b in keys) + "</ul>"
            '<p class="g-ops"><kbd>?</kbd> 再打开本页 · <kbd>Esc</kbd> 关闭</p>'
            "</dialog>")
