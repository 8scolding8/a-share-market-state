"""六个视图：01 市场总览、02 状态矩阵、03 历史时间线、04 指标拆解、05 模型验证、06 方法与数据。

所有数字都取自模型输出（out）、指标（ind）、分位（pct）、评估（ev）、数据说明（info）和方案参数（p），不写死。
语义名、确认与否一律取模型输出；本文件只负责呈现。
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from ..inputs import PCT_WINDOWS
from ..model import CIRCLED, SEMANTIC, TEMP_ITEMS, cell_levels, label, neutral_name
from .charts import (TEMP_NAME, TREND_NAME, axis_ticks, dumbbell_svg, dv_bar, mini_matrix, plane_svg,
                     pv_bar, scale, temp_scale, timeline_svg, trend_scale)
from .fmt import E, isnan, num, p_value, pct, pp, ret_cls, table
from .icons import icon, temp_mark, trend_mark
from .logic import Leaf, Node, gt, kleene, strict

REPO_URL = "https://github.com/8scolding8/a-share-market-state"

VIEWS = [  # (id, 编号, 标题, 短名, 图标)
    ("today", "01", "市场总览", "总览", "overview"),
    ("grid", "02", "状态矩阵", "矩阵", "matrix"),
    ("timeline", "03", "历史时间线", "时间线", "timeline"),
    ("subitems", "04", "指标拆解", "拆解", "breakdown"),
    ("eval", "05", "模型验证", "验证", "validate"),
    ("method", "06", "方法与数据", "方法", "method"),
]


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
    return Ctx(out, out.dropna(subset=["cell"]), ind, pct_df, ev, info, p)


# ---------------------------------------------------------------------- 小组件
def view_header(vid, n, title, desc, asof) -> str:
    return (f'<header class="vh"><div class="vh-t"><span class="vh-n">{n}</span><h2 id="h-{vid}" tabindex="-1">{title}</h2></div>'
            f'<p class="vh-d">{desc}</p>'
            f'<p class="vh-m">{icon("calendar")}数据截至 <b>{asof}</b><span class="sep" aria-hidden="true">·</span>一次性快照，不自动更新</p></header>')


def pill(kind: str, text: str) -> str:
    ic = {"ok": icon("check"), "wait": icon("dash"), "na": icon("dash"), "alert": icon("alert")}.get(kind, "")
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
                f"由 3.3 override 跨格判定为「{r['semantic']}」，网格本身为 {label(int(r['cell_base']))}")
    if c in (3, 9):
        if r["confirmed"]:
            return "ok", "已确认", f"语义名「{SEMANTIC[c]}」经 3.3 二次确认生效"
        return "wait", "未确认", f"语义名「{SEMANTIC[c]}」需 3.3 二次确认，目前按中性名"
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
    items = [("加权全A相对60日线", ir["MS-01-02"]), ("等权全A相对60日线", ir["MS-01-06"]), ("60日线斜率", r["slope_mean"]),
             ("站上60日线占比", ir["MS-05-02"]), ("中期动量分位", r["mom_pct"]), ("RV 分位", pr["MS-10-01"]),
             ("平均相关性分位", pr["MS-11-01"]), ("涨停占比分位", pr["OS-13-02"]), ("跌停占比分位", pr["OS-04-02"]),
             ("换手率分位", pr["MS-18-01"]), ("全A PE 分位", pr["MS-27-01"]), ("加权−等权背离分位", pr["MS-04-01"]),
             ("A/D 背离", ir["MS-08-03"]), ("破净率分位", pr["OS-04-03"]), ("破净率 5 日变化", pb_rise),
             ("距250日高点回撤", ir["OS-01-09"]), ("站上20日线占比", ir["MS-05-01"])]
    return [k for k, v in items if v is None or isnan(float(v))]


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
            Leaf("加权−等权20日收益差分位（MS-04-01）", pct(pr["MS-04-01"]), f"> {pct(ov['hot_div_pct'], 0)}", gt(pr["MS-04-01"], ov["hot_div_pct"])),
            Leaf("A/D 线与指数背离（MS-08-03）", num(ad, 0), "= −1（顶背离）", None if isnan(float(ad)) else bool(ad == -1)),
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
    rep = Node("AND", [
        Leaf("趋势在下行档", TREND_NAME[lvl], "= 下行", lvl == 0),
        Leaf(f"近 {br['hot_lookback']} 个交易日内到过 ⑨", f"最近一次 {last9}", f"≤ {br['hot_lookback']} 个交易日前", bool(r["near_nine"])),
        Leaf("站上20日线占比（MS-05-01）", pct(r["breadth20"]), f"> {pct(br['breadth20_min'], 0)}", gt(r["breadth20"], br["breadth20_min"])),
        Leaf(f"RV 分位 {br['rv_days']} 日内从高位回落", f"前 {br['rv_days']} 日最高 {pct(rv_prev)} · 当日 {pct(rv.loc[ctx.t])}",
             f"前者 > {pct(br['rv_from'], 0)} 且后者 < {pct(br['rv_to'], 0)}", None if isnan(float(rv.loc[ctx.t])) else bool(r["rv_cond"])),
        Leaf("MIN(EW,5) 抬高", f"{num(ew_now, 1)} · {br['ew_low_days']} 日前 {num(ew_then, 1)}", f"当日 > {br['ew_low_days']} 日前",
             None if isnan(float(ew_now)) or isnan(float(ew_then)) else bool(r["ew_cond"])),
        Leaf("两条 60 日线斜率（MS-02-05、MS-02-06）", f"加权 {pct(ir['MS-02-05'], 2, True)} · 等权 {pct(ir['MS-02-06'], 2, True)}", "都 < 0",
             None if isnan(float(ir["MS-02-05"])) or isnan(float(ir["MS-02-06"])) else bool(r["slope_neg"])),
        Leaf(f"IV 分位连续 {br['iv_fall_days']} 日下降", "未接入", "方案条件", None, skip=True, note="IV 未接入，按方案缺项规则跳过"),
    ])
    groups.append(dict(key="repair", title="底部修复开始条件", target=None, kind="repair",
                       effect=(f"⑨ 向 ④ / ⑤ 转换的过渡标记。之后趋势分 ≥ −0.33 且斜率均值 ≥ 0 时直接升为走平档；"
                               f"站上20日线占比跌回 < {pct(br['rollback_breadth20'], 0)} 回退。"),
                       applies=lvl == 0 or bool(r["repair"]), node=rep, model=bool(r["repair"]), active=bool(r["repair"])))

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
            return "muted", "今日不适用（趋势不在下行档）"
        return ("no", "未触发（含缺数据，模型按不满足处理）") if k is None else ("no", "未触发")
    if g["kind"] == "override":
        if g["model"]:
            return "ok", "已触发"
        return ("no", "未触发（含缺数据，模型按不满足处理）") if k is None else ("no", "未触发")
    if not g["applies"]:
        word = {True: "满足", False: "不满足", None: "缺数据"}[k]
        return "muted", f"今日不适用（今日不在 {CIRCLED[g['target'] - 1]} 或已由 override 判定）· 条件本身{word}"
    if g["model"]:
        return "ok", "满足，语义名生效"
    return ("no", "不满足（含缺数据，模型按不满足处理）") if k is None else ("no", "不满足")


def logic_html(node, depth=0) -> str:
    items = []
    for x in node.items:
        if isinstance(x, Node):
            items.append(f'<li class="lgc-sub">{logic_html(x, depth + 1)}</li>')
        else:
            cls = "skip" if x.skip else ({True: "ok", False: "no", None: "na"}[x.ok])
            items.append(f'<li class="lf s-{cls}">{state_mark(x.ok, x.skip)}<span class="lf-l">{E(x.label)}</span>'
                         f'<span class="lf-v">{E(x.value)}</span><span class="lf-n">需 {E(x.need)}</span>'
                         + (f'<span class="lf-note">{E(x.note)}</span>' if x.note else "") + "</li>")
    op = "全部满足 · AND" if node.op == "AND" else "任一满足 · OR"
    return f'<div class="lgc lgc-{node.op.lower()}"><span class="lgc-op">{op}</span><ul>{"".join(items)}</ul></div>'


# ---------------------------------------------------------------------- 01 市场总览
def view_overview(ctx: Ctx, asof) -> str:
    r, c, p = ctx.r, ctx.c, ctx.p
    tl, ml = cell_levels(c)
    kind, ptxt, sentence = semantic_status(ctx)
    pend = pending(ctx)
    raw_t = "上行" if r["trend"] > p["trend"]["bands"][1] else ("下行" if r["trend"] < p["trend"]["bands"][0] else "走平")
    raw_m = "高温" if r["temp"] > p["temperature"]["bands"][1] else ("低温" if r["temp"] < p["temperature"]["bands"][0] else "常温")
    trend_note = f"按分数已是{raw_t}，档位等阈值带和 {p['trend']['confirm_days']} 日确认" if raw_t != r["trend_band"] else "档位与分数一致"
    temp_note = f"按分数已是{raw_m}，档位等阈值带和 {p['temperature']['confirm_days']} 日确认" if raw_m != r["temp_band"] else "档位与分数一致"
    trans = ("是" + (f"（{E(r['direction'])}）" if r["direction"] else "")) if r["transition"] else "否"
    miss = missing_inputs(ctx)
    n_items = len(TEMP_ITEMS)
    warns = [w for w in (r["warnings"] or "").split("；") if w]
    # 状态条
    pill_html = pill(kind, ptxt) if kind != "plain" else ""
    state = f"""
  <div class="sbar">
    <div class="sb-main">
      <p class="sb-k">截止日状态 · {asof}</p>
      <p class="sb-title"><span class="sb-no">{CIRCLED[c - 1]}</span><span>{E(neutral_name(c))}</span>{pill_html}</p>
      <p class="sb-sub">{E(sentence)}</p>
    </div>
    <dl class="sb-facts">
      <div><dt>趋势方向</dt><dd>{band_label("t", tl)}</dd></div>
      <div><dt>市场温度</dt><dd>{band_label("m", ml)}</dd></div>
      <div><dt>过渡态</dt><dd>{trans}</dd><dd class="sb-n">任一维距档界 ≤ {num(p["confidence"]["transition_band"], 2)}</dd></div>
      <div><dt>档位候选</dt><dd>{"；".join(E(x) for x in pend) if pend else "无"}</dd><dd class="sb-n">连续确认中的新档</dd></div>
    </dl>
  </div>"""
    kpis = f"""
  <div class="kpis" role="group" aria-label="关键指标">
    <div class="kpi"><div class="kpi-h"><span class="kpi-l">趋势分</span>{band_label("t", int(r["trend_lvl"]))}</div>
      <p class="kpi-v">{num(r["trend"], 2, True)}</p>{trend_scale(r["trend"])}<p class="kpi-n">{E(trend_note)}</p></div>
    <div class="kpi"><div class="kpi-h"><span class="kpi-l">温度分</span>{band_label("m", int(r["temp_lvl"]))}</div>
      <p class="kpi-v">{num(r["temp"], 2)}</p>{temp_scale(r["temp"])}<p class="kpi-n">{E(temp_note)}</p></div>
    <div class="kpi"><div class="kpi-h"><span class="kpi-l">置信度</span></div>
      <p class="kpi-v">{num(r["confidence"], 2)}</p>{scale(0, 1, r["confidence"], [(0, 1, "z-track")], (0.5,))}
      <p class="kpi-n">两维离最近档界的距离 ÷ {num(p["confidence"]["scale"], 2)}，取较小者</p></div>
    <div class="kpi"><div class="kpi-h"><span class="kpi-l">数据完整度</span>{pill("na", "低置信") if r["low_conf"] else ""}</div>
      <p class="kpi-v">{int(r["n_temp"])}<span class="kpi-u"> / {n_items} 温度项</span></p>
      <ul class="kpi-list">
        <li>{icon("dash")}期权 IV 未接入（12-02 决定先不用）</li>
        <li>{icon("dash" if miss else "check")}{("今日缺数据：" + "、".join(E(x) for x in miss)) if miss else "今日其余输入齐全"}</li>
      </ul></div>
  </div>"""
    # 右栏：预警 + 确认条件摘要
    groups = confirm_groups(ctx)
    rel = [g for g in groups if g["kind"] == "override" or (g["kind"] == "confirm" and g["target"] == c and g["applies"])]
    summ = "".join(f'<li class="gs gs-{group_result(g)[0]}"><span class="gs-t">{E(g["title"])}</span><span class="gs-r">{E(group_result(g)[1])}</span></li>' for g in rel)
    warn_html = "".join(f'<li>{icon("alert")}<span>{E(w)}</span></li>' for w in warns) if warns else '<li class="none">无</li>'
    lower = f"""
  <div class="ov-grid">
    <section class="pane" aria-labelledby="ov-plane">
      <h3 id="ov-plane" class="st">状态平面<span class="st-s">近 20 个交易日</span></h3>
      <figure class="plane-fig">{plane_svg(ctx.o)}
        <figcaption>点越亮越近；框出的是截止日所在格。</figcaption></figure>
    </section>
    <section class="pane" aria-labelledby="ov-mx">
      <h3 id="ov-mx" class="st">3×3 状态矩阵<span class="st-s">历史占比</span></h3>
      {mini_matrix(ctx.o)}
      <p class="pane-f"><a class="lk" href="#grid">各格收益与详情{icon("arrow")}</a></p>
    </section>
    <section class="pane pane-warn" aria-labelledby="ov-warn">
      <h3 id="ov-warn" class="st">关键预警</h3>
      <ul class="warns">{warn_html}</ul>
      <h3 class="st st-2">3.3 确认与 override</h3>
      <ul class="gsum">{summ}</ul>
      <p class="pane-f"><a class="lk" href="#subitems-confirm">逐条条件{icon("arrow")}</a></p>
    </section>
  </div>"""
    return (f'<section id="today" class="view" aria-labelledby="h-today" data-title="市场总览">'
            + view_header("today", "01", "市场总览", "当前处在哪一格、趋势与温度各在哪一档、语义名是否确认、有哪些预警和数据缺口。", asof)
            + state + kpis + lower + "</section>")


# ---------------------------------------------------------------------- 02 状态矩阵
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
    run = int((o["cell"][::-1] == today).cumprod().sum())
    trange = {2: f"> {num(tb[1], 2, True)}", 1: f"{num(tb[0], 2, True)} ~ {num(tb[1], 2, True)}", 0: f"< {num(tb[0], 2, True)}"}
    mrange = {0: f"< {num(mb[0], 2)}", 1: f"{num(mb[0], 2)} ~ {num(mb[1], 2)}", 2: f"> {num(mb[1], 2)}"}
    cells = ['<span class="mx-corner" aria-hidden="true"><span>趋势 ↓</span><span>温度 →</span></span>']
    cells += [f'<span class="mx-ch">{band_label("m", m)}<span class="mx-rg">{mrange[m]}</span></span>' for m in (0, 1, 2)]
    for tl in (2, 1, 0):
        cells.append(f'<span class="mx-rh">{band_label("t", tl)}<span class="mx-rg">{trange[tl]}</span></span>')
        for ml in (0, 1, 2):
            c = (2 - tl) * 3 + ml + 1
            sh = float(share.get(c, 0))
            cur = c == today
            m20 = b[c]["mean20"]
            cells.append(
                f'<button type="button" class="mc t{tl} m{ml}{" now" if cur else ""}" id="grid-c{c}" data-cell="{c}" role="radio" '
                f'aria-checked="{"true" if cur else "false"}" tabindex="{0 if cur else -1}" '
                f'aria-label="{label(c)}，{SEMANTIC[c]}，历史占比 {pct(sh, 0)}，2020 年起之后 20 日 {pct(m20, 1, True)}{"，截止日所在格" if cur else ""}">'
                f'<span class="mc-top"><span class="mc-no">{CIRCLED[c - 1]}</span><span class="mc-nm">{E(neutral_name(c))}</span>'
                + ('<span class="tag-now">截止日</span>' if cur else "") + "</span>"
                f'<span class="mc-sem">{E(SEMANTIC[c])}' + ('<span class="tag-dash">须确认</span>' if c in (3, 9) else "") + "</span>"
                f'<span class="mc-st"><span><span class="k">历史占比</span><b>{pct(sh, 0)}</b><span class="d">{int(days.get(c, 0))} 天</span></span>'
                f'<span><span class="k">20 日后</span><b class="{ret_cls(m20, 5e-4)}">{pct(m20, 1, True)}</b><span class="d">2020 年起</span></span></span>'
                f'<span class="mc-bar" aria-hidden="true"><i style="width:{sh / smax * 100:.0f}%"></i></span></button>')
    # 详情
    sem = ev["semantic"]
    tm1, tm2 = ev["transition"]["前段"], ev["transition"]["后段"]

    def dest(m, c):
        row = m[c - 1]
        tot = sum(row)
        top = sorted([(v, j) for j, v in enumerate(row) if v > 0 and j != c - 1], reverse=True)[:3]
        if not tot:
            return "无切出"
        return f"共 {tot} 次：" + "、".join(f"{CIRCLED[j]} {v} 次" for v, j in top)

    det = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        tl, ml = cell_levels(c)
        rows = [["天数", (str(x["days"]), ""), (str(y["days"]), "")],
                ["5 日后均值", (pct(x["mean5"], 2, True), ret_cls(x["mean5"])), (pct(y["mean5"], 2, True), ret_cls(y["mean5"]))],
                ["20 日后均值", (pct(x["mean20"], 2, True), ret_cls(x["mean20"])), (pct(y["mean20"], 2, True), ret_cls(y["mean20"]))],
                ["20 日胜率", (pct(x["win20"], 0), ""), (pct(y["win20"], 0), "")]]
        t1 = table(["", f"前段\n{tr[0][:7]} ~ {tr[1][:7]}", f"后段\n{te[0][:7]} ~ {te[1][:7]}"], rows, num_cols=(1, 2), cls="compact", first_sticky=False)
        extra = ""
        if c in (3, 9):
            srows = [[E(g["group"].replace(CIRCLED[c - 1] + " ", "")), (str(g["days"]), ""), (str(g.get("episodes", "")), ""),
                      (pct(g["mean20"], 2, True), ret_cls(g["mean20"])), (pct(g["win20"], 0), "")]
                     for g in sem if g["group"].startswith(CIRCLED[c - 1])]
            extra = '<h4 class="md-h4">按 3.3 确认与否（全样本）</h4>' + table(["分组", "天数", "段数", "20 日后", "胜率"], srows, num_cols=(1, 2, 3, 4), cls="compact", first_sticky=False)
        now = (f'<p class="md-now">{icon("calendar")}截止日 {asof} 在此格，已连续 {run} 个交易日</p>' if c == today else "")
        det.append(
            f'<section class="md{" now" if c == today else ""}" data-cell="{c}" aria-labelledby="md-h{c}">'
            f'<h3 id="md-h{c}" class="md-h"><span class="mc-no">{CIRCLED[c - 1]}</span>{E(neutral_name(c))}</h3>'
            f'<p class="md-sem">语义名「{E(SEMANTIC[c])}」' + ("，须 3.3 二次确认或 override 才生效" if c in (3, 9) else "") + "</p>"
            f'<p class="md-pos">{band_label("t", tl)}<span class="mx-rg">趋势分 {trange[tl]}</span>{band_label("m", ml)}<span class="mx-rg">温度分 {mrange[ml]}</span></p>'
            + now + '<h4 class="md-h4">之后的等权全A 收益（日度重叠，只作参考）</h4>' + t1 + extra
            + f'<h4 class="md-h4">切出去向（转移矩阵）</h4><p class="md-tr">前段 {dest(tm1, c)}</p><p class="md-tr">后段 {dest(tm2, c)}</p></section>')
    return (f'<section id="grid" class="view" aria-labelledby="h-grid" data-title="状态矩阵">'
            + view_header("grid", "02", "状态矩阵", "行是趋势档，列是温度档；格名中性化，③ ⑨ 的语义名须经 3.3 二次确认或 override 才生效。选一格看详情。", asof)
            + f'<div class="mx-layout"><div class="mx" role="radiogroup" aria-label="3×3 状态矩阵，选一格看详情">{"".join(cells)}</div>'
            + f'<div class="mx-detail" aria-live="polite">{"".join(det)}</div></div>'
            + '<p class="note">左边线为趋势档、底边线为温度档，与时间线色带一致。“20 日后”为 2020 年起处在该格时，之后 20 个交易日等权全A 的平均收益（红涨绿跌）；细条为历史占比（相对占比最大的格）。</p>'
            + "</section>")


# ---------------------------------------------------------------------- 03 历史时间线
def view_timeline(ctx: Ctx, asof) -> str:
    out, ind, o = ctx.out, ctx.ind, ctx.o
    last = o.tail(250)
    svg_all = timeline_svg(out, ind, "tl-all-t")
    svg_1y = timeline_svg(out.loc[last.index[0]:], ind, "tl-1y-t")
    recent = o.tail(20).iloc[::-1]
    rows = [[str(t.date()), E(r["cell_name"]), E(r["semantic"]), (num(r["trend"], 2, True), ""), (num(r["temp"], 2), ""),
             (num(r["confidence"], 2), ""), E(r["direction"] or "")] for t, r in recent.iterrows()]
    sw = lambda cls: f'<i class="sw {cls}"></i>'  # noqa: E731
    legend = (f'<span class="lg-g"><span class="lg-k">趋势档</span>'
              + "".join(f'<span class="lg">{sw(f"f-t{k}")}{trend_mark(k)}{TREND_NAME[k]}</span>' for k in (2, 1, 0)) + "</span>"
              + f'<span class="lg-g"><span class="lg-k">温度档</span>'
              + "".join(f'<span class="lg">{sw(f"f-m{k}")}{TEMP_NAME[k]}</span>' for k in (0, 1, 2)) + "</span>"
              + '<span class="lg-g"><span class="lg-k">事件</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-pan" d="M1 2h8l-4 7z"/></svg>恐慌 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-hot" d="M1 8h8l-4-7z"/></svg>过热 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="ev-rep" cx="5" cy="5" r="3"/></svg>底部修复</span></span>'
              + '<span class="lg-g"><span class="lg-k">指数</span><span class="lg"><i class="ln wa"></i>加权全A</span><span class="lg"><i class="ln ew"></i>等权全A</span></span>')
    return (f'<section id="timeline" class="view" aria-labelledby="h-timeline" data-title="历史时间线">'
            + view_header("timeline", "03", "历史时间线", "每日所在档位、事件与两维得分，与加权 / 等权全A 对齐在同一时间轴上。", asof)
            + f"""
  <div class="toolbar">
    <div class="seg" role="tablist" aria-label="时间范围" hidden>
      <button role="tab" id="tab-all" aria-selected="true" aria-controls="tl-all" tabindex="0">全部 · {o.index[0].year} 年起</button>
      <button role="tab" id="tab-1y" aria-selected="false" aria-controls="tl-1y" tabindex="-1">近 250 个交易日</button>
    </div>
    <p class="legend">{legend}</p>
  </div>
  <div class="tl-wrap">
    <figure id="tl-all" role="tabpanel" aria-labelledby="tab-all" class="fig"><figcaption id="tl-all-t" class="sr">全部历史的指数、趋势档、温度档、事件、趋势分与温度分</figcaption>{svg_all}</figure>
    <figure id="tl-1y" role="tabpanel" aria-labelledby="tab-1y" class="fig js-hide"><figcaption id="tl-1y-t" class="sr">近 250 个交易日</figcaption>{svg_1y}</figure>
    <div class="tip" role="status" aria-live="polite" hidden></div>
  </div>
  <p id="tl-help" class="note">{icon("info")}鼠标移到图上看每日读数；键盘聚焦图后用 ← → 逐日移动，Shift 加速，Home / End 到两端。手机上可横向滑动。</p>
  <details class="disc"><summary>{icon("chevron")}表格视图：最近 20 个交易日</summary>
  {table(["日期", "网格", "语义状态", "趋势分", "温度分", "置信度", "过渡方向"], rows, num_cols=(3, 4, 5))}
  </details>
