"""「市场状态」一块的六个视图：01 市场总览、02 历史时间线、03 依据与验证（状态矩阵、指标拆解、模型验证、方法与数据）。
导航分四块（用户 12-09）：市场状态、超跌分级、三级指标、低频信号；结构见 sections()。

所有数字都取自模型输出（out）、指标（ind）、分位（pct）、评估（ev）、数据说明（info）和方案参数（p），不写死。
语义名、确认与否一律取模型输出；本文件只负责呈现。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from ..inputs import PCT_WINDOWS
from ..pct import min_valid
from ..model import (CIRCLED, IV_CODES, ORIGINAL_TREND, SEMANTIC, TEMP_ITEMS, _near, br_slope_cols, cell_levels, label, neutral_name,
                     slope_code, trend_cols, trend_spec, trend_sub_names)
from .charts import (TEMP_NAME, TREND_NAME, axis_ticks, confirm_strip, dumbbell_summary, dumbbell_svg, dv_bar, exit_line, guide_style, mini_matrix,
                     plane_svg, pv_bar, scale, senti_strip, spark_svg, temp_scale, timeline_svg, trend_scale, yes)
from .fmt import E, isnan, num, p_value, pct, pp, ret_cls, table, tip
from .icons import icon, temp_mark, trend_mark
from .logic import Leaf, Node, gt, kleene, strict
from .mainchart import controls as mc_controls, frame as mc_frame, range_buttons as mc_ranges, static_svg as mc_static
from .payload import group_values, override_transitions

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
    """「怎么看」导览（用户 12-09 选：侧栏按钮打开一屏导览，平时不占地方）。views：build_site 排好的页序 (id, 编号, 标题, 短名, 图标)。
    不开脚本时作为正文最前面的一段显示（style.css）。内容只有定位、三步看法、每页的问题和颜色的意思，不含任何数字。
    页的列表与侧栏同样分四块（用户 12-09）。"""
    n = {v[0]: v[2] for v in views}
    look = "、".join(n[k] for k in ("oversold", "lib") if k in n)
    steps = [("先看 01 总览", "今天在哪一格，确认了没有。")]
    if look:
        # 12-09 复核 A：侧栏角标「1」「28」没有单位 → 导览里写明它们是什么
        steps.append((f"再看 {look}", "超跌到了几级、几个指标到了极端：侧栏这两项旁边的数字就是，荧光黄 = 需要注意。"))
    steps.append(("要追根据", f"进 02 历史时间线和 03 {BASIS[2]}；点 ⓘ 看口径，点卡片看详情。"))

    def link(v, one=False):
        # 组里四页不编号，留空的编号格让页名和「依据与验证」对齐；独占一块的页（超跌分级等）页名就是块名，与「市场状态」对齐
        vid, num, title = v[:3]
        n, cls = ("", ' class="g-one"') if one else (f'<span class="g-n">{num}</span>', "")
        return (f'<li><a href="#{vid}"{cls}>{n}<b>{E(title)}</b>'
                f'<span class="g-q">{E(VIEW_Q.get(vid, ""))}</span></a></li>')
    secs = []
    for pid, name, _, items in sections(views):
        if pid == STATE[0]:
            rows = []
            for it in items:
                if it[0] == "group":
                    g = it[1]
                    rows.append(f'<li class="g-grp"><p class="g-gh"><span class="g-n">{g[1]}</span><b>{E(g[2])}</b></p>'
                                f'<ul>{"".join(link(v) for v in it[2])}</ul></li>')
                else:
                    rows.append(link(it))
            secs.append(f'<li class="g-sec g-state"><p class="g-h">{E(name)}</p><ul>{"".join(rows)}</ul></li>')
        else:
            secs.append(f'<li class="g-sec"><ul>{link(items[0], one=True)}</ul></li>')
    pages = "".join(secs)
    keys = (('<i class="g-sw g-main"></i>冰蓝', "位置、选中、可点"), ('<i class="g-sw g-hot"></i>荧光黄', "需要注意"),
            ('<i class="g-sw g-dash"></i>虚线 · 斜纹', "未确认、样本少或缺数据"), ('<b class="up">红</b> / <b class="dn">绿</b>', "涨 / 跌"))
    # id 用 help：地址 #help 直达（发给经理的链接可以带上）；不开脚本时 #help 跳到正文最前面这一段
    return ('<dialog class="guide" id="help" aria-labelledby="guide-t" closedby="any">'
            f'<form method="dialog" class="guide-x"><button type="submit" class="ib" aria-label="关闭（Esc）">{icon("close")}</button></form>'
            '<h2 id="guide-t">怎么看这个看板</h2>'
            f'<p class="g-goal">{E(GOAL)}</p>'
            '<p class="g-who"><b>经理</b>看结论，一分钟；<b>研究员</b>点开提示、折叠和「方法与数据」页核对口径。只陈述状态和证据，不给买卖建议。</p>'
            '<ol class="g-steps">' + "".join(f"<li><b>{E(a)}</b>{E(b)}</li>" for a, b in steps) + "</ol>"
            f'<ul class="g-pages">{pages}</ul>'
            '<ul class="g-keys">' + "".join(f"<li><span>{a}</span>{E(b)}</li>" for a, b in keys) + "</ul>"
            '<p class="g-ops"><kbd>?</kbd> 再打开本页 · <kbd>Esc</kbd> 关闭</p>'
            "</dialog>")

# 「指标拆解」里「来源指标」写到的编号，有指标库时链到三级指标页对应的卡片（用户 12-08 定：指标拆解保持表格，每行加跳转）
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
    原来每页一段功能描述和「一次性快照，不自动更新」：描述换成一句问题，更新方式只在侧栏留一处（用户 12-09：删掉不必要的描述；12-22 起自动更新）。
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


def band_label(kind: str, lvl: int) -> str:
    if kind == "t":
        return f'<span class="bl">{trend_mark(lvl)}{TREND_NAME[lvl]}</span>'
    return f'<span class="bl">{temp_mark(lvl)}{TEMP_NAME[lvl]}</span>'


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


def trend_cmp_html(ctx: Ctx) -> str:
    """「模型验证」页：趋势分改 20 日线前后对照（经理 12-09 通知；常数寻优是修改建议，待经理确认）。评估里没有对照时不出。"""
    t = ctx.ev.get("trend")
    if not t or not t.get("variants"):
        return ""
    w, vs = t["window"], t["variants"]
    n = t["spec"]["ma"]

    def lag(v, kind):
        s = v["lag"][kind]
        if not s["n"]:
            return ("—", "")
        m = s["median"]
        med = "—" if m is None else f"{num(m, 0 if float(m).is_integer() else 1)} 天"   # 偶数个时中位数可能是 x.5，不四舍五入成整数
        return (f"{med} · {s['n']} 次里 {s['n'] - s['missed']} 次", "")

    def tag(v):
        if v["key"] == "cur":
            return '<span class="tag-today">现行</span>'
        if v["key"] == "best":
            return '<span class="tag-q">修改建议</span>'
        return ""

    rows = []
    for v in vs:
        a, b = v["前段"], v["后段"]
        rows.append([E(v["name"]) + tag(v), (num(a["eta2_20"], 3), ""), (num(b["eta2_20"], 3), ""), (num(v["ic20"], 3, True), ""),
                     (num(b["sw"], 1), ""), (str(b["flip"]), ""), (pct(b["spread20"], 2, True), ret_cls(b["spread20"])),
                     lag(v, "底"), lag(v, "顶")])
    t_main = table(["做法", "η²·前", "η²·后", "秩相关·后", "每年切换·后", "5日切回·后", "上行−下行·后", "底 → 上行档", "顶 → 下行档"], rows,
                   num_cols=(1, 2, 3, 4, 5, 6), cls="dense", labelledby="ev-ma")
    # 每个顶和底：各组过几个交易日进入对应方向
    by = {v["key"]: {x["date"]: x for x in v["lags"]} for v in vs}
    t_rows = []
    for x in t["turns"]:
        cells = []
        for v in vs:
            e = by[v["key"]].get(x["date"])
            cells.append(("—" if e is None else "没进" if e["enter"] is None else str(e["enter"]), ""))
        t_rows.append([x["date"], x["kind"], *cells])
    t_turn = table(["日期", "顶 / 底", *[v["name"] for v in vs]], t_rows, num_cols=tuple(range(2, 2 + len(vs))), cls="narrow",
                   label="每个顶和底之后几个交易日进入对应方向")
    sr = t.get("search")
    t_sr = ""
    if sr and sr.get("top"):
        s_rows = [[pct(g["ma_dev"], 1), (pct(g["slope"], 1), ""), (pct(g["breadth_scale"], 0), ""), (pct(g["mom_scale"], 0), ""),
                   (num(g["前段"]["eta2_20"], 3), ""), (num(g["前段"]["sw"], 1), ""), (num(g["后段"]["eta2_20"], 3), ""),
                   (num(g["后段"]["sw"], 1), ""), (num(g["ic20"], 3, True), ""),
                   "前段最优" if i == 0 else "原文常数" if g["is_original"] else ""] for i, g in enumerate(sr["top"])]
        t_sr = (f'<h4 class="st st-4">映射常数：前段 η² 最高的 {len(sr["top"])} 组<span class="st-s">共 {sr["n"]} 组 · '
                f'前段每年切换不多于原文常数（{num(sr["base_sw_train"], 1)} 次）的 {sr["n_ok"]} 组</span></h4>'
                + table(["均线偏离", "斜率", "占比", "动量", "η²·前", "每年切换·前", "η²·后", "每年切换·后", "秩相关·后", "备注"], s_rows,
                        num_cols=tuple(range(0, 9)), cls="dense", label="映射常数寻优"))
    why = (MA_WHY + f" 三组都从 {w['start']} 起算（{ORIGINAL_TREND['ma']} 日版本要到这天才有判断），前段 {w['train'][0]} ~ {w['train'][1]}，"
           f"后段 {w['test'][0]} ~ {w['test'][1]}。η² 和秩相关都按 20 日后的等权全A 收益。"
           f"顶和底：加权全A 从上一个极值反向走了 {pct(t['turn_thr'], 0)} 以上，就把那个极值记为顶或底（事后才知道，只用来量滞后）；"
           "「底 → 上行档」是底之后过几个交易日趋势档才进入上行（中位数），到下一个顶之前都没进入的不计入中位数。"
           "「上行−下行」是趋势在上行档的日子与在下行档的日子，之后 20 日等权全A 平均收益之差。每年切换和 5 日切回按九格算（同下方切换稳定性）。"
           "映射常数照第八章只在前段挑：前段 20 日 η² 最高、且前段每年切换不多于原文常数，后段只用来看结果，没有上线。")
    return f"""
  <section class="sec" aria-labelledby="ev-ma">
    <h3 id="ev-ma" class="st">趋势分 {n} 日线 vs {ORIGINAL_TREND['ma']} 日线（方案原文）<span class="tag-q">待经理确认</span></h3>
    <p class="note md-ln"><span>三组同一区间 {w['start']} 起</span><span>前段 {w['train'][0][:7]} ~ {w['train'][1][:7]} · 后段 {w['test'][0][:7]} ~ {w['test'][1][:7]}</span><span>顶和底 = 加权全A 反向走 {pct(t['turn_thr'], 0)} 的拐点{tip(E(why), "这张表怎么来的")}</span></p>
    {t_main}
    <details class="disc" id="eval-ma-more"><summary>{icon("chevron")}每个顶和底的滞后、映射常数寻优<span class="st-s">{len(t['turns'])} 个顶和底</span></summary>
    {t_turn}
    {t_sr}
    </details>
  </section>"""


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
def confirm_groups(ctx: Ctx) -> list[dict]:
    r, ir, pr, p, c = ctx.r, ctx.ir, ctx.pr, ctx.p, ctx.c
    ov, br = p["override"], p["bottom_repair"]
    pb_rise = float(ctx.ind["OS-04-03"].diff(ov["aux_pb_days"]).loc[ctx.t])
    ad = ir["MS-08-03"]
    lvl = int(r["trend_lvl"])
    groups = []

    hot = Node("AND", [
        Leaf("全A PE（TTM）分位（MS-27-01）", pct(pr["MS-27-01"]), f"> {pct(ov['hot_pe_pct'], 0)}", gt(pr["MS-27-01"], ov["hot_pe_pct"])),
        Leaf("热合成（涨停、换手、1 − 跌停 三个分位均值）", pct(r["heat"]), f"> {pct(ov['hot_heat'], 0)}", gt(r["heat"], ov["hot_heat"])),
        Node("OR", [
            Leaf("趋势档为上行", TREND_NAME[lvl], "= 上行", lvl == 2),
            Leaf("加权−等权20日收益差分位（MS-04-01）", pct(pr["MS-04-01"]), f"> {pct(ov['hot_div_pct'], 0)}", gt(pr["MS-04-01"], ov["hot_div_pct"]),
                 note="总览预警「加权−等权背离」看的就是这一条：加权全A 20 日收益减等权全A 20 日收益，取分位。它是过热 override 的三个可选条件之一。"),
            Leaf("A/D 线与指数背离（MS-08-03）", num(ad, 0), "= −1（顶背离）", None if isnan(float(ad)) else bool(ad == -1),
                 note="总览预警「A/D 线顶背离」看的就是这一条，同为过热 override 的三个可选条件之一。"),
        ]),
    ])
    groups.append(dict(key="hot_ovr", title="过热 override", target=3, kind="override",
                       effect="触发后当日直接记为 ③，语义名「过热冲顶」；跨格生效，不经连续确认。",
                       applies=True, node=hot, model=r["override"] == "过热"))

    hot_cf = Node("AND", [
        Leaf("点位高位代理：距250日高点回撤（OS-01-09）", pct(ir["OS-01-09"]), f"> {pct(ov['high_dd'], 0, True)}", gt(ir["OS-01-09"], ov["high_dd"])),
        Leaf("全A PE（TTM）分位（MS-27-01）", pct(pr["MS-27-01"]), f"> {pct(ov['hot_pe_pct'], 0)}", gt(pr["MS-27-01"], ov["hot_pe_pct"])),
    ])
    app = c == 3 and not r["override"]
    groups.append(dict(key="hot_cf", title="过热冲顶二次确认", target=3, kind="confirm",
                       effect="③ 没有触发过热 override 时，两条同时满足才用语义名「过热冲顶」。",
                       applies=app, node=hot_cf,
                       model=bool(r["confirmed"]) if app else bool(r["high_pos"] and gt(pr["MS-27-01"], ov["hot_pe_pct"]))))

    pan = Node("AND", [
        Leaf("跌停家数占比分位（OS-04-02）", pct(pr["OS-04-02"]), f"> {pct(ov['panic_dn_pct'], 0)}", gt(pr["OS-04-02"], ov["panic_dn_pct"])),
        Leaf("平均相关性分位（MS-11-01）", pct(pr["MS-11-01"]), f"> {pct(ov['panic_corr_pct'], 0)}", gt(pr["MS-11-01"], ov["panic_corr_pct"])),
    ])
    groups.append(dict(key="pan_ovr", title="恐慌 override", target=9, kind="override",
                       effect="触发后当日直接记为 ⑨，语义名「恐慌出清」；跨格生效，不经连续确认（同日过热 override 优先）。",
                       applies=True, node=pan, model=bool(r["panic_ovr"])))

    aux = Node("AND", [
        Leaf("破净率分位（OS-04-03）", pct(pr["OS-04-03"]), f"> {pct(ov['aux_pb_pct'], 0)}", gt(pr["OS-04-03"], ov["aux_pb_pct"])),
        Leaf(f"破净率 {ov['aux_pb_days']} 日变化", pp(pb_rise), f"> +{num(ov['aux_pb_rise'] * 100, 0)} 个百分点", gt(pb_rise, ov["aux_pb_rise"])),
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
        Leaf("站上20日线占比（MS-05-01）", pct(r["breadth20"]), f"> {pct(br['breadth20_min'], 0)}", gt(r["breadth20"], br["breadth20_min"])),
        Leaf(f"RV 分位 {br['rv_days']} 日内从高位回落", f"前 {br['rv_days']} 日最高 {pct(rv_prev)} · 当日 {pct(rv.loc[ctx.t])}",
             f"前者 > {pct(br['rv_from'], 0)} 且后者 < {pct(br['rv_to'], 0)}", None if isnan(float(rv.loc[ctx.t])) else bool(r["rv_cond"])),
        Leaf("MIN(EW,5) 抬高", f"{num(ew_now, 1)} · {br['ew_low_days']} 日前 {num(ew_then, 1)}", f"当日 > {br['ew_low_days']} 日前",
             None if isnan(float(ew_now)) or isnan(float(ew_then)) else bool(r["ew_cond"])),
        Leaf(f"两条 {bn} 日线斜率（{bs[0]}、{bs[1]}）", f"加权 {pct(ir[bs[0]], 2, True)} · 等权 {pct(ir[bs[1]], 2, True)}", "都 < 0",
             None if isnan(float(ir[bs[0]])) or isnan(float(ir[bs[1]])) else bool(r["slope_neg"])),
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


def logic_html(node, depth=0, key="", seen=None) -> str:
    seen = set() if seen is None else seen
    items = []
    for x in node.items:
        if isinstance(x, Node):
            items.append(f'<li class="lgc-sub">{logic_html(x, depth + 1, key, seen)}</li>')
        else:
            cls = "skip" if x.skip else ({True: "ok", False: "no", None: "na"}[x.ok])
            code = re.search(r"（((?:MS|OS)-\d{2}-\d{2})）", x.label)
            lid = f"lf-{key}-{code.group(1)}" if key and code else ""
            if lid in seen:
                lid = ""
            seen.add(lid)
            ida = f' id="{lid}"' if lid else ""
            items.append(f'<li class="lf s-{cls}"{ida}>{state_mark(x.ok, x.skip)}<span class="lf-l">{E(x.label)}</span>'
                         f'<span class="lf-v">{E(x.value)}</span><span class="lf-n">需 {E(x.need)}</span>'
                         + (f'<span class="lf-note">{tip(E(x.note), "这一条的说明")}</span>' if x.note else "") + "</li>")
    op = "全部满足 · AND" if node.op == "AND" else "任一满足 · OR"
    return f'<div class="lgc lgc-{node.op.lower()}"><span class="lgc-op">{op}</span><ul>{"".join(items)}</ul></div>'


# ---------------------------------------------------------------------- 01 市场总览
def run_length(o, c) -> int:
    """截止日所在格已连续的交易日数。"""
    return int((o["cell"][::-1] == c).cumprod().sum())


def recent_confirms(ctx: Ctx, n: int = 20):
    """近 n 个交易日里，截止日所在格（③ / ⑨）经确认（含 override）的天数和最近一次日期。"""
    tail = ctx.o.tail(n)
    hit = tail[(tail["cell"] == ctx.c) & tail["confirmed"].map(yes)]
    return len(hit), (hit.index[-1] if len(hit) else None)


def exit_note(ctx: Ctx, dim: str) -> str:
    """离开当前档需要什么（方案 5.1 / 5.2）：越过退出线（中间档为进入阈值）并连续确认 K 日。只展示，不改判定。"""
    r, p = ctx.r, ctx.p
    key = "trend" if dim == "trend" else "temperature"
    v, lvl = float(r[dim]), int(r[f"{dim}_lvl"])
    k = p[key]["confirm_days"]
    names = TREND_NAME if dim == "trend" else TEMP_NAME
    lo, hi = p[key]["bands"]
    cnt = int(r[f"{dim}_cnt"])
    e0 = exit_line(p, dim, lvl)
    rule = tip(E(f"连续 {k} 日越过退出线才换档。" if e0 is not None else f"需连续 {k} 日越线才换档。"),
               f"{'趋势分' if dim == 'trend' else '温度分'}怎么换档")
    if cnt > 0:
        return f"已连续 {cnt} / {k} 日越线 · 候选「{names[int(r[f'{dim}_cand'])]}」{rule}"
    e = exit_line(p, dim, lvl)
    d = {0: lo - v, 2: v - hi}.get(lvl, min(v - lo, hi - v))  # 与置信度同一口径：离当前档的档界有多远
    if e is None:
        return f"距档界 {num(d, 3)}{rule}"
    # 页面上只留两个距离（数字事实）；换档规则进提示（用户 12-09：说明收进提示）
    return f"距档界 {num(d, 3)} · 距退出线 {num(abs(v - e), 3)}{rule}"


def conf_note(ctx: Ctx) -> str:
    """置信度的算法：页面上只留算式，「不是概率」等说明进提示。"""
    r, p = ctx.r, ctx.p
    dx, bx = _near(float(r["trend"]), tuple(p["trend"]["bands"]))
    dy, by = _near(float(r["temp"]), tuple(p["temperature"]["bands"]))
    dim, d, b = ("趋势分", dx, bx) if dx <= dy else ("温度分", dy, by)
    long = f"取{dim}距档界 {num(b, 2, dim == '趋势分' and b > 0)} 的 {num(d, 3)} ÷ {num(p['confidence']['scale'], 2)}；不是概率，换档看退出线。"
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


def pb_rise_spark(ctx: Ctx, n: int = 20) -> str:
    """恐慌辅助确认里「破净率 N 日变化」这一条的近 n 日走势和门槛线：哪几天过线、截止日在哪。只陈述数据。"""
    ov = ctx.p["override"]
    s = ctx.ind["OS-04-03"].diff(ov["aux_pb_days"]).reindex(ctx.o.index).tail(n)
    thr = float(ov["aux_pb_rise"])
    above = int((s > thr).sum())
    need = f"+{num(thr * 100, 0)} 个百分点"
    aria = (f"近 {len(s)} 个交易日破净率 {ov['aux_pb_days']} 日变化：{above} 天高于门槛 {need}，"
            f"最高 {pp(float(s.max()))}（{s.idxmax().strftime('%m-%d')}），截止日 {pp(float(s.iloc[-1]))}。")
    return spark_svg(s, thr, 84, 18, aria, cls="gs-sp")


def short(lbl: str) -> str:
    return lbl.split("（")[0]


def _sp(t: str) -> str:
    """接在汉字后面的词：以西文或数字开头时前面留一个空格（「差 RV 分位」），以汉字开头时不留（「差破净率」）。"""
    return " " if t[:1].isascii() else ""


def warn_link(w: str) -> str:
    """预警整条是一个链接（好点），下划线只画在名字下面，不拖到全角括号外。"""
    name, sep, rest = w.partition("（")
    return f'<a href="{warn_href(w)}"><span class="wn">{E(name)}</span>' + (E(sep + rest) if sep else "") + "</a>"


def group_detail(g) -> str:
    """组内满足几条、还差哪几条（只列不满足的叶子条件的当前值与阈值）。"""
    items = [x for x in g["node"].items if not (isinstance(x, Leaf) and x.skip)]
    ok = sum(1 for x in items if kleene(x) is True)
    unmet = [x for x in items if isinstance(x, Leaf) and x.ok is False]
    s = f"满足 {ok}/{len(items)}" if g["node"].op == "AND" else f"任一即可 · 满足 {ok} 条"
    if unmet and not g["model"]:
        x = unmet[0]
        s += f" · 差{_sp(short(x.label))}{E(short(x.label))} {E(x.value)}（需 {E(x.need)}）" + (f" 等 {len(unmet)} 条" if len(unmet) > 1 else "")
    return s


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


def why_unconfirmed(ctx: Ctx, groups) -> str:
    """③ / ⑨ 未确认（也没有 override）时：两条路径各差在哪，以及这条确认路径是待确认的落地口径。只读模型和条件明细。"""
    c = ctx.c
    ovr, cfk = ("pan_ovr", "pan_aux") if c == 9 else ("hot_ovr", "hot_cf")
    g = {x["key"]: x for x in groups}
    go, gc = g[ovr], g[cfk]
    unmet = [x for x in gc["node"].items if isinstance(x, Leaf) and x.ok is False]
    gap = (f"，差{_sp(short(unmet[0].label))}{E(short(unmet[0].label))} {E(unmet[0].value)}（需 {E(unmet[0].need)}）" + (f" 等 {len(unmet)} 条" if len(unmet) > 1 else "")) if unmet else "，含缺数据"
    long = (f'<a class="lk" href="#cg-{ovr}">{E(go["title"])}</a> 未触发；<a class="lk" href="#cg-{cfk}">{E(gc["title"])}</a>{gap}。'
            f'这一口径方案未写明，<a class="lk" href="#tbd-{TBD_ITEM[cfk]}">待经理确认（第 {TBD_ITEM[cfk]} 条）</a>。')
    its = [x for x in gc["node"].items if not (isinstance(x, Leaf) and x.skip)]
    n_ok = sum(1 for x in its if kleene(x) is True)
    # 页面上：卡在哪一组、满足几条、口径待确认；差多少写在右栏这一组的那一行，原句进提示（12-09：同一句只留一处）
    return (f'<p class="sb-why"><span class="sb-wk">卡在</span><a href="#cg-{cfk}">{E(gc["title"])}</a>'
            f'<span class="sb-wn">满足 {n_ok}/{len(its)}</span>{tbd(cfk)}{tip(long, "为什么未确认")}</p>')


def main_keys(main: dict | None, extra=()) -> list[str]:
    """主图这一页能勾的项：超跌分级、股债性价比要有数据（mstate.site.payload.main_cols）才给。"""
    main = main or {}
    return ["ew", "trend", "temp", "evt"] + list(extra) + [k for k in ("ovs", "erp") if k in main]


# 主图的操作说明（读屏从图的 aria-describedby 读到；看得见的人点区间按钮旁的 ⓘ）
MAIN_OPS = ("鼠标移到图上看每日读数，点一下固定某天，再点或按 Esc 解除；拖动平移，Ctrl + 滚轮缩放，拖底部滑块选区间，"
            "也可以点上方的时间段按钮，或在「从 … 到 …」里填起止日期。"
            "键盘聚焦图后：← → 逐日，Shift + ← → 每次 20 日，Home / End 到两端，+ / − 缩放，0 重置，Enter 固定，Esc 解除。"
            "图上方的勾选框管每一项画不画：「叠加」画在走势图上，「副图」画在走势图下面单独一格，两个都能勾。")


def view_overview(ctx: Ctx, asof, main: dict | None = None) -> str:
    r, c, p, o = ctx.r, ctx.c, ctx.p, ctx.o
    kind, ptxt, sentence = semantic_status(ctx)
    pend = pending(ctx)
    trans = ("是" + (f"（{E(r['direction'])}）" if r["direction"] else "")) if r["transition"] else "否"
    miss = missing_inputs(ctx)
    n_items = len(TEMP_ITEMS)
    warns = [w for w in (r["warnings"] or "").split("；") if w]
    run = run_length(o, c)
    # 状态条：格名 + 确认状态；下方给出“会不会翻”要看的事实
    pill_html = pill(kind, ptxt) if kind != "plain" else ""
    facts = [("已连续", f"{run} 个交易日", f"在 {CIRCLED[c - 1]}")]
    if c in (3, 9):
        n_cf, last_cf = recent_confirms(ctx)
        facts.append(("近 20 日经确认", f"{n_cf} 天", f"最近一次 {last_cf.strftime('%m-%d')}" if last_cf is not None else "近 20 日没有"))
    facts.append(('<a class="term" href="#me-conf" data-def>过渡态</a>', trans, f"任一维距档界 ≤ {num(p['confidence']['transition_band'], 2)}"))
    facts.append(('<a class="term" href="#me-sw" data-def>档位候选</a>', "；".join(E(x) for x in pend) if pend else "无", "连续确认中的新档"))
    facts_html = "".join(f'<div><dt>{a}</dt><dd>{b}</dd><dd class="sb-n">{c_}</dd></div>' for a, b, c_ in facts)
    groups = confirm_groups(ctx)
    why = why_unconfirmed(ctx, groups) if kind == "wait" else ""
    # 格名下面一行只写语义名（短事实），「为什么按中性名显示」这句进提示（12-09）
    if r["override"]:
        sub = f"判定为「{r['semantic']}」"
    elif c in (3, 9):
        sub = f"语义名「{SEMANTIC[c]}」" if r["confirmed"] else f"确认后为「{SEMANTIC[c]}」"
    else:
        sub = sentence
    sub_html = E(sub) + (tip(E(sentence + "。"), "语义名的规则") if kind != "plain" else "")
    state = f"""
  <div class="sbar cut">
    <div class="sb-main">
      <h3 class="sb-title"><span class="sb-no">{CIRCLED[c - 1]}</span><span>{E(neutral_name(c))}</span>{pill_html}</h3>
      <p class="sb-sub">{sub_html}</p>
    </div>
    <dl class="sb-facts">{facts_html}</dl>{why}
  </div>"""
    tick = p["confidence"]["transition_band"] / p["confidence"]["scale"]
    if uses_iv(ctx):   # 用户 12-09：IV 接进温度分；这里只写截止日有几个品种出了分位
        n_iv = len(iv_avail(ctx))
        iv_li = (f'<li>{icon("check" if n_iv == len(IV_CODES) else "dash")}<span><a href="#si-iv">期权 IV</a> {n_iv} / {len(IV_CODES)} 个品种'
                 f'{tip(E("IV 分位 = 300ETF、50ETF、500ETF 期权 30 日平值 IV 三者已出分位的等权平均（方案 3.1），某品种还没出分位时按其余品种平均，不补值。" + iv_starts(ctx) + "。"), "IV 分位怎么算")}</span></li>')
    else:
        iv_li = f'<li>{icon("dash")}<span><a href="#me-gap">期权 IV 暂未接入</a>，温度分按其余 {n_items - 1} 项</span></li>'
    kpis = f"""
  <div class="kpis cut" role="group" aria-label="关键指标">
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#subitems-trend">趋势分</a>{band_label("t", int(r["trend_lvl"]))}</div>
      <p class="kpi-v">{num(r["trend"], 2, True)}</p>{trend_scale(r["trend"], int(r["trend_lvl"]), p)}<p class="kpi-n">{exit_note(ctx, "trend")}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#subitems-temp">温度分</a>{band_label("m", int(r["temp_lvl"]))}</div>
      <p class="kpi-v">{num(r["temp"], 2)}</p>{temp_scale(r["temp"], int(r["temp_lvl"]), p)}<p class="kpi-n">{exit_note(ctx, "temp")}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#me-conf" data-def>置信度</a>{pill("wait", "过渡态") if r["transition"] else ""}</div>
      <p class="kpi-v">{num(r["confidence"], 2)}</p>{scale(0, 1, r["confidence"], [(0, tick, "z-trans"), (tick, 1, "z-track")], (tick,), tick_note=(0, f"过渡区 0–{num(tick, 2)}"))}
      <p class="kpi-n">{conf_note(ctx)}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#me-gap">数据完整度</a>{pill("na", "低置信") if r["low_conf"] else ""}</div>
      <p class="kpi-v">{int(r["n_temp"])}<span class="kpi-u"> / {n_items} 温度项</span></p>
      <ul class="kpi-list">
        {iv_li}
        <li>{icon("dash" if miss else "check")}{("截止日缺数据：" + "、".join(E(x) for x in miss)) if miss else "截止日其余输入齐全"}</li>
      </ul></div>
  </div>"""
    # 右栏：预警（带当前值）+ 确认条件摘要（满足几条、差在哪）
    rel = [g for g in groups if g["kind"] == "override" or (g["kind"] == "confirm" and g["target"] == c and g["applies"])]
    if c in (3, 9):  # 与 04 一致：截止日所在一侧在前；另一侧的 override 只留结论，明细在 04
        rel = [g for g in rel if g["target"] == c] + [g for g in rel if g["target"] != c]
    summ = "".join(
        # 恐慌辅助确认那一行，标题和结论之间放近 20 日「破净率变化」小图（带门槛虚线）
        f'<li class="gs gs-{group_result(g)[0]}"><span class="gs-t">{E(g["title"])}{tbd(g["key"])}'
        + (pb_rise_spark(ctx) if g["key"] == "pan_aux" and g["applies"] else "") + "</span>"
        f'<span class="gs-r">{E(group_result(g)[1])}</span>'
        + (f'<span class="gs-d">{group_detail(g)}</span>' if c not in (3, 9) or g["target"] == c or g["model"] else "") + "</li>" for g in rel)
    # 底部修复：趋势在下行档（或修复进行中）时给出进度（满足几条），明细在 04
    rg = next(g for g in groups if g["key"] == "repair")
    if rg["applies"]:
        its = [x for x in rg["node"].items if not (isinstance(x, Leaf) and x.skip)]
        n_ok = sum(1 for x in its if kleene(x) is True)
        prog = (f'<span class="gs-t"><a href="#cg-repair">底部修复</a></span>'
                f'<span class="gs-r" title="开始条件满足 {n_ok} 条，共 {len(its)} 条">{E(group_result(rg)[1])} · <span aria-hidden="true">{n_ok}/{len(its)}</span>'
                f'<span class="sr">开始条件满足 {n_ok} 条，共 {len(its)} 条</span></span>')
        last = rel[-1] if rel else None
        if c in (3, 9) and last is not None and last["target"] != c and not last["model"]:
            # ③ / ⑨ 时最后一行是另一侧的 override（只有结论）：和底部修复进度并排成一行，不多占高度
            head, sep, tail = summ.rpartition('<li class="gs ')
            one = tail[tail.index(">") + 1:-len("</li>")]
            summ = head + f'<li class="gs gs-2"><span class="gs-h">{one}</span><span class="gs-h">{prog}</span></li>'
        else:
            summ += f'<li class="gs gs-{group_result(rg)[0]}">{prog}</li>'
    warn_html = "".join(f'<li>{icon("alert")}{warn_link(w)}' +(f'<span class="wv">{E(warn_value(ctx, w))}</span>' if warn_value(ctx, w) else "") + "</li>"
                        for w in warns) if warns else '<li class="none">无</li>'
    plane, plane_txt, pl_title, pl_sub = plane_svg(o, p)
    cf_key = ('<span class="pk"><i class="pk-d"></i>经确认</span><span class="pk"><i class="pk-d open"></i>未确认</span>'
              if c in (3, 9) else "")
    sk_key = '<span class="pk"><i class="sk-d h"></i>热合成较高</span><span class="pk"><i class="sk-d p"></i>恐慌合成较高</span>'
    # 一维轨迹图把「退出线」直接标在线上；二维状态平面有两条退出线和档界，仍用图例
    line_key = "" if 'class="plane track"' in plane else '<span class="pk"><i class="pk-x"></i>退出线</span><span class="pk"><i class="pk-b"></i>档界</span>'
    lower = f"""
  <div class="ov-grid">
    <section class="pane" aria-labelledby="ov-plane">
      <h3 id="ov-plane" class="st">{pl_title}<span class="st-s">{E(pl_sub)}</span></h3>
      <figure class="plane-fig">{plane}
        <figcaption>{confirm_strip(o)}{senti_strip(o)}<span class="pl-key">{cf_key}{sk_key}{line_key}<span class="pl-sum">{tip(E(plane_txt), "轨迹的文字摘要")}</span></span></figcaption></figure>
    </section>
    <section class="pane" aria-labelledby="ov-mx">
      <div class="pane-h"><h3 id="ov-mx" class="st">3×3 状态矩阵<span class="st-s">历史占比</span></h3><a class="lk" href="#grid" aria-label="各格详情">详情{icon("arrow")}</a></div>
      {mini_matrix(o, kind == "wait")}
    </section>
    <section class="pane pane-warn" aria-labelledby="ov-warn">
      <h3 id="ov-warn" class="st">关键预警</h3>
      <ul class="warns">{warn_html}</ul>
      <div class="pane-h st-2"><h3 class="st">3.3 确认与 override</h3><a class="lk" href="#subitems-confirm">逐条条件{icon("arrow")}</a></div>
      <ul class="gsum">{summ}</ul>
    </section>
  </div>"""
    # 主图（用户 12-10）：中证全指 + 可勾选的各维指标；默认只叠加趋势档背景和恐慌 / 过热触发点（我定）
    chart = (f'<section class="pane mc-pane" aria-labelledby="ov-main"><div class="pane-h"><h3 id="ov-main" class="st">中证全指与各维指标'
             f'<span class="st-s">勾选叠加或副图</span></h3><span class="mc-hd">{tip(E(MAIN_OPS), "主图怎么操作")}'
             f'<a class="lk" href="#timeline" aria-label="历史时间线">历史时间线{icon("arrow")}</a></span></div>'
             + mc_frame("ovm", main_keys(main), {"trend": (True, False), "evt": (True, False)}, "trend",
                        mc_ranges("ovm", str(o.index[0].date()), str(o.index[-1].date())), readout_html(ctx),
                        mc_static(ctx), E(MAIN_OPS)) + "</section>")
    return (f'<section id="today" class="view is-active" aria-labelledby="h-today" data-title="市场总览">'
            + view_header("today", "01", "市场总览", "当前处在哪一格、离翻档还有多远、语义名是否确认、有哪些预警和数据缺口。", asof)
            + state + kpis + chart + lower + "</section>")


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
    o, ev = ctx.o, ctx.ev
    today = ctx.c
    share = o["cell"].value_counts(normalize=True)
    days = o["cell"].value_counts()
    smax = float(share.max()) if len(share) else 1.0
    a = {r["cell"]: r for r in ev["cells"]["前段"]}
    b = {r["cell"]: r for r in ev["cells"]["后段"]}
    tr, te = ev["train"], ev["test"]
    tb, mb = ctx.p["trend"]["bands"], ctx.p["temperature"]["bands"]
    run = run_length(o, today)
    st = today_status(ctx)
    trange = {2: f"&gt; {num(tb[1], 2, True)}", 1: f"{num(tb[0], 2, True)} ~ {num(tb[1], 2, True)}", 0: f"&lt; {num(tb[0], 2, True)}"}
    mrange = {0: f"&lt; {num(mb[0], 2)}", 1: f"{num(mb[0], 2)} ~ {num(mb[1], 2)}", 2: f"&gt; {num(mb[1], 2)}"}
    # 指标切换用的底色深浅：各指标按九格里绝对值最大的一格归一（胜率看离 50% 多远）；正负另用 data- 属性给出
    def _amax(vals):
        v = [abs(x) for x in vals if not isnan(x)]
        return max(v) if v and max(v) > 0 else 1.0
    mx20, mx5 = _amax([b[c]["mean20"] for c in b]), _amax([b[c]["mean5"] for c in b])
    mxw = _amax([b[c]["win20"] - 0.5 for c in b if not isnan(b[c]["win20"])])

    def _tint(v, top, eps=REV_EPS):
        if isnan(v) or abs(v) < eps:
            return "0%", "0"
        return f"{6 + 22 * abs(v) / top:.0f}%", ("up" if v > 0 else "dn")
    cells = ['<span class="mx-corner" aria-hidden="true"><span>趋势 ↓</span><span>温度 →</span></span>']
    cells += [f'<span class="mx-ch">{band_label("m", m)}<span class="mx-rg">{mrange[m]}</span></span>' for m in (0, 1, 2)]
    for tl in (2, 1, 0):
        cells.append(f'<span class="mx-rh">{band_label("t", tl)}<span class="mx-rg">{trange[tl]}</span></span>')
        for ml in (0, 1, 2):
            c = (2 - tl) * 3 + ml + 1
            sh = float(share.get(c, 0))
            cur = c == today
            m20, a20 = b[c]["mean20"], a[c]["mean20"]
            rev = reversed_sign(a20, m20)
            aria = (f"{label(c)}，" + (f"语义名须经方案 3.3 二次确认（确认后为「{SEMANTIC[c]}」）" if c in (3, 9) else f"语义名「{SEMANTIC[c]}」")
                    + f"，历史占比 {pct(sh, 0)}（{int(days.get(c, 0))} 天），后段之后 20 日 {pct(m20, 1, True)}" + ("（样本含经确认日）" if c in (3, 9) else "")
                    + (f"，前段 {pct(a20, 1, True)}，前后段方向相反" if rev else "")
                    + (f"，截止日所在格" + (f"，{st}" if st else "") if cur else ""))
            badge = (f'<span class="tag-now{" is-wait" if st == "未确认" else ""}"><span>截止日</span>' + (f'<span class="tn-st">{E(st)}</span>' if st else "") + "</span>") if cur else ""
            w20, m5 = b[c]["win20"], b[c]["mean5"]
            (a20_, s20), (a5_, s5), (aw_, sw) = _tint(m20, mx20), _tint(m5, mx5), _tint(w20 - 0.5 if not isnan(w20) else float("nan"), mxw, 1e-9)
            # 宽格写全「，样本含经确认日」；手机窄格放不下，换成短写「·样本含确认」，不能整句隐藏（否则 ⑨ 的数会被读成未确认日的表现）。
            # 写「样本含…」而不是「含…」：这句话紧挨着「截止日」标记，不能被连读成「截止日已确认」
            inc = '<span class="d-x">，样本含经确认日</span><span class="d-xs">·样本含确认</span>' if c in (3, 9) else ""
            cells.append(
                f'<button type="button" class="mc t{tl} m{ml}{" now" if cur else ""}" id="grid-c{c}" data-cell="{c}" role="radio" aria-controls="mx-detail" '
                f'data-s20="{s20}" data-s5="{s5}" data-sw="{sw}" style="--a-m20:{a20_};--a-m5:{a5_};--a-w20:{aw_}" '
                f'aria-checked="{"true" if cur else "false"}" tabindex="{0 if cur else -1}" aria-label="{E(aria)}">'
                f'<span class="mc-top"><span class="mc-no">{CIRCLED[c - 1]}</span><span class="mc-nm">{E(neutral_name(c))}</span>'
                f'<span class="mc-g" aria-hidden="true">{trend_mark(tl)}{temp_mark(ml)}</span></span>'
                f'<span class="mc-sem">' + (f'<span class="tag-q">须确认</span><span class="sem-cond">{E(SEMANTIC[c])}</span>' if c in (3, 9) else E(SEMANTIC[c])) + '</span>'
                + badge +
                f'<span class="mc-st"><span><span class="k">历史占比</span><b>{pct(sh, 0)}</b><span class="d">{int(days.get(c, 0))} 天</span></span>'
                f'<span class="mv mv-m20"><span class="k">20 日后</span><b class="{ret_cls(m20, REV_EPS)}">{pct(m20, 1, True)}</b><span class="d">后段{inc}</span></span>'
                f'<span class="mv mv-w20"><span class="k">20 日胜率</span><b>{pct(w20, 0)}</b><span class="d">后段{inc}</span></span>'
                f'<span class="mv mv-m5"><span class="k">5 日后</span><b class="{ret_cls(m5, REV_EPS)}">{pct(m5, 1, True)}</b><span class="d">后段{inc}</span></span></span>'
                + (f'<span class="mc-rev"><span class="tag-q">前后段反向</span><span class="mc-rv">前段 {pct(a20, 1, True)}</span></span>' if rev else "") +
                f'<span class="mc-bar" aria-hidden="true"><i style="width:{sh / smax * 100:.0f}%"></i></span></button>')
    # 详情
    sem = ev["semantic"]
    small = small_groups(sem)
    tm1, tm2 = ev["transition"]["前段"], ev["transition"]["后段"]
    tg = today_group_prefix(ctx)

    ovt = override_transitions(ctx)
    gv = group_values(ctx)

    def dest(seg, m, c):
        """这一格切出去的去向：前三个去向各一条小条形（长度 = 次数 ÷ 该段切出总次数），并写明其中多少次与 override 跨格有关。"""
        row = m[c - 1]
        tot = sum(row)
        if not tot:
            return f'<div class="md-out"><span class="md-out-h">{seg}</span><span class="md-out-n">无切出</span></div>'
        top = sorted([(v, j) for j, v in enumerate(row) if v > 0 and j != c - 1], reverse=True)[:3]
        rest = tot - sum(v for v, _ in top)
        nov = sum(ovt[seg][c - 1])
        items = "".join(f'<li><span class="mc-no">{CIRCLED[j]}</span><span class="ob" aria-hidden="true"><i style="width:{v / tot * 100:.0f}%"></i></span>'
                        f'<b>{v}</b><span class="sr"> 次</span></li>' for v, j in top)
        tail = (f"其余 {rest} 次" if rest else "") + (" · " if rest and nov else "") + (f"override 相关 {nov} 次" if nov else "")
        why = tip(E(f"其中 {nov} 次切换当天或前一天有 override。"), "override 相关是什么意思") if nov else ""
        return (f'<div class="md-out"><span class="md-out-h">{seg} 共 {tot} 次</span><ul>{items}</ul>'
                + (f'<span class="md-out-n">{tail}{why}</span>' if tail else "") + "</div>")

    det = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        tl, ml = cell_levels(c)
        rows = [["天数", (str(x["days"]), ""), (str(y["days"]), "")],
                ["5 日后均值", (pct(x["mean5"], 2, True), ret_cls(x["mean5"])), (pct(y["mean5"], 2, True), ret_cls(y["mean5"]))],
                ["20 日后均值", (pct(x["mean20"], 2, True), ret_cls(x["mean20"])), (pct(y["mean20"], 2, True), ret_cls(y["mean20"]))],
                ["20 日胜率", (pct(x["win20"], 0), ""), (pct(y["win20"], 0), "")]]
        t1 = table(["", f"前段\n{tr[0][:7]} ~ {tr[1][:7]}", f"后段\n{te[0][:7]} ~ {te[1][:7]}"], rows, num_cols=(1, 2), cls="compact", first_sticky=False,
                   label=f"{CIRCLED[c - 1]} 前段与后段对照", blank_head="指标")
        extra = ""
        if c in (3, 9):
            srows = []
            for g in sem:
                if not g["group"].startswith(CIRCLED[c - 1]):
                    continue
                nm = E(g["group"].replace(CIRCLED[c - 1] + " ", ""))
                if c == today and tg and g["group"].startswith(tg):
                    nm += '<span class="tag-today">截止日属此组</span>'
                if g["group"] in small:
                    nm += SMALL_TAG
                fw = " few" if g["group"] in small else ""
                srows.append([nm, (str(g["days"]), fw), (str(g.get("episodes", "")), fw),
                              (pct(g["mean20"], 2, True), ret_cls(g["mean20"]) + fw), (pct(g["win20"], 0), fw)])
            # 原来是一句说明；改成防误读的短标签 + 提示（12-09）
            inc_t = f"上表后段的 {y['days']} 天里含经确认的日子。确认与否分开看见下表；下表是全样本口径，与上表的前后段口径不同。"
            extra = (f'<p class="md-tag"><span class="tag-q">后段含经确认日</span>{tip(E(inc_t), "后段含经确认日")}</p>'
                     '<h4 class="md-h4">按 3.3 确认与否（全样本）</h4>') + table(["分组", "天数", "段数", "20 日后", "胜率"], srows, num_cols=(1, 2, 3, 4), cls="compact", first_sticky=False,
                                                                                      label=f"{CIRCLED[c - 1]} 按 3.3 确认与否（全样本）")
        if c == today:
            cfk = "pan_aux" if c == 9 else "hot_cf"
            long = (f"截止日 {asof} 在此格，已连续 {run} 个交易日" + (f"；{E(st)}" + ("，按中性名显示" if st == "未确认" else "") if st else "")
                    + (f'。没有 override 时的确认口径<a class="lk" href="#tbd-{TBD_ITEM[cfk]}">待经理确认（第 {TBD_ITEM[cfk]} 条）</a>。' if st == "未确认" else "。"))
            now = (f'<p class="md-now">{icon("calendar")}<span>截止日 {asof} · 连续 {run} 个交易日</span>'
                   + (f'<span class="md-st">{E(st)}</span>' if st else "") + (tbd(cfk) if st == "未确认" else "")
                   + tip(long, "截止日这一格的状态") + "</p>")
        else:
            now = f'<p class="md-back"><a class="lk" href="#grid-c{today}">{icon("arrow")}回到截止日格 {CIRCLED[today - 1]}</a></p>'
        semp = (f'<p class="md-sem"><span class="tag-q">须确认</span>语义名「{E(SEMANTIC[c])}」'
                f'{tip(E(f"经方案 3.3 二次确认或 override 后，才用语义名「{SEMANTIC[c]}」。"), "语义名什么时候生效")}</p>'
                if c in (3, 9) else f'<p class="md-sem">语义名「{E(SEMANTIC[c])}」</p>')
        det.append(
            f'<section class="md{" now" if c == today else ""}" data-cell="{c}" aria-labelledby="md-h{c}">'
            f'<h3 id="md-h{c}" class="md-h"><span class="mc-no">{CIRCLED[c - 1]}</span>{E(neutral_name(c))}</h3>'
            + semp +
            f'<p class="md-pos">{band_label("t", tl)}<span class="mx-rg">趋势分 {trange[tl]}</span>{band_label("m", ml)}<span class="mx-rg">温度分 {mrange[ml]}</span></p>'
            + now + '<h4 class="md-h4">之后的等权全A 收益（日度重叠，只作参考）</h4>' + t1 + extra
            + f'<div class="md-dist ec-only"><h4 class="md-h4" id="dist-h{c}">20 日后收益的分布<span class="st-s">两段各自按占比画，每格 2 个百分点</span></h4>'
              f'<div class="ch ch-dist" id="dist-{c}" data-cell="{c}" role="img" aria-labelledby="dist-h{c}" aria-describedby="dist-s{c}"></div>'
              f'<p class="md-n md-ln" id="dist-s{c}"><span>前段 {x["n20"]} 天 · 中位数 {pct(x["median20"], 2, True)} · 均值 {pct(x["mean20"], 2, True)}</span>'
              f'<span>后段 {y["n20"]} 天 · 中位数 {pct(y["median20"], 2, True)} · 均值 {pct(y["mean20"], 2, True)}</span></p>'
              + ((f'<h4 class="md-h4" id="distg-h{c}">按确认与否分开的分布<span class="st-s">全样本，两组各自按占比画</span></h4>'
                  f'<div class="ch ch-dist" id="distg-{c}" data-cell="{c}" role="img" aria-labelledby="distg-h{c}" aria-describedby="distg-s{c}"></div>'
                  f'<p class="md-n" id="distg-s{c}">有 20 日后收益：经确认 {len(gv[(c, "经确认")])} 天 · 未确认 {len(gv[(c, "未确认")])} 天</p>')
                 if c in (3, 9) else "") + "</div>"
            + f'<h4 class="md-h4">切出去向（转移矩阵）</h4><div class="md-outs">{dest("前段", tm1, c)}{dest("后段", tm2, c)}</div>'
            + f'<p class="md-tl ec-only"><a class="lk" href="#timeline" data-tl-cell="{c}">{icon("arrow")}在时间线上标出这一格的日子</a></p></section>')
    # 图例只留名称和区间；每条的完整说明进提示（12-09）
    note = ('<dl class="mx-legend">'
            f'<div><dt>{trend_mark(2)}{temp_mark(2)}</dt><dd>三角 = 趋势档 · 刻度 = 温度档'
            f'{tip(E("行头三角为趋势档、列头三格刻度为温度档（宽屏格内右上角也有），与时间线色带一致。"), "图形的意思")}</dd></div>'
            f'<div><dt>20 日后</dt><dd>后段 {te[0][:7]} ~ {te[1][:7]} 的均值'
            f'{tip(E(f"后段（{te[0][:7]} ~ {te[1][:7]}）处在该格时，之后 20 个交易日等权全A 的平均收益（红涨绿跌）。"), "20 日后是什么")}</dd></div>'
            f'<div><dt><span class="tag-q">前后段反向</span></dt><dd>前段 {tr[0][:7]} ~ {tr[1][:7]} 方向相反'
            f'{tip(E(f"前段（{tr[0][:7]} ~ {tr[1][:7]}）同一数值的方向相反（两段都超过 ±{pct(REV_EPS, 2)}）。"), "前后段反向是什么")}</dd></div>'
            '<div><dt><span class="mc-bar" aria-hidden="true"><i></i></span>细条</dt><dd>历史占比（相对占比最大的格）</dd></div></dl>')
    return (f'<section id="grid" class="view" aria-labelledby="h-grid" data-title="状态矩阵">'
            + view_header("grid", "", "状态矩阵", "行是趋势档，列是温度档；格名中性化，③ ⑨ 的语义名须经方案 3.3 二次确认或 override 才生效。<span class='nw'>选一格看详情。</span>", asof)
            + '<div class="toolbar mx-tools" hidden><div class="seg mx-metric" role="group" aria-label="格内着色的指标">'
              '<button type="button" data-metric="share" aria-pressed="true">历史占比</button>'
              '<button type="button" data-metric="m20" aria-pressed="false">20 日后均值</button>'
              '<button type="button" data-metric="w20" aria-pressed="false">20 日胜率</button>'
              '<button type="button" data-metric="m5" aria-pressed="false">5 日后均值</button></div>'
              f'<p class="legend mx-key"><span class="lg-k">底色</span><span class="lg"><i class="sw sw-up"></i>正（胜率 &gt; 50%）</span>'
              f'<span class="lg"><i class="sw sw-dn"></i>负（胜率 &lt; 50%）</span><span class="lg">越深离 0（或 50%）越远 · 数字均为后段</span></p></div>'
            + f'<div class="mx-layout"><div class="mx-col"><div class="mx" role="radiogroup" aria-label="3×3 状态矩阵，选一格看详情">{"".join(cells)}</div>{note}</div>'
            + f'<div class="mx-detail" id="mx-detail">{"".join(det)}</div></div>'
            + "</section>")


# ---------------------------------------------------------------------- 02 历史时间线
def timeline_summary_1y(ctx: Ctx) -> str:
    """近 250 个交易日那张图的文字摘要：区间、以窗口起点 = 100 的指数终值、事件天数、各档天数。只陈述数据。"""
    o, ind = ctx.o.tail(250), ctx.ind
    wa = ind["WA"].reindex(o.index).dropna()
    ew = ind["EW"].reindex(o.index).dropna()
    ov = o["override"].fillna("")
    cf = (o["confirmed"].map(yes) & (ov == "") & o["cell"].isin([3, 9])).sum()
    tcnt = o["trend_lvl"].astype(int).value_counts()
    mcnt = o["temp_lvl"].astype(int).value_counts()
    return (f"近 {len(o)} 个交易日：{o.index[0].date()} ~ {o.index[-1].date()}。以窗口起点 = 100 计，"
            f"加权全A 到 {num(wa.iloc[-1] / wa.iloc[0] * 100, 1)}，等权全A 到 {num(ew.iloc[-1] / ew.iloc[0] * 100, 1)}。"
            f"恐慌 override {int((ov == '恐慌').sum())} 天，过热 override {int((ov == '过热').sum())} 天，"
            f"③ / ⑨ 经二次确认（不含 override）{int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。"
            f"趋势 上行 {int(tcnt.get(2, 0))} / 走平 {int(tcnt.get(1, 0))} / 下行 {int(tcnt.get(0, 0))} 天，"
            f"温度 低温 {int(mcnt.get(0, 0))} / 常温 {int(mcnt.get(1, 0))} / 高温 {int(mcnt.get(2, 0))} 天。")


def timeline_summary(ctx: Ctx) -> str:
    """时间线的文字摘要：只陈述数据（区间、指数终值、事件天数、近 250 日各档天数）。"""
    o, ind = ctx.o, ctx.ind
    wa = ind["WA"].reindex(o.index).dropna()
    ew = ind["EW"].reindex(o.index).dropna()
    ov = o["override"].fillna("")
    cf = (o["confirmed"].map(yes) & (ov == "") & o["cell"].isin([3, 9])).sum()
    last = o.tail(250)
    tcnt = last["trend_lvl"].astype(int).value_counts()
    mcnt = last["temp_lvl"].astype(int).value_counts()
    return (f"{o.index[0].date()} ~ {o.index[-1].date()} 共 {len(o)} 个交易日。以起点 = 100 计，"
            f"加权全A 到 {num(wa.iloc[-1] / wa.iloc[0] * 100, 1)}，等权全A 到 {num(ew.iloc[-1] / ew.iloc[0] * 100, 1)}。"
            f"恐慌 override {int((ov == '恐慌').sum())} 天，过热 override {int((ov == '过热').sum())} 天，"
            f"③ / ⑨ 经二次确认（不含 override）{int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。"
            f"近 250 个交易日：趋势 上行 {int(tcnt.get(2, 0))} / 走平 {int(tcnt.get(1, 0))} / 下行 {int(tcnt.get(0, 0))} 天，"
            f"温度 低温 {int(mcnt.get(0, 0))} / 常温 {int(mcnt.get(1, 0))} / 高温 {int(mcnt.get(2, 0))} 天。")


def window_summary(o: pd.DataFrame, ind: pd.DataFrame) -> str:
    """交互时间线「当前区间」的文字摘要。句式和取数与 charts.js 的 summary() 完全相同（指数用页面内嵌的一位小数值），只陈述数据。"""
    wa = [round(float(v), 1) for v in ind["WA"].reindex(o.index)]
    ew = [round(float(v), 1) for v in ind["EW"].reindex(o.index)]
    ov = o["override"].fillna("")
    cf = (o["confirmed"].map(yes) & (ov == "") & o["cell"].isin([3, 9])).sum()
    tcnt = o["trend_lvl"].astype(int).value_counts()
    mcnt = o["temp_lvl"].astype(int).value_counts()
    return (f"当前区间：{o.index[0].date()} ~ {o.index[-1].date()} 共 {len(o)} 个交易日。以区间起点 = 100 计，"
            f"加权全A 到 {num(wa[-1] / wa[0] * 100, 1)}，等权全A 到 {num(ew[-1] / ew[0] * 100, 1)}。"
            f"恐慌 override {int((ov == '恐慌').sum())} 天，过热 override {int((ov == '过热').sum())} 天，"
            f"③ / ⑨ 经二次确认（不含 override）{int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。"
            f"趋势 上行 {int(tcnt.get(2, 0))} / 走平 {int(tcnt.get(1, 0))} / 下行 {int(tcnt.get(0, 0))} 天，"
            f"温度 低温 {int(mcnt.get(0, 0))} / 常温 {int(mcnt.get(1, 0))} / 高温 {int(mcnt.get(2, 0))} 天。")


def readout_html(ctx: Ctx) -> str:
    """交互时间线固定读数行的初始内容（截止日）。结构与 charts.js 的 readout() 相同。"""
    r, o, ind = ctx.r, ctx.o, ctx.ind
    wa = [round(float(v), 1) for v in ind["WA"].reindex(o.index)]
    ew = [round(float(v), 1) for v in ind["EW"].reindex(o.index)]
    sem = r["semantic"] + (f"（过渡方向 {r['direction']}）" if r["direction"] else "")
    rows = [("趋势分", num(r["trend"], 2, True)), ("温度分", num(r["temp"], 2)), ("置信度", num(r["confidence"], 2)),
            ("热 / 恐慌合成", f"{num(r['heat'], 2)} / {num(r['panic'], 2)}"),
            ("加权全A", f"{num(wa[-1], 1)}（区间起点 = 100：{num(wa[-1] / wa[0] * 100, 1)}）"),
            ("等权全A", f"{num(ew[-1], 1)}（区间起点 = 100：{num(ew[-1] / ew[0] * 100, 1)}）")]
    return (f'<div class="rd-h"><b>{ctx.t.date()}  {CIRCLED[ctx.c - 1]} {E(neutral_name(ctx.c))}</b><span class="rd-s">{E(sem)}</span></div>'
            '<dl class="rd-l">' + "".join(f"<div><dt>{E(k)}</dt><dd>{E(v)}</dd></div>" for k, v in rows) + "</dl>")


# 交互时间线的操作说明（12-09：不再常驻页面，进图旁的 ⓘ 提示；读屏仍从图的 aria-describedby 读到）
TLX_OPS = ('<span class="tl h-m">鼠标移到图上看每日读数，点一下固定某天，再点或按 Esc 解除。拖动平移；Ctrl + 滚轮缩放；拖底部滑块选区间。</span>'
           '<span class="tl h-t">轻点图上某一天固定读数，再点一下解除。左右拖动平移；双指缩放；拖底部滑块选区间。</span>'
           '<span class="tl h-k">键盘聚焦图后：← → 逐日，Shift + ← → 每次 20 日，Home / End 到两端，+ / − 缩放，0 重置，Enter 固定，Esc 解除，[ ] 上一个 / 下一个事件。</span>'
           '<span class="tl">图上方的勾选框管每一项画不画：「叠加」画在走势图上，「副图」画在走势图下面单独一格，两个都能勾（12-10）。</span>')


def view_timeline(ctx: Ctx, asof, main: dict | None = None) -> str:
    out, ind, o, p = ctx.out, ctx.ind, ctx.o, ctx.p
    last = o.tail(250)
    svg_all = timeline_svg(out, ind, "tl-all-t", p)
    svg_1y = timeline_svg(out.loc[last.index[0]:], ind, "tl-1y-t", p)
    recent = o.tail(20).iloc[::-1]
    rows = [[str(t.date()), E(r["cell_name"]), E(r["semantic"]), (num(r["trend"], 2, True), ""), (num(r["temp"], 2), ""),
             (num(r["confidence"], 2), ""), E(r["direction"] or "")] for t, r in recent.iterrows()]
    sw = lambda cls: f'<i class="sw {cls}"></i>'  # noqa: E731
    legend = (f'<span class="lg-g"><span class="lg-k">趋势档</span>'
              + "".join(f'<span class="lg">{sw(f"f-t{k}")}{trend_mark(k)}{TREND_NAME[k]}</span>' for k in (2, 1, 0)) + "</span>"
              + f'<span class="lg-g"><span class="lg-k">温度档</span>'
              + "".join(f'<span class="lg">{sw(f"f-m{k}")}{TEMP_NAME[k]}</span>' for k in (0, 1, 2)) + "</span>"
              + '<span class="lg-g"><span class="lg-k">事件</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-pan" d="M1 8h8l-4-7z"/></svg>恐慌 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-hot" d="M1 2h8l-4 7z"/></svg>过热 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="ev-rep" cx="5" cy="5" r="3"/></svg>底部修复</span>'
              + '<span class="lg lg-st"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><rect class="ev-cf" x="4" y="1" width="2" height="8"/></svg>③ / ⑨ 经二次确认（不含 override）</span></span>'
              # 交互图多出的两行：在 ③ / ⑨（实块 = 经确认，细条 = 未确认）和情绪取自哪一侧（上 = 热合成较高，下 = 恐慌合成较高）
              + '<span class="lg-g ec-only"><span class="lg-k">在 ③ / ⑨</span><span class="lg"><i class="lgb on"></i>经确认（含 override）</span>'
                '<span class="lg"><i class="lgb off"></i>未确认</span>'
                '<span class="lg"><svg class="ic cf-end" viewBox="0 0 10 10" aria-hidden="true"><circle class="off" cx="5" cy="5" r="3.5"/></svg>右端圆圈为截止日：虚线空心 = 未确认，实心 = 经确认</span></span>'
              + '<span class="lg-g ec-only"><span class="lg-k">情绪</span><span class="lg"><i class="sk-d h"></i>热合成较高</span>'
                '<span class="lg"><i class="sk-d p"></i>恐慌合成较高</span></span>'
              + ('<span class="lg-g ec-only"><span class="lg-k">超跌分级</span>'
                 + "".join(f'<span class="lg"><i class="sw ovs-sw{k}"></i>{k} 级</span>' for k in (1, 2, 3)) + "</span>" if "ovs" in (main or {}) else "")
              + ('<span class="lg-g ec-only"><span class="lg-k">股债性价比</span><span class="lg"><i class="ln erp"></i>右轴 0–100%</span></span>'
                 if "erp" in (main or {}) else "")
              + '<span class="lg-g"><span class="lg-k">指数</span><span class="lg"><i class="ln wa"></i>加权全A</span><span class="lg"><i class="ln ew"></i>等权全A</span></span>')
    # 勾选框（用户 12-10）：默认与改版前画的内容对应：等权全A、趋势档（背景）、恐慌 / 过热（触发点）叠加，温度分、③ / ⑨ 作副图（我定）
    ly = mc_controls("tlx-ly", main_keys(main, ("cell",)), {"ew": (True, False), "trend": (True, False), "temp": (False, True), "evt": (True, False),
                                                           "cell": (False, True)}, "trend")
    return (f'<section id="timeline" class="view" aria-labelledby="h-timeline" data-title="历史时间线">'
            + view_header("timeline", "02", "历史时间线", "每日所在档位、事件与两维得分，与加权 / 等权全A 对齐在同一时间轴上。", asof)
            + f"""
  <div class="toolbar">
    <div class="seg" role="tablist" aria-label="时间范围" hidden>
      <button role="tab" id="tab-all" aria-selected="true" aria-controls="tl-all" tabindex="0">全部 · {o.index[0].year} 年起</button>
      <button role="tab" id="tab-1y" aria-selected="false" aria-controls="tl-1y" tabindex="-1">近 250 个交易日</button>
    </div>
    <div id="tlx-bar" class="tlx-bar ec-only">
      {mc_ranges("tlx", str(o.index[0].date()), str(o.index[-1].date()))}
      <div class="seg" role="group" aria-label="事件跳转">
        <button type="button" data-ev="-1">{icon("chevron", "ic flip")}上一个事件</button>
        <button type="button" data-ev="1">下一个事件{icon("chevron")}</button>
      </div>
      <label class="tlx-date"><span>跳到日期</span><input type="date" id="tlx-date" min="{o.index[0].date()}" max="{o.index[-1].date()}" aria-describedby="tlx-date-h"></label>
      <span id="tlx-date-h" class="sr">选一天后固定到那一天；休市日落到之后的第一个交易日</span>
      <div class="seg" role="group" aria-label="图层与缩放">
        <button type="button" data-layer="hp" aria-pressed="false">热 / 恐慌合成</button>
        <button type="button" data-act="box" aria-pressed="false">框选放大</button>
        <button type="button" data-act="reset">重置</button>
      </div>
      {tip(TLX_OPS, "时间线怎么操作")}
    </div>
    {ly}
    <p class="legend">{legend}</p>
  </div>
  <p id="tl-sum" class="fig-sum" data-for="tl-all">全部历史：{E(timeline_summary(ctx))}</p>
  <p id="tl-sum-1y" class="fig-sum js-hide" data-for="tl-1y">{E(timeline_summary_1y(ctx))}</p>
  <div class="tl-wrap">
    <div id="tlx" class="tlx ec-only">
      <div id="tlx-read" class="tlx-read">{readout_html(ctx)}</div>
      <p id="tlx-cell" class="tlx-cell" hidden></p>
      <div id="tlx-chart" class="tlx-chart"></div>
    </div>
    <figure id="tl-all" role="tabpanel" aria-labelledby="tab-all" class="fig"><figcaption id="tl-all-t" class="sr">全部历史的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_all}</figure>
    <figure id="tl-1y" role="tabpanel" aria-labelledby="tab-1y" class="fig js-hide"><figcaption id="tl-1y-t" class="sr">近 250 个交易日的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_1y}</figure>
    <div class="tip" aria-hidden="true" hidden></div>
  </div>
  <details class="disc ec-only" id="tl-sumd"><summary>{icon("chevron")}文字摘要<span class="st-s">当前区间</span></summary>
  <p id="tl-sum-x" class="fig-sum"><span class="w-all">{E(window_summary(o, ind))}</span><span class="w-1y">{E(window_summary(last, ind))}</span></p></details>
  <p id="tl-help" class="note">{icon("info")}鼠标移到图上或手指轻点看每日读数；键盘聚焦图后用 ← → 逐日移动，Shift + ← → 每次 20 日，Home / End 到两端。手机上可横向滑动。</p>
  <p id="tlx-help" class="sr">{TLX_OPS}</p>
  <details class="disc"><summary>{icon("chevron")}表格视图：最近 20 个交易日</summary>
  {table(["日期", "网格", "语义状态", "趋势分", "温度分", "置信度", "过渡方向"], rows, num_cols=(3, 4, 5), label="最近 20 个交易日")}
  </details>
