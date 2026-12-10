"""「超跌分级」页（导航第二块，用户 12-09 分四块）：《框架》判定标准第 10–13 行的超跌分级，按经理 12-08 通知的口径计算（mstate/lib/oversold.py）。

- 用户 12-08 要求做进看板，排在三级指标前面；「操作」照框架原文显示，右侧确认暂缓。
- 首屏的级别、逐条条件、历史位置图、统计表都由这里写进 HTML，关掉脚本也完整可读。
- 试算器（docs/oversold.js，用户 12-08 要求给经理自己调门槛）进到本页时才加载 docs/oversold-data.js，按所选门槛重算表格和图上的底色。
  图的几何参数写在 SVG 的 data-* 上，脚本按同一套公式重画，两边一致由 tests/test_oversold.py 和交付时的 node 对账保证。
- 颜色只用 style.css 的令牌（ovs- 前缀），不写色值。
- 文字（12-09 精简，用户要求删掉不必要的描述）：页面上只留级别、读数、门槛表、试算器和防误读的短标签；
  说明原文一字不改收进提示（fmt.tip）或折叠，口径表和「请经理确认」收进折叠。读数行和摘要改成两行短事实，docs/oversold.js 同步。
- 区间（用户 12-09 要求：可选近十年、五年、三年、一年、今年以来，不要把全部历史都放上去）：图、统计表、各段和 x 对照都只看所选区间。
  静态内容按默认区间（近 5 年，我定）写好；开脚本后在「放在历史上看」上方换区间，docs/oversold.js 用同一套算法重画、重算。
- 叠加曲线（12-10 会议要求「在图上叠加，不要在下面叠加」）：价格图上叠加股债性价比（config/oversold.yaml 的 overlay），右侧 0–100% 刻度，
  图例和读数行都写名字和数值；只画，不参与分级。没有这列数据时不画。
- 主图（12-10 用户要求，mstate/site/mainchart.py）：开脚本、图表库加载成功后，这张图换成与 01、02 同一个可勾选的交互图（docs/charts.js），
  趋势档、温度档、恐慌 / 过热、超跌分级、股债性价比都能勾「叠加」或「副图」；这一页超跌分级用背景色。这里写的 SVG 是不开脚本时的静态图和图表库加载失败时的退路。
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .fmt import E, isnan, num, pct, ret_cls, table, tip
from .icons import icon
from .mainchart import controls as mc_controls, custom_range
from .views import state_mark

# 主图（12-10 用户要求，与 01、02 同一个组件）在这一页能勾的项；默认超跌分级叠加（背景）并作副图（指标个数）、股债性价比叠加（我定，与改版前画的内容对应）
MC_KEYS = ("ew", "trend", "temp", "evt", "ovs")

VIEW = ("oversold", "超跌分级", "超跌", "oversold")   # id、标题、短名、图标；编号由 build_site 按位置给
ASSETS = ("oversold.js", "oversold-data.js")
CN_NUM = {1: "一", 2: "二", 3: "三"}
# 图的操作说明（12-09 精简：页面上不再常驻；读屏经 #ovs-help 仍念得到，看得见的人点「图怎么操作」的 ⓘ）
OPS = "鼠标移到图上看某一天；键盘聚焦图后用 ← → 逐日、Shift 加 ← → 每次 20 日、Home / End 到两头。"

# 图的几何（viewBox 单位）；docs/oversold.js 从 SVG 的 data-* 读同一组数
W, H = 960, 300
L, R = 56, 918     # 右边留出叠加曲线的刻度（12-10 起；原来 R = 948）
BT = 10            # 级别底色的上沿（也是价格图的上沿）
PB = 186           # 价格图的下沿
NT, NB = 202, 266  # 下图：进入极端分位的指标个数
SEP = (PB + NT) // 2   # 上下两图之间的分隔线
AX = 284           # 横轴刻度标签（年份或月份）的基线
OV_TICKS = (0.0, 0.5, 1.0)   # 叠加曲线的右侧刻度（0–100%，在价格图的上下沿之间）

# 区间：(键, 按钮上的字)。用户 12-09 要求可选近十年、五年、三年、一年、今年以来；「全部」保留；默认近 5 年（我定：图上每天约一个单位宽，三级仍有几段可看）
RANGES = (("all", "全部"), ("10y", "近 10 年"), ("5y", "近 5 年"), ("3y", "近 3 年"), ("1y", "近 1 年"), ("ytd", "今年以来"))
RANGE0 = "5y"


def _x(i: int, n: int) -> float:
    return L + (i / (n - 1) if n > 1 else 0.0) * (R - L)


def win_start(dates: pd.DatetimeIndex, r: str) -> int:
    """区间第一天的下标。近 N 年：截止日往前推 N 个日历年（同月同日，2 月 29 日推到 2 月 28 日），取那天之后的交易日；
    今年以来：截止日所在年份的交易日；全部（或不认识的键）：0。docs/oversold.js 的 winStart() 相同。"""
    last = dates[-1]
    if r == "ytd":
        return int(dates.searchsorted(pd.Timestamp(last.year, 1, 1)))
    if r.endswith("y") and r[:-1].isdigit():
        return int(dates.searchsorted(last - pd.DateOffset(years=int(r[:-1])), side="right"))
    return 0


def range_name(r: str) -> str:
    return dict(RANGES).get(r, r)


def has_early(cfg: dict, d0) -> bool:
    """区间在前后分界（oos_split）前一年或更早就开始时，才把统计分成前后两段列出；否则前段只有几天，两列几乎是空的。docs/oversold.js 的 hasEarly() 相同。"""
    return pd.Timestamp(d0) <= pd.Timestamp(cfg["oos_split"]) - pd.DateOffset(years=1)


def window(o, r: str = RANGE0) -> dict:
    """所选区间的下标、各级统计、平时（docs/oversold.js 换区间时按同一算法重算）。"""
    from ..lib.oversold import baseline, stats
    cfg = o.cfg
    i0 = win_start(o.dates, r)
    st = {k: stats(o.lv[f"l{k}"].to_numpy(), o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"], i0) for k in (1, 2, 3)}
    return {"r": r, "i0": i0, "st": st, "base": baseline(o.paths, o.dates, cfg["oos_split"], i0), "early": has_early(cfg, o.dates[i0])}


def range_label(o, w: dict) -> str:
    return f"{range_name(w['r'])} · {o.dates[w['i0']].date()} 起"


def _tp(t: float) -> str:
    """门槛写法：0.05 → 5%，0.1 → 10%。"""
    return f"{t * 100:g}%"


def _key(t: float) -> str:
    return f"{t:g}"


# ---------------------------------------------------------------------- 文字
def lv_name(cfg: dict, n: int) -> str:
    for x in cfg["frame"]["levels"]:
        if int(x["level"]) == n:
            return x["name"]
    return f"{CN_NUM.get(n, n)}级"


def applied(cfg: dict) -> dict:
    """看板现在的算法（每级一句），门槛取配置。"""
    names = cfg["categories"]
    l2 = "、".join(names[c] for c in cfg["level2_cats"])
    return {
        1: f"任一类 ≥ {cfg['level1_min']} 个指标进入 {_tp(cfg['tail'])} 分位（同原文）",
        2: f"{l2}三类各 ≥ 1 个指标进入 {_tp(cfg['tail'])} 分位（不看综合分位，经理 12-08 通知）",
        3: f"≥ {cfg['level3_min']} 个指标进入 {_tp(cfg['extreme_tail'])} 分位（经理 12-08 通知；{cfg['level3_min']} 是试算后选的，待经理确认）。右侧确认暂缓",
    }


def applied_cell(cfg: dict, n: int) -> str:
    """框架对照表「看板现在的算法」一格：条件本身 + 防误读的短标签，出处那半句（applied 原文）进提示。"""
    names = cfg["categories"]
    l2 = "、".join(names[c] for c in cfg["level2_cats"])
    q = lambda t: f'<span class="tag-q">{E(t)}</span>'  # noqa: E731
    body = {1: E(f"任一类 ≥ {cfg['level1_min']} 个指标进入 {_tp(cfg['tail'])} 分位") + q("同原文"),
            2: E(f"{l2}三类各 ≥ 1 个指标进入 {_tp(cfg['tail'])} 分位") + q("不看综合分位"),
            3: E(f"≥ {cfg['level3_min']} 个指标进入 {_tp(cfg['extreme_tail'])} 分位") + q("x 待经理确认") + q("右侧确认暂缓")}[n]
    return body + tip(E(applied(cfg)[n]), f"{CN_NUM[n]}级的算法和出处")


def cond_short(cfg: dict, n: int, x=None, tail=None, ext=None) -> str:
    x = cfg["level3_min"] if x is None else x
    tail = cfg["tail"] if tail is None else tail
    ext = cfg["extreme_tail"] if ext is None else ext
    return {1: f"任一类 ≥ {cfg['level1_min']} 个进 {_tp(tail)}", 2: f"三类各 ≥ 1 个进 {_tp(tail)}", 3: f"≥ {x} 个进 {_tp(ext)}"}[n]


def _ret(a: dict | None, win=True):
    """平均涨跌（· 上涨概率），按 A 股习惯着色；四舍五入为 0 的不着色。"""
    if not a or not a.get("n"):
        return "—"
    m = a["mean"]
    t = pct(m, 1, True) + (f'<span class="ovs-w"> · {pct(a["win"], 0)}</span>' if win else "")
    c = ret_cls(m, 5e-4)
    return (t, c) if c else t


def _one(v):
    if v is None or isnan(v):
        return "—"
    c = ret_cls(v, 5e-4)
    return (pct(v, 1, True), c) if c else pct(v, 1, True)


def _split(a: dict | None) -> str:
    if not a or not a.get("n"):
        return "—"
    return f'{a["n"]} 段 · {pct(a["mean"], 1, True)}'


# ---------------------------------------------------------------------- 各块
def _now(o) -> str:
    cfg = o.cfg
    lv = int(o.lv["level"].iloc[-1])
    k5 = o.k[cfg["tail"]].iloc[-1]
    n1 = int(o.n_ext().iloc[-1])
    names = cfg["categories"]
    hit = [f"{names[c]} {int(k5[c])} 个" for c in o.cats if int(k5[c])]
    none = [names[c] for c in o.cats if not int(k5[c])]
    s5 = ("进入 " + _tp(cfg["tail"]) + " 分位：" + "、".join(hit) if hit else "没有指标进入 " + _tp(cfg["tail"]) + " 分位")
    s0 = (" · " + "、".join(none) + "类没有" if hit and none else "")
    big = lv_name(cfg, lv) if lv else "未到超跌一级"
    # 原来一句话（分号连接），拆成两行短事实（12-09 精简），数字不变
    return (f'<div class="ovs-now ovs-l{lv}"><span class="ovs-badge" aria-hidden="true">{lv}</span>'
            f'<div><p class="ovs-now-k">截至 {E(o.asof)}</p><p class="ovs-now-v">{E(big)}</p>'
            f'<p class="ovs-now-d md-ln"><span>{E(s5 + s0)}</span><span>进入 {_tp(cfg["extreme_tail"])} 分位 {n1} 个 · 三级要 ≥ {cfg["level3_min"]} 个</span></p></div></div>')


def _frame_table(o) -> str:
    cfg = o.cfg
    ap = applied(cfg)
    last = o.lv.iloc[-1]
    cur = int(last["level"])
    rows = []
    for x in cfg["frame"]["levels"]:
        n = int(x["level"])
        ok = bool(last[f"l{n}"])
        rows.append([(f'{E(x["name"])}', "ovs-cur" if n == cur else ""), E(x["rule"]), applied_cell(cfg, n), E(x["action"]), state_mark(ok)])
    return table(["级别", "框架原文 · 标准", "看板现在的算法", "框架原文 · 操作", "今天"], rows, cls="ovs-ft", label="超跌分级：框架原文与看板算法")


def _check_table(o) -> str:
    cfg = o.cfg
    names = cfg["categories"]
    k5 = o.k[cfg["tail"]].iloc[-1]
    k1 = o.k[cfg["extreme_tail"]].iloc[-1]
    l2c = set(cfg["level2_cats"])
    skip = f'<span class="cs cs-skip">{icon("dash")}<span>不参与</span></span>'
    rows = []
    for c in o.cats:
        nm = sum(m["cat"] == c for m in o.mem)
        rows.append([f'{E(names[c])}<span class="ovs-d" translate="no">{E(c)}</span>', str(nm), str(int(k5[c])), str(int(k1[c])),
                     state_mark(int(k5[c]) >= cfg["level1_min"]), state_mark(int(k5[c]) >= 1) if c in l2c else skip])
    last = o.lv.iloc[-1]
    rows.append([("合计 · 判定", "ovs-tot"), (str(len(o.mem)), "ovs-tot"), (str(int(k5.sum())), "ovs-tot"), (str(int(k1.sum())), "ovs-tot"),
                 (f'一级{state_mark(bool(last["l1"]))}', "ovs-tot"), (f'二级{state_mark(bool(last["l2"]))}', "ovs-tot")])
    head = ["类别", "参与的\n指标", f"进入 {_tp(cfg['tail'])}\n分位", f"进入 {_tp(cfg['extreme_tail'])}\n分位",
            f"一级\n本类 ≥ {cfg['level1_min']} 个进 {_tp(cfg['tail'])}", f"二级\n本类 ≥ 1 个进 {_tp(cfg['tail'])}"]
    t = table(head, rows, cls="narrow ovs-ck", num_cols=(1, 2, 3), label="今天的逐条条件")
    n1 = int(k1.sum())
    # 两行短事实（12-09 精简）；原来第二句原文进提示
    l3 = (f'<p class="fig-sum md-ln"><span>三级：进入 {_tp(cfg["extreme_tail"])} 分位的指标合计 <b>{n1}</b> 个 · 门槛 ≥ {cfg["level3_min"]} 个 → '
          f'{"满足" if bool(last["l3"]) else "不满足"}</span>'
          f'<span>一级任一类满足即可 · 二级要三类都满足 · 右侧确认暂缓{tip(E("一级任一类满足即可，二级要三类都满足；右侧确认暂缓，不参与判定。"), "一级、二级怎么算满足")}</span></p>')
    return t + l3


def _cards(o, lib_codes) -> str:
    cfg = o.cfg
    u = o.U.iloc[-1]
    tail, ext = cfg["tail"], cfg["extreme_tail"]
    out = []
    for c in o.cats:
        mem = [m for m in o.mem if m["cat"] == c]
        mem.sort(key=lambda m: (isnan(float(u[m["code"]])), float(u[m["code"]]) if not isnan(float(u[m["code"]])) else 9))

        def li(m):
            v = float(u[m["code"]])
            cls = "ovs-t1" if not isnan(v) and v <= ext + 1e-12 else "ovs-t5" if not isnan(v) and v <= tail + 1e-12 else ""
            nm = f'<span class="ovs-c">{E(m["code"])}</span>{E(m["name"])}'
            a = f'<a class="lk" href="#lib/{E(m["code"])}">{nm}</a>' if m["code"] in lib_codes else f"<span>{nm}</span>"
            val = "—" if isnan(v) else pct(v, 1)
            return f'<li class="{cls}">{a}<b class="ovs-u">{val}</b></li>'
        k5 = sum(1 for m in mem if not isnan(float(u[m["code"]])) and float(u[m["code"]]) <= tail + 1e-12)
        head = (f'<h4><span>{E(cfg["categories"][c])}</span><span class="ovs-d" translate="no">{E(c)}</span>'
                f'<span class="ovs-k">{k5} / {len(mem)} 进 {_tp(tail)}</span></h4>')
        top, rest = mem[:5], mem[5:]
        more = (f'<details class="ovs-more"><summary>其余 {len(rest)} 个</summary><ul>{"".join(li(m) for m in rest)}</ul></details>' if rest else "")
        out.append(f'<div class="ovs-cat">{head}<ul>{"".join(li(m) for m in top)}</ul>{more}</div>')
    long = f"每类按今天统一方向后的分位从小到大排（越小越超跌），{_tp(ext)} 以内加粗描边，{_tp(tail)} 以内加底色；点名字看三级指标页的卡片。"
    return (f'<p class="fig-sum">分位从小到大 · {_tp(ext)} 以内加粗描边 · {_tp(tail)} 以内加底色{tip(E(long), "这几列怎么读")}</p>'
            f'<div class="ovs-cats">{"".join(out)}</div>')


def _price_ticks(lo: float, hi: float) -> list[int]:
    for step in (200, 500, 1000, 2000, 5000):
        a = math.ceil(lo / step) * step
        t = list(range(int(a), int(hi) + 1, step))
        if len(t) <= 5:
            return t
    return []


def bands(lv, n: int) -> str:
    """级别底色：同一级别连续的日子画成一块；一天的宽度不足 1 个单位时按 1 个单位画。docs/oversold.js 的 bands() 与此相同。"""
    dx = (R - L) / max(n - 1, 1)
    out, i = [], 0
    while i < n:
        v = int(lv[i])
        if not v:
            i += 1
            continue
        j = i
        while j + 1 < n and int(lv[j + 1]) == v:
            j += 1
        x0, x1 = _x(i, n) - dx / 2, _x(j, n) + dx / 2
        out.append(f'<rect class="ovs-b{v}" x="{x0:.1f}" y="{BT}" width="{max(x1 - x0, 1.0):.1f}" height="{NB - BT}"/>')
        i = j + 1
    return "".join(out)


def bars(cnt, n: int, nmax: int) -> str:
    """下图：每天进入极端分位的指标个数（竖线）。docs/oversold.js 的 bars() 与此相同。"""
    return "".join(f"M{_x(i, n):.1f} {NB}V{NB - min(int(v), nmax) / nmax * (NB - NT):.1f}" for i, v in enumerate(cnt) if int(v) > 0)


def ov_y(v: float) -> float:
    """叠加曲线的纵坐标：0–100% 对应价格图的下沿到上沿。docs/oversold.js 的 ovY() 相同。"""
    return BT + (1 - min(max(float(v), 0.0), 1.0)) * (PB - BT)


def overlay(v, n: int) -> str:
    """叠加曲线（path 的 d）：没有值的日子断开，不连线。docs/oversold.js 的 overlay() 与此相同。"""
    out, prev = [], False
    for i, x in enumerate(v):
        if isnan(x):
            prev = False
            continue
        out.append(f"{'L' if prev else 'M'}{_x(i, n):.1f} {ov_y(x):.1f}")
        prev = True
    return "".join(out)


def ov_info(o) -> dict | None:
    """叠加曲线的名字、编号、说明和有值的起止；没有数据时返回 None。"""
    if getattr(o, "ov", None) is None:
        return None
    c = o.cfg.get("overlay") or {}
    ok = o.ov.dropna()
    return {"code": c.get("code", ""), "name": c.get("name", c.get("code", "")), "note": c.get("note", ""),
            "first": str(ok.index[0].date()), "last": str(ok.index[-1].date())}


def x_ticks(d: pd.DatetimeIndex, i0: int) -> list[tuple[int, str]]:
    """横轴刻度 (下标, 标签)：区间超过 730 天按年（标年份），否则按月（1 月标年份，其余标「M月」）。
    只在换年（月）的那天标；区间第一天只有前一个交易日在上一年（月）时才标，全部历史的第一天只有在 1 月时标年份。docs/oversold.js 的 xTicks() 相同。"""
    yearly = (d[-1] - d[i0]).days > 730
    ys, ms = d.year.to_numpy(), d.month.to_numpy()
    out = []
    for i in range(i0, len(d)):
        if i == 0:
            new = yearly and ms[0] == 1
        elif yearly:
            new = ys[i] != ys[i - 1]
        else:
            new = ys[i] != ys[i - 1] or ms[i] != ms[i - 1]
        if new:
            out.append((i, str(ys[i]) if yearly or ms[i] == 1 else f"{ms[i]}月"))
    return out


def chart_aria(o, i0: int, lvl, cnt_days: dict, ext: float) -> str:
    """图的文字说明（读屏）；docs/oversold.js 换区间或门槛后按同一写法重写。"""
    cfg = o.cfg
    ov = ov_info(o)
    return (f"{o.dates[i0].date()} 至 {o.asof} 的中证全指（对数刻度）与超跌级别底色，下方是每天进入 {_tp(ext)} 分位的指标个数。"
            + (f"价格图上叠加{ov['name']}（右侧刻度 0–100%）。" if ov else "") +
            f"满足一级 {cnt_days[1]} 天、二级 {cnt_days[2]} 天、三级 {cnt_days[3]} 天；今天{lv_name(cfg, int(lvl[-1])) if lvl[-1] else '未到一级'}。")


def _chart(o, w: dict) -> str:
    """所选区间的图：级别底色、中证全指、进入极端分位的个数。区间内的天数均分横轴。"""
    cfg = o.cfg
    d = o.dates
    i0 = w["i0"]
    n = len(d) - i0
    wa = o.close["WA"].to_numpy(float)[i0:]
    ok = wa[~np.isnan(wa)]
    lo, hi = float(ok.min()) * 0.97, float(ok.max()) * 1.03
    ly0, ly1 = math.log(lo), math.log(hi)

    def py(v):
        return BT + (1 - (math.log(v) - ly0) / (ly1 - ly0)) * (PB - BT)
    pts = " ".join(f"{_x(i, n):.1f},{py(v):.1f}" for i, v in enumerate(wa) if not math.isnan(v))
    nmax = len(o.mem)
    x = cfg["level3_min"]
    ty = NB - min(x, nmax) / nmax * (NB - NT)
    yt = "".join(f'<line class="ovs-g" x1="{L}" x2="{R}" y1="{py(t):.1f}" y2="{py(t):.1f}"/><text class="ovs-yl" x="{L - 6}" y="{py(t) + 4:.1f}">{t}</text>'
                 for t in _price_ticks(lo, hi))
    xt = "".join(f'<line class="ovs-g" x1="{_x(i - i0, n):.1f}" x2="{_x(i - i0, n):.1f}" y1="{NB}" y2="{NB + 5}"/>'
                 f'<text class="ovs-xl" x="{_x(i - i0, n):.1f}" y="{AX}">{lab}</text>' for i, lab in x_ticks(d, i0))
    lvl = o.lv["level"].to_numpy()[i0:]
    cnt = o.n_ext().to_numpy()[i0:]
    days = {k: int(o.lv[f"l{k}"].to_numpy()[i0:].sum()) for k in (1, 2, 3)}
    aria = chart_aria(o, i0, lvl, days, cfg["extreme_tail"])
    # 叠加曲线（12-10 会议）：右侧 0–100% 刻度只在价格图里；画在价格线下面，价格线仍是主线
    ov = ov_info(o)
    ovl = ""
    if ov:
        ticks = "".join(f'<line class="ovs-axr" x1="{R}" x2="{R + 4}" y1="{ov_y(t):.1f}" y2="{ov_y(t):.1f}"/>'
                        f'<text class="ovs-yr" x="{R + 6}" y="{ov_y(t) + 4:.1f}">{round(t * 100)}%</text>' for t in OV_TICKS)
        ovl = (f'<g class="ovs-ty2"><line class="ovs-axr" x1="{R}" x2="{R}" y1="{BT}" y2="{PB}"/>{ticks}</g>'
               f'<path class="ovs-ov" d="{overlay(o.ov.to_numpy(float)[i0:], n)}"/>')
    # data-n 是全部历史的天数（脚本据此确认数据和页面是同一次生成的），data-i0 是静态内容所画区间的第一天
    attrs = (f'data-l="{L}" data-r="{R}" data-bt="{BT}" data-pb="{PB}" data-nt="{NT}" data-nb="{NB}" data-ax="{AX}" '
             f'data-nmax="{nmax}" data-n="{len(d)}" data-i0="{i0}"')
    return (f'<svg class="ovs-svg" id="ovs-svg" viewBox="0 0 {W} {H}" role="img" aria-label="{E(aria)}" {attrs}>'
            f'<g class="ovs-bands">{bands(lvl, n)}</g><g class="ovs-ty">{yt}</g>'
            f'<line class="ovs-sep" x1="{L}" x2="{R}" y1="{SEP}" y2="{SEP}"/>'
            f'<line class="ovs-axis" x1="{L}" x2="{R}" y1="{NB}" y2="{NB}"/>'
            + ovl +
            f'<polyline class="ovs-px" points="{pts}"/>'
            f'<path class="ovs-n1" d="{bars(cnt, n, nmax)}"/>'
            f'<line class="ovs-thr" x1="{L}" x2="{R}" y1="{ty:.1f}" y2="{ty:.1f}"/>'
            f'<text class="ovs-thr-t" x="{R}" y="{ty - 4:.1f}">x = {x}</text>'
            f'<text class="ovs-yl" x="{L - 6}" y="{NB + 4}">0</text><text class="ovs-yl" x="{L - 6}" y="{NT + 4}">{nmax}</text>'
            f'<g class="ovs-tx">{xt}</g>'
            f'<text class="ovs-pn" x="{L + 6}" y="{BT + 14}">中证全指（对数刻度）</text>'
            + (f'<text class="ovs-pn ovs-pn-r" x="{R - 6}" y="{BT + 14}">{E(ov["name"])}（右侧刻度）</text>' if ov else "") +
            f'<text class="ovs-pn" id="ovs-pn2" x="{L + 6}" y="{NT + 12}">进入 {_tp(cfg["extreme_tail"])} 分位的指标个数</text>'
            f'<line class="ovs-today" x1="{_x(n - 1, n):.1f}" x2="{_x(n - 1, n):.1f}" y1="{BT}" y2="{NB}"/>'
            f'<line class="ovs-cur" x1="0" x2="0" y1="{BT}" y2="{NB}" visibility="hidden"/>'
            "</svg>")


def _range_bar(w: dict, o=None) -> str:
    """区间按钮（开脚本后才出现）；静态内容停在默认区间，标题旁写着是哪个区间。
    自定义时间段（用户 12-10 要求）：起止两个日期框，图和统计都按这一段（docs/oversold.js）。"""
    b = "".join(f'<button type="button" data-r="{k}" aria-pressed="{"true" if k == w["r"] else "false"}">{E(t)}</button>' for k, t in RANGES)
    cu = custom_range("ovs", str(o.dates[0].date()), o.asof) if o is not None else ""
    return (f'<div class="ovs-rg" id="ovs-rg" data-def="{w["r"]}" hidden><span class="ovs-cl" id="ovs-l-r">区间</span>'
            f'<div class="seg" role="group" aria-labelledby="ovs-l-r">{b}</div>{cu}</div>')


def _legend(o) -> str:
    cfg = o.cfg
    sw = "".join(f'<span class="ovs-lg"><i class="ovs-sw ovs-sw{k}"></i>{E(lv_name(cfg, k))}</span>' for k in (1, 2, 3))
    ov = ov_info(o)
    ovl = ""
    if ov:
        long = (f"{ov['note']}（{ov['code']}）。画在价格图上，右侧刻度 0–100%；数据从 {ov['first']} 到 {ov['last']}，之后没有值。"
                "只画在图上，不参与超跌分级。12-10 会议要求叠加。")
        ovl = f'<span class="ovs-lg"><i class="ovs-sw ovs-swo"></i>{E(ov["name"])}（右侧刻度 0–100%）{tip(E(long), ov["name"] + "这条线")}</span>'
    return (f'<p class="ovs-legend">{sw}<span class="ovs-lg"><i class="ovs-sw ovs-swl"></i>中证全指（对数刻度）</span>{ovl}'
            f'<span class="ovs-lg"><i class="ovs-sw ovs-swn"></i>进入 <span id="ovs-lg-ext">{_tp(cfg["extreme_tail"])}</span> 分位的指标个数（下图，满格 {len(o.mem)} 个）</span></p>')


def _ov_read(o, i: int) -> str:
    """读数行里的叠加曲线：当天的值；当天没有值时取之前最近一天的值并注明日期；之前都没有值时不写。docs/oversold.js 的 ovRead() 相同。"""
    ov = ov_info(o)
    if not ov:
        return ""
    v = o.ov.to_numpy(float)[: i + 1]
    ok = np.flatnonzero(~np.isnan(v))
    if not len(ok):
        return ""
    j = int(ok[-1])
    return f" · {E(ov['name'])} {pct(float(v[j]), 1)}" + ("" if j == i else f"（截至 {o.dates[j].date()}）")


def _readout(o, i: int) -> str:
    cfg = o.cfg
    lv = int(o.lv["level"].iloc[i])
    k5 = o.k[cfg["tail"]].iloc[i]
    parts = "、".join(f'{cfg["categories"][c]} {int(k5[c])}' for c in o.cats)
    # 两行短事实（12-09 精简）；docs/oversold.js 的 readout() 同一写法
    return (f'<span><b>{o.dates[i].date()}</b> · 中证全指 {num(float(o.close["WA"].iloc[i]), 0)}{_ov_read(o, i)} · {E(lv_name(cfg, lv) if lv else "未到一级")}</span>'
            f'<span><span class="sr">，</span>进入 {_tp(cfg["tail"])}：{parts} · 进入 {_tp(cfg["extreme_tail"])}：{int(o.n_ext().iloc[i])} 个</span>')


def stats_rows(o, tgt: str, w: dict) -> list:
    """各级在所选区间里的表现；区间不跨前后分界时（has_early 为假）不列前后两段。"""
    cfg = o.cfg
    h1, h2 = cfg["horizons"][0], cfg["horizons"][-1]
    rows = []
    for k in (1, 2, 3):
        s = w["st"][k]
        b = s["by"]
        rows.append([f'{E(lv_name(cfg, k))}<span class="ovs-d">{E(cond_short(cfg, k))}</span>', str(s["days"]), str(s["episodes"]),
                     num(s["per_year"], 1), _ret(b[f"{tgt}{h1}"]), _ret(b[f"{tgt}{h2}"]), _one(b[f"{tgt}{h2}"]["mae"])]
                    + ([_split(b[f"{tgt}{h2}"]["early"]), _split(b[f"{tgt}{h2}"]["late"])] if w["early"] else []))
    base = w["base"]
    a2 = base[f"{tgt}{h2}"]
    rows.append([("平时<span class=\"ovs-d\">区间内所有交易日</span>", "base"), (str(len(o.dates) - w["i0"]), "base"), ("—", "base"), ("—", "base"),
                 _ret(base[f"{tgt}{h1}"]), _ret(a2), _one(a2["mae"])]
                + ([f'{pct(a2["early"]["mean"], 1, True)}', f'{pct(a2["late"]["mean"], 1, True)}'] if w["early"] else []))
    return rows


def stats_head(cfg: dict, early: bool = True) -> list:
    h1, h2 = cfg["horizons"][0], cfg["horizons"][-1]
    y = str(cfg["oos_split"])[:4]
    return (["条件", "天数", "段数", "每年\n段数", f"之后 {h1} 日\n平均 · 上涨概率", f"之后 {h2} 日\n平均 · 上涨概率", f"{h2} 日最大\n不利幅度"]
            + ([f"{h2} 日 · {y} 年及以前\n段数 · 平均", f"{h2} 日 · {int(y) + 1} 年起\n段数 · 平均"] if early else []))


def _stats_table(o, tgt: str, w: dict) -> str:
    nc = tuple(range(1, 9 if w["early"] else 7))
    return table(stats_head(o.cfg, w["early"]), stats_rows(o, tgt, w), cls="ovs-st", num_cols=nc, label="各级的历史表现")


def _eps_table(o, k: int, tgt: str, w: dict) -> str:
    cfg = o.cfg
    h1, h2 = cfg["horizons"][0], cfg["horizons"][-1]
    s = w["st"][k]
    b1, b2 = s["by"][f"{tgt}{h1}"], s["by"][f"{tgt}{h2}"]
    rows = []
    for i in range(len(s["eps"]) - 1, -1, -1):
        e = s["eps"][i]
        f1, f2, m2 = b1["each"][i], b2["each"][i], b2["each_mae"][i]
        rows.append([f'<span class="nw">{e["start"]}</span>', f'<span class="nw">{e["end"]}</span>', str(e["days"]),
                     _one(f1) if f1 is not None else "未满期", _one(f2) if f2 is not None else "未满期", _one(m2) if m2 is not None else "—"])
    head = ["开始", "结束", "触发\n天数", f"之后 {h1} 日", f"之后 {h2} 日", f"{h2} 日最大\n不利幅度"]
    name = f"{lv_name(cfg, k)}的各段"
    t = table(head, rows, cls="narrow ovs-et", num_cols=(2, 3, 4, 5), label=name)
    t = t.replace('role="region" aria-label="开始"', f'role="region" aria-label="{E(name)}"', 1)   # 两张表首列同名：滚动区按表名区分
    return f'<div class="ovs-ep"><h4 class="ovs-h4">{E(name)}<span class="ovs-d">{len(s["eps"])} 段，新的在上</span></h4>{t}</div>'


def _x_table(o, w: dict) -> str:
    """三级取不同 x 在所选区间里的表现（1% 分位，两个标的）。直接回答经理「x 取多少」。docs/oversold.js 换区间时按同一写法重画。"""
    from ..lib.oversold import stats
    cfg = o.cfg
    h1, h2 = cfg["horizons"][0], cfg["horizons"][-1]
    n_ext = o.n_ext().to_numpy()
    ea = w["early"]
    rows = []
    for x in cfg["calc"]["level3_min"]:
        s = stats(n_ext >= x, o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"], w["i0"])
        b = s["by"]
        cur = "ovs-cur" if x == cfg["level3_min"] else ""
        rows.append([(f"≥ {x} 个", cur), str(s["days"]), str(s["episodes"]), num(s["per_year"], 1),
                     _ret(b[f"WA{h1}"]), _ret(b[f"WA{h2}"]), _ret(b[f"EW{h2}"])]
                    + ([_split(b[f"WA{h2}"]["early"]), _split(b[f"WA{h2}"]["late"])] if ea else []))
    base = w["base"]
    rows.append([("平时", "base"), (str(len(o.dates) - w["i0"]), "base"), ("—", "base"), ("—", "base"),
                 _ret(base[f"WA{h1}"]), _ret(base[f"WA{h2}"]), _ret(base[f"EW{h2}"])] + (["", ""] if ea else []))
    y = str(cfg["oos_split"])[:4]
    head = ([f"进入 {_tp(cfg['extreme_tail'])}\n分位的指标", "天数", "段数", "每年\n段数", f"中证全指\n{h1} 日", f"中证全指\n{h2} 日", f"等权全A\n{h2} 日"]
            + ([f"中证全指 {h2} 日\n{y} 年及以前", f"中证全指 {h2} 日\n{int(y) + 1} 年起"] if ea else []))
    return table(head, rows, cls="ovs-xt", num_cols=tuple(range(1, 9 if ea else 7)), label="三级取不同个数的历史表现")


def _controls(o) -> str:
    cfg = o.cfg
    c = cfg["calc"]

    def seg(name, label, opts, cur, fmt):
        b = "".join(f'<button type="button" data-k="{name}" data-v="{_key(v) if isinstance(v, float) else v}" aria-pressed="{"true" if v == cur else "false"}">{E(fmt(v))}</button>'
                    for v in opts)
        return f'<div class="ovs-cg"><span class="ovs-cl" id="ovs-l-{name}">{E(label)}</span><div class="seg" role="group" aria-labelledby="ovs-l-{name}">{b}</div></div>'
    tg = "".join(f'<button type="button" data-k="tgt" data-v="{k}" aria-pressed="{"true" if k == "WA" else "false"}">{E(v)}</button>'
                 for k, v in cfg["targets"].items())
    pre = "".join(f'<button type="button" data-preset="{i}">{E(p["name"])}</button>' for i, p in enumerate(c["presets"]))
    return (f'<div class="ovs-ctl" id="ovs-ctl" hidden>'
            + seg("x", "三级：进入极端分位的指标 ≥", c["level3_min"], cfg["level3_min"], lambda v: f"{v} 个")
            + seg("ext", "三级的极端分位", c["extreme_tail"], cfg["extreme_tail"], _tp)
            + seg("tail", "一级、二级的分位", c["tail"], cfg["tail"], _tp)
            + f'<div class="ovs-cg"><span class="ovs-cl" id="ovs-l-tgt">标的</span><div class="seg" role="group" aria-labelledby="ovs-l-tgt">{tg}</div></div>'
            + f'<div class="ovs-cg"><span class="ovs-cl" id="ovs-l-pre">一键对照</span><div class="seg" role="group" aria-labelledby="ovs-l-pre">{pre}</div></div>'
            + "</div>")


def summary_line(o, w: dict) -> str:
    cfg = o.cfg
    s = w["st"][3]
    lv = int(o.lv["level"].iloc[-1])
    # 两行短事实（12-09 精简）；docs/oversold.js 改门槛或区间后按同一写法重写。开头写区间（12-09 加区间选择）
    return (f'<span>{E(range_name(w["r"]))} · 按现行门槛（{E(cond_short(cfg, 3))} · 一级、二级看 {_tp(cfg["tail"])} 分位）</span><span>三级 {s["days"]} 天 · {s["episodes"]} 段 · '
            f'每年约 {num(s["per_year"], 1)} 段 · 今天为{E(lv_name(cfg, lv) if lv else "未到一级")}</span>')


def _method(o) -> str:
    cfg = o.cfg
    names = cfg["categories"]
    per = "、".join(f"{names[c]} {sum(m['cat'] == c for m in o.mem)}" for c in o.cats)
    sk = "；".join(f"{s['code']} {s['name']}：{s['why']}" for s in o.skip)
    full = max(o.U[c].first_valid_index() for c in o.U.columns)
    low = "、".join(m["code"] for m in o.mem if m["side"] == "low")
    rows = [
        ["参与的指标", f"超跌确认四类 {len(o.mem)} 个（{per}）；复用行取被复用指标的分位", "框架「观察框架」第 39–42 行、P0-1；四类都参与：用户 12-08 定"],
        ["不计入", sk, "我定，待经理确认"],
        ["分位", "直接用三级指标页的分位：近 1260 个交易日、只用当日以前、有效数不足 40% 不出值", "P0-1"],
        ["方向统一", f"「越低越超跌」取分位 p，「越高越超跌」取 1 − p，统一成越小越超跌。按方向文字的开头判断（越低：{low}；其余为越高）", "用户 12-08 要求"],
        ["一级", applied(cfg)[1], "框架原文"],
        ["二级", applied(cfg)[2] + "。原文另有「且综合分位 < 10%」", "经理 12-08 通知"],
        ["三级", applied(cfg)[3], "经理 12-08 通知 x 个；x 我定，待经理确认；右侧确认暂缓：用户 12-08 定"],
        ["综合分位", "不用", "经理 12-08 通知（「不要这样子套娃算法」）"],
        ["级别", "当天满足的最高一级；三级不要求先满足二级", "照原文：各级各写各的条件"],
        ["操作", "照框架原文显示，不给具体仓位", "用户 12-08 定"],
        ["历史统计", f"与上一个触发日相隔 ≤ {cfg['episode_gap']} 个交易日的并成一段，每段第一天次日收盘进场，看之后 {' / '.join(str(h) for h in cfg['horizons'])} 个交易日；"
                     f"统计按条件算，同一天满足二级和三级时两行都计入", "我定；进场与三级指标页相同"],
        ["区间", f"可选{'、'.join(t for _, t in RANGES)}，默认{range_name(RANGE0)}。近 N 年 = 截止日往前推 N 个日历年之后的交易日，今年以来 = 截止日所在年份的交易日。"
                 "图、各级的表现、各段和 x 对照都只看区间内：天数只数区间内的交易日；段仍按全部历史并，只算区间内开始的段；「平时」也只取区间内的交易日；"
                 f"区间在 {(pd.Timestamp(cfg['oos_split']) - pd.DateOffset(years=1)).date()} 或更早开始时才分前后两段列出",
         "用户 12-09 要求可选近十年、五年、三年、一年、今年以来；默认近 5 年和其余做法我定"],
        ["起止", f"{o.dates[0].date()}（四类都有分位的第一天）至 {o.asof}；{len(o.mem)} 个指标全部有分位从 {full.date()} 起，之前的日子参与的指标少一些", "数据"],
    ]
    ov = ov_info(o)
    if ov:
        rows.append(["叠加曲线", f"价格图上叠加{ov['name']}（{ov['code']}，{ov['note']}），右侧刻度 0–100%；{ov['first']} 至 {ov['last']} 有值，之后没有值，"
                                 "读数行写之前最近一天的值和日期。只画在图上，不参与分级", "12-10 会议要求（「在图上叠加，不要在下面叠加」）"])
    t = table(["项目", "做法", "出处"], [[E(a), E(b), E(c)] for a, b, c in rows], cls="ovs-mt", label="超跌分级的口径与出处")
    # 口径表原样收进折叠（12-09 精简）；标题行写项目数
    return (f'<details class="disc" id="ovs-med"><summary>{icon("chevron")}{len(rows)} 项做法<span class="st-s">每项写明出处</span></summary>'
            f'{t}</details>')


def _ask(o) -> str:
    cfg = o.cfg
    n_ext = o.n_ext()
    peak = n_ext.idxmax()
    u34 = o.U["OS-03-04"].loc[peak] if "OS-03-04" in o.U.columns else float("nan")
    names = cfg["categories"]
    npx = sum(m["cat"] == "OS-01" for m in o.mem)
    items = [
        f"<li><b>三级的 x</b>：现行取 {cfg['level3_min']}。全部历史上 x = 2 时之后 {cfg['horizons'][-1]} 日的平均涨跌不如平时，x 越大越准但段数越少，"
        f"对照见上表（区间选「全部」）；阈值是用同一段历史挑的。</li>",
        "<li><b>不计入的指标</b>：" + "；".join(f"{E(s['code'])} {E(s['name'])}（{E(s['why'])}）" for s in o.skip) + "。</li>",
        "<li><b>右侧确认</b>：原文三级要求「并出现右侧确认」，现在暂缓。以后加回时，用框架「右侧确认」第 47–52 行的哪几条、怎么算「出现」。</li>",
        (f"<li><b>观察</b>：OS-03-04 个股分化度相对20日均值写的是「越低越超跌（分化度骤降）」，但在进入极端分位的指标最多的那天（{peak.date()}，{int(n_ext.max())} 个），"
         f"它统一方向后为 {pct(float(u34), 1)}，在另一端。急跌日个股分化反而变大，要不要改方向或不计入。</li>") if not isnan(float(u34)) else "",
        f"<li><b>价格类偏重</b>：{names['OS-01']}类有 {npx} 个指标，其中加权与等权、不同天数的涨跌幅很接近，一次急跌常同时进好几个；三级的「x 个」因此偏向价格类。</li>",
    ]
    items = [x for x in items if x]
    # 折叠的标题行列出各条的题目（12-09 精简：原文收进折叠，经理一眼看到有哪几件事）
    titles = [x.split("<b>", 1)[1].split("</b>", 1)[0] for x in items]
    return (f'<details class="disc" id="ovs-askd"><summary>{icon("chevron")}{len(items)} 条<span class="st-s">{" · ".join(titles)}</span></summary>'
            f'<ul class="rules">{"".join(items)}</ul></details>')


# ---------------------------------------------------------------------- 资源与页面
def payload(o) -> dict:
    cfg = o.cfg
    k = {_key(t): ["".join(np.base_repr(int(v), 36).lower() for v in df[c].to_numpy()) for c in o.cats] for t, df in o.k.items()}
    return {
        "dates": [str(t.date()) for t in o.dates],
        "close": {t: [None if math.isnan(v) else round(float(v), 2) for v in o.close[t].to_numpy(float)] for t in cfg["targets"]},
        "cats": o.cats,
        "catName": cfg["categories"],
        "nmem": len(o.mem),
        "k": k,
        "cfg": {"tail": cfg["tail"], "ext": cfg["extreme_tail"], "l1min": cfg["level1_min"], "l2cats": list(cfg["level2_cats"]), "x": cfg["level3_min"],
                "gap": cfg["episode_gap"], "split": str(cfg["oos_split"]), "horizons": list(cfg["horizons"]), "targets": cfg["targets"],
                "names": {str(n): lv_name(cfg, n) for n in (1, 2, 3)}, "presets": cfg["calc"]["presets"],
                "xs": list(cfg["calc"]["level3_min"])},   # x 对照表的各行（换区间时脚本重算这张表）
        # 叠加曲线（12-10 会议）：读数取到 0.001，没有值的日子为 null；没有这列数据时为 null，脚本不画
        "ov": ({"name": ov_info(o)["name"], "v": [None if math.isnan(v) else round(float(v), 4) for v in o.ov.to_numpy(float)]}
               if ov_info(o) else None),
    }


def write_oversold_assets(docs, o) -> None:
    js = "window.MS_OVS=" + json.dumps(payload(o), ensure_ascii=False, separators=(",", ":")) + ";\n"
    (Path(docs) / "oversold-data.js").write_text(js, encoding="utf-8", newline="\n")


def view_oversold(o, n: str, view_header, lib_codes=()) -> str:
    vid, title = VIEW[0], VIEW[1]
    cfg = o.cfg
    lib_codes = set(lib_codes)
    desc = (f"框架「判定标准」里的超跌分级：价格、广度、波动、情绪/结构四类共 {len(o.mem)} 个指标，看有几个进入历史最超跌的 {_tp(cfg['tail'])} 和 {_tp(cfg['extreme_tail'])}。"
            "口径按经理 12-08 通知；没有接入市场状态的判断。")
    head = view_header(vid, n, title, desc, o.asof)
    tgt = "WA"
    w = window(o, RANGE0)
    caveat = (f"门槛是用同一段历史挑的，段数也少（三级每年约一段），平均数容易被一两段左右；{str(cfg['oos_split'])[:4]} 年及以前的段数尤其少。"
              "只陈述历史上的读数，不构成投资建议。")
    return (f'<section id="{vid}" class="view" aria-labelledby="h-{vid}" data-title="{title}">' + head + f"""
  <div class="doc ovs">
  <section class="sec" aria-labelledby="ovs-h-now"><h3 id="ovs-h-now" class="st">今天<span class="ovs-n">口径按经理 12-08 通知 · 没有接入市场状态的判断</span></h3>
  {_now(o)}
  {_frame_table(o)}
  <p class="note">框架原文 = 《框架(1).xlsx》判定标准第 10–13 行{tip(E("「框架原文」两列照《框架(1).xlsx》判定标准第 10–13 行抄录，不改字；「看板现在的算法」是实际计算用的口径，出处见页末。"), "两列的出处")}</p></section>
  <section class="sec" aria-labelledby="ovs-h-ck"><h3 id="ovs-h-ck" class="st">逐条条件</h3>
  {_check_table(o)}
  {_cards(o, lib_codes)}</section>
  <section class="sec" aria-labelledby="ovs-h-hist"><h3 id="ovs-h-hist" class="st">放在历史上看<span class="ovs-n" id="ovs-from">{E(range_label(o, w))}</span></h3>
  {_range_bar(w, o)}
  {_legend(o)}
  {mc_controls("ovs-ly", MC_KEYS + (("erp",) if ov_info(o) else ()), {"ovs": (True, True), "erp": (True, False)}, "ovs")}
  <div class="mc-box mc-ovs"><div id="ovs-mc" class="tlx-chart mc-chart"></div></div>
  <div class="ovs-fig" id="ovs-fig" tabindex="0" role="group" aria-label="超跌级别走势" aria-describedby="ovs-read">{_chart(o, w)}</div>
  <p class="ovs-read" id="ovs-read">{_readout(o, len(o.dates) - 1)}</p>
  <p class="sr" id="ovs-help">{E(OPS)}</p>
  <p class="note ovs-js ovs-ops">图怎么操作{tip(E(OPS), "超跌级别走势怎么操作")}</p></section>
  <section class="sec" aria-labelledby="ovs-h-st"><h3 id="ovs-h-st" class="st">历史上的表现<span class="ovs-n">每段第一天次日收盘进场 · 只算已满期的段</span></h3>
  {_controls(o)}
  <p class="fig-sum md-ln" id="ovs-sum" aria-live="polite">{summary_line(o, w)}</p>
  <div id="ovs-stats">{_stats_table(o, tgt, w)}</div>
  <div class="ovs-eps" id="ovs-eps">{_eps_table(o, 3, tgt, w)}{_eps_table(o, 2, tgt, w)}</div>
  <p class="note ovs-caveat"><span class="tag-q">样本少</span><span class="tag-q">门槛按同段历史挑</span>{tip(E(caveat), "读这张表要注意")}</p>
  <h4 class="ovs-h4">三级的 x 取多少<span class="ovs-d"><span class="ovs-rl">{E(range_name(w["r"]))}</span> · 进入 {_tp(cfg['extreme_tail'])} 分位的指标 ≥ x 个 · 平均 · 上涨概率 · 加粗的是现行</span></h4>
  <div id="ovs-xtab">{_x_table(o, w)}</div></section>
  <section class="sec" aria-labelledby="ovs-h-me"><h3 id="ovs-h-me" class="st">口径与出处</h3>
  {_method(o)}</section>
  <section class="sec" aria-labelledby="ovs-h-ask"><h3 id="ovs-h-ask" class="st">请经理确认</h3>
  {_ask(o)}</section>
  <p class="note">只陈述读数 · 不构成投资建议{tip(E("用户 12-08 要求把框架的超跌分级做进看板；经理 12-08 通知去掉综合分位、改二级和三级的写法。只陈述读数，不构成投资建议。"), "这一页的来历")}</p>
  </div>
</section>""")