</section>""")


# ---------------------------------------------------------------------- 04 指标拆解
def _row(name, raw, bar, val, more: list[tuple[str, str]] | None, cls="") -> str:
    head = (f'<span class="b-n">{name}</span><span class="b-raw">{raw}</span><span class="b-x">{bar}</span>'
            f'<span class="b-v">{val}</span>')
    if not more:
        return f'<div class="b-row {cls}"><div class="b-s">{head}<span class="b-c"></span></div></div>'
    dl = "".join(f"<div><dt>{E(k)}</dt><dd>{v}</dd></div>" for k, v in more)
    return (f'<details class="b-row {cls}"><summary class="b-s">{head}<span class="b-c">{icon("chevron")}</span></summary>'
            f'<dl class="b-more">{dl}</dl></details>')


def view_breakdown(ctx: Ctx, asof) -> str:
    r, ir, pr, p, info = ctx.r, ctx.ir, ctx.pr, ctx.p, ctx.info
    m = p["trend"]["map"]
    W = PCT_WINDOWS
    src_wa = "中证全指 000985 日线（中证指数公司）"
    src_ew = "个股日线自建等权全A（腾讯行情不复权日线 + 除权信息自算复权）"
    src_panel = "个股日线（同上），按 U_t / U^L_t 股票池"
    tb = p["trend"]["bands"]
    tl = int(r["trend_lvl"])
    trend_rows = [
        _row("加权均线位置", pct(ir["MS-01-02"], 2, True), dv_bar(r["t_wa_ma"]), num(r["t_wa_ma"], 2, True),
             [("来源指标", "MS-01-02 加权全A相对60日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_wa)]),
        _row("等权均线位置", pct(ir["MS-01-06"], 2, True), dv_bar(r["t_ew_ma"]), num(r["t_ew_ma"], 2, True),
             [("来源指标", "MS-01-06 等权全A相对60日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_ew)]),
        _row("60日线斜率", pct(r["slope_mean"], 2, True), dv_bar(r["t_slope"]), num(r["t_slope"], 2, True),
             [("来源指标", f"MS-02-05、MS-02-06 均值（加权 {pct(ir['MS-02-05'], 2, True)}，等权 {pct(ir['MS-02-06'], 2, True)}）"),
              ("映射", f"clip(s ÷ {pct(m['slope'], 0)})"), ("数据来源", "同上两项")]),
        _row("站上60日线占比", pct(ir["MS-05-02"], 1), dv_bar(r["t_breadth"]), num(r["t_breadth"], 2, True),
             [("来源指标", "MS-05-02 站上60日线占比"), ("映射", f"clip((b − {pct(m['breadth_mid'], 0)}) ÷ {pct(m['breadth_scale'], 0)})"), ("数据来源", src_panel)]),
        _row("中期动量", pct(r["mom_pct"], 1), dv_bar(r["t_mom"]), num(r["t_mom"], 2, True),
             [("来源指标", "MS-03-01～04 四个分位均值（加权 / 等权 × 两个期限）"),
              ("映射", f"clip((m − {pct(m['mom_mid'], 0)}) ÷ {pct(m['mom_scale'], 0)})；分位窗口 {W['MS-03-01']} 日"), ("数据来源", "加权全A + 自建等权全A")]),
        _row("趋势分", "五项等权平均", dv_bar(r["trend"]), num(r["trend"], 2, True), None, "tot"),
    ]
    heat, panic = r["heat"], r["panic"]
    n_items = len(TEMP_ITEMS)
    ml = int(r["temp_lvl"])
    senti_more = [
        ("情绪极端度", f"max(热合成, 恐慌合成) = max({pct(heat, 1)}, {pct(panic, 1)}) = {pct(r['senti'], 1)}"),
        ("热合成", f"(涨停占比分位 {pct(pr['OS-13-02'], 0)} + 换手率分位 {pct(pr['MS-18-01'], 0)} + (1 − 跌停占比分位) {pct(1 - pr['OS-04-02'], 0)}) ÷ 3"),
        ("恐慌合成", f"(跌停占比分位 {pct(pr['OS-04-02'], 0)} + (1 − 涨停占比分位) {pct(1 - pr['OS-13-02'], 0)} + 换手率分位 {pct(pr['MS-18-01'], 0)}) ÷ 3"),
        ("原始值", f"涨停家数占比 {pct(ir['OS-13-02'], 2)}（OS-13-02），跌停家数占比 {pct(ir['OS-04-02'], 2)}（OS-04-02），全市场换手率 {pct(ir['MS-18-01'], 2)}（MS-18-01）"),
        ("分位窗口", f"涨跌停 {W['OS-13-02']} 日，换手率 {W['MS-18-01']} 日"),
    ]
    temp_rows = [
        _row("RV 分位", f"RV20 {pct(ir['MS-10-01'], 1)}", pv_bar(r["rv"]), pct(r["rv"], 1),
             [("来源指标", "MS-10-01 全A RV20"), ("计算", f"Pct(RV20, {W['MS-10-01']} 日)"), ("数据来源", src_wa)]),
        _row("IV 分位", "未接入", pv_bar(r["iv"], "未接入"), '<span class="muted">未接入</span>',
             [("来源指标", "MS-15-01/02/04 期权隐含波动率"), ("状态", "用户 12-02 决定先不用；按方案缺项规则，温度分用其余三项等权")], "na"),
        _row("平均相关性分位", f"相关系数 {num(ir['MS-11-01'], 3)}", pv_bar(r["corr"]), pct(r["corr"], 1),
             [("来源指标", "MS-11-01 个股平均相关性（20日）：所有股票对的相关系数等权平均"), ("计算", f"Pct(·, {W['MS-11-01']} 日)"), ("数据来源", src_panel)]),
        _row("情绪极端度", f"热 {pct(heat, 1)} / 恐慌 {pct(panic, 1)}", pv_bar(r["senti"]), pct(r["senti"], 1), senti_more),
        _row("温度分", f"可用 {int(r['n_temp'])} / {n_items} 项等权平均", pv_bar(r["temp"]), num(r["temp"], 2), None, "tot"),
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
                         f'<header class="cg-h"><h5 id="cg-{g["key"]}">{E(g["title"])}</h5>{tgt}<span class="res res-{rc}">{E(rt)}</span></header>'
                         f'<p class="cg-e">{E(g["effect"])}</p>{logic_html(g["node"])}</article>')
        ghtml.append(f'<section class="cside"><h4 class="cside-h">{E(side)}<span>{E(sub)}</span></h4>{"".join(items)}</section>')
    assert not groups, f"未展示的条件组：{list(groups)}"
    jump = ('<nav class="seg seg-links" aria-label="本页分区">'
            '<a href="#subitems-trend"><b>A</b>趋势分</a><a href="#subitems-temp"><b>B</b>温度分</a><a href="#subitems-confirm"><b>C</b>二次确认与特殊状态</a></nav>')
    return (f'<section id="subitems" class="view" aria-labelledby="h-subitems" data-title="指标拆解">'
            + view_header("subitems", "04", "指标拆解", f"截止日 {asof} 的趋势分、温度分怎么来的，以及 3.3 二次确认与特殊状态逐条判定。点一行看指标编号、公式和来源。", asof)
            + jump
            + f"""
  <section id="subitems-trend" class="blk" aria-labelledby="h-bt">
    <header class="blk-h">
      <div><h3 id="h-bt" class="st"><span class="blk-k">A</span>趋势分</h3><p class="blk-d">五项 clip 子打分等权平均（方案 2.1）；&gt; {num(tb[1], 2, True)} 上行，&lt; {num(tb[0], 2, True)} 下行。</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["trend"], 2, True)}</p>{band_label("t", tl)}</div>
    </header>
    <div class="b-list b-dv">
      <div class="b-head" aria-hidden="true"><span class="b-n">子项</span><span class="b-raw">原始量</span><span class="b-x">{axis_ticks("dv")}</span><span class="b-v">子打分</span><span class="b-c"></span></div>
      {"".join(trend_rows)}
    </div>
  </section>
  <section id="subitems-temp" class="blk" aria-labelledby="h-bm">
    <header class="blk-h">
      <div><h3 id="h-bm" class="st"><span class="blk-k">B</span>温度分</h3><p class="blk-d">各项为 0–100% 分位，有效项等权平均（方案 3.1）；&lt; 0.33 低温，&gt; 0.66 高温。有效 {int(r["n_temp"])} / {n_items} 项{"，低置信" if r["low_conf"] else ""}。</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["temp"], 2)}</p>{band_label("m", ml)}</div>
    </header>
    <div class="b-list b-pv">
      <div class="b-head" aria-hidden="true"><span class="b-n">项</span><span class="b-raw">原始值</span><span class="b-x">{axis_ticks("pv")}</span><span class="b-v">分位</span><span class="b-c"></span></div>
      {"".join(temp_rows)}
    </div>
    <p class="note b-key"><span><i class="kb m0"></i>&lt; 33%</span><span><i class="kb m1"></i>33% ~ 66%</span><span><i class="kb m2"></i>&gt; 66%</span><span><i class="kb na"></i>未接入 / 无数据（不计入，不按 0 处理）</span></p>
  </section>
  <section id="subitems-confirm" class="blk" aria-labelledby="h-bc">
    <header class="blk-h"><div><h3 id="h-bc" class="st"><span class="blk-k">C</span>二次确认与特殊状态</h3>
      <p class="blk-d">按方案 3.3 与第六章原样列出判断逻辑。每条给出当前值、阈值和判定；组结论取模型输出。模型把缺数据当作不满足。</p></div></header>
    <div class="cgs">{"".join(ghtml)}</div>
  </section>
