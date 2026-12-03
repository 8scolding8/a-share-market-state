"""六个视图：01 市场总览、02 状态矩阵、03 历史时间线、04 指标拆解、05 模型验证、06 方法与数据。

所有数字都取自模型输出（out）、指标（ind）、分位（pct）、评估（ev）、数据说明（info）和方案参数（p），不写死。
语义名、确认与否一律取模型输出；本文件只负责呈现。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

from ..inputs import PCT_WINDOWS
from ..pct import min_valid
from ..model import CIRCLED, SEMANTIC, TEMP_ITEMS, _near, cell_levels, label, neutral_name
from .charts import (TEMP_NAME, TREND_NAME, axis_ticks, confirm_strip, dumbbell_summary, dumbbell_svg, dv_bar, exit_line, guide_style, mini_matrix,
                     plane_svg, pv_bar, scale, temp_scale, timeline_svg, trend_scale, yes)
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
                       effect=(f"⑨ 向 ④ / ⑤ 转换的过渡标记。之后趋势分 ≥ {num(p['trend']['enter']['down'], 2, True)} 且斜率均值 ≥ 0 时直接升为走平档；"
                               f"站上20日线占比跌回 < {pct(br['rollback_breadth20'], 0)} 回退。"),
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
                         + (f'<span class="lf-note">{E(x.note)}</span>' if x.note else "") + "</li>")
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
    if cnt > 0:
        return f"已连续 {cnt} / {k} 日越线，候选「{names[int(r[f'{dim}_cand'])]}」"
    e = exit_line(p, dim, lvl)
    d = {0: lo - v, 2: v - hi}.get(lvl, min(v - lo, hi - v))  # 与置信度同一口径：离当前档的档界有多远
    if e is None:
        return f"距档界 {num(d, 3)}，需连续 {k} 日越线才换档"
    return f"距档界 {num(d, 3)}、距退出线 {num(abs(v - e), 3)}；连续 {k} 日越过退出线才换档"


def conf_note(ctx: Ctx) -> str:
    r, p = ctx.r, ctx.p
    dx, bx = _near(float(r["trend"]), tuple(p["trend"]["bands"]))
    dy, by = _near(float(r["temp"]), tuple(p["temperature"]["bands"]))
    dim, d, b = ("趋势分", dx, bx) if dx <= dy else ("温度分", dy, by)
    return f"= {dim}距档界 {num(b, 2, dim == '趋势分' and b > 0)} 的 {num(d, 3)} ÷ {num(p['confidence']['scale'], 2)}；不是概率，换档看退出线"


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


def group_detail(g) -> str:
    """组内满足几条、还差哪几条（只列不满足的叶子条件的当前值与阈值）。"""
    items = [x for x in g["node"].items if not (isinstance(x, Leaf) and x.skip)]
    ok = sum(1 for x in items if kleene(x) is True)
    unmet = [x for x in items if isinstance(x, Leaf) and x.ok is False]
    s = f"满足 {ok}/{len(items)}" if g["node"].op == "AND" else f"任一满足即可，满足 {ok} 条"
    if unmet and not g["model"]:
        x = unmet[0]
        s += f"；差 {E(short(x.label))} {E(x.value)}（需 {E(x.need)}）" + (f" 等 {len(unmet)} 条" if len(unmet) > 1 else "")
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
    gap = (f"，差{E(short(unmet[0].label))} {E(unmet[0].value)}（需 {E(unmet[0].need)}）" + (f" 等 {len(unmet)} 条" if len(unmet) > 1 else "")) if unmet else "，含缺数据"
    return (f'<p class="sb-why"><a href="#cg-{ovr}">{E(go["title"])}</a> 未触发；<a href="#cg-{cfk}">{E(gc["title"])}</a>{gap}。'
            f'这一口径方案未写明，<a href="#tbd-{TBD_ITEM[cfk]}">待经理确认（第 {TBD_ITEM[cfk]} 条）</a>。</p>')


def view_overview(ctx: Ctx, asof) -> str:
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
    facts.append(("过渡态", trans, f"任一维距档界 ≤ {num(p['confidence']['transition_band'], 2)}"))
    facts.append(("档位候选", "；".join(E(x) for x in pend) if pend else "无", "连续确认中的新档"))
    facts_html = "".join(f'<div><dt>{a}</dt><dd>{b}</dd><dd class="sb-n">{c_}</dd></div>' for a, b, c_ in facts)
    groups = confirm_groups(ctx)
    why = why_unconfirmed(ctx, groups) if kind == "wait" else ""
    state = f"""
  <div class="sbar">
    <div class="sb-main">
      <h3 class="sb-title"><span class="sb-no">{CIRCLED[c - 1]}</span><span>{E(neutral_name(c))}</span>{pill_html}</h3>
      <p class="sb-sub">{E(sentence)}</p>
    </div>
    <dl class="sb-facts">{facts_html}</dl>{why}
  </div>"""
    tick = p["confidence"]["transition_band"] / p["confidence"]["scale"]
    kpis = f"""
  <div class="kpis" role="group" aria-label="关键指标">
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#subitems-trend">趋势分</a>{band_label("t", int(r["trend_lvl"]))}</div>
      <p class="kpi-v">{num(r["trend"], 2, True)}</p>{trend_scale(r["trend"], int(r["trend_lvl"]), p)}<p class="kpi-n">{exit_note(ctx, "trend")}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#subitems-temp">温度分</a>{band_label("m", int(r["temp_lvl"]))}</div>
      <p class="kpi-v">{num(r["temp"], 2)}</p>{temp_scale(r["temp"], int(r["temp_lvl"]), p)}<p class="kpi-n">{exit_note(ctx, "temp")}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#me-conf">置信度</a>{pill("wait", "过渡态") if r["transition"] else ""}</div>
      <p class="kpi-v">{num(r["confidence"], 2)}</p>{scale(0, 1, r["confidence"], [(0, tick, "z-trans"), (tick, 1, "z-track")], (tick,), tick_note=(tick / 2, "过渡区"))}
      <p class="kpi-n">{E(conf_note(ctx))}</p></div>
    <div class="kpi"><div class="kpi-h"><a class="kpi-l" href="#me-gap">数据完整度</a>{pill("na", "低置信") if r["low_conf"] else ""}</div>
      <p class="kpi-v">{int(r["n_temp"])}<span class="kpi-u"> / {n_items} 温度项</span></p>
      <ul class="kpi-list">
        <li>{icon("dash")}<span><a href="#me-gap">期权 IV 暂未接入</a>，温度分按其余 {n_items - 1} 项</span></li>
        <li>{icon("dash" if miss else "check")}{("截止日缺数据：" + "、".join(E(x) for x in miss)) if miss else "截止日其余输入齐全"}</li>
      </ul></div>
  </div>"""
    # 右栏：预警（带当前值）+ 确认条件摘要（满足几条、差在哪）
    rel = [g for g in groups if g["kind"] == "override" or (g["kind"] == "confirm" and g["target"] == c and g["applies"])]
    if c in (3, 9):  # 与 04 一致：截止日所在一侧在前；另一侧的 override 只留结论，明细在 04
        rel = [g for g in rel if g["target"] == c] + [g for g in rel if g["target"] != c]
    summ = "".join(
        f'<li class="gs gs-{group_result(g)[0]}"><span class="gs-t">{E(g["title"])}{tbd(g["key"])}</span>'
        f'<span class="gs-r">{E(group_result(g)[1])}</span>'
        + (f'<span class="gs-d">{group_detail(g)}</span>' if c not in (3, 9) or g["target"] == c or g["model"] else "") + "</li>" for g in rel)
    warn_html = "".join(f'<li>{icon("alert")}<a href="{warn_href(w)}">{E(w)}</a>' + (f'<span class="wv">{E(warn_value(ctx, w))}</span>' if warn_value(ctx, w) else "") + "</li>"
                        for w in warns) if warns else '<li class="none">无</li>'
    plane, plane_txt, pl_title, pl_sub = plane_svg(o, p)
    cf_key = ('<span class="pk"><i class="pk-d"></i>经确认</span><span class="pk"><i class="pk-d open"></i>未确认</span>'
              if c in (3, 9) else "")
    lower = f"""
  <div class="ov-grid">
    <section class="pane" aria-labelledby="ov-plane">
      <h3 id="ov-plane" class="st">{pl_title}<span class="st-s">{E(pl_sub)}</span></h3>
      <figure class="plane-fig">{plane}
        <figcaption>{confirm_strip(o)}<span class="pl-key">{cf_key}<span class="pk"><i class="pk-x"></i>退出线</span><span class="pk"><i class="pk-b"></i>档界</span></span>
        <span class="pl-sum">{E(plane_txt)}</span></figcaption></figure>
    </section>
    <section class="pane" aria-labelledby="ov-mx">
      <div class="pane-h"><h3 id="ov-mx" class="st">3×3 状态矩阵<span class="st-s">历史占比</span></h3><a class="lk" href="#grid">各格详情{icon("arrow")}</a></div>
      {mini_matrix(o, kind == "wait")}
    </section>
    <section class="pane pane-warn" aria-labelledby="ov-warn">
      <h3 id="ov-warn" class="st">关键预警</h3>
      <ul class="warns">{warn_html}</ul>
      <div class="pane-h st-2"><h3 class="st">3.3 确认与 override</h3><a class="lk" href="#subitems-confirm">逐条条件{icon("arrow")}</a></div>
      <ul class="gsum">{summ}</ul>
    </section>
  </div>"""
    return (f'<section id="today" class="view is-active" aria-labelledby="h-today" data-title="市场总览">'
            + view_header("today", "01", "市场总览", "当前处在哪一格、离翻档还有多远、语义名是否确认、有哪些预警和数据缺口。", asof)
            + state + kpis + lower + "</section>")


# ---------------------------------------------------------------------- 02 状态矩阵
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
                    + f"，历史占比 {pct(sh, 0)}（{int(days.get(c, 0))} 天），后段之后 20 日 {pct(m20, 1, True)}"
                    + (f"，前段 {pct(a20, 1, True)}，前后段方向相反" if rev else "")
                    + (f"，截止日所在格" + (f"，{st}" if st else "") if cur else ""))
            badge = (f'<span class="tag-now{" is-wait" if st == "未确认" else ""}"><span>截止日</span>' + (f'<span class="tn-st">{E(st)}</span>' if st else "") + "</span>") if cur else ""
            cells.append(
                f'<button type="button" class="mc t{tl} m{ml}{" now" if cur else ""}" id="grid-c{c}" data-cell="{c}" role="radio" aria-controls="mx-detail" '
                f'aria-checked="{"true" if cur else "false"}" tabindex="{0 if cur else -1}" aria-label="{E(aria)}">'
                f'<span class="mc-top"><span class="mc-no">{CIRCLED[c - 1]}</span><span class="mc-nm">{E(neutral_name(c))}</span>'
                f'<span class="mc-g" aria-hidden="true">{trend_mark(tl)}{temp_mark(ml)}</span></span>'
                f'<span class="mc-sem">' + (f'<span class="tag-q">须确认</span><span class="sem-cond">{E(SEMANTIC[c])}</span>' if c in (3, 9) else E(SEMANTIC[c])) + '</span>'
                + badge +
                f'<span class="mc-st"><span><span class="k">历史占比</span><b>{pct(sh, 0)}</b><span class="d">{int(days.get(c, 0))} 天</span></span>'
                f'<span><span class="k">20 日后</span><b class="{ret_cls(m20, REV_EPS)}">{pct(m20, 1, True)}</b><span class="d">后段</span></span></span>'
                + (f'<span class="mc-rev"><span class="tag-q">前后段反向</span><span class="mc-rv">前段 {pct(a20, 1, True)}</span></span>' if rev else "") +
                f'<span class="mc-bar" aria-hidden="true"><i style="width:{sh / smax * 100:.0f}%"></i></span></button>')
    # 详情
    sem = ev["semantic"]
    small = small_groups(sem)
    tm1, tm2 = ev["transition"]["前段"], ev["transition"]["后段"]
    tg = today_group_prefix(ctx)

    def dest(m, c):
        row = m[c - 1]
        tot = sum(row)
        top = sorted([(v, j) for j, v in enumerate(row) if v > 0 and j != c - 1], reverse=True)[:3]
        if not tot:
            return "无切出"
        rest = tot - sum(v for v, _ in top)
        return f"共 {tot} 次：" + "、".join(f"{CIRCLED[j]} {v} 次" for v, j in top) + (f"，其余 {rest} 次" if rest else "")

    det = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        tl, ml = cell_levels(c)
        rows = [["天数", (str(x["days"]), ""), (str(y["days"]), "")],
                ["5 日后均值", (pct(x["mean5"], 2, True), ret_cls(x["mean5"])), (pct(y["mean5"], 2, True), ret_cls(y["mean5"]))],
                ["20 日后均值", (pct(x["mean20"], 2, True), ret_cls(x["mean20"])), (pct(y["mean20"], 2, True), ret_cls(y["mean20"]))],
                ["20 日胜率", (pct(x["win20"], 0), ""), (pct(y["win20"], 0), "")]]
        t1 = table(["", f"前段\n{tr[0][:7]} ~ {tr[1][:7]}", f"后段\n{te[0][:7]} ~ {te[1][:7]}"], rows, num_cols=(1, 2), cls="compact", first_sticky=False,
                   label=f"{CIRCLED[c - 1]} 前段与后段对照")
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
            extra = '<h4 class="md-h4">按 3.3 确认与否（全样本）</h4>' + table(["分组", "天数", "段数", "20 日后", "胜率"], srows, num_cols=(1, 2, 3, 4), cls="compact", first_sticky=False,
                                                                                      label=f"{CIRCLED[c - 1]} 按 3.3 确认与否（全样本）")
        if c == today:
            cfk = "pan_aux" if c == 9 else "hot_cf"
            now = (f'<p class="md-now">{icon("calendar")}<span>截止日 {asof} 在此格，已连续 {run} 个交易日'
                   + (f"；{E(st)}" + ("，按中性名显示" if st == "未确认" else "") if st else "")
                   + (f'。没有 override 时的确认口径<a href="#tbd-{TBD_ITEM[cfk]}">待经理确认（第 {TBD_ITEM[cfk]} 条）</a>' if st == "未确认" else "") + "</span></p>")
        else:
            now = f'<p class="md-back"><a class="lk" href="#grid-c{today}">{icon("arrow")}回到截止日格 {CIRCLED[today - 1]}</a></p>'
        semp = (f'<p class="md-sem"><span class="tag-q">须确认</span>经方案 3.3 二次确认或 override 后，才用语义名「{E(SEMANTIC[c])}」</p>'
                if c in (3, 9) else f'<p class="md-sem">语义名「{E(SEMANTIC[c])}」</p>')
        det.append(
            f'<section class="md{" now" if c == today else ""}" data-cell="{c}" aria-labelledby="md-h{c}">'
            f'<h3 id="md-h{c}" class="md-h"><span class="mc-no">{CIRCLED[c - 1]}</span>{E(neutral_name(c))}</h3>'
            + semp +
            f'<p class="md-pos">{band_label("t", tl)}<span class="mx-rg">趋势分 {trange[tl]}</span>{band_label("m", ml)}<span class="mx-rg">温度分 {mrange[ml]}</span></p>'
            + now + '<h4 class="md-h4">之后的等权全A 收益（日度重叠，只作参考）</h4>' + t1 + extra
            + f'<h4 class="md-h4">切出去向（转移矩阵）</h4><p class="md-tr">前段 {dest(tm1, c)}</p><p class="md-tr">后段 {dest(tm2, c)}</p></section>')
    note = ('<p class="note mx-note">行头三角为趋势档、列头三格刻度为温度档（宽屏格内右上角也有），与时间线色带一致。'
            f'“20 日后”是后段（{te[0][:7]} ~ {te[1][:7]}）处在该格时，之后 20 个交易日等权全A 的平均收益（红涨绿跌）；'
            f'虚线框「前后段反向」表示前段（{tr[0][:7]} ~ {tr[1][:7]}）同一数值的方向相反（两段都超过 ±{pct(REV_EPS, 2)}）；细条为历史占比（相对占比最大的格）。</p>')
    return (f'<section id="grid" class="view" aria-labelledby="h-grid" data-title="状态矩阵">'
            + view_header("grid", "02", "状态矩阵", "行是趋势档，列是温度档；格名中性化，③ ⑨ 的语义名须经方案 3.3 二次确认或 override 才生效。选一格看详情。", asof)
            + f'<div class="mx-layout"><div class="mx-col"><div class="mx" role="radiogroup" aria-label="3×3 状态矩阵，选一格看详情">{"".join(cells)}</div>{note}</div>'
            + f'<div class="mx-detail" id="mx-detail">{"".join(det)}</div></div>'
            + "</section>")


# ---------------------------------------------------------------------- 03 历史时间线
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
            f"③ / ⑨ 经二次确认 {int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。"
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
            f"③ / ⑨ 经二次确认 {int(cf)} 天，底部修复 {int(o['repair'].map(yes).sum())} 天。"
            f"近 250 个交易日：趋势 上行 {int(tcnt.get(2, 0))} / 走平 {int(tcnt.get(1, 0))} / 下行 {int(tcnt.get(0, 0))} 天，"
            f"温度 低温 {int(mcnt.get(0, 0))} / 常温 {int(mcnt.get(1, 0))} / 高温 {int(mcnt.get(2, 0))} 天。")


def view_timeline(ctx: Ctx, asof) -> str:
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
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-pan" d="M1 2h8l-4 7z"/></svg>恐慌 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><path class="ev-hot" d="M1 8h8l-4-7z"/></svg>过热 override</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="ev-rep" cx="5" cy="5" r="3"/></svg>底部修复</span>'
              + '<span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><rect class="ev-cf" x="4" y="1" width="2" height="8"/></svg>③ / ⑨ 经二次确认</span></span>'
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
  <p id="tl-sum" class="fig-sum" data-for="tl-all">全部历史：{E(timeline_summary(ctx))}</p>
  <p id="tl-sum-1y" class="fig-sum js-hide" data-for="tl-1y">{E(timeline_summary_1y(ctx))}</p>
  <div class="tl-wrap">
    <figure id="tl-all" role="tabpanel" aria-labelledby="tab-all" class="fig"><figcaption id="tl-all-t" class="sr">全部历史的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_all}</figure>
    <figure id="tl-1y" role="tabpanel" aria-labelledby="tab-1y" class="fig js-hide"><figcaption id="tl-1y-t" class="sr">近 250 个交易日的指数、趋势档、温度档、事件、确认、趋势分与温度分</figcaption>{svg_1y}</figure>
    <div class="tip" aria-hidden="true" hidden></div>
  </div>
  <p id="tl-help" class="note">{icon("info")}鼠标移到图上或手指轻点看每日读数；键盘聚焦图后用 ← → 逐日移动，Shift + ← → 每次 20 日，Home / End 到两端。手机上可横向滑动。</p>
  <details class="disc"><summary>{icon("chevron")}表格视图：最近 20 个交易日</summary>
  {table(["日期", "网格", "语义状态", "趋势分", "温度分", "置信度", "过渡方向"], rows, num_cols=(3, 4, 5), label="最近 20 个交易日")}
  </details>
</section>""")


