"""03 依据与验证 · 指标拆解（第三版，2026-12-23）：今天的趋势分和温度分是怎么算出来的，离确认、触发还差多少。

A 趋势分、B 温度分左右并排：大字是分数和档位，旁边写哪几项拉高、哪几项拉低；下面一项一行，点到平均分那道白竖线的横线有多长，
就是这一项离平均分多远（总览 overview.spread 的大号版）。右边一列子打分往下加，横线下面就是它们的平均。点开一行看近 250 日的线、公式和来源。
C 确认条件：每条一把短尺，门槛是竖线，点是当前值，横线是还差多少；左边的括线写明全部满足还是任一满足。
所有数取自模型输出、指标、分位和方案参数；条件的判定和组结论由 views.confirm_groups 给，这里只画。
"""
from __future__ import annotations

import re

from ..inputs import PCT_WINDOWS
from ..model import IV_CODES, TEMP_ITEMS, label, trend_cols, trend_spec, trend_sub_names
from .charts import TEMP_NAME, TREND_NAME, exit_line, spark_svg
from .fmt import E, isnan, num, pct, tip
from .icons import icon, trend_mark
from .logic import Leaf, Node, Rule, kleene
from .overview import _delta
from .views import (IV_NAME, Ctx, _lib_links, _src_panel, _src_wa, confirm_groups, group_result, iv_avail, iv_starts, ma_tag, ma_why, tbd, uses_iv, view_header,
                    warn_href)

N_SMALL, N_BIG = 60, 250   # 行内小线、展开后的线各看多少个交易日
EVEN = 0.005               # 离平均分不到这么多（页面上写两位小数）就不说它拉高还是拉低