</section>""")


# ---------------------------------------------------------------------- 05 模型验证
def view_eval(ctx: Ctx, asof) -> str:
    ev = ctx.ev
    tr, te = ev["train"], ev["test"]
    a, b = {r["cell"]: r for r in ev["cells"]["前段"]}, {r["cell"]: r for r in ev["cells"]["后段"]}
    rows = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        rows.append([E(label(c)), (str(x["days"]), ""), (str(y["days"]), ""),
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
                    num_cols=tuple(range(1, 9)), cls="dense")
    info_rows = []
    for seg in ("前段", "后段"):
        for h in ("5", "20"):
            d = ev["info"][seg][h]
            wu, wd = d["within_base"]["60日线上"], d["within_base"]["60日线下"]
            info_rows.append([f"{seg} · {h} 日", (num(d["eta2_model"], 3), ""), (num(d["eta2_base"], 3), ""),
                              (num(wu["eta2"], 3), ""), (num(wd["eta2"], 3), ""), (p_value(d["p_model"]), ""), (p_value(d["p_base"]), "")])
    t_info = table(["区间 · 期限", "η² 九格", "η² 基准", "η² 九格｜60日线上", "η² 九格｜60日线下", "p 九格", "p 基准"], info_rows, num_cols=(1, 2, 3, 4, 5, 6))
    ic = ev["oos_ic"]
    ic_rows = [[f"{h} 日", (num(ic[h]["ic_model"], 3, True), ""), (num(ic[h]["ic_base"], 3, True), ""), (str(ic[h]["n"]), "")] for h in ic]
    t_ic = table(["期限", "九格", "基准", "后段天数"], ic_rows, num_cols=(1, 2, 3), cls="narrow")
    st_rows = []
    for k, v in ev["stability"].items():
        x = v["全段"]
        st_rows.append([E(k), (num(x["per_year"], 1), ""), (num(x["mean_days"], 1), ""), (num(x["median_days"], 0), ""), (str(x["flip_back_5d"]), "")])
    t_st = table(["做法", "每年切换次数", "平均持续天数", "持续天数中位数", "5 日内切回次数"], st_rows, num_cols=(1, 2, 3, 4), cls="narrow")
    sem_rows = [[E(r["group"]), (str(r["days"]), ""), (str(r.get("episodes", "")), ""), (pct(r["mean5"], 2, True), ret_cls(r["mean5"])),
                 (pct(r["mean20"], 2, True), ret_cls(r["mean20"])), (pct(r["win20"], 0), "")] for r in ev["semantic"]]
    t_sem = table(["分组（全样本）", "天数", "段数", "5 日后", "20 日后", "20 日胜率"], sem_rows, num_cols=(1, 2, 3, 4, 5), cls="narrow")
    s = ev.get("sensitivity")
    sens = ""
    if s:
        bst = s["best"]
        sens = f"""
  <details class="disc" id="eval-sens"><summary>{icon("chevron")}前段定参、后段验证（walk-forward）</summary>
  <p>在前段（{tr[0]} ~ {tr[1]}）对阈值带宽度（×0.5 / ×1 / ×1.5）、映射常数（×0.75 / ×1 / ×1.25）、确认天数（趋势 3/5/8、温度 2/3/5）共 {s['n_grid']} 组做网格，
  目标是前段 20 日 η² 最大、且每年切换次数不多于原参数。前段最优：阈值带 ×{num(bst['g'], 2)}、映射常数 ×{num(bst['m'], 2)}、K = {int(bst['kt'])}/{int(bst['km'])}，
  前段 η² {num(bst['eta2_train'], 3)}（原参数 {num(s['orig_train']['eta2'], 3)}）。</p>
  {table(["参数", "前段 η²（20日）", "后段 η²（20日）", "后段每年切换"], [
      ["方案原参数", (num(s['orig_train']['eta2'], 3), ""), (num(s['test']['orig']['eta2'], 3), ""), (num(s['test']['orig']['sw'], 1), "")],
      ["前段最优参数", (num(bst['eta2_train'], 3), ""), (num(s['test']['best']['eta2'], 3), ""), (num(s['test']['best']['sw'], 1), "")]], num_cols=(1, 2, 3), cls="narrow")}
  </details>"""
    kd_rows = []
    for k in ev["key_dates"]:
        if k.get("cell") is None:
            kd_rows.append([k["date"], E(k["note"]), "—", E(k["semantic"]), ("", ""), ("", ""), ""])
        else:
            kd_rows.append([k["date"], E(k["note"]), E(k["name"]), E(k["semantic"]), (num(k["trend"], 2, True), ""), (num(k["temp"], 2), ""),
                            E("；".join(x for x in [k.get("pending", ""), k.get("direction", "")] if x))])
    t_kd = table(["日期", "事件", "网格", "语义状态", "趋势分", "温度分", "待确认 / 过渡"], kd_rows, num_cols=(4, 5))
    m1, m2 = ev["transition"]["前段"], ev["transition"]["后段"]
    cov = ev["coverage"]
    sem9 = next((r_ for r_ in ev["semantic"] if r_["group"].startswith("⑨ 经确认")), None)
    stab = list(ev["stability"].values())
    full = stab[0]["全段"] if stab else None
    none_ = stab[-1]["全段"] if stab else None
    tiles = []
    if sem9:
        tiles.append(("⑨ 经确认之后 20 日", pct(sem9["mean20"], 1, True), ret_cls(sem9["mean20"], 5e-4),
                      f"等权全A 平均；胜率 {pct(sem9['win20'], 0)}，{sem9.get('episodes', '—')} 段 {sem9['days']} 天（样本少）"))
    if full and none_:
        tiles.append(("每年切换次数", num(full["per_year"], 1), "", f"不用阈值带和连续确认时 {num(none_['per_year'], 1)} 次"))
    tiles.append(("样本外 20 日秩相关", num(ic["20"]["ic_model"], 3, True), "", f"“单用 60 日线”基准为 {num(ic['20']['ic_base'], 3, True)}"))
    tiles.append(("过渡态占比", pct(cov["transition_share"], 0), "", f"任一维距档界 ≤ {num(ctx.p['confidence']['transition_band'], 2)} 的交易日"))
    tiles_html = '<div class="stats">' + "".join(
        f'<div class="stat"><p class="stat-l">{E(a_)}</p><p class="stat-v {c_}">{b_}</p><p class="stat-s">{E(d_)}</p></div>' for a_, b_, c_, d_ in tiles) + "</div>"
    reps = ev["repairs"]
    rep_txt = "；".join(f"{r_['start']} ~ {r_['end'] or '进行中'}（{r_['outcome']}）" for r_ in reps) if reps else "没有触发"
    return (f'<section id="eval" class="view" aria-labelledby="h-eval" data-title="模型验证">'
            + view_header("eval", "05", "模型验证", "九格有没有增量信息、稳不稳（方案第八章）。先看关键读数和解读须知，证据在下方。", asof)
            + tiles_html
            + f"""
  <aside class="callout" aria-label="解读须知">{icon("info")}<div>
    <p><b>解读须知</b></p>
    <ul>
      <li>有效区间 {E(ev['first'])} ~ {E(ev['last'])}（分位要有效值满 40% 窗口才出数，加权全A 数据 2015 年起，所以 2017-07 前没有判断）。前段 {tr[0]} ~ {tr[1]}，后段 {te[0]} ~ {te[1]}。</li>
      <li>未来收益用等权全A（自建），按日重叠计算，p 值偏乐观，只作参考。</li>
      <li>样本外检验：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。</li>
    </ul></div></aside>
  <section class="sec" aria-labelledby="db-t">
    <h3 id="db-t" class="st">前段 vs 后段：各格之后 20 日的等权全A 平均收益</h3>
    <p class="legend"><span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-a" cx="5" cy="5" r="3.5"/></svg>前段 {tr[0][:7]} ~ {tr[1][:7]}</span>
      <span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-b" cx="5" cy="5" r="3.5"/></svg>后段 {te[0][:7]} ~ {te[1][:7]}</span>
      <span class="lg muted db-wl">右侧数值红涨绿跌；悬停圆点看天数</span><span class="lg muted db-cl">各格数值见下表</span></p>
    <div class="fig-x db-f">{dumbbell_svg(ev)}{dumbbell_svg(ev, compact=True)}</div>
  </section>
  <section class="sec" aria-labelledby="ev-cells">
    <h3 id="ev-cells" class="st">各格之后 5 / 20 个交易日的等权全A 收益（均值）</h3>
    {t_cells}
  </section>
  <section class="sec" aria-labelledby="ev-info">
    <h3 id="ev-info" class="st">增量信息：九格 vs “单用 60 日线”</h3>
    <p class="note">η² = 组间平方和 ÷ 总平方和，表示分组能解释多少未来收益差异；组越多 η² 天然越大，所以另看“60 日线同一侧内部”九格还能解释多少（第 4、5 列）。p 为 Kruskal–Wallis 检验。</p>
    {t_info}
    <h4 class="st st-4">样本外秩相关</h4>
    {t_ic}
  </section>
  <section class="sec" aria-labelledby="ev-sem">
    <h3 id="ev-sem" class="st">③ / ⑨ 确认与否、底部修复</h3>
    {t_sem}
    <p class="note">底部修复：{E(rep_txt)}。全段 override：过热 {cov['override_hot']} 天、恐慌 {cov['override_panic']} 天；过渡态占 {pct(cov['transition_share'], 0)} 的交易日。</p>
  </section>
  <section class="sec" aria-labelledby="ev-st">
    <h3 id="ev-st" class="st">切换稳定性（{E(ev['first'])} 起全段）</h3>
    {t_st}
  </section>
  <details class="disc" id="eval-mx"><summary>{icon("chevron")}转移矩阵（切换事件次数，行 = 切出格，列 = 切入格）</summary>
    <div class="two">{_matrix(m1, "前段")}{_matrix(m2, "后段")}</div>
    <p class="note">前后两段都有 ≥ 5 次切出的格，行分布的总变差距离平均 {num(ev['transition']['drift']['mean_tvd'], 2)}（0 = 相同，1 = 完全不同）。</p>
  </details>
  {sens}
  <details class="disc" id="eval-dates"><summary>{icon("chevron")}关键时点</summary>
  {t_kd}
  </details>