# ---------------------------------------------------------------------- 04 指标拆解
def _row(name, raw, bar, val, more: list[tuple[str, str]] | None, cls="", rid="") -> str:
    head = (f'<span class="b-n">{name}</span><span class="b-raw">{raw}</span><span class="b-x">{bar}</span>'
            f'<span class="b-v">{val}</span>')
    ida = f' id="{rid}"' if rid else ""
    if not more:
        return f'<div class="b-row {cls}"{ida}><div class="b-s">{head}<span class="b-c"></span></div></div>'
    dl = "".join(f"<div><dt>{E(k)}</dt><dd>{v}</dd></div>" for k, v in more)
    return (f'<details class="b-row {cls}"{ida}><summary class="b-s">{head}<span class="b-c">{icon("chevron")}</span></summary>'
            f'<dl class="b-more">{dl}</dl></details>')


def view_breakdown(ctx: Ctx, asof) -> str:
    r, ir, pr, p, info = ctx.r, ctx.ir, ctx.pr, ctx.p, ctx.info
    m = p["trend"]["map"]
    W = PCT_WINDOWS
    src_wa = "中证全指 000985 日线（中证指数公司）"
    src_ew = "个股日线自建等权全A（腾讯行情不复权日线 + 除权信息自算复权）"
    src_panel = "个股日线（同上），按 U_t / U^L_t 股票池"
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tl = int(r["trend_lvl"])
    trend_rows = [
        _row("加权均线位置", "偏离 " + pct(ir["MS-01-02"], 2, True), dv_bar(r["t_wa_ma"]), num(r["t_wa_ma"], 2, True),
             [("来源指标", "MS-01-02 加权全A相对60日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_wa)]),
        _row("等权均线位置", "偏离 " + pct(ir["MS-01-06"], 2, True), dv_bar(r["t_ew_ma"]), num(r["t_ew_ma"], 2, True),
             [("来源指标", "MS-01-06 等权全A相对60日线"), ("映射", f"clip(d ÷ {pct(m['ma_dev'], 0)})"), ("数据来源", src_ew)]),
        _row("60日线斜率", "斜率 " + pct(r["slope_mean"], 2, True), dv_bar(r["t_slope"]), num(r["t_slope"], 2, True),
             [("来源指标", f"MS-02-05、MS-02-06 均值（加权 {pct(ir['MS-02-05'], 2, True)}，等权 {pct(ir['MS-02-06'], 2, True)}）"),
              ("映射", f"clip(s ÷ {pct(m['slope'], 0)})"), ("数据来源", "同上两项")]),
        _row("站上60日线占比", "占比 " + pct(ir["MS-05-02"], 1), dv_bar(r["t_breadth"]), num(r["t_breadth"], 2, True),
             [("来源指标", "MS-05-02 站上60日线占比"), ("映射", f"clip((b − {pct(m['breadth_mid'], 0)}) ÷ {pct(m['breadth_scale'], 0)})"), ("数据来源", src_panel)]),
        _row("中期动量", "分位均值 " + pct(r["mom_pct"], 1), dv_bar(r["t_mom"]), num(r["t_mom"], 2, True),
             [("来源指标", "MS-03-01～04 四个分位均值（加权 / 等权 × 两个期限）"),
              ("映射", f"clip((m − {pct(m['mom_mid'], 0)}) ÷ {pct(m['mom_scale'], 0)})；分位窗口 {W['MS-03-01']} 日"), ("数据来源", "加权全A + 自建等权全A")]),
        _row("趋势分", "五项等权平均", dv_bar(r["trend"]), num(r["trend"], 2, True), None, "tot"),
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
             [("来源指标", "MS-10-01 全A RV20"), ("计算", f"Pct(RV20, {W['MS-10-01']} 日)"), ("数据来源", src_wa)], rid="si-rv"),
        _row("IV 分位", "未接入", pv_bar(r["iv"], mb, "未接入"), '<span class="muted">未接入</span>',
             [("来源指标", "MS-15-01/02/04 期权隐含波动率"), ("状态", f"暂未接入；按方案缺项规则，温度分用其余 {len(TEMP_ITEMS) - 1} 项等权")], "na"),
        _row("平均相关性分位", f"相关系数 {num(ir['MS-11-01'], 3)}", pv_bar(r["corr"], mb), pct(r["corr"], 1),
             [("来源指标", "MS-11-01 个股平均相关性（20日）：所有股票对的相关系数等权平均"), ("计算", f"Pct(·, {W['MS-11-01']} 日)"), ("数据来源", src_panel)], rid="si-corr"),
        _row("情绪极端度", f"热 {pct(heat, 1)} / 恐慌 {pct(panic, 1)}", pv_bar(r["senti"], mb), pct(r["senti"], 1), senti_more),
        _row("温度分", f"可用 {int(r['n_temp'])} / {n_items} 项等权平均", pv_bar(r["temp"], mb), num(r["temp"], 2), None, "tot"),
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
                         f'<header class="cg-h"><h5 id="cg-{g["key"]}">{E(g["title"])}</h5>{tgt}{tbd(g["key"])}<span class="res res-{rc}">{E(rt)}</span></header>'
                         f'<p class="cg-e">{E(g["effect"])}</p>{logic_html(g["node"], key=g["key"])}</article>')
        ghtml.append(f'<section class="cside"><h4 class="cside-h">{E(side)}<span>{E(sub)}</span></h4>{"".join(items)}</section>')
    assert not groups, f"未展示的条件组：{list(groups)}"
    jump = ('<nav class="seg seg-links" aria-label="本页分区">'
            '<a href="#subitems-trend"><b>A</b>趋势分</a><a href="#subitems-temp"><b>B</b>温度分</a><a href="#subitems-confirm"><b>C</b>二次确认与特殊状态</a></nav>')
    return (f'<section id="subitems" class="view" aria-labelledby="h-subitems" data-title="指标拆解">'
            + view_header("subitems", "04", "指标拆解", f"截止日 {asof} 的趋势分、温度分怎么来的，以及方案 3.3 二次确认与特殊状态逐条判定。点一行看指标编号、公式和来源。", asof)
            + jump
            + f"""
  <section id="subitems-trend" class="blk" aria-labelledby="h-bt">
    <header class="blk-h">
      <div><h3 id="h-bt" class="st"><span class="blk-k">A</span>趋势分</h3><p class="blk-d">五项 clip 子打分等权平均（方案 2.1）；&gt; {num(tb[1], 2, True)} 上行，&lt; {num(tb[0], 2, True)} 下行。</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["trend"], 2, True)}</p>{band_label("t", tl)}</div>
    </header>
    <div class="b-list b-dv" style="{guide_style("dv", tb)}">
      <div class="b-head" aria-hidden="true"><span class="b-n">子项</span><span class="b-raw">原始量</span><span class="b-x">{axis_ticks("dv", tb)}</span><span class="b-v">子打分</span><span class="b-c"></span></div>
      {"".join(trend_rows)}
    </div>
  </section>
  <section id="subitems-temp" class="blk" aria-labelledby="h-bm">
    <header class="blk-h">
      <div><h3 id="h-bm" class="st"><span class="blk-k">B</span>温度分</h3><p class="blk-d">各项为 0–100% 分位，有效项等权平均（方案 3.1）；&lt; {num(mb[0], 2)} 低温，&gt; {num(mb[1], 2)} 高温。有效 {int(r["n_temp"])} / {n_items} 项{"，低置信" if r["low_conf"] else ""}。</p></div>
      <div class="blk-sum"><p class="kpi-v">{num(r["temp"], 2)}</p>{band_label("m", ml)}</div>
    </header>
    <div class="b-list b-pv" style="{guide_style("pv", mb)}">
      <div class="b-head" aria-hidden="true"><span class="b-n">项</span><span class="b-raw">原始值</span><span class="b-x">{axis_ticks("pv", mb)}</span><span class="b-v">分位</span><span class="b-c"></span></div>
      {"".join(temp_rows)}
    </div>
    <p class="note b-key"><span><i class="kb m0"></i>&lt; {pct(mb[0], 0)}</span><span><i class="kb m1"></i>{pct(mb[0], 0)} ~ {pct(mb[1], 0)}</span><span><i class="kb m2"></i>&gt; {pct(mb[1], 0)}</span><span><i class="kb na"></i>未接入 / 无数据（不计入，不按 0 处理）</span></p>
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
        rows.append([E(label(c)) + ('<span class="tag-today">截止日</span>' if c == ctx.c else ""), (str(x["days"]), ""), (str(y["days"]), ""),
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
    st_rows = []
    for k, v in ev["stability"].items():
        x = v["全段"]
        st_rows.append([E(k), (num(x["per_year"], 1), ""), (num(x["mean_days"], 1), ""), (num(x["median_days"], 0), ""), (str(x["flip_back_5d"]), "")])
    t_st = table(["做法", "每年切换次数", "平均持续天数", "持续天数中位数", "5 日内切回次数"], st_rows, num_cols=(1, 2, 3, 4), cls="narrow", labelledby="ev-st")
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
        sens = f"""
  <details class="disc" id="eval-sens" open><summary>{icon("chevron")}前段定参、后段验证（walk-forward）</summary>
  <p>在前段（{tr[0]} ~ {tr[1]}）对阈值带宽度（×0.5 / ×1 / ×1.5）、映射常数（×0.75 / ×1 / ×1.25）、确认天数（趋势 3/5/8、温度 2/3/5）共 {s['n_grid']} 组做网格，
  目标是前段 20 日 η² 最大、且每年切换次数不多于原参数。前段最优：阈值带 ×{num(bst['g'], 2)}、映射常数 ×{num(bst['m'], 2)}、K = {int(bst['kt'])}/{int(bst['km'])}，
  前段 η² {num(bst['eta2_train'], 3)}（原参数 {num(s['orig_train']['eta2'], 3)}）。</p>
  {table(["参数", "前段 η²（20日）", "后段 η²（20日）", "后段每年切换"], [
      ["方案原参数", (num(s['orig_train']['eta2'], 3), ""), (num(s['test']['orig']['eta2'], 3), ""), (num(s['test']['orig']['sw'], 1), "")],
      ["前段最优参数", (num(bst['eta2_train'], 3), ""), (num(s['test']['best']['eta2'], 3), ""), (num(s['test']['best']['sw'], 1), "")]], num_cols=(1, 2, 3), cls="narrow", label="前段定参、后段验证")}
  </details>"""
    kd_rows = []
    for k in ev["key_dates"]:
        if k.get("cell") is None:
            kd_rows.append([k["date"], E(k["note"]), "—", E(k["semantic"]), ("", ""), ("", ""), ""])
        else:
            kd_rows.append([k["date"], E(k["note"]), E(k["name"]), E(k["semantic"]), (num(k["trend"], 2, True), ""), (num(k["temp"], 2), ""),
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
                  f"后段 {ic['20']['n']} 天；九格{'高于' if icd > 0 else '低于'}基准 {num(abs(icd), 3)}" if abs(icd) >= 5e-4 else f"后段 {ic['20']['n']} 天；九格与基准持平"))
    if full and none_:
        tiles.append(("one", "每年切换次数", f'<p class="pr-v">{num(full["per_year"], 1)}</p>', f"不用阈值带和连续确认时 {num(none_['per_year'], 1)} 次"))
    tiles.append(("one", "过渡态占比", f'<p class="pr-v">{pct(cov["transition_share"], 0)}</p>',
                  f"任一维距档界 ≤ {num(ctx.p['confidence']['transition_band'], 2)} 的交易日"))
    tiles_html = '<div class="stats">' + "".join(
        f'<section class="stat stat-{k_}" aria-label="{E(l_)}"><p class="stat-l">{E(l_)}</p>{v_}<p class="stat-s">{E(d_)}</p></section>'
        for k_, l_, v_, d_ in tiles) + "</div>"
    reps = ev["repairs"]
    rep_txt = "；".join(f"{r_['start']} ~ {r_['end'] or '进行中'}（{r_['outcome']}）" for r_ in reps) if reps else "没有触发"
    return (f'<section id="eval" class="view" aria-labelledby="h-eval" data-title="模型验证">'
            + view_header("eval", "05", "模型验证", "九格有没有增量信息、稳不稳（方案第八章）。先看关键读数和解读须知，证据在下方。", asof)
            + tiles_html
            + f"""
  <aside class="callout" aria-label="解读须知">{icon("info")}<div>
    <p><b>解读须知</b></p>
    <ul>
      <li>有效区间 {E(ev['first'])} ~ {E(ev['last'])}（分位要有效值满 40% 窗口才出数，加权全A 数据 {wa_start(ctx).year} 年起，所以 {E(ev['first'][:7])} 前没有判断）。前段 {tr[0]} ~ {tr[1]}，后段 {te[0]} ~ {te[1]}。</li>
      <li>未来收益用等权全A（自建），按日重叠计算，p 值偏乐观，只作参考。</li>
      <li>样本外检验：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。</li>
    </ul></div></aside>
  <section class="sec" aria-labelledby="db-t">
    <h3 id="db-t" class="st">前段 vs 后段：各格之后 20 日的等权全A 平均收益</h3>
    <p class="legend"><span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-a" cx="5" cy="5" r="3.5"/></svg>前段 {tr[0][:7]} ~ {tr[1][:7]}</span>
      <span class="lg"><svg class="ic" viewBox="0 0 10 10" aria-hidden="true"><circle class="db-b" cx="5" cy="5" r="3.5"/></svg>后段 {te[0][:7]} ~ {te[1][:7]}</span>
      <span class="lg muted db-wl">右侧数值红涨绿跌；天数见下表，键盘聚焦一行可读出该行</span><span class="lg muted db-cl">各格数值与天数见下表</span></p>
    <p id="db-s" class="fig-sum">{E(dumbbell_summary(ev))}</p>
    <div class="fig-x db-f">{dumbbell_svg(ev, today=ctx.c)}{dumbbell_svg(ev, compact=True, today=ctx.c)}</div>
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
  {sens}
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
            a = 0 if v == 0 else 10 + 55 * v / mx  # 底色深浅（%），只随次数变
            tds.append(f'<td style="--a:{a:.0f}%" title="{CIRCLED[i]} → {CIRCLED[j]}：{v} 次">{v or ""}</td>')
        rows.append(f'<tr><th scope="row">{CIRCLED[i]}</th>{"".join(tds)}</tr>')
    return (f'<div class="tw" tabindex="0" role="region" aria-label="{title}转移矩阵"><table class="tm"><caption>{title}</caption>'
            f'<thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


# ---------------------------------------------------------------------- 06 方法与数据
def view_method(ctx: Ctx, asof) -> str:
    info, ev, p = ctx.info, ctx.ev, ctx.p
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    tx, mx = p["trend"]["exit"], p["temperature"]["exit"]
    cf, br, ov = p["confidence"], p["bottom_repair"], p["override"]
    W = PCT_WINDOWS
    wa_last, panel_end = str(info.get("wa_last", "")), str(info.get("panel_end", ""))
    wa_first = wa_start(ctx)
    lag = (f'<p class="note">{icon("info")}个股日线到 {E(panel_end)}，但趋势分里的加权均线位置、60日线斜率和中期动量都用到加权全A，'
           f'它的数据只到 {E(wa_last)}；趋势分要五项齐全才出数，所以状态截至 {E(str(asof))}。</p>'
           if wa_last and panel_end and wa_last < panel_end else "")
    src_rows = [
        ["加权全A（WA）", "中证全指 000985 日线，中证指数公司", f'<span class="nw">{E(str(wa_first))} ~ {E(wa_last)}</span>'],
        ["个股日线（EW、广度、相关性、涨跌停、换手率）", "腾讯行情不复权日线 + 除权信息自算复权", f'<span class="nw">{E(str(info.get("panel_start", "")))} ~ {E(str(info.get("panel_end", "")))}</span>'],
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
    <li><b>指标口径</b>：一律按 P0-1 三级指标与符号说明（WA = 中证全指；EW = U_t 等权日收益累乘；U_t 剔除停牌、上市不足 60 个交易日；U^L_t 再剔除 ST 和退市整理期；Pct 为“≤ 当日值”的占比，有效值不足窗口 40% 不出数；分位窗口 {W["MS-10-01"]} 日，换手率 {W["MS-18-01"]} 日，PE {W["MS-27-01"]} 日）。</li>
    <li><b>趋势分</b>：五项 clip 子打分等权（2.1），&gt; {num(tb[1], 2, True)} 上行，&lt; {num(tb[0], 2, True)} 下行。<b>温度分</b>：RV、相关性、情绪极端度三项分位等权（IV 暂未接入，按方案缺项规则用其余项），&lt; {num(mb[0], 2)} 低温，&gt; {num(mb[1], 2)} 高温。</li>
    <li><b>状态切换</b>：阈值带（上行退出 &lt; {num(tx["up"], 2, True)}、下行退出 &gt; {num(tx["down"], 2, True)}、高温退出 &lt; {num(mx["high"], 2)}、低温退出 &gt; {num(mx["low"], 2)}）+ 连续确认（趋势 {p["trend"]["confirm_days"]} 日、温度 {p["temperature"]["confirm_days"]} 日，中途回到当前档清零）。</li>
    <li id="me-conf"><b>置信度</b> = min(两维距最近档边界 ÷ {num(cf["scale"], 2)})，截到 [0, 1]；任一维距边界 ≤ {num(cf["transition_band"], 2)} 标过渡态并给出方向。</li>
    <li><b>底部修复</b>：趋势在下行档、近 {br["hot_lookback"]} 日到过 ⑨，且同时满足站上20日线占比 &gt; {pct(br["breadth20_min"], 0)}、RV 分位 {br["rv_days"]} 日内从 &gt; {pct(br["rv_from"], 0)} 回落到 &lt; {pct(br["rv_to"], 0)}、MIN(EW,5) 抬高、两条 60 日线斜率仍 &lt; 0；趋势分 ≥ {num(tb[0], 2, True)} 且斜率均值 ≥ 0 时直接升为走平档；站上20日线占比跌回 &lt; {pct(br["rollback_breadth20"], 0)} 回退。</li>
  </ul></section>
  <section class="sec" aria-labelledby="me-src"><h3 id="me-src" class="st">数据来源与截止日</h3>
  {table(["数据", "来源", "区间 / 说明"], src_rows, labelledby="me-src")}{lag}</section>
  <section class="sec" aria-labelledby="me-tbd"><h3 id="me-tbd" class="st">方案没写明、按以下口径落地（待经理确认）</h3>
  <ol class="rules tbd-list">
    <li id="tbd-1">③ 未触发过热 override 时，语义名“过热冲顶”需同时满足点位高位代理（距250日高点回撤 &gt; {pct(ov["high_dd"], 0, True)}）和全A PE 分位 &gt; {pct(ov["hot_pe_pct"], 0)}；⑨ 未触发恐慌 override 时，需满足恐慌辅助确认（破净率分位 &gt; {pct(ov["aux_pb_pct"], 0)} 且 {ov["aux_pb_days"]} 日升 &gt; {num(ov["aux_pb_rise"] * 100, 0)} 个百分点）。</li>
    <li id="tbd-2">override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。</li>
    <li id="tbd-3">底部修复的“⑨ 向 ④/⑤ 转换”：要求近 {br["hot_lookback"]} 个交易日内到过 ⑨；RV“≤ {br["rv_days"]} 日内回落”取前 {br["rv_days"]} 日最高分位 &gt; {pct(br["rv_from"], 0)} 且当日 &lt; {pct(br["rv_to"], 0)}；IV 连降条件因无 IV 数据跳过（标在数据质量里），否则底部修复永远不会触发。</li>
    <li id="tbd-4">过渡方向：取离边界更近的维度；分数已越界但档位未切换时，方向指向分数所在的档。</li>
    <li id="tbd-5">个股均线占比：均线用后复权价，窗口内有效价不少于 75% 才算。</li>
    <li id="tbd-6">退市整理期按摘牌前最后 15 个交易日近似。</li>
  </ol></section>
  <section class="sec" aria-labelledby="me-gap"><h3 id="me-gap" class="st">已知缺口</h3>
  <ul class="rules">
    <li>期权 IV（MS-15-01/02/04）暂未接入（2026-12-02 决定暂不使用），温度分按其余 {len(TEMP_ITEMS) - 1} 项。</li>
    <li>个股总市值、归母净利润没有，全A PE 用中证全指官方滚动市盈率代替；PE 分位要满 {min_valid(W["MS-27-01"])} 个有效日，{E(str(ev['coverage'].get('pe_pct_start') or '—'))} 起才有，此前过热 override 不可能触发。</li>
    <li>加权全A 只有 {wa_first.year} 年起的数据，所以 120 日动量的 5 年分位 {E(ev["first"][:7])} 才满足 40% 门槛，前段只有约 {num(years(ev["train"]), 1)} 年。</li>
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