# ---------------------------------------------------------------------- 子项的内容：名字、原始读数、展开后的明细
def trend_items(ctx: Ctx) -> list[dict]:
    r, ir, p, info = ctx.r, ctx.ir, ctx.p, ctx.info
    m = p["trend"]["map"]
    src_wa = f"中证全指 000985 日线（{_src_wa(info)}）"
    src_ew = f"个股日线自建等权全A（{_src_panel(info)}）"
    src_panel = '个股日线（同上），按 <var class="v">U</var><sub>t</sub> / <var class="v">U</var><sup>L</sup><sub>t</sub> 股票池'
    tc, (n, k, mom) = trend_cols(p), trend_spec(p)
    sn = trend_sub_names(p)
    sl = tc["slope"]
    sl_f = "P0-1" if sl[0].startswith("MS-") else f"MA{n}_t ÷ MA{n}_t−{k} − 1，P0-1 没有这一项"
    mom_src = "、".join(tc["mom"]) + f" {len(tc['mom'])} 个分位均值（加权 / 等权 × {'、'.join(map(str, mom))} 日涨跌幅）"
    more = {
        "t_wa_ma": ("偏离 " + pct(ir[tc["wa_ma"]], 2, True),
                    [("来源指标", f"{tc['wa_ma']} 加权全A相对{n}日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_wa)]),
        "t_ew_ma": ("偏离 " + pct(ir[tc["ew_ma"]], 2, True),
                    [("来源指标", f"{tc['ew_ma']} 等权全A相对{n}日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_ew)]),
        "t_slope": ("斜率 " + pct(r["slope_mean"], 2, True),
                    [("来源指标", f"{sl[0]}、{sl[1]} 均值（加权 {pct(ir[sl[0]], 2, True)}，等权 {pct(ir[sl[1]], 2, True)}）"), ("计算", sl_f),
                     ("映射", f"clip(s ÷ {pct(m['slope'], 0)})"), ("数据来源", "同上两项")]),
        "t_breadth": ("占比 " + pct(ir[tc["breadth"]], 1),
                      [("来源指标", f"{tc['breadth']} 站上{n}日线占比"), ("映射", f"clip((b − {pct(m['breadth_mid'], 0)}) ÷ {pct(m['breadth_scale'], 0)})"),
                       ("数据来源", src_panel)]),
        "t_mom": ("分位均值 " + pct(r["mom_pct"], 1),
                  [("来源指标", mom_src), ("映射", f"clip((m − {pct(m['mom_mid'], 0)}) ÷ {pct(m['mom_scale'], 0)})；分位窗口 {PCT_WINDOWS[tc['mom'][0]]} 日"),
                   ("数据来源", "加权全A + 自建等权全A")]),
    }
    return [dict(k=key, name=name, raw=more[key][0], more=more[key][1]) for key, name in sn.items()]


def iv_item(ctx: Ctx) -> dict:
    """温度分的 IV 项（用户 12-09 要求接入；方案 3.1：三者可用项分位等权）。没有 IV 数据时仍标「未接入」。"""
    from ..bridge import iv_is_substitute
    r, ir, pr = ctx.r, ctx.ir, ctx.pr
    it = dict(k="iv", name="IV 分位", rid="si-iv")
    if not uses_iv(ctx):
        return it | dict(raw="", gap="未接入", more=[("来源指标", "MS-15-01/02/04 期权隐含波动率"),
                                                 ("状态", f"暂未接入；按方案缺项规则，温度分用其余 {len(TEMP_ITEMS) - 1} 项等权")])
    av = iv_avail(ctx)
    parts = [f"{IV_NAME[c]} IV {pct(ir[c], 1)} · 分位 {pct(pr[c], 1)}" for c in av]
    miss = [IV_NAME[c] for c in IV_CODES if c not in av]
    calc = f"({' + '.join(pct(pr[c], 1) for c in av)}) ÷ {len(av)} = {pct(r['iv'], 1)}" if av else "—"
    # iFinD 文件以后接 tushare 反推（用户 12-14 定）：标签露在行上，不只写在收起的「数据来源」里（test_words 的防误读标签规则）；品种不齐也写在行上
    raw = (f"{len(av)} 个品种" if not miss else f'{len(av)} / {len(IV_CODES)} 个品种') + ('<span class="tag-q">替代口径</span>' if iv_is_substitute(ctx.info) else "")
    return it | dict(raw=raw, more=[
        ("来源指标", "MS-15-01 300ETF、MS-15-02 50ETF、MS-15-04 500ETF 期权隐含波动率（30日平值）"),
        ("计算", f"三者已出分位的 Pct(·, {PCT_WINDOWS['MS-15-01']} 日) 等权平均：{calc}"),
        ("各品种", "；".join(parts) + (f"；{'、'.join(miss)} 截止日没有分位" if miss else "")),
        ("起止", iv_starts(ctx)),
        ("数据来源", E(ctx.info.get("iv_source", "")))])


def temp_items(ctx: Ctx) -> list[dict]:
    r, ir, pr, W = ctx.r, ctx.ir, ctx.pr, PCT_WINDOWS
    src_panel = '个股日线（同上），按 <var class="v">U</var><sub>t</sub> / <var class="v">U</var><sup>L</sup><sub>t</sub> 股票池'
    heat, panic = r["heat"], r["panic"]
    own = {
        "rv": dict(raw=f"RV20 {pct(ir['MS-10-01'], 1)}", rid="si-rv",
                   more=[("来源指标", "MS-10-01 全A RV20"), ("计算", f"Pct(RV20, {W['MS-10-01']} 日)"), ("数据来源", f"中证全指 000985 日线（{_src_wa(ctx.info)}）")]),
        "corr": dict(raw=f"相关系数 {num(ir['MS-11-01'], 3)}", rid="si-corr",
                     more=[("来源指标", "MS-11-01 个股平均相关性（20日）：所有股票对的相关系数等权平均"), ("计算", f"Pct(·, {W['MS-11-01']} 日)"), ("数据来源", src_panel)]),
        "senti": dict(raw=f"热 {pct(heat, 1)} / 恐慌 {pct(panic, 1)}", more=[
            ("情绪极端度", f"max(热合成, 恐慌合成) = max({pct(heat, 1)}, {pct(panic, 1)}) = {pct(r['senti'], 1)}"),
            ("热合成", f"(涨停占比分位 {pct(pr['OS-13-02'], 1)} + 换手率分位 {pct(pr['MS-18-01'], 1)} + (1 − 跌停占比分位) {pct(1 - pr['OS-04-02'], 1)}) ÷ 3 = {pct(heat, 1)}"),
            ("恐慌合成", f"(跌停占比分位 {pct(pr['OS-04-02'], 1)} + (1 − 涨停占比分位) {pct(1 - pr['OS-13-02'], 1)} + 换手率分位 {pct(pr['MS-18-01'], 1)}) ÷ 3 = {pct(panic, 1)}"),
            ("原始值", f"涨停家数占比 {pct(ir['OS-13-02'], 2)}（OS-13-02），跌停家数占比 {pct(ir['OS-04-02'], 2)}（OS-04-02），全市场换手率 {pct(ir['MS-18-01'], 2)}（MS-18-01）"),
            ("分位窗口", f"涨跌停 {W['OS-13-02']} 日，换手率 {W['MS-18-01']} 日")]),
    }
    return [iv_item(ctx) if key == "iv" else dict(k=key, name=name) | own[key] for key, name in TEMP_ITEMS.items()]


def warned(ctx: Ctx) -> dict[str, str]:
    """{锚点: 预警名}：模型给的关键预警里，落在本页某一行上的（同总览预警链过来的位置）。"""
    return {warn_href(w)[1:]: w for w in (ctx.r["warnings"] or "").split("；") if w}


def _warn(text: str, why: str | None) -> str:
    return f'<span class="si-wn">{icon("alert")}{text}<span class="sr">，预警：{E(why)}</span></span>' if why else text


# ---------------------------------------------------------------------- A / B：点到平均分的距离
class Axis:
    """一个分数的尺：范围、档界、退出线、平均分在哪，数怎么写。"""

    def __init__(self, ctx: Ctx, dim: str):
        self.tr = tr = dim == "trend"
        self.dim, self.lo, self.hi = dim, -1.0 if tr else 0.0, 1.0
        self.bands = ctx.p["trend" if tr else "temperature"]["bands"]
        self.lvl, self.mean = int(ctx.r[f"{dim}_lvl"]), float(ctx.r[dim])
        self.exit = exit_line(ctx.p, dim, self.lvl)
        self.names = TREND_NAME if tr else TEMP_NAME
        self.ref = [0] if tr else list(self.bands)   # 子项小线里的参考虚线：趋势画 0，分位画档界

    def pos(self, x: float) -> float:
        return (min(max(x, self.lo), self.hi) - self.lo) / (self.hi - self.lo) * 100

    def total(self, v) -> str:
        return num(v, 2, self.tr)

    def item(self, v) -> str:   # 趋势子项是 −1 ~ +1 的打分，温度子项本身就是分位
        return num(v, 2, True) if self.tr else pct(v, 1)

    @property
    def style(self) -> str:
        out = [f"--g1:{self.pos(self.bands[0]):.2f}%", f"--g2:{self.pos(self.bands[1]):.2f}%", f"--m:{self.pos(self.mean):.2f}%"]
        return ";".join(out + ([f"--e:{self.pos(self.exit):.2f}%"] if self.exit is not None else []))


def drift(ctx: Ctx, items: list[dict], ax: Axis) -> tuple[list[str], list[str]]:
    """(拉高平均分的, 拉低平均分的)：离平均分最远的排在前面；缺数据的不计，和平均分写出来一样的不列。"""
    d = [(float(ctx.r[it["k"]]) - ax.mean, it["name"]) for it in items if not isnan(ctx.r[it["k"]])]
    up = [n for x, n in sorted(d, key=lambda t: -t[0]) if x >= EVEN]
    return up, [n for x, n in sorted(d, key=lambda t: t[0]) if x <= -EVEN]


def _lines(ctx: Ctx, col: str, ax: Axis, name: str, lines, fmtv) -> tuple[str, str]:
    """(行内近 60 日的小线, 展开后近 250 日的大线)。纵轴固定为取值范围，各行可以直接比。只画模型输出里这一列的历史，不另算任何东西。"""
    s = ctx.o[col]
    small = spark_svg(s.tail(N_SMALL), lines, 96, 24, lo=ax.lo, hi=ax.hi, cls="si-sp")
    big = s.tail(N_BIG)
    ok = big.dropna()
    if len(ok) < 2:
        return small, ""
    hi, lo = f"最高 {fmtv(float(ok.max()))}", f"最低 {fmtv(float(ok.min()))}"
    aria = f"近 {len(big)} 个交易日的{name}：{hi}（{ok.idxmax().date()}），{lo}（{ok.idxmin().date()}），截止日 {fmtv(float(ok.iloc[-1]))}。"
    cap = (f'<figcaption class="b-cap">近 {len(big)} 个交易日的{name}，{big.index[0].date()} ~ {big.index[-1].date()}；{hi}（{ok.idxmax().strftime("%m-%d")}），'
           f'{lo}（{ok.idxmin().strftime("%m-%d")}）；纵轴 {fmtv(ax.lo)} ~ {fmtv(ax.hi)}，虚线为' + ("档界" if len(lines) > 1 else " 0") + "</figcaption>")
    return small, f'<figure class="si-big">{spark_svg(big, lines, 620, 84, aria, lo=ax.lo, hi=ax.hi)}{cap}</figure>'


def item_row(ctx: Ctx, it: dict, ax: Axis, warns: dict) -> str:
    v, why = ctx.r[it["k"]], warns.get(it.get("rid"))
    ida = f' id="{it["rid"]}"' if it.get("rid") else ""
    dl = "".join(f"<div><dt>{E(k)}</dt><dd>{_lib_links(t) if k == '来源指标' else t}</dd></div>" for k, t in ([("预警", E(why))] if why else []) + it["more"])
    big = sp = ""
    if isnan(v):   # 缺的画斜纹，不画点，不当 0
        track, val = f'<span class="si-t na"><em>{it.get("gap", "无数据")} · 不计入</em></span>', "—"
    else:
        v = float(v)
        q, m = ax.pos(v), ax.pos(ax.mean)
        track = f'<span class="si-t"><i style="left:{min(q, m):.2f}%;width:{abs(q - m):.2f}%"></i><b style="left:{q:.2f}%"></b></span>'
        side = "，拉高" if v - ax.mean >= EVEN else "，拉低" if v - ax.mean <= -EVEN else ""
        val = _warn(ax.item(v), why) + (f'<span class="sr">{side}</span>' if side else "")
    if not it.get("gap"):
        sp, big = _lines(ctx, it["k"], ax, "子打分" if ax.tr else "分位", ax.ref, ax.item)
    raw = f'<small>{it["raw"]}</small>' if it["raw"] else ""
    return (f'<details class="b-row"{ida}><summary class="si-s"><span class="si-n">{E(it["name"])}{raw}</span>{track}<span class="si-v">{val}</span>'
            f'<span class="si-h">{sp}</span><span class="si-c">{icon("chevron")}</span></summary><div class="si-m">{big}<dl>{dl}</dl></div></details>')


def score(ctx: Ctx, dim: str, items: list[dict], warns: dict) -> str:
    """一个分数的整块：大字答案 → 拉高 / 拉低的几项 → 一项一行 → 平均分 → 刻度。"""
    r, p, o = ctx.r, ctx.p, ctx.o
    ax = Axis(ctx, dim)
    tr = ax.tr
    n_all = len(items)
    n_ok = n_all if tr else int(r["n_temp"])
    name, key, hid = ("趋势分", "A", "h-bt") if tr else ("温度分", "B", "h-bm")
    mark = (lambda k: trend_mark(k)) if tr else (lambda k: f'<i class="tp-d tp-{k}" aria-hidden="true"></i>')
    rule = ("五项 clip 子打分等权平均（方案 2.1）。" + ma_why(p)) if tr else "各项为 0–100% 分位，有效项等权平均（方案 3.1）。缺数据的项不计入，不按 0 处理。"
    tags = ma_tag(p) if tr else '<span class="tag-q">低置信</span>' if r["low_conf"] else ""
    how = f"{'五' if n_all == 5 else n_all}项等权平均" if tr else f"可用 {n_ok} / {n_all} 项等权平均"
    up, dn = drift(ctx, items, ax)
    pull = "".join(f'<div><dt>{t}</dt><dd>{"".join(f"<span>{E(x)}</span>" for x in xs) or "无"}</dd></div>' for t, xs in (("拉高", up), ("拉低", dn)))
    if not up and not dn:
        pull = "<div><dt>各项</dt><dd><span>都等于平均分</span></dd></div>"
    cnt = int(r[f"{dim}_cnt"])
    if cnt > 0:   # 分数已经越线、档还没换：写出候选和连续了几天，免得大字的分数和档位看着对不上
        k = p["trend" if tr else "temperature"]["confirm_days"]
        pull += f'<div><dt>候选</dt><dd><span>{ax.names[int(r[f"{dim}_cand"])]} 已连续 {cnt} / {k} 天</span></dd></div>'
    prev = float(o[dim].iloc[-2]) if len(o) > 1 else float("nan")
    g1, g2 = ax.pos(ax.bands[0]), ax.pos(ax.bands[1])
    zones = "".join(f'<span class="{"on" if k == ax.lvl else ""}" style="left:{(a + b) / 2:.2f}%">{mark(k)}{ax.names[k]}</span>' for k, a, b in ((0, 0, g1), (1, g1, g2), (2, g2, 100)))
    ticks = ([(0, "−1"), (g1, ax.total(ax.bands[0])), (50, "0"), (g2, ax.total(ax.bands[1])), (100, "+1")] if tr
             else [(0, "0"), (g1, ax.total(ax.bands[0])), (g2, ax.total(ax.bands[1])), (100, "1")])   # 刻度按分数写，和总览、状态平面同一把尺
    axis = "".join(f'<span style="left:{q:.2f}%">{t}</span>' for q, t in ticks)
    ek = f'<span class="si-ek"><i></i>退出线 {ax.total(ax.exit)}</span>' if ax.exit is not None else ""
    small, _ = _lines(ctx, dim, ax, name, list(ax.bands), ax.total)
    return f"""
    <section id="subitems-{dim}" class="si-sc" aria-labelledby="{hid}">
      <header class="hd"><h3 id="{hid}" class="st"><span class="si-k">{key}</span>{name}{tags}</h3>{tip(E(rule), f"{name}怎么算")}{_delta(ax.mean, prev)}</header>
      <div class="si-a"><p class="si-an"><b>{ax.total(ax.mean)}</b><span>{mark(ax.lvl)}{ax.names[ax.lvl]}</span></p><dl class="si-pl">{pull}</dl></div>
      <div class="si-b{" has-e" if ax.exit is not None else ""}" style="{ax.style}">
        <div class="si-s si-hd" aria-hidden="true"><span class="si-n">{"子项" if tr else "项"} · {"原始量" if tr else "原始值"}</span><span class="si-t">{zones}</span><span class="si-v">{"子打分" if tr else "分位"}</span><span class="si-h">近 {N_SMALL} 日</span><span class="si-c"></span></div>
        {"".join(item_row(ctx, it, ax, warns) for it in items)}
        <div class="si-s si-tot"><span class="si-n">{name}<small>{how}</small></span><span class="si-t"></span><span class="si-v">{ax.total(ax.mean)}</span><span class="si-h">{small}</span><span class="si-c"></span></div>
        <div class="si-s si-ax" aria-hidden="true"><span class="si-n">{ek}</span><span class="si-t">{axis}</span><span class="si-v"></span><span class="si-h"></span><span class="si-c"></span></div>
      </div>
    </section>"""


# ---------------------------------------------------------------------- C：离门槛多远
MARK = {"ok": ("满足", "check"), "no": ("不满足", ""), "na": ("缺数据", ""), "skip": ("跳过", "dash")}


def _mark(kind: str) -> str:
    say, ic = MARK[kind]
    return f'<span class="si-mk is-{kind}">{icon(ic) if ic else ""}<span class="sr">{say}</span></span>'


def _kind(x) -> str:
    return "skip" if isinstance(x, Leaf) and x.skip else {True: "ok", False: "no", None: "na"}[kleene(x)]


def rule_pos(rl: Rule, v: float) -> float:
    return (min(max(v, rl.lo), rl.hi) - rl.lo) / (rl.hi - rl.lo) * 100


def ruler(rl: Rule, ends: tuple | None = None) -> str:
    """一把短尺：淡色一段是满足的那一侧，竖线是门槛，点是当前值，横线是点到门槛的距离（有两个点时画到远的那个）。读屏读旁边的当前值和门槛。"""
    t = rule_pos(rl, rl.thr)
    a, b = (t, 100.0) if rl.above else (0.0, t)
    now = [rule_pos(rl, v) for v in rl.now if not isnan(v)]
    ends = rl.ends or ends
    ends = f"<small>{E(ends[0])}</small><small>{E(ends[1])}</small>" if ends else ""
    if len(now) < len(rl.now):
        return f'<span class="si-r na" aria-hidden="true">{ends}</span>'
    body = f'<i class="si-z" style="left:{a:.2f}%;width:{b - a:.2f}%"></i>'
    if rl.since and not isnan(rl.since[0]):   # 从高位回落：先画起点（小点）和起点的门槛，再连到现在
        s0, s1 = rule_pos(rl, rl.since[0]), rule_pos(rl, rl.since[1])
        body += f'<i class="si-g0" style="left:{s1:.2f}%"></i><i class="si-d" style="left:{min(s0, *now):.2f}%;width:{abs(s0 - now[0]):.2f}%"></i><b class="si-p0" style="left:{s0:.2f}%"></b>'
    far = max(now, key=lambda q: abs(q - t))
    body += f'<i class="si-d" style="left:{min(far, t):.2f}%;width:{abs(far - t):.2f}%"></i><i class="si-g" style="left:{t:.2f}%"></i>'
    return f'<span class="si-r" aria-hidden="true">{body}{"".join(f"""<b style="left:{q:.2f}%"></b>""" for q in now)}{ends}</span>'


_TAIL = re.compile(r"^(.*?)（([^（）]*)）$")


def leaf_html(x: Leaf, key: str, seen: set, warns: dict, ends: tuple | None = None) -> str:
    """一条条件：记号、名字（下面是指标编号，点开到三级指标）、尺、当前值、需要多少。"""
    m = _TAIL.match(x.label)
    name, sub = (m.group(1), m.group(2)) if m else (x.label, "")
    pre, _, rest = name.partition("：")
    if rest:   # 「点位高位代理：距250日高点回撤」：说明性的前半截放到下面一行
        name, sub = rest, f"{pre} · {sub}" if sub else pre
    code = re.search(r"(?:MS|OS)-\d{2}-\d{2}", sub)
    lid = f"lf-{key}-{code.group(0)}" if code else ""
    ida = f' id="{lid}"' if lid and lid not in seen else ""
    seen.add(lid)
    kind = _kind(x)
    val = f"<b>{_warn(E(x.value), warns.get(lid))}</b>"
    if kind == "na":
        val = '<em class="tag-q">缺数据</em>' + (val if x.value != "—" else "")
    return (f'<li class="lf si-lf is-{kind}"{ida}>{_mark(kind)}<span class="si-ln"><span>{E(name)}{tip(E(x.note), "这一条的说明") if x.note else ""}</span>'
            + (f"<small>{_lib_links(E(sub))}</small>" if sub else "") + "</span>"
            + (ruler(x.rule, ends) if x.rule else "") + f'<span class="si-lv">{val}<small>需 {E(x.need)}</small></span></li>')


def _tally(node: Node) -> str:
    its = [x for x in node.items if not (isinstance(x, Leaf) and x.skip)]
    return f'{"全部满足" if node.op == "AND" else "任一满足"} <b>{sum(1 for x in its if kleene(x) is True)} / {len(its)}</b>'


def node_html(node: Node, key: str, seen: set, warns: dict, cols: bool = False) -> str:
    """一组条件：左边一道括线把同一组的串起来。嵌在里面的「任一满足」本身也是一条，满足与否的记号写在它那一行。"""
    lis = [leaf_html(x, key, seen, warns, ("0", "100%") if cols else None) if isinstance(x, Leaf) else
           f'<li class="si-sub is-{_kind(x)}"><p class="si-op">{_mark(_kind(x))}<span>{_tally(x)}</span></p>{node_html(x, key, seen, warns)}</li>' for x in node.items]
    style = f' style="--n:{(len(lis) + 1) // 2}"' if cols else ""
    return f'<ul class="si-ls si-{node.op.lower()}{" si-2" if cols else ""}"{style}>{"".join(lis)}</ul>'


def _verdict(g: dict) -> str:
    """组结论：文字取 group_result，括号里的缘由另起一小段。"""
    cls, word = group_result(g)
    main, _, rest = word.partition("（")
    if rest:
        rest = rest.replace("）· ", " · ").rstrip("）")
    tone = {"hot_ovr": " si-heat", "pan_ovr": " si-hot"}.get(g["key"], "") if cls == "ok" else ""   # 触发了才上色：过热杏橙、恐慌荧光黄
    return (f"<small>{E(rest)}</small>" if rest else "") + f'<b class="si-w is-{cls}{tone}">{E(main)}</b>'


def group_html(g: dict, warns: dict) -> str:
    cols = g["key"] == "repair"   # 底部修复通栏，条件分两列排；尺的两端写在各自下面
    tgt = f'<span class="si-tg">→ {label(g["target"])}</span>' if g["target"] else ""
    pctl = not cols and any(isinstance(x, Leaf) and x.rule and not x.rule.ends for x in g["node"].items)   # 有 0–100% 的尺，表头写一次两端
    ends = '<span class="si-r0" aria-hidden="true"><i>0</i><i>100%</i></span>' if pctl else ""
    return (f'<article class="cg si-g1{"" if g["applies"] else " off"}" aria-labelledby="cg-{g["key"]}"><header>'
            f'<h5 id="cg-{g["key"]}">{E(g["title"])}</h5>{tgt}{tip(E(g["effect"]), "触发后会怎样")}{tbd(g["key"])}<span class="si-vd">{_verdict(g)}</span></header>'
            f'<div class="si-op si-top"><span>{_tally(g["node"])}</span>{ends}</div>{node_html(g["node"], g["key"], set(), warns, cols)}</article>')


def confirm_html(ctx: Ctx, warns: dict) -> str:
    """过热、恐慌两侧左右对照（override 对 override、二次确认对二次确认），今天那一格所在的一侧在左；底部修复通栏。"""
    groups = {g["key"]: g for g in confirm_groups(ctx)}
    sides = [("过热一侧", "决定 ③ 是否用语义名「过热冲顶」", ("hot_ovr", "hot_cf")), ("恐慌一侧", "决定 ⑨ 是否用语义名「恐慌出清」", ("pan_ovr", "pan_aux"))]
    if ctx.c == 9:
        sides.reverse()
    sides.append(("底部修复", "⑨ 之后的过渡标记", ("repair",)))
    out = "".join(f'<section class="si-side"><h4>{E(t)}<span>{E(sub)}</span></h4>{"".join(group_html(groups.pop(k), warns) for k in keys)}</section>' for t, sub, keys in sides)
    assert not groups, f"未展示的条件组：{list(groups)}"
    return f'<div class="si-cs">{out}</div>'


def view(ctx: Ctx, asof) -> str:
    warns = warned(ctx)
    key = "".join(f"<span>{_mark(k)}{MARK[k][0]}</span>" for k in ("ok", "no"))
    note = ("按方案 3.3 与第六章原样列出判断逻辑。每条给出当前值、阈值和判定；组结论取模型输出。模型把缺数据当作不满足。"
            "尺子上竖线是门槛，点是当前值，淡色一段是满足的那一侧。没有写两端的尺是 0–100%；回撤、几日变化、斜率的尺，两端是它们历史上的最低和最高。")
    return (f'<section id="subitems" class="view" aria-labelledby="h-subitems" data-title="指标拆解">'
            + view_header("subitems", "", "指标拆解", "", asof) + f"""
  <nav class="si-nav" aria-label="本页分区"><div class="seg seg-links"><a href="#subitems-trend"><b>A</b>趋势分<i aria-hidden="true">{num(ctx.r["trend"], 2, True)}</i></a><a href="#subitems-temp"><b>B</b>温度分<i aria-hidden="true">{num(ctx.r["temp"], 2)}</i></a><a href="#subitems-confirm"><b>C</b>二次确认与特殊状态</a></div></nav>
  <div class="si-ab">{score(ctx, "trend", trend_items(ctx), warns)}{score(ctx, "temp", temp_items(ctx), warns)}
  </div>
  <section id="subitems-confirm" class="si-c3" aria-labelledby="h-bc">
    <header class="hd"><h3 id="h-bc" class="st"><span class="si-k">C</span>二次确认与特殊状态<span class="tag-q">缺数据按不满足</span></h3>{tip(E(note), "这一节怎么读")}
      <p class="si-key">{key}<span><i class="si-kg"></i>门槛</span><span><i class="si-kz"></i>满足的一侧</span></p></header>
    {confirm_html(ctx, warns)}
  </section>
</section>""")