</section>""")


def _matrix(m, title):
    mx = max(max(r) for r in m) or 1
    head = "".join(f'<th scope="col">{CIRCLED[j]}</th>' for j in range(9))
    rows = []
    for i in range(9):
        tds = []
        for j in range(9):
            v = m[i][j]
            a = 0 if v == 0 else 0.10 + 0.55 * v / mx
            tds.append(f'<td style="--a:{a:.2f}" title="{CIRCLED[i]} → {CIRCLED[j]}：{v} 次">{v or ""}</td>')
        rows.append(f'<tr><th scope="row">{CIRCLED[i]}</th>{"".join(tds)}</tr>')
    return (f'<div class="tw" tabindex="0" role="region" aria-label="{title}转移矩阵"><table class="tm"><caption>{title}</caption>'
            f'<thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


# ---------------------------------------------------------------------- 06 方法与数据
def view_method(ctx: Ctx, asof) -> str:
    info, ev = ctx.info, ctx.ev
    src_rows = [
        ["加权全A（WA）", "中证全指 000985 日线，中证指数公司", E(str(info.get("wa_last", "")))],
        ["个股日线（EW、广度、相关性、涨跌停、换手率）", "腾讯行情不复权日线 + 除权信息自算复权", f'<span class="nw">{E(str(info.get("panel_start", "")))}</span> ~ <span class="nw">{E(str(info.get("panel_end", "")))}</span>'],
        ["全A PE（MS-27-01）", E(info.get("pe_source", "")), "按公布日"],
        ["破净率（OS-04-03）", E(info.get("pb_source", "")), "按公布日"],
        ["ST 状态（U^L 股票池）", E(info.get("st_source", "")), ""],
        ["国家队 ETF 份额（OS-07/08）", "上交所每日份额：" + E("、".join(info.get("etf_used", []))), "深交所 3 只没有历史"],
    ]
    return (f'<section id="method" class="view" aria-labelledby="h-method" data-title="方法与数据">'
            + view_header("method", "06", "方法与数据", "规则、口径、数据来源与已知缺口。", asof)
            + f"""
  <div class="doc">
  <section class="sec" aria-labelledby="me-rules"><h3 id="me-rules" class="st">规则</h3>
  <ul class="rules">
    <li><b>指标口径</b>：一律按 P0-1 三级指标与符号说明（WA = 中证全指；EW = U_t 等权日收益累乘；U_t 剔除停牌、上市不足 60 个交易日；U^L_t 再剔除 ST 和退市整理期；Pct 为“≤ 当日值”的占比，有效值不足窗口 40% 不出数；分位窗口 1260 日，换手率 756 日，PE 2520 日）。</li>
    <li><b>趋势分</b>：五项 clip 子打分等权（2.1），&gt; +0.33 上行，&lt; −0.33 下行。<b>温度分</b>：RV、相关性、情绪极端度三项分位等权（IV 未接入，按方案缺项规则用其余项），&lt; 0.33 低温，&gt; 0.66 高温。</li>
    <li><b>状态切换</b>：阈值带（上行退出 &lt; +0.25、下行退出 &gt; −0.25、高温退出 &lt; 0.60、低温退出 &gt; 0.40）+ 连续确认（趋势 5 日、温度 3 日，中途回到当前档清零）。</li>
    <li><b>置信度</b> = min(两维距最近档边界 ÷ 0.33)，截到 [0, 1]；任一维距边界 ≤ 0.10 标过渡态并给出方向。</li>
    <li><b>底部修复</b>：趋势在下行档、近 20 日到过 ⑨，且同时满足站上20日线占比 &gt; 30%、RV 分位 5 日内从 &gt; 90% 回落到 &lt; 70%、MIN(EW,5) 抬高、两条 60 日线斜率仍 &lt; 0；趋势分 ≥ −0.33 且斜率均值 ≥ 0 时直接升为走平档；站上20日线占比跌回 &lt; 20% 回退。</li>
  </ul></section>
  <section class="sec" aria-labelledby="me-src"><h3 id="me-src" class="st">数据来源与截止日</h3>
  {table(["数据", "来源", "区间 / 说明"], src_rows)}</section>
  <section class="sec" aria-labelledby="me-tbd"><h3 id="me-tbd" class="st">方案没写明、按以下口径落地（待经理确认）</h3>
  <ul class="rules">
    <li>③ 未触发过热 override 时，语义名“过热冲顶”需同时满足点位高位代理（距250日高点回撤 &gt; −5%）和全A PE 分位 &gt; 85%；⑨ 未触发恐慌 override 时，需满足恐慌辅助确认（破净率分位 &gt; 90% 且 5 日升 &gt; 2 个百分点）。</li>
    <li>override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。</li>
    <li>底部修复的“⑨ 向 ④/⑤ 转换”：要求近 20 个交易日内到过 ⑨；RV“≤ 5 日内回落”取前 5 日最高分位 &gt; 90% 且当日 &lt; 70%；IV 连降条件因无 IV 数据跳过（标在数据质量里），否则底部修复永远不会触发。</li>
    <li>过渡方向：取离边界更近的维度；分数已越界但档位未切换时，方向指向分数所在的档。</li>
    <li>个股均线占比：均线用后复权价，窗口内有效价不少于 75% 才算；退市整理期按摘牌前最后 15 个交易日近似。</li>
  </ul></section>
  <section class="sec" aria-labelledby="me-gap"><h3 id="me-gap" class="st">已知缺口</h3>
  <ul class="rules">
    <li>期权 IV（MS-15-01/02/04）未接入（用户 12-02 决定先不用），温度为 3 项。</li>
    <li>个股总市值、归母净利润没有，全A PE 用中证全指官方滚动市盈率代替；PE 分位要满 1008 个有效日，{E(str(ev['coverage'].get('pe_pct_start') or '—'))} 起才有，此前过热 override 不可能触发。</li>
    <li>加权全A 只有 2015 年起的数据，所以 120 日动量的 5 年分位 2017-07 才满足 40% 门槛，前段只有约两年半。</li>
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