</section>""")


# ---------------------------------------------------------------------- 指标拆解（03 依据与验证）
def _trail(ctx: Ctx, col: str, lo: float, hi: float, lines, fmtv, n: int = 60, n_big: int = 250) -> tuple[str, tuple[str, str]]:
    """子项的走势：行内放近 n 日的小线，展开后放近 n_big 日的大一号的线。纵轴固定为该项的取值范围，各行可以直接比。
    只画模型输出里这一列的历史，不另算任何东西。"""
    s = ctx.o[col]
    small = spark_svg(s.tail(n), lines, 96, 24, lo=lo, hi=hi, cls="b-sp")
    big = s.tail(n_big)
    ok = big.dropna()
    if len(ok) < 2:
        return small, ("", "")
    # 小线画的是这一行右侧的数（子打分 / 分位 / 总分），不是左边的原始量：图注和读屏文本都写明画的是什么
    what = {"trend": "趋势分", "temp": "温度分"}.get(col, "子打分" if lo < 0 else "分位")
    aria = (f"近 {len(big)} 个交易日的{what}：最高 {fmtv(float(ok.max()))}（{ok.idxmax().date()}），最低 {fmtv(float(ok.min()))}（{ok.idxmin().date()}），"
            f"截止日 {fmtv(float(ok.iloc[-1]))}。")
    cap = (f'<span class="b-cap">{what}，{big.index[0].date()} ~ {big.index[-1].date()}；最高 {fmtv(float(ok.max()))}（{ok.idxmax().strftime("%m-%d")}），'
           f'最低 {fmtv(float(ok.min()))}（{ok.idxmin().strftime("%m-%d")}）；纵轴 {fmtv(lo)} ~ {fmtv(hi)}，虚线为' + ("档界" if len(lines) > 1 else " 0") + "</span>")
    return small, (f"近 {len(big)} 个交易日的{what}", spark_svg(big, lines, 520, 56, aria, lo=lo, hi=hi, cls="b-big") + cap)


def iv_row(ctx: Ctx, mb) -> str:
    """04 温度分的 IV 项（用户 12-09 要求接入；方案 3.1：三者可用项分位等权）。没有 IV 数据时仍标「未接入」。"""
    r, ir, pr, W = ctx.r, ctx.ir, ctx.pr, PCT_WINDOWS
    if not uses_iv(ctx):
        return _row("IV 分位", "未接入", pv_bar(r["iv"], mb, "未接入"), '<span class="muted">未接入</span>',
                    [("来源指标", "MS-15-01/02/04 期权隐含波动率"), ("状态", f"暂未接入；按方案缺项规则，温度分用其余 {len(TEMP_ITEMS) - 1} 项等权")], "na")
    av = iv_avail(ctx)
    parts = [f"{IV_NAME[c]} IV {pct(ir[c], 1)} · 分位 {pct(pr[c], 1)}" for c in av]
    miss = [IV_NAME[c] for c in IV_CODES if c not in av]
    calc = (f"({' + '.join(pct(pr[c], 1) for c in av)}) ÷ {len(av)} = {pct(r['iv'], 1)}" if av else "—")
    more = [("来源指标", "MS-15-01 300ETF、MS-15-02 50ETF、MS-15-04 500ETF 期权隐含波动率（30日平值）"),
            ("计算", f"三者已出分位的 Pct(·, {W['MS-15-01']} 日) 等权平均：{calc}"),
            ("各品种", "；".join(parts) + (f"；{'、'.join(miss)} 截止日没有分位" if miss else "")),
            ("起止", iv_starts(ctx)),
            ("数据来源", E(ctx.info.get("iv_source", "")))]
    from ..bridge import iv_is_substitute
    # iFinD 文件以后接 tushare 反推（用户 12-14 定）：标签露在行上，不只写在收起的「数据来源」里（test_words 的防误读标签规则）
    sub = '<span class="tag-q">替代口径</span>' if iv_is_substitute(ctx.info) else ""
    return _row("IV 分位", f"{sub}{len(av)} 个品种", pv_bar(r["iv"], mb), pct(r["iv"], 1), more,
                rid="si-iv", trail=_trail(ctx, "iv", 0, 1, list(mb), lambda v: pct(v, 1)))


def _row(name, raw, bar, val, more: list[tuple[str, str]] | None, cls="", rid="", trail=None) -> str:
    sp = trail[0] if trail else ""
    if trail and more is not None and trail[1][0]:
        more = [trail[1]] + list(more)
    head = (f'<span class="b-n">{name}</span><span class="b-raw"><span>{raw}</span>{sp}</span><span class="b-x">{bar}</span>'
            f'<span class="b-v">{val}</span>')
    ida = f' id="{rid}"' if rid else ""
    if not more:
        return f'<div class="b-row {cls}"{ida}><div class="b-s">{head}<span class="b-c"></span></div></div>'
    dl = "".join(f"<div><dt>{E(k)}</dt><dd>{_lib_links(v) if k == '来源指标' else v}</dd></div>" for k, v in more)
    return (f'<details class="b-row {cls}"{ida}><summary class="b-s">{head}<span class="b-c">{icon("chevron")}</span></summary>'
            f'<dl class="b-more">{dl}</dl></details>')


def _src_panel(info) -> str:
    """个股日线来源：工作数据由 mstate build 从 tushare 原始层生成时（info.data_source），否则为旧的腾讯日线。"""
    if (info.get("data_source") or {}).get("panel"):
        return "tushare 个股日线：不复权收盘 + 交易所前收盘，换手率取每日指标"
    return "腾讯行情不复权日线 + 除权信息自算复权"


def _src_wa(info) -> str:
    return "tushare 指数日线" if (info.get("data_source") or {}).get("panel") else "中证指数公司"


def view_breakdown(ctx: Ctx, asof) -> str:
    r, ir, pr, p, info = ctx.r, ctx.ir, ctx.pr, ctx.p, ctx.info
    m = p["trend"]["map"]
    W = PCT_WINDOWS
    src_wa = f"中证全指 000985 日线（{_src_wa(info)}）"
    src_ew = f"个股日线自建等权全A（{_src_panel(info)}）"
    src_panel = '个股日线（同上），按 <var class="v">U</var><sub>t</sub> / <var class="v">U</var><sup>L</sup><sub>t</sub> 股票池'
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tl = int(r["trend_lvl"])
    tc, (n, k, mom) = trend_cols(p), trend_spec(p)
    sn = trend_sub_names(p)
    sl = tc["slope"]
    sl_f = "P0-1" if sl[0].startswith("MS-") else f"MA{n}_t ÷ MA{n}_t−{k} − 1，P0-1 没有这一项"
    mom_src = "、".join(tc["mom"]) + f" {len(tc['mom'])} 个分位均值（加权 / 等权 × {'、'.join(map(str, mom))} 日涨跌幅）"
    trend_rows = [
        _row(sn["t_wa_ma"], "偏离 " + pct(ir[tc["wa_ma"]], 2, True), dv_bar(r["t_wa_ma"]), num(r["t_wa_ma"], 2, True),
             [("来源指标", f"{tc['wa_ma']} 加权全A相对{n}日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_wa)], trail=_trail(ctx, "t_wa_ma", -1, 1, [0], lambda v: num(v, 2, True))),
        _row(sn["t_ew_ma"], "偏离 " + pct(ir[tc["ew_ma"]], 2, True), dv_bar(r["t_ew_ma"]), num(r["t_ew_ma"], 2, True),
             [("来源指标", f"{tc['ew_ma']} 等权全A相对{n}日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_ew)], trail=_trail(ctx, "t_ew_ma", -1, 1, [0], lambda v: num(v, 2, True))),
        _row(sn["t_slope"], "斜率 " + pct(r["slope_mean"], 2, True), dv_bar(r["t_slope"]), num(r["t_slope"], 2, True),
             [("来源指标", f"{sl[0]}、{sl[1]} 均值（加权 {pct(ir[sl[0]], 2, True)}，等权 {pct(ir[sl[1]], 2, True)}）"), ("计算", sl_f),
              ("映射", f"clip(s ÷ {pct(m['slope'], 0)})"), ("数据来源", "同上两项")], trail=_trail(ctx, "t_slope", -1, 1, [0], lambda v: num(v, 2, True))),
        _row(sn["t_breadth"], "占比 " + pct(ir[tc["breadth"]], 1), dv_bar(r["t_breadth"]), num(r["t_breadth"], 2, True),
             [("来源指标", f"{tc['breadth']} 站上{n}日线占比"), ("映射", f"clip((b − {pct(m['breadth_mid'], 0)}) ÷ {pct(m['breadth_scale'], 0)})"), ("数据来源", src_panel)], trail=_trail(ctx, "t_breadth", -1, 1, [0], lambda v: num(v, 2, True))),
        _row(sn["t_mom"], "分位均值 " + pct(r["mom_pct"], 1), dv_bar(r["t_mom"]), num(r["t_mom"], 2, True),
             [("来源指标", mom_src),
              ("映射", f"clip((m − {pct(m['mom_mid'], 0)}) ÷ {pct(m['mom_scale'], 0)})；分位窗口 {W[tc['mom'][0]]} 日"), ("数据来源", "加权全A + 自建等权全A")], trail=_trail(ctx, "t_mom", -1, 1, [0], lambda v: num(v, 2, True))),
        _row("趋势分", "五项等权平均", dv_bar(r["trend"]), num(r["trend"], 2, True), None, "tot", trail=_trail(ctx, "trend", -1, 1, list(tb), lambda v: num(v, 2, True))),
    ]
    heat, panic = r["heat"], r["panic"]
    n_items = len(TEMP_ITEMS)
    ml = int(r["temp_lvl"])
    senti_more = [
        ("情绪极端度", f"max(热合成, 恐慌合成) = max({pct(heat, 1)}, {pct(panic, 1)}) = {pct(r['senti'], 1)}"),
        ("热合成", f"(涨停占比分位 {pct(pr['OS-13-02'], 1)} + 换手率分位 {pct(pr['MS-18-01'], 1)} + (1 − 跌停占比分位) {pct(1 - pr['OS-04-02'], 1)}) ÷ 3 = {pct(heat, 1)}"),
        ("恐慌合成", f"(跌停占比分位 {pct(pr['OS-04-02'], 1)} + (1 − 涨停占比分位) {pct(1 - pr['OS-13-02'], 1)} + 换手率分位 {pct(pr['MS-18-01'], 1)}) ÷ 3 = {pct(panic, 1)}"),
        ("原始值", f"涨停家数占比 {pct(ir['OS-13-02'], 2)}（OS-13-02），跌停家数占比 {pct(ir['OS-04-02'], 2)}（OS-04-02），全市场换手率 {pct(ir['MS-18-01'], 2)}（MS-18-01）"),
        ("分位窗口", f"涨跌停 {W['OS-13-02']} 日，换手率 {W['MS-18-01']} 日"),
    ]
    temp_rows = [
        _row("RV 分位", f"RV20 {pct(ir['MS-10-01'], 1)}", pv_bar(r["rv"], mb), pct(r["rv"], 1),
             [("来源指标", "MS-10-01 全A RV20"), ("计算", f"Pct(RV20, {W['MS-10-01']} 日)"), ("数据来源", src_wa)], rid="si-rv", trail=_trail(ctx, "rv", 0, 1, list(mb), lambda v: pct(v, 1))),
        iv_row(ctx, mb),
        _row("平均相关性分位", f"相关系数 {num(ir['MS-11-01'], 3)}", pv_bar(r["corr"], mb), pct(r["corr"], 1),
             [("来源指标", "MS-11-01 个股平均相关性（20日）：所有股票对的相关系数等权平均"), ("计算", f"Pct(·, {W['MS-11-01']} 日)"), ("数据来源", src_panel)], rid="si-corr", trail=_trail(ctx, "corr", 0, 1, list(mb), lambda v: pct(v, 1))),
        _row("情绪极端度", f"热 {pct(heat, 1)} / 恐慌 {pct(panic, 1)}", pv_bar(r["senti"], mb), pct(r["senti"], 1), senti_more, trail=_trail(ctx, "senti", 0, 1, list(mb), lambda v: pct(v, 1))),
        _row("温度分", f"可用 {int(r['n_temp'])} / {n_items} 项等权平均", pv_bar(r["temp"], mb), num(r["temp"], 2), None, "tot", trail=_trail(ctx, "temp", 0, 1, list(mb), lambda v: num(v, 2))),
    ]
    groups = {g["key"]: g for g in confirm_groups(ctx)}
    # 按方案的两侧分组：恐慌一侧决定 ⑨ 的语义名，过热一侧决定 ③；底部修复是过渡标记。今日格所在一侧排在前面
    sides = [("恐慌一侧", "决定 ⑨ 是否用语义名「恐慌出清」", ["pan_ovr", "pan_aux"]),
             ("过热一侧", "决定 ③ 是否用语义名「过热冲顶」", ["hot_ovr", "hot_cf"]),
             ("底部修复", "⑨ 之后的过渡标记", ["repair"])]
    if ctx.c != 9:
        sides[0], sides[1] = sides[1], sides[0]
    ghtml = []
    for side, sub, keys in sides:
        items = []
        for k in keys:
            g = groups.pop(k)
            rc, rt = group_result(g)
            tgt = f'<span class="cg-tg">→ {label(g["target"])}</span>' if g["target"] else ""
            items.append(f'<article class="cg{"" if g["applies"] else " off"}" aria-labelledby="cg-{g["key"]}">'
                         f'<header class="cg-h"><h5 id="cg-{g["key"]}">{E(g["title"])}</h5>{tgt}{tip(E(g["effect"]), "触发后会怎样")}{tbd(g["key"])}'
                         f'<span class="res res-{rc}">{E(rt)}</span></header>'
                         f'{logic_html(g["node"], key=g["key"])}</article>')   # 「触发后会怎样」原是一句，进提示（12-09）
        ghtml.append(f'<section class="cside"><h4 class="cside-h">{E(side)}<span>{E(sub)}</span></h4>{"".join(items)}</section>')
    assert not groups, f"未展示的条件组：{list(groups)}"
    jump = ('<nav class="seg seg-links" aria-label="本页分区">'
            '<a href="#subitems-trend"><b>A</b>趋势分</a><a href="#subitems-temp"><b>B</b>温度分</a><a href="#subitems-confirm"><b>C</b>二次确认与特殊状态</a></nav>')
    return (f'<section id="subitems" class="view" aria-labelledby="h-subitems" data-title="指标拆解">'
            + view_header("subitems", "", "指标拆解", f"截止日 {asof} 的趋势分、温度分怎么来的，以及方案 3.3 二次确认与特殊状态逐条判定。点一行看指标编号、公式和来源。", asof)
            + jump
            + f"""
  <section id="subitems-trend" class="blk" aria-labelledby="h-bt">
    <header class="blk-h">
      <div><h3 id="h-bt" class="st"><span class="blk-k">A</span>趋势分</h3><p class="blk-d">&gt; {num(tb[1], 2, True)} 上行 · &lt; {num(tb[0], 2, True)} 下行{ma_tag(p)}{tip(E("五项 clip 子打分等权平均（方案 2.1）。" + ma_why(p)), "趋势分怎么算")}</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["trend"], 2, True)}</p>{band_label("t", tl)}</div>
    </header>
    <div class="b-list b-dv" style="{guide_style("dv", tb)}">
      <div class="b-head" aria-hidden="true"><span class="b-n">子项</span><span class="b-raw">原始量<span class="b-hx">小线：近 60 日子打分</span></span><span class="b-x">{axis_ticks("dv", tb)}</span><span class="b-v">子打分</span><span class="b-c"></span></div>
      {"".join(trend_rows)}
    </div>
  </section>
  <section id="subitems-temp" class="blk" aria-labelledby="h-bm">
    <header class="blk-h">
      <div><h3 id="h-bm" class="st"><span class="blk-k">B</span>温度分</h3><p class="blk-d">&lt; {num(mb[0], 2)} 低温 · &gt; {num(mb[1], 2)} 高温 · 有效 {int(r["n_temp"])} / {n_items} 项{" · 低置信" if r["low_conf"] else ""}{tip(E("各项为 0–100% 分位，有效项等权平均（方案 3.1）。"), "温度分怎么算")}</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["temp"], 2)}</p>{band_label("m", ml)}</div>
    </header>
    <div class="b-list b-pv" style="{guide_style("pv", mb)}">
      <div class="b-head" aria-hidden="true"><span class="b-n">项</span><span class="b-raw">原始值<span class="b-hx">小线：近 60 日分位</span></span><span class="b-x">{axis_ticks("pv", mb)}</span><span class="b-v">分位</span><span class="b-c"></span></div>
      {"".join(temp_rows)}
    </div>
    <p class="note b-key"><span><i class="kb m0"></i>&lt; {pct(mb[0], 0)}</span><span><i class="kb m1"></i>{pct(mb[0], 0)} ~ {pct(mb[1], 0)}</span><span><i class="kb m2"></i>&gt; {pct(mb[1], 0)}</span><span><i class="kb na"></i>{"" if uses_iv(ctx) else "未接入 / "}无数据（不计入，不按 0 处理）</span></p>
  </section>
  <section id="subitems-confirm" class="blk" aria-labelledby="h-bc">
    <header class="blk-h"><div><h3 id="h-bc" class="st"><span class="blk-k">C</span>二次确认与特殊状态</h3>
      <p class="blk-d"><span class="tag-q">缺数据按不满足</span>{tip(E("按方案 3.3 与第六章原样列出判断逻辑。每条给出当前值、阈值和判定；组结论取模型输出。模型把缺数据当作不满足。"), "这一节怎么读")}</p></div></header>
    <div class="cgs">{"".join(ghtml)}</div>
  </section>
