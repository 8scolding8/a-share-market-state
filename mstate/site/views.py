"""「市场状态」一块的六个视图：01 市场总览、02 历史时间线、03 依据与验证（状态矩阵、指标拆解、模型验证、方法与数据）。
导航分四块（用户 12-09）：市场状态、超跌分级、三级指标、低频信号；结构见 sections()。

所有数字都取自模型输出（out）、指标（ind）、分位（pct）、评估（ev）、数据说明（info）和方案参数（p），不写死。
语义名、确认与否一律取模型输出；本文件只负责呈现。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from ..model import CIRCLED, IV_CODES, ORIGINAL_TREND, SEMANTIC, _near, br_slope_cols, label, slope_code, trend_cols, trend_spec
from .charts import TEMP_NAME, TREND_NAME, yes
from .fmt import E, isnan, num, pct, pp, tip
from .icons import icon
from .logic import Leaf, Node, Rule, gt, kleene, strict
from .mainchart import frame as mc_frame, full_buttons as mc_full, range_buttons as mc_ranges, static_svg as mc_static
from . import overview as OV, timeline_page as TP
from .plane import state_plane
from .timeline_page import readout_html

REPO_URL = "https://github.com/8scolding8/a-share-market-state"

# 导航分四块（用户 12-09：「目录太乱」）：市场状态（01 市场总览、02 历史时间线、03 依据与验证）、超跌分级、三级指标、低频信号。
# 只有市场状态里的 01–03 编号；03 组里的四页和其余三块只写名字（用户 12-09 选）。页面地址（#today、#grid …）不变，旧链接照样能用
VIEWS = [  # (id, 编号, 标题, 短名, 图标)，按导航顺序
    ("today", "01", "市场总览", "总览", "overview"),
    ("timeline", "02", "历史时间线", "时间线", "timeline"),
    ("grid", "", "状态矩阵", "矩阵", "matrix"),
    ("subitems", "", "指标拆解", "拆解", "breakdown"),
    ("eval", "", "模型验证", "验证", "validate"),
    ("method", "", "方法与数据", "方法", "method"),
]
STATE = ("state", "市场状态", "matrix")   # 第一块：id、名字、图标
BASIS = ("basis", "03", "依据与验证", "folder", ("grid", "subitems", "eval", "method"))   # 03 组：id、编号、名字（用户 12-09 选）、图标、组里的页
LIB_VIEW = ("lib", "三级指标", "指标", "library")   # 有指标库结果（derived/lib_*）时才加这一页（12-08 经理要求并入旧看板的指标页）

# 每页只回答一个问题（用户 12-09：看板给谁看、怎么看要明确）。页头和「怎么看」导览共用这一份，只在这里改
VIEW_Q = {
    "today": "今天在哪一格，确认了吗？",
    "grid": "九格各占多少时间，之后怎么走？",
    "timeline": "过去每一天在哪一格？",
    "subitems": "今天的趋势分和温度分是怎么算出来的？",
    "eval": "这套分法在历史上分得开吗？",
    "method": "公式、阈值和数据来源是什么？",
    "oversold": "截止日到了框架超跌分级的几级？（0–3 级）",   # 用户 12-09 定用截止日问法（超跌会话转达）
    "lib": "每个指标处在什么分位，哪些到了极端？",
    "lowfreq": "哪些低频信号历史上期望更高，现在到位了几条？",   # 低频信号会话 12-09 建议的问法
}

GOAL = "一分钟内说出：今天全市场在 3×3 的哪一格、确认没有；截止日到了超跌分级的几级；哪些指标到了历史极端。"


def sections(views) -> list:
    """导航的四块（用户 12-09）：[(块 id, 块名, 图标, [项])]。项是视图 (id, 编号, 标题, 短名, 图标)，或 03 组 ("group", BASIS, [视图])。
    市场状态放 01 总览、02 时间线、03 依据与验证；超跌分级、三级指标、低频信号每块一页，有数据才出现。views：build_site 排好的页。"""
    by = {v[0]: v for v in views}
    out = [(STATE[0], STATE[1], STATE[2], [by["today"], by["timeline"], ("group", BASIS, [by[k] for k in BASIS[4]])])]
    out += [(by[k][0], by[k][2], by[k][4], [by[k]]) for k in ("oversold", "lib", "lowfreq") if k in by]
    return out


def guide_html(views) -> str:
    """「怎么看」导览，版面在 evalm_page.guide。"""
    from .evalm_page import guide   # 那个模块引用本文件里的取数函数，放在函数里免得循环引用
    return guide(views)


# 「指标拆解」里「来源指标」写到的编号，有指标库时链到三级指标页对应的一行（用户 12-08 定：指标拆解保持表格，每行加跳转）
_LIB_CODES: set = set()
_CODE_LINK = re.compile(r"\b((?:MS|OS)-\d{2}-\d{2})\b")


def set_lib_links(codes) -> None:
    _LIB_CODES.clear()
    _LIB_CODES.update(codes)


def _lib_links(text: str) -> str:
    if not _LIB_CODES:
        return text
    return _CODE_LINK.sub(lambda m: f'<a class="lk" href="#lib/{m.group(1)}">{m.group(1)}</a>' if m.group(1) in _LIB_CODES else m.group(1), text)


@dataclass
class Ctx:
    out: pd.DataFrame
    o: pd.DataFrame
    ind: pd.DataFrame
    pct: pd.DataFrame
    ev: dict
    info: dict
    p: dict

    @property
    def r(self):
        return self.o.iloc[-1]

    @property
    def t(self):
        return self.o.index[-1]

    @property
    def c(self) -> int:
        return int(self.r["cell"])

    @property
    def ir(self):
        return self.ind.loc[self.t]

    @property
    def pr(self):
        return self.pct.loc[self.t]


def make_ctx(out, ind, pct_df, ev, info, p) -> Ctx:
    # 12-09 分四块以前生成的 derived/info.json，来源说明写的是「与 08 页三级指标库同一份」：显示时改成库名
    # （直接调 build_site 的测试也走这里；python -m mstate site 在读 info.json 时已改过一遍，再改不变）
    from ..bridge import fix_old_sources
    info = fix_old_sources(info)
    return Ctx(out, out.dropna(subset=["cell"]), ind, pct_df, ev, info, p)


# ---------------------------------------------------------------------- 小组件
def view_header(vid, n, title, desc, asof) -> str:
    """页头：编号、标题、本页回答的问题（VIEW_Q）、截至日期。desc 只在 VIEW_Q 没有这一页时才用。
    原来每页一段功能描述和「一次性快照，不自动更新」：描述换成一句问题，更新方式只在页脚留一处（用户 12-09：删掉不必要的描述；12-22 起自动更新）。
    编号（用户 12-09 分四块后）：01、02 照写；03 组里的页写「03 依据与验证 /」；n 为空（超跌分级、三级指标、低频信号）时不写。"""
    q = E(VIEW_Q[vid]) if vid in VIEW_Q else desc
    if vid in BASIS[4]:
        n = f'{BASIS[1]} {BASIS[2]}<span class="vh-sl" aria-hidden="true">/</span>'
    num = f'<span class="vh-n">{n}</span>' if n else ""
    return (f'<header class="vh"><div class="vh-t">{num}<h2 id="h-{vid}" tabindex="-1">{title}</h2></div>'
            f'<p class="vh-d">{q}</p>'
            f'<p class="vh-m">{icon("calendar")}截至 <b>{asof}</b></p></header>')


def pill(kind: str, text: str) -> str:
    ic = {"ok": icon("check"), "wait": icon("pending"), "na": icon("dash"), "alert": icon("alert")}.get(kind, "")
    return f'<span class="pill pill-{kind}">{ic}{E(text)}</span>'


def state_mark(ok, skip=False) -> str:
    if skip:
        return f'<span class="cs cs-skip">{icon("dash")}<span>跳过</span></span>'
    if ok is None:
        return f'<span class="cs cs-na">{icon("dash")}<span>缺数据</span></span>'
    return (f'<span class="cs cs-ok">{icon("check")}<span>满足</span></span>' if ok
            else f'<span class="cs cs-no">{icon("x")}<span>不满足</span></span>')


def semantic_status(ctx: Ctx):
    """(pill 类型, pill 文字, 一句话)。全部取模型输出。"""
    r, c = ctx.r, ctx.c
    if r["override"]:
        return ("ok", f"{r['override']} override",
                f"由方案 3.3 override 跨格判定为「{r['semantic']}」，网格本身为 {label(int(r['cell_base']))}")
    if c in (3, 9):
        if r["confirmed"]:
            return "ok", "已确认", f"语义名「{SEMANTIC[c]}」经方案 3.3 二次确认生效"
        return "wait", "未确认", f"未通过方案 3.3 二次确认，按中性名显示；确认后语义名为「{SEMANTIC[c]}」"
    return "plain", "语义名", f"语义名「{r['semantic']}」"


def pending(ctx: Ctx) -> list[str]:
    r, p = ctx.r, ctx.p
    out = []
    if r["trend_cnt"] > 0:
        out.append(f"趋势候选「{TREND_NAME[int(r['trend_cand'])]}」已连续 {int(r['trend_cnt'])} / {p['trend']['confirm_days']} 天")
    if r["temp_cnt"] > 0:
        out.append(f"温度候选「{TEMP_NAME[int(r['temp_cand'])]}」已连续 {int(r['temp_cnt'])} / {p['temperature']['confirm_days']} 天")
    return out


def missing_inputs(ctx: Ctx) -> list[str]:
    """今日用到的输入里缺数据的（由 NaN 推出）。"""
    ir, pr, r = ctx.ir, ctx.pr, ctx.r
    pb_rise = float(ctx.ind["OS-04-03"].diff(ctx.p["override"]["aux_pb_days"]).loc[ctx.t])
    tc, (n, _, mom) = trend_cols(ctx.p), trend_spec(ctx.p)
    items = [(f"加权全A相对{n}日线", ir[tc["wa_ma"]]), (f"等权全A相对{n}日线", ir[tc["ew_ma"]]), (f"{n}日线斜率", r["slope_mean"]),
             (f"站上{n}日线占比", ir[tc["breadth"]]), ("动量分位", r["mom_pct"]), ("RV 分位", pr["MS-10-01"]),
             ("平均相关性分位", pr["MS-11-01"]), ("涨停占比分位", pr["OS-13-02"]), ("跌停占比分位", pr["OS-04-02"]),
             ("换手率分位", pr["MS-18-01"]), ("全A PE 分位", pr["MS-27-01"]), ("加权−等权背离分位", pr["MS-04-01"]),
             ("A/D 背离", ir["MS-08-03"]), ("破净率分位", pr["OS-04-03"]), ("破净率 5 日变化", pb_rise),
             ("距250日高点回撤", ir["OS-01-09"]), ("站上20日线占比", ir["MS-05-01"])]
    if uses_iv(ctx):
        items.append(("IV 分位", r["iv"]))
    return [k for k, v in items if v is None or isnan(float(v))]


MA_WHY = ("经理 12-09 通知：方案原文的 60 日线滞后太多，趋势分改用 20 日线。用户 12-09 定：五项全部用 20 日，"
          "斜率取 20 日线的 5 日变化率，动量取 20 日涨跌幅；先看效果再决定改不改 P0-1。"
          "底部修复的斜率条件和「模型验证」页「单用 60 日线」基准照原文不变。")


def _ma_changed(p: dict) -> bool:
    n, k, mom = trend_spec(p)
    return (n, k, mom) != (ORIGINAL_TREND["ma"], ORIGINAL_TREND["slope_lag"], ORIGINAL_TREND["mom"])


def ma_tag(p: dict) -> str:
    """趋势分均线长度和方案原文不同时，在趋势分旁边挂一个短标签（原委写进同一行「趋势分怎么算」的提示）。"""
    if not _ma_changed(p):
        return ""
    return f' <span class="tag-q">{trend_spec(p)[0]} 日线 · 原文 {ORIGINAL_TREND["ma"]} 日</span>'


def ma_why(p: dict) -> str:
    return (" " + MA_WHY) if _ma_changed(p) else ""


def trend_rule(p: dict) -> str:
    """「方法与数据」页规则里的趋势分口径（均线长度、斜率、动量），与方案原文不同时写明出处。"""
    n, k, mom = trend_spec(p)
    o = ORIGINAL_TREND
    now = f"均线 {n} 日，斜率取 {n} 日线的 {k} 日变化率，动量取 {'、'.join(map(str, mom))} 日涨跌幅分位"
    if (n, k, mom) == (o["ma"], o["slope_lag"], o["mom"]):
        return now
    return (now + f"（方案原文 {o['ma']} 日线、{o['slope_lag']} 日变化率、{'、'.join(map(str, o['mom']))} 日动量；"
            f"经理 12-09 通知改 {n} 日线，斜率和动量的取法用户 12-09 定，映射常数照原文；"
            f"{n} 日线斜率 P0-1 里没有，记作 {slope_code('WA', n, k)}、{slope_code('EW', n, k)}）")


def uses_iv(ctx: Ctx) -> bool:
    """温度分用了期权 IV（params 的 use_iv 打开，且分位表里有 MS-15 的列；用户 12-09 要求接入）。"""
    return bool(ctx.p["temperature"].get("use_iv")) and any(c in ctx.pr.index for c in IV_CODES)


def iv_avail(ctx: Ctx) -> list[str]:
    """截止日已出分位的 IV 品种。"""
    return [c for c in IV_CODES if c in ctx.pr.index and not isnan(float(ctx.pr[c]))]


IV_NAME = {"MS-15-01": "300ETF", "MS-15-02": "50ETF", "MS-15-04": "500ETF"}


def iv_starts(ctx: Ctx) -> str:
    """各 IV 品种第一天有数值、第一天有分位（从数据里取，不写死）。"""
    out = []
    for c in IV_CODES:
        if c in ctx.pct and c in ctx.ind:
            v0, p0 = ctx.ind[c].first_valid_index(), ctx.pct[c].first_valid_index()
            if v0 is not None:
                out.append(f"{IV_NAME[c]} {v0.date()} 起有数值、{p0.date() if p0 is not None else '—'} 起有分位")
    return "；".join(out)


def iv_fall_leaf(ctx: Ctx) -> Leaf:
    """第六章「IV 分位均值连续 n 日下降」：与 model.run 的 iv_cond 同一算法（n 个日差都 < 0，缺数据按不满足）。"""
    n = ctx.p["bottom_repair"]["iv_fall_days"]
    label_ = f"IV 分位均值连续 {n} 日下降"
    if not uses_iv(ctx):
        return Leaf(label_, "未接入", "方案条件", None, skip=True, note="IV 未接入，按方案缺项规则跳过")
    win = ctx.out["iv"].loc[: ctx.t].tail(n + 1)
    shown = " → ".join(pct(v) for v in win)
    ok = None if len(win) < n + 1 or win.isna().any() else bool((win.diff().iloc[1:] < 0).all())
    return Leaf(label_, shown, f"连续 {n} 日下降", ok)


# ---------------------------------------------------------------------- 3.3 条件组（总览与指标拆解共用）
def _q(v, thr) -> Rule:
    """分位、占比类条件的尺：0–100%。"""
    return Rule(0.0, 1.0, float(thr), (float(v),))


def _hist_rule(series, thr, now, fmt, above=True) -> Rule | None:
    """自己有范围的条件（回撤、几日变化、斜率）的尺：两端是这些数历史上的最低和最高（到截止日为止），从数据里取。"""
    ok = pd.concat(series).dropna()
    if ok.empty or not float(ok.min()) < float(ok.max()):
        return None
    lo, hi = min(float(ok.min()), float(thr)), max(float(ok.max()), float(thr))
    return Rule(lo, hi, float(thr), tuple(float(x) for x in now), above, (fmt(lo), fmt(hi)))


def confirm_groups(ctx: Ctx) -> list[dict]:
    r, ir, pr, p, c = ctx.r, ctx.ir, ctx.pr, ctx.p, ctx.c
    ov, br = p["override"], p["bottom_repair"]
    past = ctx.ind.loc[: ctx.t]
    pb_ch = past["OS-04-03"].diff(ov["aux_pb_days"])
    pb_rise = float(pb_ch.loc[ctx.t])
    ad = ir["MS-08-03"]
    lvl = int(r["trend_lvl"])
    groups = []

    hot = Node("AND", [
        Leaf("全A PE（TTM）分位（MS-27-01）", pct(pr["MS-27-01"]), f"> {pct(ov['hot_pe_pct'], 0)}", gt(pr["MS-27-01"], ov["hot_pe_pct"]), rule=_q(pr["MS-27-01"], ov["hot_pe_pct"])),
        Leaf("热合成（涨停、换手、1 − 跌停 三个分位均值）", pct(r["heat"]), f"> {pct(ov['hot_heat'], 0)}", gt(r["heat"], ov["hot_heat"]), rule=_q(r["heat"], ov["hot_heat"])),
        Node("OR", [
            Leaf("趋势档为上行", TREND_NAME[lvl], "= 上行", lvl == 2),
            Leaf("加权−等权20日收益差分位（MS-04-01）", pct(pr["MS-04-01"]), f"> {pct(ov['hot_div_pct'], 0)}", gt(pr["MS-04-01"], ov["hot_div_pct"]), rule=_q(pr["MS-04-01"], ov["hot_div_pct"]),
                 note="总览预警「加权−等权背离」看的就是这一条：加权全A 20 日收益减等权全A 20 日收益，取分位。它是过热 override 的三个可选条件之一。"),
            Leaf("A/D 线与指数背离（MS-08-03）", num(ad, 0), "= −1（顶背离）", None if isnan(float(ad)) else bool(ad == -1),
                 note="总览预警「A/D 线顶背离」看的就是这一条，同为过热 override 的三个可选条件之一。"),
        ]),
    ])
    groups.append(dict(key="hot_ovr", title="过热 override", target=3, kind="override",
                       effect="触发后当日直接记为 ③，语义名「过热冲顶」；跨格生效，不经连续确认。",
                       applies=True, node=hot, model=r["override"] == "过热"))

    hot_cf = Node("AND", [
        Leaf("点位高位代理：距250日高点回撤（OS-01-09）", pct(ir["OS-01-09"]), f"> {pct(ov['high_dd'], 0, True)}", gt(ir["OS-01-09"], ov["high_dd"]),
             rule=_hist_rule([past["OS-01-09"]], ov["high_dd"], [ir["OS-01-09"]], pct)),
        Leaf("全A PE（TTM）分位（MS-27-01）", pct(pr["MS-27-01"]), f"> {pct(ov['hot_pe_pct'], 0)}", gt(pr["MS-27-01"], ov["hot_pe_pct"]), rule=_q(pr["MS-27-01"], ov["hot_pe_pct"])),
    ])
    app = c == 3 and not r["override"]
    groups.append(dict(key="hot_cf", title="过热冲顶二次确认", target=3, kind="confirm",
                       effect="③ 没有触发过热 override 时，两条同时满足才用语义名「过热冲顶」。",
                       applies=app, node=hot_cf,
                       model=bool(r["confirmed"]) if app else bool(r["high_pos"] and gt(pr["MS-27-01"], ov["hot_pe_pct"]))))

    pan = Node("AND", [
        Leaf("跌停家数占比分位（OS-04-02）", pct(pr["OS-04-02"]), f"> {pct(ov['panic_dn_pct'], 0)}", gt(pr["OS-04-02"], ov["panic_dn_pct"]), rule=_q(pr["OS-04-02"], ov["panic_dn_pct"])),
        Leaf("平均相关性分位（MS-11-01）", pct(pr["MS-11-01"]), f"> {pct(ov['panic_corr_pct'], 0)}", gt(pr["MS-11-01"], ov["panic_corr_pct"]), rule=_q(pr["MS-11-01"], ov["panic_corr_pct"])),
    ])
    groups.append(dict(key="pan_ovr", title="恐慌 override", target=9, kind="override",
                       effect="触发后当日直接记为 ⑨，语义名「恐慌出清」；跨格生效，不经连续确认（同日过热 override 优先）。",
                       applies=True, node=pan, model=bool(r["panic_ovr"])))

    aux = Node("AND", [
        Leaf("破净率分位（OS-04-03）", pct(pr["OS-04-03"]), f"> {pct(ov['aux_pb_pct'], 0)}", gt(pr["OS-04-03"], ov["aux_pb_pct"]), rule=_q(pr["OS-04-03"], ov["aux_pb_pct"])),
        Leaf(f"破净率 {ov['aux_pb_days']} 日变化", pp(pb_rise), f"> +{num(ov['aux_pb_rise'] * 100, 0)} 个百分点", gt(pb_rise, ov["aux_pb_rise"]),
             rule=_hist_rule([pb_ch], ov["aux_pb_rise"], [pb_rise], lambda v: num(v * 100, 1, True))),
    ])
    app = c == 9 and not r["override"]
    groups.append(dict(key="pan_aux", title="恐慌辅助确认", target=9, kind="confirm",
                       effect="⑨ 没有触发恐慌 override 时，两条同时满足才用语义名「恐慌出清」。",
                       applies=app, node=aux, model=bool(r["panic_aux"])))

    # 底部修复（第六章）的开始条件
    rv = ctx.out["rv"]
    rv_prev = rv.shift(1).rolling(br["rv_days"], min_periods=1).max().loc[ctx.t]
    ewm = ctx.ind["EW_MIN5"]
    ew_now, ew_then = ewm.loc[ctx.t], ewm.shift(br["ew_low_days"]).loc[ctx.t]
    nine = ctx.o[(ctx.o["cell"] == 9) | (ctx.o["cell_base"] == 9)]
    last9 = str(nine.index[-1].date()) if len(nine) else "—"
    bs, bn = br_slope_cols(p), int(br.get("slope_ma", 60))   # 底部修复的斜率照原文看 60 日线（不随趋势分改 20 日）
    rep = Node("AND", [
        Leaf("趋势在下行档", TREND_NAME[lvl], "= 下行", lvl == 0),
        Leaf(f"近 {br['hot_lookback']} 个交易日内到过 ⑨", f"最近一次 {last9}", f"≤ {br['hot_lookback']} 个交易日前", bool(r["near_nine"])),
        Leaf("站上20日线占比（MS-05-01）", pct(r["breadth20"]), f"> {pct(br['breadth20_min'], 0)}", gt(r["breadth20"], br["breadth20_min"]), rule=_q(r["breadth20"], br["breadth20_min"])),
        Leaf(f"RV 分位 {br['rv_days']} 日内从高位回落", f"前 {br['rv_days']} 日最高 {pct(rv_prev)} · 当日 {pct(rv.loc[ctx.t])}",
             f"前者 > {pct(br['rv_from'], 0)} 且后者 < {pct(br['rv_to'], 0)}", None if isnan(float(rv.loc[ctx.t])) else bool(r["rv_cond"]),
             rule=Rule(0.0, 1.0, float(br["rv_to"]), (float(rv.loc[ctx.t]),), False, since=(float(rv_prev), float(br["rv_from"])))),
        Leaf("MIN(EW,5) 抬高", f"{num(ew_now, 1)} · {br['ew_low_days']} 日前 {num(ew_then, 1)}", f"当日 > {br['ew_low_days']} 日前",
             None if isnan(float(ew_now)) or isnan(float(ew_then)) else bool(r["ew_cond"])),
        Leaf(f"两条 {bn} 日线斜率（{bs[0]}、{bs[1]}）", f"加权 {pct(ir[bs[0]], 2, True)} · 等权 {pct(ir[bs[1]], 2, True)}", "都 < 0",
             None if isnan(float(ir[bs[0]])) or isnan(float(ir[bs[1]])) else bool(r["slope_neg"]),
             rule=_hist_rule([past[bs[0]], past[bs[1]]], 0.0, [ir[bs[0]], ir[bs[1]]], lambda v: pct(v, 1, True), above=False)),
        iv_fall_leaf(ctx),
    ])
    groups.append(dict(key="repair", title="底部修复开始条件", target=None, kind="repair",
                       effect=(f"⑨ 向 ④ / ⑤ 转换的过渡标记。之后趋势分 ≥ {num(p['trend']['enter']['down'], 2, True)} 且 {bn} 日线斜率均值 ≥ 0 时直接升为走平档；"
                               f"站上20日线占比跌回 < {pct(br['rollback_breadth20'], 0)}"
                               + (f" 或 IV 分位 > {pct(br['rollback_iv'], 0)}" if uses_iv(ctx) else "") + " 回退。"),
                       applies=lvl == 0 or bool(r["repair"]), node=rep, model=bool(r["repair"]), active=bool(r["repair"])))

    # 不适用的具体原因（截止日在哪一格、是否已由 override 判定），取模型输出
    for g in groups:
        if g["kind"] == "confirm" and not g["applies"]:
            g["na"] = (f"已由{r['override']} override 判定" if r["override"]
                       else f"截止日在 {CIRCLED[c - 1]}，不在 {CIRCLED[g['target'] - 1]}")

    # 展示与模型一致性核对：缺数据按不满足（模型口径）时，逐条判定的结论必须等于模型输出
    for g in groups:
        s = strict(g["node"])
        if g["key"] == "repair":
            if s and not g["model"]:
                raise ValueError("底部修复条件逐条判定为满足，但模型没有进入底部修复")
        elif g["key"] == "hot_cf" and not g["applies"]:
            pass  # 今日不适用，展示的是条件本身
        elif s != g["model"]:
            raise ValueError(f"{g['title']}：逐条判定 {s} 与模型输出 {g['model']} 不一致")
    return groups


def group_result(g) -> tuple[str, str]:
    """(class, 文字)。"""
    k = kleene(g["node"])
    if g["kind"] == "repair":
        if g.get("active"):
            return "ok", "进行中"
        if not g["applies"]:
            return "muted", "截止日不适用（趋势不在下行档）"
        return ("no", "未触发（含缺数据，模型按不满足处理）") if k is None else ("no", "未触发")
    if g["kind"] == "override":
        if g["model"]:
            return "ok", "已触发"
        return ("no", "未触发（含缺数据，模型按不满足处理）") if k is None else ("no", "未触发")
    if not g["applies"]:
        word = {True: "满足", False: "不满足", None: "缺数据"}[k]
        return "muted", f"截止日不适用（{g['na']}）· 条件本身{word}"
    if g["model"]:
        return "ok", "满足，语义名生效"
    return ("no", "不满足（含缺数据，模型按不满足处理）") if k is None else ("no", "不满足")


# ---------------------------------------------------------------------- 01 市场总览
def run_length(o, c) -> int:
    """截止日所在格已连续的交易日数。"""
    return int((o["cell"][::-1] == c).cumprod().sum())


def recent_confirms(ctx: Ctx, n: int = 20):
    """近 n 个交易日里，截止日所在格（③ / ⑨）经确认（含 override）的天数和最近一次日期。"""
    tail = ctx.o.tail(n)
    hit = tail[(tail["cell"] == ctx.c) & tail["confirmed"].map(yes)]
    return len(hit), (hit.index[-1] if len(hit) else None)


def conf_note(ctx: Ctx) -> str:
    """置信度的算法：页面上只留算式，「不是概率」等说明进提示。"""
    r, p = ctx.r, ctx.p
    dx, bx = _near(float(r["trend"]), tuple(p["trend"]["bands"]))
    dy, by = _near(float(r["temp"]), tuple(p["temperature"]["bands"]))
    dim, d = ("趋势分", dx) if dx <= dy else ("温度分", dy)
    long = (f"两维各看离最近的档界多远：趋势分距 {num(bx, 2, bx > 0)} 差 {num(dx, 3)}，温度分距 {num(by, 2)} 差 {num(dy, 3)}。"
            f"取近的那个（{dim}）÷ {num(p['confidence']['scale'], 2)}。不是概率，换档看退出线。")
    return f"{dim}距档界 {num(d, 3)} ÷ {num(p['confidence']['scale'], 2)}{tip(E(long), '置信度怎么算')}"


WARN_HREF = (("波动极端", "#si-rv"), ("相关性冲高", "#si-corr"), ("加权−等权背离", "#lf-hot_ovr-MS-04-01"), ("A/D", "#lf-hot_ovr-MS-08-03"),
             ("破净率快速上升", "#cg-pan_aux"), ("恐慌 override", "#cg-pan_ovr"), ("过热 override", "#cg-hot_ovr"))


def warn_href(w: str) -> str:
    """预警直接链到指标拆解里对应的那一行（子指标行或条件），落点高亮；其余（底部修复等事件）链到二次确认分区。"""
    return next((h for k, h in WARN_HREF if w.startswith(k)), "#subitems-confirm")


def warn_value(ctx: Ctx, w: str) -> str:
    """预警的当前值（取当日指标与分位）。"""
    r, pr = ctx.r, ctx.pr
    if w.startswith("波动极端"):
        return f"当前 {pct(r['rv'], 1)}"
    if w.startswith("相关性冲高"):
        return f"当前 {pct(r['corr'], 1)}"
    if w.startswith("加权−等权背离"):
        return f"当前 {pct(pr['MS-04-01'], 1)}"
    if w.startswith("破净率快速上升"):
        rise = float(ctx.ind["OS-04-03"].diff(ctx.p["override"]["aux_pb_days"]).loc[ctx.t])
        return f"分位 {pct(pr['OS-04-03'], 1)}，{ctx.p['override']['aux_pb_days']} 日 {pp(rise)}"
    return ""


def short(lbl: str) -> str:
    return lbl.split("（")[0]


def warn_link(w: str) -> str:
    """预警整条是一个链接（好点），下划线只画在名字下面，不拖到全角括号外。"""
    name, sep, rest = w.partition("（")
    return f'<a href="{warn_href(w)}"><span class="wn">{E(name)}</span>' + (E(sep + rest) if sep else "") + "</a>"


SMALL_TAG = '<span class="tag-q">样本少</span>'


def small_groups(sem) -> set:
    """「样本少」的分组：③ / ⑨ 各自两组里天数较少的一组，以及只有 1 段的分组。只看样本量，不另设阈值。"""
    out = set()
    for ch in (CIRCLED[2], CIRCLED[8]):
        grp = [g for g in sem if g["group"].startswith(ch)]
        if len(grp) > 1:
            out.add(min(grp, key=lambda g: g["days"])["group"])
    return out | {g["group"] for g in sem if str(g.get("episodes", "")).isdigit() and int(g["episodes"]) <= 1}


REV_EPS = 5e-4  # 与收益着色的“持平”阈值相同：两段都超过它才算方向相反


def reversed_sign(x, y) -> bool:
    """前段与后段的同一收益方向相反（两段都超过 ±REV_EPS）。"""
    return not (isnan(x) or isnan(y)) and abs(x) >= REV_EPS and abs(y) >= REV_EPS and (x > 0) != (y > 0)


TBD_ITEM = {"pan_aux": 1, "hot_cf": 1, "repair": 3}  # 方法页「待经理确认」清单里的条目号（与 README 同号）


def tbd(key: str) -> str:
    n = TBD_ITEM.get(key)
    return f'<a class="tag-tbd" href="#tbd-{n}" aria-label="口径待确认，见待确认清单第 {n} 条">口径待确认</a>' if n else ""


def wa_start(ctx: Ctx):
    """加权全A 数据的第一天（取指标表里 WA 的第一个有效值）。"""
    return ctx.ind["WA"].first_valid_index().date()


def years(period) -> float:
    """区间长度（年），按自然日 ÷ 365.25，保留到 0.5 年。"""
    import pandas as pd
    d = (pd.Timestamp(period[1]) - pd.Timestamp(period[0])).days / 365.25
    return round(d * 2) / 2


def main_keys(main: dict | None, extra=()) -> list[str]:
    """主图这一页能勾的项：超跌分级、股债性价比要有数据（mstate.site.payload.main_cols）才给。"""
    main = main or {}
    return ["ew", "trend", "temp", "evt"] + list(extra) + [k for k in ("ovs", "erp") if k in main]


# 主图的操作说明（读屏从图的 aria-describedby 读到；看得见的人点区间按钮旁的 ⓘ）
MAIN_OPS = ("鼠标移到图上看每日读数，点一下固定某天，再点或按 Esc 解除；拖动平移，Ctrl + 滚轮缩放，拖底部滑块选区间，"
            "也可以点上方的时间段按钮，或在「从 … 到 …」里填起止日期。"
            "键盘聚焦图后：← → 逐日，Shift + ← → 每次 20 日，Home / End 到两端，+ / − 缩放，0 重置，Enter 固定，Esc 解除。"
            "图上方的勾选框管每一项画不画：「叠加」画在走势图上，「副图」画在走势图下面单独一格，两个都能勾。")


def view_overview(ctx: Ctx, asof, main: dict | None = None, oversold=None, cards=None, lib_key: str = "") -> str:
    """01 市场总览（第三版 2026-12-23）：各块在 overview.py 里拼，这里只取数和排顺序。oversold、cards 没有时不出对应的那一块。"""
    r, c, o = ctx.r, ctx.c, ctx.o
    status = semantic_status(ctx)
    kind = status[0]
    run = run_length(o, c)
    n_cf, last_cf = recent_confirms(ctx) if c in (3, 9) else (None, None)
    miss = missing_inputs(ctx)
    warns = [w for w in (r["warnings"] or "").split("；") if w]
    groups = confirm_groups(ctx)
    left, right = OV.answer(ctx, status, run)
    counts = None
    if cards:
        from .lib_payload import counts as lib_counts
        counts = lib_counts(cards, lib_key)
    say = OV.conclusion(ctx, status, groups, run, oversold, counts["hot"] if counts else None)
    fx = OV.facts(ctx, run=run, n_cf=n_cf, last_cf=last_cf, pend=pending(ctx), n_iv=len(iv_avail(ctx)) if uses_iv(ctx) else None, n_iv_all=len(IV_CODES), miss=miss, conf=conf_note(ctx))
    copy = f'<button type="button" class="cp" id="ov-copy" data-copy="{E(say)}" hidden>{icon("copy")}<span>复制结论</span></button>'
    band1 = f"""
  <div class="b1">
    <div class="b1-a">{left}{fx}{copy}</div>
    <div class="b1-b">{right}{OV.conditions(ctx, groups, group_result, tbd)}{OV.warnings_html(ctx, warns, warn_link, warn_value)}</div>
    <div class="b1-c">{OV.spread(ctx, "trend")}{OV.spread(ctx, "temp")}</div>
    <section class="b1-p" aria-labelledby="ov-plane"><h3 id="ov-plane" class="sr">状态平面：今天的位置和历史疏密</h3>{state_plane(o, ctx.p, kind == "wait")}</section>
  </div>"""
    b2 = (OV.ladder(oversold) if oversold is not None else "") + (OV.extremes(cards, lib_key, counts, asof) if cards else "")
    band2 = f'<div class="b2">{b2}</div>' if b2 else ""
    # 主图（用户 12-10）：中证全指 + 可勾选的各维指标；默认只叠加趋势档背景和恐慌 / 过热触发点（我定）。宽屏时读数、勾选、图例排在图左边一栏
    chart = (f'<section class="b3 mc-pane" id="ovm-pane" aria-labelledby="ov-main"><header class="hd"><h3 id="ov-main" class="st">中证全指</h3>{tip(E(MAIN_OPS), "主图怎么操作")}'
             f'<div class="mch-bar ec-only" id="ovm-bar">{mc_ranges("ovm", str(o.index[0].date()), str(o.index[-1].date()))}</div>{mc_full("ovm-pane")}'
             f'<a class="lk" href="#timeline" aria-label="历史时间线">历史时间线{icon("arrow")}</a></header>'
             + mc_frame("ovm", main_keys(main), {"trend": (True, False), "evt": (True, False)}, "trend", None, readout_html(ctx),
                        mc_static(ctx), E(MAIN_OPS), side=True) + "</section>")
    band4 = f'<div class="b4">{OV.log20(ctx)}{OV.stay_html(ctx)}</div>'
    return (f'<section id="today" class="view is-active" aria-labelledby="h-today" data-title="市场总览">'
            + view_header("today", "01", "市场总览", "", asof) + band1 + band2 + chart + band4 + "</section>")


# ---------------------------------------------------------------------- 状态矩阵（03 依据与验证）
def today_status(ctx: Ctx) -> str:
    """截止日格的确认状态短语：未确认 / 已确认 / 恐慌 override；非 ③ ⑨ 返回空串。取模型输出。"""
    kind, ptxt, _ = semantic_status(ctx)
    return "" if kind == "plain" else ptxt


def today_group_prefix(ctx: Ctx) -> str:
    """截止日所属的 3.3 分组名前缀（与 eval.json 的 semantic 分组同名）。"""
    c, r = ctx.c, ctx.r
    if c not in (3, 9):
        return ""
    done = yes(r["confirmed"]) or bool(r["override"])
    return f"{CIRCLED[c - 1]} {'经确认' if done else '未确认'}"


def view_matrix(ctx: Ctx, asof) -> str:
    """版面和图都在 grid_page.py（第三版）；它要用本文件的小组件，所以在函数里引用，免得循环引用。"""
    from .grid_page import page
    return page(ctx, asof)


# ---------------------------------------------------------------------- 02 历史时间线
def view_timeline(ctx: Ctx, asof, main: dict | None = None) -> str:
    """02 历史时间线：主图 + 一年一行的年历，画法都在 timeline_page.py。"""
    return TP.page(ctx, view_header("timeline", "02", "历史时间线", "", asof), main_keys(main, ("cell",)))


# ---------------------------------------------------------------------- 指标拆解（03 依据与验证）
def _src_panel(info) -> str:
    """个股日线来源：工作数据由 mstate build 从 tushare 原始层生成时（info.data_source），否则为旧的腾讯日线。"""
    if (info.get("data_source") or {}).get("panel"):
        return "tushare 个股日线：不复权收盘 + 交易所前收盘，换手率取每日指标"
    return "腾讯行情不复权日线 + 除权信息自算复权"


def _src_wa(info) -> str:
    return "tushare 指数日线" if (info.get("data_source") or {}).get("panel") else "中证指数公司"


def view_breakdown(ctx: Ctx, asof) -> str:
    """指标拆解：画法在 subitems_page.py（那边要用本文件的条件组，放在函数里引用免得循环）。"""
    from .subitems_page import view
    return view(ctx, asof)


# ---------------------------------------------------------------------- 模型验证、方法与数据（03 依据与验证）：版面在 evalm_page.py
def view_eval(ctx: Ctx, asof) -> str:
    from .evalm_page import eval_page
    return eval_page(ctx, asof)


def view_method(ctx: Ctx, asof) -> str:
    from .evalm_page import method_page
    return method_page(ctx, asof)