</section>""")


# ---------------------------------------------------------------------- 模型验证（03 依据与验证）
def view_eval(ctx: Ctx, asof) -> str:
    ev = ctx.ev
    tr, te = ev["train"], ev["test"]
    a, b = {r["cell"]: r for r in ev["cells"]["前段"]}, {r["cell"]: r for r in ev["cells"]["后段"]}
    rows = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        # ③ ⑨ 两行的数含经 3.3 确认的日子：和状态矩阵格内同样写明，免得把 ⑨ 的数读成「未确认日的表现」。
        # 截止日标记带上它自己的确认状态（未确认时虚线框，同矩阵格），旁边的口径标注写「样本含…」，两句不会被连读成「截止日已确认」
        st_today = today_status(ctx)
        tag = (f'<span class="tag-today{" is-wait" if st_today == "未确认" else ""}">截止日{" · " + E(st_today) if st_today else ""}</span>' if c == ctx.c else "")
        rows.append([E(label(c)) + tag + ('<span class="row-x">样本含经确认日</span>' if c in (3, 9) else ""),
                     (str(x["days"]), ""), (str(y["days"]), ""),
                     (pct(x["mean5"], 2, True), ret_cls(x["mean5"])), (pct(y["mean5"], 2, True), ret_cls(y["mean5"])),
                     (pct(x["mean20"], 2, True), ret_cls(x["mean20"])), (pct(y["mean20"], 2, True), ret_cls(y["mean20"])),
                     (pct(x["win20"], 0), ""), (pct(y["win20"], 0), "")])
    ba, bb = {r["state"]: r for r in ev["base"]["前段"]}, {r["state"]: r for r in ev["base"]["后段"]}
    for k in ("60日线上", "60日线下"):
        x, y = ba[k], bb[k]
        rows.append([(f"基准：等权全A {k}", "base"), (str(x["days"]), "base"), (str(y["days"]), "base"),
                     (pct(x["mean5"], 2, True), "base"), (pct(y["mean5"], 2, True), "base"),
                     (pct(x["mean20"], 2, True), "base"), (pct(y["mean20"], 2, True), "base"),
                     (pct(x["win20"], 0), "base"), (pct(y["win20"], 0), "base")])
    t_cells = table(["网格", "天数·前", "天数·后", "5日·前", "5日·后", "20日·前", "20日·后", "20日胜率·前", "20日胜率·后"], rows,
                    num_cols=tuple(range(1, 9)), cls="dense", labelledby="ev-cells")
    info_rows = []
    for seg in ("前段", "后段"):
        for h in ("5", "20"):
            d = ev["info"][seg][h]
            wu, wd = d["within_base"]["60日线上"], d["within_base"]["60日线下"]
            info_rows.append([f"{seg} · {h} 日", (num(d["eta2_model"], 3), ""), (num(d["eta2_base"], 3), ""),
                              (num(wu["eta2"], 3), ""), (num(wd["eta2"], 3), ""), (p_value(d["p_model"]), ""), (p_value(d["p_base"]), "")])
    t_info = table(["区间 · 期限", "η² 九格", "η² 基准", "η² 九格｜60日线上", "η² 九格｜60日线下", "p 九格", "p 基准"], info_rows, num_cols=(1, 2, 3, 4, 5, 6), labelledby="ev-info")
    ic = ev["oos_ic"]
    ic_rows = [[f"{h} 日", (num(ic[h]["ic_model"], 3, True), ""), (num(ic[h]["ic_base"], 3, True), ""), (str(ic[h]["n"]), "")] for h in ic]
    t_ic = table(["期限", "九格", "基准", "后段天数"], ic_rows, num_cols=(1, 2, 3), cls="narrow", label="样本外秩相关")
    # 图上画的前段 / 后段数也写进表里（图对读屏是隐藏的，表是它的文字版）
    st_rows = []
    for k, v in ev["stability"].items():
        x, xa, xb = v["全段"], v["前段"], v["后段"]
        st_rows.append([E(k), (num(xa["per_year"], 1), ""), (num(xb["per_year"], 1), ""), (num(x["per_year"], 1), ""),
                        (num(x["mean_days"], 1), ""), (num(x["median_days"], 0), ""),
                        (str(xa["flip_back_5d"]), ""), (str(xb["flip_back_5d"]), ""), (str(x["flip_back_5d"]), "")])
    # 表头用和「各格收益」表相同的短写（前 / 后 / 全），九列在 1280 宽下不用横向滚动
    t_st = table(["做法", "每年切换·前", "每年切换·后", "每年切换·全", "平均持续·全", "持续中位数·全",
                  "5日切回·前", "5日切回·后", "5日切回·全"], st_rows, num_cols=tuple(range(1, 9)), cls="dense", labelledby="ev-st")
    tg = today_group_prefix(ctx)
    small = small_groups(ev["semantic"])
    few = lambda g: " few" if g["group"] in small else ""  # noqa: E731  样本少的数值：虚下划线（虚线即未定）
    sem_rows = [[E(r["group"]) + ('<span class="tag-today">截止日属此组</span>' if tg and r["group"].startswith(tg) else "")
                 + (SMALL_TAG if r["group"] in small else ""), (str(r["days"]), few(r)), (str(r.get("episodes", "")), few(r)),
                 (pct(r["mean5"], 2, True), ret_cls(r["mean5"]) + few(r)),
                 (pct(r["mean20"], 2, True), ret_cls(r["mean20"]) + few(r)), (pct(r["win20"], 0), few(r))] for r in ev["semantic"]]
    t_sem = table(["分组（全样本）", "天数", "段数", "5 日后", "20 日后", "20 日胜率"], sem_rows, num_cols=(1, 2, 3, 4, 5), cls="narrow", labelledby="ev-sem")
    s = ev.get("sensitivity")
    sens = ""
    if s:
        bst = s["best"]
        # 散点图上的各组也列成表（图对读屏是隐藏的）：评估只保存了前段 η² 最高的这几组
        is_best = lambda g: all(abs(float(g[k]) - float(bst[k])) < 1e-9 for k in ("g", "m", "kt", "km"))  # noqa: E731
        is_orig = lambda g: (float(g["g"]) == 1.0 and float(g["m"]) == 1.0 and int(g["kt"]) == int(ctx.p["trend"]["confirm_days"])  # noqa: E731
                             and int(g["km"]) == int(ctx.p["temperature"]["confirm_days"]))
        g_rows = [[f"×{num(g['g'], 2)}", (f"×{num(g['m'], 2)}", ""), (f"{int(g['kt'])} / {int(g['km'])}", ""),
                   (num(g["eta2_train"], 3), ""), (num(g["sw_train"], 1), ""),
                   "前段最优" if is_best(g) else "方案原参数" if is_orig(g) else ""] for g in s["grid"]]
        t_grid = table(["阈值带", "映射常数", "K 趋势 / 温度", "前段 η²（20日）", "前段每年切换", "备注"], g_rows, num_cols=(1, 2, 3, 4), cls="narrow",
                       label=f"保存下来的 {len(s['grid'])} 组参数")
        # 定参说明原文进提示（12-09 精简），页面上只留网格组数和前段最优参数
        sens_long = (f"在前段（{tr[0]} ~ {tr[1]}）对阈值带宽度（×0.5 / ×1 / ×1.5）、映射常数（×0.75 / ×1 / ×1.25）、确认天数（趋势 3/5/8、温度 2/3/5）共 {s['n_grid']} 组做网格，"
                     f"目标是前段 20 日 η² 最大、且每年切换次数不多于原参数。前段最优：阈值带 ×{num(bst['g'], 2)}、映射常数 ×{num(bst['m'], 2)}、"
                     f"K = {int(bst['kt'])}/{int(bst['km'])}，前段 η² {num(bst['eta2_train'], 3)}（原参数 {num(s['orig_train']['eta2'], 3)}）。")
        sens_p = (f'<p class="note">网格 {s["n_grid"]} 组 · 前段最优 阈值带 ×{num(bst["g"], 2)} · 映射常数 ×{num(bst["m"], 2)} · '
                  f'K = {int(bst["kt"])}/{int(bst["km"])}{tip(E(sens_long), "怎么定参")}</p>')
        sens = f"""
  <details class="disc" id="eval-sens" open><summary>{icon("chevron")}前段定参、后段验证（walk-forward）</summary>
  {sens_p}
  <div class="cvs"><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>前段各组参数：每年切换次数与 η²</span><span class="st-s">评估只保存了前段 η² 最高的 {len(s['grid'])} 组（共 {s['n_grid']} 组）</span></figcaption><div class="ch" id="ch-grid" style="height:240px"></div></figure><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>从前段到后段的 η²</span><span class="st-s">方案原参数与前段最优参数</span></figcaption><div class="ch" id="ch-wf" style="height:240px"></div></figure></div>
  {table(["参数", "前段 η²（20日）", "后段 η²（20日）", "后段每年切换"], [
      ["方案原参数", (num(s['orig_train']['eta2'], 3), ""), (num(s['test']['orig']['eta2'], 3), ""), (num(s['test']['orig']['sw'], 1), "")],
      ["前段最优参数", (num(bst['eta2_train'], 3), ""), (num(s['test']['best']['eta2'], 3), ""), (num(s['test']['best']['sw'], 1), "")]], num_cols=(1, 2, 3), cls="narrow", label="前段定参、后段验证")}
  <h4 class="st st-4">保存下来的 {len(s['grid'])} 组参数<span class="st-s">前段 η² 从高到低 · 原参数前段每年切换 {num(s['orig_train']['sw'], 1)} 次</span></h4>
  {t_grid}
  </details>"""
    kd_rows = []
    for k in ev["key_dates"]:
        if k.get("cell") is None:
            kd_rows.append([k["date"], E(k["note"]), "—", E(k["semantic"]), ("", ""), ("", ""), ""])
        else:
            # 日期可以直接跳到时间线上那一天（交互图会固定这一天；静态图时就是普通的视图跳转）
            kd_rows.append([f'<a class="lk-d" href="#timeline" data-tl-date="{k["date"]}">{k["date"]}</a>', E(k["note"]), E(k["name"]), E(k["semantic"]), (num(k["trend"], 2, True), ""), (num(k["temp"], 2), ""),
                            E("；".join(x for x in [k.get("pending", ""), k.get("direction", "")] if x))])
    t_kd = table(["日期", "事件", "网格", "语义状态", "趋势分", "温度分", "待确认 / 过渡"], kd_rows, num_cols=(4, 5), label="关键时点")
    m1, m2 = ev["transition"]["前段"], ev["transition"]["后段"]
    cov = ev["coverage"]
    stab = list(ev["stability"].values())
    full = stab[0]["全段"] if stab else None
    none_ = stab[-1]["全段"] if stab else None
    # 关键读数：③ / ⑨ 两组并列（今日所在格；不在 ③ ⑨ 时看 ⑨），标出今日所属；样本外秩相关九格与基准并列，同等字重
    gc = ctx.c if ctx.c in (3, 9) else 9
    # 截止日所属组在前；样本量写在数值前；样本少的组加限定（与下方表格同一规则）
    pair = sorted((g for g in ev["semantic"] if g["group"].startswith(CIRCLED[gc - 1])),
                  key=lambda g: not (bool(tg) and g["group"].startswith(tg)))

    def pair_cell(g):
        nm = g["group"].replace(CIRCLED[gc - 1] + " ", "")
        mine = bool(tg) and g["group"].startswith(tg)
        return (f'<div class="pr{" mine" if mine else ""}{" few" if g["group"] in small else ""}"><dt>{E(nm)}' + ('<span class="tag-today">截止日属此组</span>' if mine else "")
                + (SMALL_TAG if g["group"] in small else "") + "</dt>"
                f'<dd class="pr-n">{g.get("episodes", "—")} 段 · {g["days"]} 天</dd>'
                f'<dd class="pr-v {ret_cls(g["mean20"], REV_EPS)}">{pct(g["mean20"], 1, True)}</dd>'
                f'<dd class="pr-s">胜率 {pct(g["win20"], 0)}</dd></div>')
    tiles = []
    if pair:
        few = [g["group"].replace(CIRCLED[gc - 1] + " ", "").split("（")[0] for g in pair if g["group"] in small]
        tiles.append(("pair", f"{CIRCLED[gc - 1]} 之后 20 日的等权全A 平均收益（按方案 3.3 确认与否，全样本）",
                      '<dl class="prs">' + "".join(pair_cell(g) for g in pair) + "</dl>",
                      "日度重叠计算，" + (f"{'、'.join(few)}一组样本少，" if few else "") + "只作参考"))
    icm, icb = ic["20"]["ic_model"], ic["20"]["ic_base"]
    icd = icm - icb
    tiles.append(("pair", "样本外 20 日秩相关（后段）",
                  f'<dl class="prs"><div class="pr"><dt>九格</dt><dd class="pr-v">{num(icm, 3, True)}</dd></div>'
                  f'<div class="pr"><dt>基准：单用 60 日线</dt><dd class="pr-v">{num(icb, 3, True)}</dd></div></dl>',
                  f"后段 {ic['20']['n']} 天 · 九格{'高于' if icd > 0 else '低于'}基准 {num(abs(icd), 3)}" if abs(icd) >= 5e-4 else f"后段 {ic['20']['n']} 天 · 九格与基准持平"))
    if full and none_:
        tiles.append(("one", "每年切换次数", f'<p class="pr-v">{num(full["per_year"], 1)}</p>', f"不用阈值带和连续确认时 {num(none_['per_year'], 1)} 次"))
    tiles.append(("one", "过渡态占比", f'<p class="pr-v">{pct(cov["transition_share"], 0)}</p>',
                  f"任一维距档界 ≤ {num(ctx.p['confidence']['transition_band'], 2)} 的交易日"))
    tiles_html = '<div class="stats">' + "".join(
        f'<section class="stat stat-{k_}" aria-label="{E(l_)}"><p class="stat-l">{E(l_)}</p>{v_}<p class="stat-s">{E(d_)}</p></section>'
        for k_, l_, v_, d_ in tiles) + "</div>"
    # 转移矩阵里与 override 跨格有关的切换（切换当天或前一天带 override）：逐格列出「几次里有几次」
    ovt = override_transitions(ctx)
    parts = []
    for seg, mm in (("前段", m1), ("后段", m2)):
        hit = [f"{CIRCLED[i]} → {CIRCLED[j]} {mm[i][j]} 次里 {ovt[seg][i][j]} 次" for i in range(9) for j in range(9) if ovt[seg][i][j]]
        parts.append(f"{seg}：" + ("、".join(hit) if hit else "没有"))
    ovt_note = "切换当天或前一天带 override 的切换（override 跨格生效，当天直接记为 ③ / ⑨，次日可能又回到原格）。" + "；".join(parts) + "。"
    # 「5 日内切回次数」是区间累计数，两段长度差很多：副标题写明各段多长（年数按评估同一口径：交易日 ÷ 244）
    n_a, n_b = sum(r_["days"] for r_ in ev["cells"]["前段"]), sum(r_["days"] for r_ in ev["cells"]["后段"])
    fb_sub = (f'<span>区间累计次数，不是每年次数</span>'
              f'<span>前段 {n_a} 个交易日（约 {num(n_a / 244, 1)} 年） · 后段 {n_b} 个交易日（约 {num(n_b / 244, 1)} 年）</span>')
    reps = ev["repairs"]
    # 每次修复一行；结果文字开头的「底部修复：」与行首重复，显示时去掉（12-09 精简，其余一字不改）
    rep_lines = ("".join(f"<span>底部修复 {r_['start']} ~ {r_['end'] or '进行中'} · {E(str(r_['outcome']).removeprefix('底部修复：'))}</span>" for r_ in reps)
                 if reps else "<span>底部修复 没有触发</span>")
    # 哑铃图的文字摘要：原来一句话（分号连接），拆成两行短事实（12-09），数字和措辞不变；id 仍是 db-s（图的 aria-describedby 指向它）
    db_a, _, db_b = dumbbell_summary(ev).rstrip("。").partition("；")
    # 解读须知、η² 说明、表头说明：原文一字不改，收进折叠或提示（12-09 精简）
    read_li = (f"<li>有效区间 {E(ev['first'])} ~ {E(ev['last'])}（分位要有效值满 40% 窗口才出数，加权全A 数据 {wa_start(ctx).year} 年起，所以 {E(ev['first'][:7])} 前没有判断）。"
               f"前段 {tr[0]} ~ {tr[1]}，后段 {te[0]} ~ {te[1]}。</li>"
               "<li>未来收益用等权全A（自建），按日重叠计算，p 值偏乐观，只作参考。</li>"
               "<li>样本外检验：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。</li>")
    eta_long = "η² = 组间平方和 ÷ 总平方和，表示分组能解释多少未来收益差异；组越多 η² 天然越大，所以另看“60 日线同一侧内部”九格还能解释多少（第 4、5 列）。p 为 Kruskal–Wallis 检验。"
    lgw_long = "③ ⑨ 两行的样本里含经确认的日子；确认与否分开看，见下方「③ / ⑨ 确认与否」"
    st_long = "表头的前 / 后 / 全指前段、后段、全段。持续天数的单位是交易日；「5日切回」是切出去 5 个交易日内又切回原格的次数（区间累计）。"
    return (f'<section id="eval" class="view" aria-labelledby="h-eval" data-title="模型验证">'
            + view_header("eval", "", "模型验证", "九格有没有增量信息、稳不稳（方案第八章）。先看关键读数和解读须知，证据在下方。", asof)
            + tiles_html
            + f"""
  <details class="disc" id="eval-read"><summary>{icon("chevron")}解读须知<span class="st-s">有效区间 {E(ev['first'])} ~ {E(ev['last'])} · p 值偏乐观</span></summary>
    <ul>{read_li}</ul></details>
  {trend_cmp_html(ctx)}
  <section class="sec" aria-labelledby="db-t">
    <h3 id="db-t" class="st">前段 vs 后段：各格之后 20 日的等权全A 平均收益</h3>
    <p class="legend"><span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-a" cx="5" cy="5" r="3.5"/></svg>前段 {tr[0][:7]} ~ {tr[1][:7]}</span>
      <span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-b" cx="5" cy="5" r="3.5"/></svg>后段 {te[0][:7]} ~ {te[1][:7]}</span>
      <span class="lg muted db-wl">右侧数值红涨绿跌 · 天数见下表<span class="kb-only"> · 聚焦图后用 ↑ ↓ 逐行读出</span></span><span class="lg muted db-cl">各格数值与天数见下表</span>
      <span class="lg lg-w"><span class="tag-q">③ ⑨ 含经确认日</span>{tip(E(lgw_long), "③ ⑨ 两行的口径")}</span></p>
    <p id="db-s" class="fig-sum md-ln"><span>{E(db_a)}</span><span>{E(db_b)}</span></p>
    <div class="fig-x db-f">{dumbbell_svg(ev, today=ctx.c)}{dumbbell_svg(ev, compact=True, today=ctx.c)}</div>
  </section>
  <section class="sec" aria-labelledby="ev-cells">
    <h3 id="ev-cells" class="st">各格之后 5 / 20 个交易日的等权全A 收益（均值）</h3>
    {t_cells}
  </section>
  <section class="sec" aria-labelledby="ev-info">
    <h3 id="ev-info" class="st">增量信息：九格 vs “单用 60 日线”</h3>
    <p class="note">η² 与 p 的含义{tip(E(eta_long), "η² 与 p 的含义")}</p>
    <div class="cvs"><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>η²：分组能解释多少未来收益差异</span><span class="st-s">数值见下表</span></figcaption><div class="ch" id="ch-info" style="height:220px"></div></figure><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>样本外秩相关（后段）</span><span class="st-s">前段均值作预测</span></figcaption><div class="ch" id="ch-ic" style="height:220px"></div></figure></div>
    {t_info}
    <h4 class="st st-4">样本外秩相关</h4>
    {t_ic}
  </section>
  {sens}
  <section class="sec" aria-labelledby="ev-sem">
    <h3 id="ev-sem" class="st">③ / ⑨ 确认与否、底部修复</h3>
    <figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>各组之后 20 日的等权全A 平均收益</span><span class="st-s md-ln"><span>分组为全样本 · 基准「单用 60 日线」分前段、后段</span><span>淡色虚线框 = 样本少 · 超出横轴的条截到边上、数值照写</span></span></figcaption><div class="ch" id="ch-sem" style="height:300px"></div></figure>
    {t_sem}
    <p class="note md-ln">{rep_lines}<span>全段 override · 过热 {cov['override_hot']} 天 · 恐慌 {cov['override_panic']} 天</span><span>过渡态占 {pct(cov['transition_share'], 0)} 的交易日</span></p>
  </section>
  <section class="sec" aria-labelledby="ev-st">
    <h3 id="ev-st" class="st">切换稳定性（前段、后段，以及 {E(ev['first'])} 起全段）</h3>
    <div class="cvs"><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>每年切换次数</span><span class="st-s">前段、后段、全段</span></figcaption><div class="ch" id="ch-sw" style="height:220px"></div></figure><figure class="cv ec-only" aria-hidden="true"><figcaption class="cv-t"><span>5 日内切回次数</span><span class="st-s md-ln">{fb_sub}</span></figcaption><div class="ch" id="ch-fb" style="height:220px"></div></figure></div>
    {t_st}
    <p class="note">前 / 后 / 全 = 前段 / 后段 / 全段 · 单位：交易日{tip(E(st_long), "表头怎么读")}</p>
  </section>
  <details class="disc" id="eval-mx"><summary>{icon("chevron")}转移矩阵（切换事件次数，行 = 切出格，列 = 切入格）</summary>
    <div class="toolbar tm-tools" hidden><div class="seg" role="group" aria-label="矩阵里显示的数">
      <button type="button" data-tm="n" aria-pressed="true">次数</button><button type="button" data-tm="p" aria-pressed="false">行占比</button></div>
      <p class="legend"><span class="lg"><i class="tm-dot"></i>其中有切换当天或前一天带 override 的次数</span></p></div>
    <div class="two">{_matrix(m1, "前段", ovt["前段"])}{_matrix(m2, "后段", ovt["后段"])}</div>
    <p class="note">{E(ovt_note)}</p>
    <p class="note">前后两段都有 ≥ 5 次切出的格，行分布的总变差距离平均 {num(ev['transition']['drift']['mean_tvd'], 2)}（0 = 相同，1 = 完全不同）。</p>
  </details>
  <details class="disc" id="eval-dates"><summary>{icon("chevron")}关键时点</summary>
  {t_kd}
  </details>
</section>""")


def _matrix(m, title, ov=None):
    """转移矩阵表。ov 是同样大小的矩阵：每个格子里，切换当天或前一天带 override 的次数（标一个小点，并写进提示）。
    每格同时带上行占比（data-p），页面上可以在「次数 / 行占比」之间切换。"""
    mx = max(max(r) for r in m) or 1
    head = "".join(f'<th scope="col">{CIRCLED[j]}</th>' for j in range(9))
    rows = []
    for i in range(9):
        tds = []
        tot = sum(m[i])
        for j in range(9):
            v = m[i][j]
            a = 0 if v == 0 else 10 + 55 * v / mx  # 底色深浅（%），只随次数变
            k = ov[i][j] if ov else 0
            share = f"{v / tot * 100:.0f}%" if v and tot else ""
            tip = f"{CIRCLED[i]} → {CIRCLED[j]}：{v} 次" + (f"，占该格切出的 {share}" if share else "") + (f"；其中 {k} 次切换当天或前一天有 override" if k else "")
            tds.append(f'<td style="--a:{a:.0f}%" title="{tip}" data-n="{v or ""}" data-p="{share}"{" data-o" if k else ""}>{v or ""}'
                       + (f'<span class="sr">，其中 {k} 次与 override 有关</span>' if k else "") + "</td>")
        rows.append(f'<tr><th scope="row">{CIRCLED[i]}</th>{"".join(tds)}</tr>')
    return (f'<div class="tw" tabindex="0" role="region" aria-label="{title}转移矩阵"><table class="tm"><caption>{title}</caption>'
            f'<thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


# ---------------------------------------------------------------------- 方法与数据（03 依据与验证）
def view_method(ctx: Ctx, asof) -> str:
    info, ev, p = ctx.info, ctx.ev, ctx.p
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tx, mx = p["trend"]["exit"], p["temperature"]["exit"]
    cf, br, ov = p["confidence"], p["bottom_repair"], p["override"]
    W = PCT_WINDOWS
    wa_last, panel_end = str(info.get("wa_last", "")), str(info.get("panel_end", ""))
    wa_first = wa_start(ctx)
    on_iv = uses_iv(ctx)
    n_dv = len(TEMP_ITEMS) if on_iv else len(TEMP_ITEMS) - 1
    temp_rule = (f"RV、IV、相关性、情绪极端度四项分位可用项等权（3.1；IV 分位 = 300ETF、50ETF、500ETF 期权 30 日平值 IV 三者已出分位的等权平均）"
                 if on_iv else "RV、相关性、情绪极端度三项分位等权（IV 暂未接入，按方案缺项规则用其余项）")
    repair_iv = f"、IV 分位均值连续 {br['iv_fall_days']} 日下降" if on_iv else ""
    rollback_iv = f" 或 IV 分位 &gt; {pct(br['rollback_iv'], 0)}" if on_iv else ""
    tbd_iv = (f"IV 分位均值“连续 {br['iv_fall_days']} 日下降”取连续 {br['iv_fall_days']} 个交易日每天都比前一天低，缺数据按不满足。" if on_iv
              else "IV 连降条件因无 IV 数据跳过（标在数据质量里），否则底部修复永远不会触发。")
    gap_iv = ("" if on_iv else
              f"<li>期权 IV（MS-15-01/02/04）暂未接入（2026-12-02 决定暂不使用），温度分按其余 {n_dv} 项。</li>")
    pe_first = ctx.ind["MS-27-01"].first_valid_index()
    pe_ps = ev['coverage'].get('pe_pct_start')
    pe_start = E(str(pe_ps or '—'))
    # 缺口只在真的截短了判定区间时才列（用户 12-09 要求用 tushare 补历史后，PE 分位、前段长度都不再缺）
    gap_pe = ("" if pe_ps and pe_ps <= ev["first"] else
              f"<li>全A PE（MS-27-01）{pe_first.date() if pe_first is not None else '—'} 起有数值；PE 分位窗口 {W['MS-27-01']} 日、要满 {min_valid(W['MS-27-01'])} 个有效日，"
              f"{pe_start} 起才有，此前过热 override 不可能触发。</li>"
              if info.get("lib_cols") and "MS-27-01" in info["lib_cols"] else
              f"<li>个股总市值、归母净利润没有，全A PE 用中证全指官方滚动市盈率代替；PE 分位要满 {min_valid(W['MS-27-01'])} 个有效日，{pe_start} 起才有，此前过热 override 不可能触发。</li>")
    sn, (n_ma, k_sl, mom) = trend_sub_names(p), trend_spec(p)
    gap_wa = (f"<li>加权全A 只有 {wa_first.year} 年起的数据，所以 {max(mom)} 日动量的 5 年分位 {E(ev['first'][:7])} 才满足 40% 门槛，前段只有约 {num(years(ev['train']), 1)} 年。</li>"
              if ev["train"][0] > p["validation"]["train"][0] else "")
    gaps = gap_iv + gap_pe + ("\n    " if gap_wa else "") + gap_wa or (
        f"<li>无。加权全A {E(str(wa_first))} 起有数据，{max(mom)} 日动量的 5 年分位满 40% 有效日后状态 {E(ev['first'])} 起才有；"
        f"前段 {E(ev['train'][0])} ~ {E(ev['train'][1])} 完整，全A PE 分位 {pe_start} 起已有。</li>")
    hist = info.get("hist") or {}
    bn = int(br.get("slope_ma", 60))
    lag = (f'<p class="note">{icon("info")}个股日线到 {E(panel_end)}，但趋势分里的加权均线位置、{sn["t_slope"]}和{sn["t_mom"]}都用到加权全A，'
           f'它的数据只到 {E(wa_last)}；趋势分要五项齐全才出数，所以状态截至 {E(str(asof))}。</p>'
           if wa_last and panel_end and wa_last < panel_end else "")
    src_rows = [
        ["加权全A（WA）", "中证全指 000985 日线，" + _src_wa(info)
         + (f"；{E(hist['bars_000985_before'])} 以前 tushare（与中证指数公司官网逐日对账）" if hist.get("bars_000985_before") else ""),
         f'<span class="nw">{E(str(wa_first))} ~ {E(wa_last)}</span>'],
        ["个股日线（EW、广度、相关性、涨跌停、换手率）", _src_panel(info)
         + (f"；{E(hist['seam'])} 以前 tushare 不复权日线 + 交易所前收盘" if hist.get("seam") else ""),
         f'<span class="nw">{E(str(info.get("panel_start", "")))} ~ {E(str(info.get("panel_end", "")))}</span>'],
        ["全A PE（MS-27-01）", E(info.get("pe_source", "")), "按公布日"],
        ["破净率（OS-04-03）", E(info.get("pb_source", "")), "按公布日"],
        ['ST 状态（<var class="v">U</var><sup>L</sup> 股票池）', E(info.get("st_source", "")), ""],
        (["国家队 ETF 份额（OS-07/08）", E(info["etf_source"]) + "：" + E("、".join(info.get("etf_used", []))), "沪深两所全部历史份额"]
         if info.get("etf_source") else
         ["国家队 ETF 份额（OS-07/08）", "上交所每日份额：" + E("、".join(info.get("etf_used", []))), "深交所 3 只没有历史"]),
    ]
    if uses_iv(ctx):
        iv_v = [ctx.ind[c].dropna() for c in IV_CODES if c in ctx.ind]
        iv_v = [s for s in iv_v if len(s)]
        if iv_v:
            src_rows.append(["期权 IV（MS-15-01/02/04）", E(info.get("iv_source", "")),
                             f'<span class="nw">{min(s.index[0] for s in iv_v).date()} ~ {max(s.index[-1] for s in iv_v).date()}</span>'])
    return (f'<section id="method" class="view" aria-labelledby="h-method" data-title="方法与数据">'
            + view_header("method", "", "方法与数据", "规则、口径、数据来源与已知缺口。", asof)
            + f"""
  <div class="doc">
  <section class="sec" aria-labelledby="me-rules"><h3 id="me-rules" class="st">规则</h3>
  <ul class="rules">
    <li><b>指标口径</b>：一律按 P0-1 三级指标与符号说明（WA = 中证全指；EW = <var class="v">U</var><sub>t</sub> 等权日收益累乘；<var class="v">U</var><sub>t</sub> 剔除停牌、上市不足 60 个交易日；<var class="v">U</var><sup>L</sup><sub>t</sub> 再剔除 ST 和退市整理期；Pct 为“≤ 当日值”的占比，有效值不足窗口 40% 不出数；分位窗口 {W["MS-10-01"]} 日，换手率 {W["MS-18-01"]} 日，PE {W["MS-27-01"]} 日）。</li>
    <li><b>趋势分</b>：五项 clip 子打分等权（2.1），&gt; {num(tb[1], 2, True)} 上行，&lt; {num(tb[0], 2, True)} 下行；{trend_rule(p)}。<b>温度分</b>：{temp_rule}，&lt; {num(mb[0], 2)} 低温，&gt; {num(mb[1], 2)} 高温。</li>
    <li id="me-sw"><b>状态切换</b>：阈值带（上行退出 &lt; {num(tx["up"], 2, True)}、下行退出 &gt; {num(tx["down"], 2, True)}、高温退出 &lt; {num(mx["high"], 2)}、低温退出 &gt; {num(mx["low"], 2)}）+ 连续确认（趋势 {p["trend"]["confirm_days"]} 日、温度 {p["temperature"]["confirm_days"]} 日，中途回到当前档清零）。</li>
    <li id="me-conf"><b>置信度</b> = min(两维距最近档边界 ÷ {num(cf["scale"], 2)})，截到 [0, 1]；任一维距边界 ≤ {num(cf["transition_band"], 2)} 标过渡态并给出方向。</li>
    <li><b>底部修复</b>：趋势在下行档、近 {br["hot_lookback"]} 日到过 ⑨，且同时满足站上20日线占比 &gt; {pct(br["breadth20_min"], 0)}、RV 分位 {br["rv_days"]} 日内从 &gt; {pct(br["rv_from"], 0)} 回落到 &lt; {pct(br["rv_to"], 0)}、MIN(EW,5) 抬高、两条 {bn} 日线斜率仍 &lt; 0{repair_iv}；趋势分 ≥ {num(tb[0], 2, True)} 且 {bn} 日线斜率均值 ≥ 0 时直接升为走平档；站上20日线占比跌回 &lt; {pct(br["rollback_breadth20"], 0)}{rollback_iv} 回退。</li>
  </ul></section>
  <section class="sec" aria-labelledby="me-src"><h3 id="me-src" class="st">数据来源与截止日</h3>
  {table(["数据", "来源", "区间 / 说明"], src_rows, labelledby="me-src")}{lag}</section>
  <section class="sec" aria-labelledby="me-tbd"><h3 id="me-tbd" class="st">方案没写明、按以下口径落地（待经理确认）</h3>
  <ol class="rules tbd-list">
    <li id="tbd-1">③ 未触发过热 override 时，语义名“过热冲顶”需同时满足点位高位代理（距250日高点回撤 &gt; {pct(ov["high_dd"], 0, True)}）和全A PE 分位 &gt; {pct(ov["hot_pe_pct"], 0)}；⑨ 未触发恐慌 override 时，需满足恐慌辅助确认（破净率分位 &gt; {pct(ov["aux_pb_pct"], 0)} 且 {ov["aux_pb_days"]} 日升 &gt; {num(ov["aux_pb_rise"] * 100, 0)} 个百分点）。</li>
    <li id="tbd-2">override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。</li>
    <li id="tbd-3">底部修复的“⑨ 向 ④/⑤ 转换”：要求近 {br["hot_lookback"]} 个交易日内到过 ⑨；RV“≤ {br["rv_days"]} 日内回落”取前 {br["rv_days"]} 日最高分位 &gt; {pct(br["rv_from"], 0)} 且当日 &lt; {pct(br["rv_to"], 0)}；{tbd_iv}</li>
    <li id="tbd-4">过渡方向：取离边界更近的维度；分数已越界但档位未切换时，方向指向分数所在的档。</li>
    <li id="tbd-5">个股均线占比：均线用后复权价，窗口内有效价不少于 75% 才算。</li>
    <li id="tbd-6">退市整理期按摘牌前最后 15 个交易日近似。</li>
  </ol></section>
  <section class="sec" aria-labelledby="me-gap"><h3 id="me-gap" class="st">已知缺口</h3>
  <ul class="rules">
    {gaps}
  </ul></section>
  <section class="sec" aria-labelledby="me-links"><h3 id="me-links" class="st">报告与代码</h3>
  <ul class="links">
    <li><a class="lk" href="{REPO_URL}/blob/main/docs/评估报告.md">评估报告{icon("external")}</a><span>详细数字</span></li>
    <li><a class="lk" href="{REPO_URL}/blob/main/docs/口径核对.md">口径核对{icon("external")}</a><span>指标实现与旧系统 v0.3、与按 P0-1 公式独立复算的对照</span></li>
    <li><a class="lk" href="{REPO_URL}">代码与复现步骤{icon("external")}</a><span>原始数据不在仓库里</span></li>
  </ul></section>
  <p class="note">按《A股全市场状态全覆盖择时体系优化方案（v3.1）》与 P0-1 三级指标口径计算。仅为研究用的状态描述，不构成投资建议。</p>
  </div>
</section>""")
