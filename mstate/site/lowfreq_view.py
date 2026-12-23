"""「低频信号」页（导航第四块，用户 12-09 分四块后不编号）：低频信号研究（事件库，第 1–4 步）的结果与文件下载。

- 用户 12-08 要求把这项研究的结果和文件上线到网站。研究本身是经理 12-04 通知的任务：反推约两三年触发一次的低频、高质量信号。
- 数据来自 <data>/derived/lowfreq/（scripts/sync_lowfreq.py 从研究目录和作业目录复制，带 manifest.json）。没有这个目录时网站与以前相同。
- 本页只展示研究结果：没有接入市场状态的判断，也不改方案 v3.1 的任何口径。数字一律取自结果文件，不写死。
- 文字（12-09 精简，用户要求删掉不必要的描述）：要点改成几行短事实（数字和措辞取自原文），要点、做法、局限的原文一字不改收进折叠；
  各段的说明句进提示（fmt.tip），页面上留防误读的短标签。研究结论和数字不变。
- 第三版（2026-12-23）从上到下：底部 / 顶部各有几条近 20 日到过阈值（按档分开数）；每条信号一把尺，看离阈值多远、期望多少；
  组合的历次触发落在哪几年；样本外跟踪、像哪类事件、失效条件；图、做法与局限、文件。
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from .fmt import E, isnan, num, pct, ret_cls, tip
from .icons import icon
from .views import REPO_URL

VIEW = ("lowfreq", "低频信号", "信号", "signal")   # id、标题、短名、图标；编号由 build_site 按位置给

# 下载区的分组与一句说明（文件名必须在 manifest.json 里，否则不列）
GROUPS = [
    ("文档", [
        ("结论.md", "第 1–4 步的结论（本页的完整版）"),
        ("事件类型说明.md", "事件类型的定义，按新闻定性的对照与来源"),
        ("候选信号清单.md", "第 2 步：候选信号怎么选出来的"),
        ("第三步检验.md", "第 3 步：保守期望、组合、稳健性、失败案例的全部表格"),
        ("监控表.md", "第 4 步：冻结后各信号的最新读数"),
    ]),
    ("事件库", [
        ("事件库.csv", "极端行情事件与每个事件的体检表"),
        ("事件增删.csv", "按当时新闻定的类型与来源链接"),
        ("政策与外部事件.csv", "极值日前后的政策与外部事件"),
    ]),
    ("结果表", [
        ("收益风险对照表.csv", "每条信号和组合一行：胜率、盈亏、期望、风险、适用与失效环境"),
        ("单信号期望.csv", "单信号在各期限、各指数上的保守期望"),
        ("组合期望.csv", "两两「且」「或」组合的保守期望"),
        ("稳健性.csv", "阈值平台、去掉最好一次、分段、跨指数、随机平移对照"),
        ("触发明细.csv", "每次触发：日期、所属事件、之后收益、最大不利幅度"),
        ("失效条件.csv", "事先写定的失效条件与失败率"),
        ("矩阵二_信号x类型.csv", "每条信号在每类行情里的表现"),
        ("监控表.csv", "最新读数、阈值、离阈值多远、近 20 日是否到过"),
        ("样本外跟踪.csv", "2026 年以来的触发与到期日"),
        ("相似事件.csv", "当前到位的信号与历次事件的相似度"),
    ]),
    ("图", [
        ("矩阵一_底_120日.png", "矩阵一（底部，120 日）"),
        ("矩阵一_底_60日.png", "矩阵一（底部，60 日）"),
        ("矩阵一_顶_120日.png", "矩阵一（顶部，120 日）"),
        ("矩阵一_顶_60日.png", "矩阵一（顶部，60 日）"),
        ("矩阵二_底.png", "矩阵二（底部：信号 × 行情类型）"),
        ("矩阵二_顶.png", "矩阵二（顶部）"),
    ]),
    ("冻结与汇总", [
        ("冻结清单.json", "冻结的信号、阈值和哈希，之后只跟踪不调整"),
        ("ev3_summary.json", "第 3 步汇总（本页的数据来源）"),
        ("manifest.json", "以上文件的来源、字节数和 SHA-256"),
    ]),
]
FIGS = [
    ("矩阵一_底_120日.png", "矩阵一（底部，120 日）：对角线（加框）是单信号，右上是两条「且」，左下是「或」；按单信号保守期望从高到低排，越靠左上越高；格内数字是已满期触发次数，不足 4 次置灰。"),
    ("矩阵二_底.png", "矩阵二（底部）：每条信号在每类行情里抓到几次、期望多少、失败几次。"),
    ("矩阵一_顶_120日.png", "矩阵一（顶部，120 日）：顶部信号按「避开的跌幅」算，正值表示之后下跌。"),
]
TIER = {"A": "重点看", "B": "观察", "C": "只记录"}
SPAN = 1.5        # 尺子两头各到阈值的几倍；再远的画箭头并写几倍
PHONE = {"one": 10, "two": 6}   # 手机上单信号、组合先列几行，其余点一下再看（docs/style.css 里是同样的数）
_NEG = re.compile(r"(?<=[\s≤≥<>(（=])-(?=[\d.])")   # 条件里的负号换成 U+2212（不动 MS-24 这类编号）

# 指数名以数字结尾、后面紧接「N 日」时补一个空格：「中证100020日涨跌」→「中证1000 20日涨跌」。只在显示时补，数据文件不动。
# 按规律切，不列指数：前一个数是整十整百（300、500、1000、2000），后一个数不以 0 开头、跟着「日」。「距120日」「近20日」不满足，不会被切开
_IDX = re.compile(r"((?<=[一-龥A-Z])[1-9]\d*0)(?=[1-9]\d*日)")


@dataclass
class LowFreq:
    root: Path
    summary: dict
    monitor: list
    oos: list
    similar: list
    fail: list
    events: list
    freeze: dict
    manifest: dict

    @property
    def asof(self) -> str:
        return str(self.summary.get("数据截止", ""))


def _csv(p: Path) -> list:
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_lowfreq(der) -> LowFreq | None:
    root = Path(der) / "lowfreq"
    if not (root / "ev3_summary.json").is_file():
        return None

    def js(n):
        return json.loads((root / n).read_text(encoding="utf-8"))
    return LowFreq(root, js("ev3_summary.json"), _csv(root / "监控表.csv"), _csv(root / "样本外跟踪.csv"), _csv(root / "相似事件.csv"),
                   _csv(root / "失效条件.csv"), _csv(root / "事件库.csv"), js("冻结清单.json"), js("manifest.json"))


def write_lowfreq_assets(docs, lf: LowFreq) -> None:
    """把可下载的文件放进 docs/lowfreq/（整份重建，这个目录只放本页的文件）。"""
    d = Path(docs) / "lowfreq"
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    for n in list(lf.manifest["文件"]) + ["manifest.json"]:
        shutil.copyfile(lf.root / n, d / n)


# ---------------------------------------------------------------------- 格式
def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def _key(x) -> float:
    v = _f(x)
    return -1e9 if isnan(v) else v


def _cond(s) -> str:
    return _IDX.sub(r"\1 ", _NEG.sub("−", E(str(s))))


def _val(x) -> str:
    v = _f(x)
    if isnan(v):
        return "—"
    a = abs(v)
    return num(v, 1 if a >= 10 else 2 if a >= 1 else 3)


def _date(x) -> str:
    s = str(x or "").strip()
    return f'<span class="nw">{E(s)}</span>' if s else "—"


def _yes(x) -> bool:
    return str(x).strip().lower() in ("true", "1", "是")


def _q(t) -> str:
    """防误读的短标签（同其余各页的 .tag-q）。"""
    return f'<span class="tag-q">{E(t)}</span>'


def _wins(n, w) -> str:
    n = int(_f(n)) if not isnan(_f(n)) else 0
    return f"{n} 次 · {pct(_f(w), 0)}" if n else "—"


def _href(lf: LowFreq, n: str) -> str:
    if n.endswith(".md"):   # Markdown 链到仓库页面，按排版显示（同「方法与数据」页的评估报告）
        return f"{REPO_URL}/blob/main/docs/lowfreq/{quote(n)}"
    h = lf.manifest["文件"].get(n, {}).get("sha256", "")[:8] if n != "manifest.json" else ""
    return f"lowfreq/{quote(n)}" + (f"?v={h}" if h else "")


def _size(lf: LowFreq, n: str) -> str:
    b = (lf.manifest["文件"].get(n) or {}).get("字节")
    if b is None:
        b = (lf.root / n).stat().st_size
    return f"{b / 1024:.0f} KB" if b < 1024 * 1024 else f"{b / 1024 / 1024:.1f} MB"


def _png_wh(p: Path) -> tuple[int, int]:
    b = p.read_bytes()[16:24]
    return int.from_bytes(b[:4], "big"), int.from_bytes(b[4:], "big")


# ---------------------------------------------------------------------- 取数：页首的答案、折叠里的原文都从这里拿，不各算各的
def _digest(lf: LowFreq) -> dict:
    sigs = lf.summary.get("信号", [])
    bot, top = ([s for s in sigs if s["方向"] == d] for d in "底顶")
    by = {s["编号"]: s for s in sigs}
    four = []   # 第四轮预先指定、成员里有一条单独用不行的组合：(单独的那条, 组合)
    for c in lf.summary.get("组合", []):
        bad = [by[x] for x in c.get("成员", []) if x in by and _f(by[x]["保守下界120"]) <= 0]
        if c.get("第四轮预先指定") and bad:
            four.append((bad[0], c))
    ps = [s for s in sigs if not isnan(_f(s.get("整体校正p120")))]
    singles = [r for r in lf.monitor if r.get("类型") == "单"]
    return {"sigs": sigs, "bot": bot, "top": top, "by": by, "four": four,
            "mon": {r["编号"]: r for r in lf.monitor},
            "best": max(bot, key=lambda s: _key(s["保守下界120"]), default=None),
            "bp": min(ps, key=lambda s: _f(s["整体校正p120"]), default=None),
            "neg": sum(_f(s["保守下界120"]) <= 0 for s in top),
            "m_bot": [r for r in singles if r["方向"] == "底"], "m_top": [r for r in singles if r["方向"] == "顶"]}


def _wins_n(s) -> tuple[int, int]:
    """(上涨几次, 已满期几次)。"""
    n = 0 if isnan(_f(s["已满期120"])) else int(_f(s["已满期120"]))
    return (round(n * _f(s["胜率120"])) if n else 0), n


def _state(m) -> int:
    """2 现在已到，1 近 20 日到过、现在没到，0 没到过。只读监控表里的两列，不另算。"""
    return 2 if _yes(m.get("当前已到")) else 1 if _yes(m.get("近20日到过阈值")) else 0


ST_NAME = ("没到过", "近 20 日到过", "已到")


def _points(lf: LowFreq, d: dict) -> str:
    """要点原文（一字不改，收在折叠里）。"""
    pts, best, bp, mon = [], d["best"], d["bp"], d["mon"]
    if best:
        w, n = _wins_n(best)
        pts.append(f'<li><b>底部</b>：120 日保守期望排第一的是 {E(best["编号"])} {_cond(best["条件"])}，保守下界 {pct(_f(best["保守下界120"]), 1, True)}，'
                   f'已满期 {n} 次里 {w} 次上涨，平均每年触发 {num(_f(best["每年触发"]), 2)} 次。估值很便宜类的信号整体好于跌得很深类。</li>')
    for p, c in d["four"]:
        pts.append(f'<li><b>只看价格的深度超跌</b>：{E(p["编号"])} {_cond(p["条件"])} 单独用时，120 日保守下界 {pct(_f(p["保守下界120"]), 1, True)}，'
                   f'因为在下跌中途也会触发；加上估值条件（{E(c["编号"])}）后为 {pct(_f(c["保守下界120"]), 1, True)}，'
                   f'已满期 {_wins(c["已满期120"], c["胜率120"]).replace(" · ", "，胜率 ")}。</li>')
    if d["top"]:
        pts.append(f'<li><b>顶部</b>：{len(d["top"])} 条候选里 {d["neg"]} 条的 120 日保守下界不为正，都在上涨中途就触发，按现有指标做不出能用的低频顶部信号。</li>')
    if bp:
        pts.append(f'<li><b>证据强度</b>：每条信号只有几次到二十几次触发。按一共检验了多少条做整体校正后，最好的一条（{E(bp["编号"])}）校正 p＝{num(_f(bp["整体校正p120"]), 2)}，'
                   f'没有一条显著。所以这份清单是值得跟踪的候选，不是已经证实的规则。</li>')
    if best:
        m = mon.get(best["编号"], {})
        hb, ht = (sum(_yes(r["近20日到过阈值"]) for r in d[k]) for k in ("m_bot", "m_top"))
        pts.append(f'<li><b>现在</b>（数据到 {E(lf.asof)}）：近 20 日到过阈值的底部信号 {hb} / {len(d["m_bot"])} 条，顶部 {ht} / {len(d["m_top"])} 条；'
                   f'{E(best["编号"])} 最新读数 {_val(m.get("最新读数"))}（{E(m.get("读数日期", ""))}），最近一次触发 {E(m.get("最近一次触发段的首日") or "—")}。'
                   f'这一批是第一个样本外案例，到期后复盘（见「样本外跟踪」）。</li>')
    return f'<ul class="rules">{"".join(pts)}</ul>'


# ---------------------------------------------------------------------- 小零件
def _rid(code) -> str:
    """信号、组合那一行的 id：「且」「或」换成字母，地址里不带汉字。"""
    return "lq-r-" + re.sub(r"[^A-Za-z0-9]", "", str(code).replace("且", "a").replace("或", "o"))


def _g(st: int, sr: bool = True) -> str:
    """到位的小方块：满 = 已到，半 = 近 20 日到过，空 = 没到过。页首的方阵和每一行的行首用同一个。"""
    return f'<i class="lq-g s{st}"></i>' + (f'<span class="sr">{ST_NAME[st]}</span>' if sr else "")


def _tier(s) -> str:
    k = str(s or "")[:1]
    return f'<span class="lq-pill p{k}"><b>{k}</b> <span>{TIER[k]}</span></span>' if k in TIER else "—"


def _axis_pos(d: float) -> float:
    """离阈值几倍 → 尺上的位置（%）：阈值固定在正中，越往右越过，越往左越远。"""
    return 50 - max(-SPAN, min(SPAN, d)) / SPAN * 50


def _rel(m, key="最新读数") -> float:
    """离阈值几倍 = 离阈值 ÷ 阈值绝对值；≤ 0 表示已到。与监控表「还差(相对阈值)」同一算法（测试逐条核对），这里再算一次是因为近 20 日最极端的读数没有现成的一列。"""
    thr, v, side = _f(m.get("阈值")), _f(m.get(key)), str(m.get("方向侧", ""))
    if isnan(thr) or isnan(v) or thr == 0 or side not in ("≤", "≥"):
        return float("nan")
    return ((v - thr) if side == "≤" else (thr - v)) / abs(thr)


def _times(d: float) -> str:
    a = abs(d)
    return f"{a:.0f} 倍" if a >= 10 else f"{num(a, 1)} 倍"


def _ruler(m) -> str:
    """一条信号一把尺。竖线 = 阈值；圆点 = 最新读数；短竖 = 近 20 日最极端的读数；超出尺子的画成箭头并写几倍。"""
    now, ext, st = _rel(m), _rel(m, "近20日最极端读数"), _state(m)
    if isnan(now):
        return f'<span class="lq-ru"><em class="lq-na">{"没有读数" if isnan(_f(m.get("最新读数"))) else "没有阈值"}</em></span>'
    x, out = _axis_pos(now), []
    if not isnan(ext):
        e = _axis_pos(ext)
        a, b = sorted((x, e))
        out.append(f'<i class="lq-w" style="left:{a:.2f}%;width:{b - a:.2f}%"></i>')
        cls = "lq-e" + (" hit" if st else "") + (" over" if abs(ext) > SPAN else "") + (" lo" if ext > SPAN else "")
        if ext > SPAN and now > SPAN:
            cls = ""   # 两个都在尺外同一侧：只留读数的箭头，不叠两个
        if cls:
            out.append(f'<i class="{cls}" style="left:{e:.2f}%" title="近 20 日最极端 {_val(m.get("近20日最极端读数"))}"></i>')
    a, b = sorted((x, 50.0))
    out.append(f'<i class="lq-l" style="left:{a:.2f}%;width:{b - a:.2f}%"></i>')
    if abs(now) > SPAN:
        side = "lo" if now > 0 else "hi"
        out.append(f'<i class="lq-d over {side}{" hit" if st == 2 else ""}" style="left:{x:.2f}%"></i><em class="lq-x {side}">{_times(now)}</em>')
    else:
        out.append(f'<i class="lq-d{" hit" if st == 2 else ""}" style="left:{x:.2f}%"></i>')
    ex = f'，近 20 日最极端 {_val(m.get("近20日最极端读数"))}' if not isnan(ext) else ""
    return f'<span class="lq-ru">{"".join(out)}</span><span class="sr">{"已过阈值" if now <= 0 else "离阈值"} {_times(now)}{ex}</span>'


def _bar(v, n, lo, hi, color=True) -> str:
    """120 日保守下界：数字 + 从零线伸出去的条。底部按涨红跌绿；顶部按避开的跌幅计，不着色。不足 4 次的画空心（与矩阵图「不足 4 次置灰」同一条线）。"""
    v = _f(v)
    if isnan(v):
        return "—"
    z, w = -lo / (hi - lo) * 100, abs(v) / (hi - lo) * 100
    c = ret_cls(v, 5e-4) if color else ""
    few = " few" if not isnan(_f(n)) and _f(n) < 4 else ""
    return (f'<b class="{c}">{pct(v, 1, True)}</b><span class="lq-b" style="--z:{z:.2f}%"><i class="{c}{few}" '
            f'style="left:{z if v >= 0 else z - w:.2f}%;width:{max(w, .6):.2f}%"></i></span>')


def _td(cls, label, html) -> str:
    return f'<td role="cell" class="{cls}{" nil" if html == "—" else ""}" data-l="{label}">{html}</td>'


def _row(code, st, cells, order="", cls="") -> str:
    return f'<tr role="row" id="{_rid(code)}" class="lq-r s{st}{cls}"{order}>{"".join(cells)}</tr>'


def _tbl(cls, label, head, rows, attrs="") -> str:
    """列随屏宽换排法的表：角色写明，换成网格排版后读屏仍按表读。"""
    h = "".join(f'<th role="columnheader" scope="col" class="{c}">{t}</th>' for c, t in head)
    return (f'<table role="table" class="lq-t {cls}" aria-label="{label}"{attrs}><thead role="rowgroup"><tr role="row">{h}</tr></thead>'
            f'<tbody role="rowgroup">{"".join(rows)}</tbody></table>')


def _more(t) -> str:
    """手机上长表先列几行，按一下看全部；宽屏和不开脚本时这个按钮不出现，表是全的。"""
    return f'<button type="button" class="lq-more" hidden>{t}</button>'


def _two(a, b) -> str:
    return f'{a}<span class="lq-hs">{b}</span>'


H120 = '120 日 <span class="nw">保守下界</span>'   # 列窄时在空格处折成两行


def _md(x, asof) -> str:
    """读数日期：和数据截止日同年时只写月-日，完整日期留给读屏和悬停。"""
    s = str(x or "")
    return s[5:] if s[:4] == asof[:4] else s


# ---------------------------------------------------------------------- 页首：答案
def _tier_rows(rows) -> str:
    """分档各几条、到了几条：每条信号一个小方块。"""
    out = []
    for k, t in TIER.items():
        st = sorted((_state(r) for r in rows if str(r.get("档", ""))[:1] == k), reverse=True)
        if st:
            out.append(f'<li>{_tier(k)}<span class="lq-gs" aria-hidden="true">{"".join(_g(x, False) for x in st)}</span>'
                       f'<b>{sum(x > 0 for x in st)}<small> / {len(st)}</small></b></li>')
    return f'<ul class="lq-tr">{"".join(out)}</ul>'


def _big(name, rows, tail, tags="") -> str:
    """一栏答案：标题、大字、（限定标签）、分档；tail 跟在分档下面。"""
    st = [_state(r) for r in rows]
    n = sum(x > 0 for x in st)
    return (f'<h4 class="lq-h"><b>{name}</b> 近 20 日到过阈值</h4><p class="an lq-an">{n}<small>/ {len(st)} 条</small></p>{tags}<div class="lq-hr">{_tier_rows(rows)}{tail}</div>')


def _hero(lf: LowFreq, d: dict, days, tags) -> str:
    """tags：这项研究的限定，排在底部信号的大字下面——先读到答案，再读到限定。"""
    best, bp, mon, cells = d["best"], d["bp"], d["mon"], []

    def cell(dt, dd, note):
        cells.append(f'<div><dt>{dt}</dt><dd>{dd}</dd><dd class="fx-n">{note}</dd></div>')
    lag = int((days > pd.Timestamp(lf.asof)).sum()) if days is not None and lf.asof else 0
    cell("本页数据到", E(lf.asof) or "—", (_q(f"比全站晚 {lag} 个交易日") if lag else "与全站同一天") + ("" if days is None else f'<span class="nw">全站 {days[-1].date()}</span>'))
    last = [(str(r.get("最近一次触发段的首日") or ""), r["编号"]) for r in d["m_bot"] + d["m_top"]]
    t = max((x for x, _ in last), default="")
    who = [c for x, c in last if x == t] if t else []
    if who:
        s = d["by"].get(who[0], {})
        cell("最近一次触发", E(t), f'<span>{E(who[0])} {_cond(s.get("条件", ""))}{f" 等 {len(who)} 条" if len(who) > 1 else ""}</span>')
    if bp:
        cell("最好一条的整体校正 p", num(_f(bp["整体校正p120"]), 2), f'{E(bp["编号"])} {_q("没有一条显著")}')
    if best:
        m, (w, n) = mon.get(best["编号"], {}), _wins_n(best)
        v = _f(best["保守下界120"])
        cell("期望排第一 · 120 日保守下界", f'{E(best["编号"])} <span class="{ret_cls(v, 5e-4)}">{pct(v, 1, True)}</span>',
             f'<span>{_cond(best["条件"])}</span>{_q("估值很便宜类好于跌得很深类")}')
        cell(f'{E(best["编号"])} 历史与现在', f'{w} / {n} <small>次上涨 · 每年 {num(_f(best["每年触发"]), 2)} 次</small>',
             f'<span>最新读数 {_val(m.get("最新读数"))}（{E(m.get("读数日期", "")) or "—"}）</span><span>最近一次触发 {E(m.get("最近一次触发段的首日") or "—")} '
             f'<a class="lk" href="#lq-oos">样本外跟踪</a></span>{_q("第一个样本外案例")}')
    for p, c in d["four"]:
        a, b = _f(p["保守下界120"]), _f(c["保守下界120"])
        cell("只看价格的深度超跌", f'<span class="{ret_cls(a, 5e-4)}">{pct(a, 1, True)}</span> <small>加估值条件</small> <span class="{ret_cls(b, 5e-4)}">{pct(b, 1, True)}</span>',
             f'<span>{E(p["编号"])} 单独 → {E(c["编号"])} · 已满期 {_wins(c["已满期120"], c["胜率120"])}</span>{_q("下跌中途也会触发")}')
    st = [_state(r) for r in d["m_bot"]]
    key = "".join(f'<span>{_g(k, False)}{ST_NAME[k]} {sum(x == k for x in st)}</span>' for k in (2, 1, 0))
    key = f'<p class="lq-key">{key}</p>'
    tail = f'<p class="lq-ht">{d["neg"]} / {len(d["top"])} 条 120 日保守下界不为正 {_q("现有指标做不出能用的顶部信号")}</p>'
    top = (f'<div class="lq-hb">{_big("顶部信号", d["m_top"], tail)}</div>'
           if d["m_top"] else "")
    return (f'<div class="lq-hero"><div class="lq-ha">{_big("底部信号", d["m_bot"], key, tags)}</div>{top}'
            f'<dl class="fx-l lq-fx">{"".join(cells)}</dl></div>')


# ---------------------------------------------------------------------- 单信号：每条一把尺
AXIS = "".join(f'<i style="left:{_axis_pos(x):.2f}%"{c}>{t}</i>' for x, t, c in
               ((1, "差 1 倍", ""), (.5, "0.5", ' class="hf"'), (0, "阈值", ' class="z"'), (-.5, "0.5", ' class="hf"'), (-1, "过 1 倍", "")))


def _singles(sigs, d, asof, span, label, color=True) -> str:
    """默认按离阈值从近到远（已到的在最上面），可切到按期望；两种次序都写在行上，切换只挪行。"""
    mon, lo_hi = d["mon"], span
    rel = {s["编号"]: _rel(mon.get(s["编号"], {})) for s in sigs}
    by_e = {s["编号"]: i for i, s in enumerate(sorted(sigs, key=lambda s: -_key(s["保守下界120"])))}
    order = sorted(sigs, key=lambda s: (-_yes(mon.get(s["编号"], {}).get("当前已到")), 1e9 if isnan(rel[s["编号"]]) else rel[s["编号"]], by_e[s["编号"]]))
    rows = []
    for i, s in enumerate(order):
        code = s["编号"]
        m = mon.get(code, {})
        st, rd, late = _state(m), _val(m.get("最新读数")), _f(m.get("比市场数据晚(交易日)"))
        dt = str(m.get("读数日期", "") or "")
        lt = f"，比市场数据晚 {int(late)} 个交易日" if not isnan(late) and late > 0 else ""
        dh = (f'<small class="{"late" if lt else ""}" title="{E(dt)}{lt}"><span aria-hidden="true">{E(_md(dt, asof))}</span><span class="sr">{E(dt)}{lt}</span></small>') if rd != "—" and dt else ""
        v60 = _f(s["保守下界60"])
        rows.append(_row(code, st, [
            _td("c-t", "档", _tier(m.get("档"))),
            f'<th role="rowheader" scope="row" class="c-s">{_g(st)}<b class="lq-id">{E(code)}</b> <span class="lq-c">{re.sub(r" ([≤≥] .+)$", r' <span class="nw">\1</span>', _cond(s["条件"]))}</span></th>',
            _td("c-r", "离阈值", _ruler(m)),
            _td("c-v", "最新读数", f"<b>{rd}</b>{dh}" if rd != "—" else "—"),
            _td("c-g", "离阈值", "<b>已到</b>" if st == 2 else _val(abs(_f(m.get("还差"))))),
            _td("c-b", "120 日保守下界", _bar(s["保守下界120"], s["已满期120"], *lo_hi, color)),
            _td("c-6", "60 日保守下界", f'<span class="{ret_cls(v60, 5e-4) if color else ""}">{pct(v60, 1, True)}</span>'),
            _td("c-n", "已满期 · 胜率", _wins(s["已满期120"], s["胜率120"])),
            _td("c-y", "每年触发", num(_f(s["每年触发"]), 2)),
            _td("c-d", "最近一次触发", _date(m.get("最近一次触发段的首日"))),
        ], f' data-g="{i}" data-e="{by_e[code]}"', "" if _f(s["保守下界120"]) > 0 else " neg"))
    head = [("c-t", "档"), ("c-s", "信号"), ("c-r", f'<span class="lq-zn"><span>没到</span><span>已到</span></span><span class="lq-ax" aria-hidden="true">{AXIS}</span>'),
            ("c-v", "最新读数"), ("c-g", "离阈值"), ("c-b", H120), ("c-6", _two("60 日", "保守下界")), ("c-n", _two("次数 · 胜率", "120 日已满期")),
            ("c-y", _two("每年", "触发")), ("c-d", _two("最近一次", "触发"))]
    return _tbl("lq-one", label, head, rows)


# ---------------------------------------------------------------------- 组合
def _combos(lf: LowFreq, combos, d, span) -> str:
    """每个组合一行：成员各自到没到、历次触发落在哪几年（空心 = 还没满 120 日）、保守下界。"""
    mon, by = d["mon"], d["by"]
    dates = [pd.Timestamp(x) for c in combos for x in c.get("历次触发", [])]
    y0 = min((t.year for t in dates), default=2005)
    a, b = pd.Timestamp(y0, 1, 1), pd.Timestamp(max(dates + ([pd.Timestamp(lf.asof)] if lf.asof else []), default=pd.Timestamp(y0, 1, 1)).year + 1, 1, 1)

    def x(t):
        return (pd.Timestamp(t) - a) / (b - a) * 100
    rows = []
    for c in sorted(combos, key=lambda c: -_key(c["保守下界120"])):
        m = mon.get(c["编号"], {})
        st = _state(m)
        said = dict(re.findall(r"(\w+?)\s+([^；]+)", str(m.get("成员状态", "") or "")))   # 「B15 未到；B22 未到」
        mem = [(k, by[k]["条件"]) for k in c.get("成员", []) if k in by]
        if len(mem) == len(c.get("成员", [])) and mem:
            ml = f'<span class="lq-op">{E(c.get("运算", ""))}</span>' + "".join(
                f'<span class="lq-m"><span><b>{E(k)}</b> {_cond(t)}</span><em class="{"" if said.get(k, "未到") == "未到" else "in"}">{E(said.get(k, ""))}</em></span>' for k, t in mem)
        else:
            ml = f'<span class="lq-m"><span>{_cond(c["条件"])}</span></span>'
        h = c.get("历次触发", [])
        n = 0 if isnan(_f(c["已满期120"])) else int(_f(c["已满期120"]))
        dots = "".join(f'<i class="{"" if i < n else "op"}" style="left:{x(t):.2f}%" title="{E(t)}{"" if i < n else " 还没满 120 日"}"></i>' for i, t in enumerate(h))
        v60 = _f(c["保守下界60"])
        tag = '<span class="lq-tag">第四轮</span>' if c.get("第四轮预先指定") else ""
        rows.append(_row(c["编号"], st, [
            f'<th role="rowheader" scope="row" class="c-s">{_g(st)}<b class="lq-id">{E(c["编号"])}</b>{tag}</th>',
            _td("c-m", "成员", ml),
            _td("c-h", "历次触发", f'<span class="lq-ti">{dots}</span><span class="sr">{len(h)} 次，日期见下面的「历次触发日期」</span>'),
            _td("c-b", "120 日保守下界", _bar(c["保守下界120"], c["已满期120"], *span)),
            _td("c-6", "60 日保守下界", f'<span class="{ret_cls(v60, 5e-4)}">{pct(v60, 1, True)}</span>'),
            _td("c-n", "已满期 · 胜率", _wins(c["已满期120"], c["胜率120"])),
            _td("c-y", "每年触发", num(_f(c["每年触发"]), 2)),
        ]))
    yrs = "".join(f'<i style="left:{x(f"{y}-01-01"):.2f}%">{y}</i>' for y in range(y0, b.year) if y % 5 == 0)
    head = [("c-s", "组合"), ("c-m", "成员与近 10 日状态"), ("c-h", f'历次触发<span class="lq-ax" aria-hidden="true">{yrs}</span>'), ("c-b", H120),
            ("c-6", _two("60 日", "保守下界")), ("c-n", _two("次数 · 胜率", "120 日已满期")), ("c-y", _two("每年", "触发"))]
    grid = ",".join(f"{x(f'{y}-01-01'):.2f}" for y in range(y0, b.year) if y % 5 == 0)
    lines = ", ".join(f"linear-gradient(var(--guide), var(--guide)) {g}% 0 / 1px 100% no-repeat" for g in grid.split(",") if g)
    lis = "".join(f'<li><b>{E(c["编号"])}</b><span>{"、".join(_date(t) for t in c.get("历次触发", [])) or "—"}</span></li>'
                  for c in sorted(combos, key=lambda c: -_key(c["保守下界120"])))
    return (_tbl("lq-two", "组合的保守期望", head, rows, f' style="--yl:{lines or "none"}"') + (_more(f"看全部 {len(combos)} 个") if len(combos) > PHONE["two"] else "")
            + f'<details class="disc" id="lq-hist"><summary>{icon("chevron")}历次触发日期<span class="st-s">{len(combos)} 个组合 · {len(dates)} 次</span></summary><ul class="lq-hl">{lis}</ul></details>')


# ---------------------------------------------------------------------- 样本外跟踪：同一天触发的并成一行（进场日相同，结果也相同）
def _oos(lf: LowFreq) -> str:
    keys = ("触发日", "方向", "样本外", "已过交易日", "到目前为止(带方向)", "期间最大不利", "60日结果", "60日到期", "120日结果", "120日到期")
    grp: dict = {}
    for r in lf.oos:
        grp.setdefault(tuple(str(r.get(k, "") or "") for k in keys), []).append(r)
    if not grp:
        return '<p class="fig-sum">还没有触发</p>'
    vals = [v for g in grp for v in (_f(g[4]), _f(g[5])) if not isnan(v)] + [0.0]
    lo, hi = min(vals) - .02, max(vals) + .02

    def px(v):
        return (v - lo) / (hi - lo) * 100
    step = .1 if hi - lo < .45 else .2
    ticks = [round(k * step, 2) for k in range(-10, 11) if lo <= k * step <= hi]
    lines = ", ".join(f"linear-gradient(var({'--guide-2' if t == 0 else '--guide'}), var({'--guide-2' if t == 0 else '--guide'})) {px(t):.2f}% 0 / 1px 100% no-repeat" for t in ticks)

    def due(res, day, color):
        v = _f(res)
        c = ret_cls(v, 5e-4) if color else ""
        return (f'<b class="{c}">{pct(v, 1, True)}</b>' if not isnan(v) else "<b class=\"nd\">未到期</b>") + (f"<small>{E(day)}</small>" if day else "")
    parts = []
    for out in (True, False):
        gs = sorted((g for g in grp if _yes(g[2]) == out), key=lambda g: g[0], reverse=True)
        if not gs:
            continue
        rows = []
        for g in gs:
            bottom, now, bad, open_ = g[1] == "底", _f(g[4]), _f(g[5]), isnan(_f(g[6]))
            c = ret_cls(now, 5e-4) if bottom else ""   # 顶部按「避开的跌幅」计，不按涨跌着色
            chips = []
            for r in sorted(grp[g], key=lambda r: (len(r["编号"]) > 4, r["编号"])):
                t = str(r.get("档", "") or "")
                tag = t[:1] if t[:1] in TIER else "组合 · 第四轮" if "第四轮" in t else "组合" if t.startswith("组合") else E(t or "—")
                chips.append(f'<a class="lq-ch" href="#{_rid(r["编号"])}" title="{_cond(r["条件"])}"><b>{E(r["编号"])}</b><i>{tag}</i></a>')
            fig = ""
            if not isnan(bad):
                fig += f'<i class="lq-l" style="left:{px(min(bad, 0)):.2f}%;width:{abs(px(bad) - px(0)):.2f}%"></i><i class="lq-e" style="left:{px(bad):.2f}%"></i>'
            if not isnan(now):
                fig += f'<i class="lq-l" style="left:{min(px(now), px(0)):.2f}%;width:{abs(px(now) - px(0)):.2f}%"></i><i class="lq-d {c}{" op" if open_ else ""}" style="left:{px(now):.2f}%"></i>'
            rows.append(f'<tr role="row" class="lq-r"><th role="rowheader" scope="row" class="c-d">{_date(g[0])}<small>已过 {E(g[3])} 日</small></th>'
                        + _td("c-s", "信号", "".join(chips)) + _td("c-r", "到目前为止", f'<span class="lq-of">{fig}</span>')
                        + _td("c-v", "到目前为止", f'<b class="{c}">{pct(now, 1, True)}</b><small>最大不利 {pct(bad, 1, True)}</small>')
                        + _td("c-6", "60 日结果", due(g[6], g[7], bottom)) + _td("c-n", "120 日结果", due(g[8], g[9], bottom)) + "</tr>")
        n = sum(len(grp[g]) for g in gs)
        parts.append(f'<tbody role="rowgroup"><tr role="row" class="lq-sub"><th role="rowheader" scope="rowgroup"><b>{"样本外" if out else "样本内"}</b> {len(gs)} 天 · {n} 条</th></tr>{"".join(rows)}</tbody>')
    ax = "".join(f'<i style="left:{px(t):.2f}%">{pct(t, 0, True)}</i>' for t in ticks if step > .1 or round(t * 10) % 2 == 0)
    head = [("c-d", "触发日"), ("c-s", "信号"), ("c-r", f'<span class="lq-ax" aria-hidden="true">{ax}</span><span class="sr">图</span>'), ("c-v", "到目前为止"),
            ("c-6", _two("60 日结果", "到期")), ("c-n", _two("120 日结果", "到期"))]
    h = "".join(f'<th role="columnheader" scope="col" class="{c}">{t}</th>' for c, t in head)
    return (f'<table role="table" class="lq-t lq-oos" aria-label="2026 年以来的触发" style="--yl:{lines}"><thead role="rowgroup"><tr role="row">{h}</tr></thead>{"".join(parts)}</table>'
            + (_more(f"再看样本内 {sum(not _yes(g[2]) for g in grp)} 天") if len(parts) > 1 else ""))


# ---------------------------------------------------------------------- 像哪类事件、失效条件
def _similar(lf: LowFreq) -> str:
    rows = [r for r in lf.similar if r.get("方向") == "底" and not _yes(r.get("样本外"))]
    if not rows:
        return '<p class="fig-sum">没有可比的事件</p>'
    rows.sort(key=lambda r: -_key(r["相似度"]))
    by: dict = {}
    for r in rows:
        by.setdefault(r["类型"], []).append(_f(r["相似度"]))
    avg = sorted(((sum(v) / len(v), k, len(v)) for k, v in by.items()), reverse=True)
    lis = "".join(f'<li><span class="nw">{E(r["事件"])}</span><span>{E(r["类型"])}</span><i class="lq-sb" style="--w:{max(0, min(1, _f(r["相似度"]))) * 100 if not isnan(_f(r["相似度"])) else 0:.0f}%"></i>'
                  f'<b>{num(_f(r["相似度"]), 2)}</b><small>{E(r["两边都到位"])} / {E(r["任一边到位"])}</small></li>' for r in rows[:5])
    a0 = avg[0]
    long = (f'近 20 日到位的底部信号，与历次底部事件前后到位的信号比重合度（两边都到位 ÷ 任一边到位）。'
            f'按类型平均，最像「{a0[1]}」（{a0[2]} 个事件，平均 {num(a0[0], 2)}）。第 1 步按新闻给这一轮定的类型与此不一定相同，待确认。')
    return (f'<p class="lq-sm">按类型平均最像 <b>{E(a0[1])}</b> · {a0[2]} 个事件 · 平均 {num(a0[0], 2)} {_q("待确认")}{tip(E(long), "相似度怎么算")}</p>'
            f'<div class="lq-si"><p class="lq-sh"><span>最像的历史事件</span><span></span><span></span><span>相似度</span><span>都到 / 任一到</span></p><ol>{lis}</ol></div>')


def _fails(lf: LowFreq) -> str:
    """失效条件成立（圆点）和不成立（短竖）时各有多大比例失败：两者的距离就是区分度，重合就是没有。"""
    out = []
    for r in lf.fail:
        if r.get("方向") != "底":
            continue
        a, af, b, bf = (_f(r[k]) for k in ("成立", "成立时失败", "不成立", "不成立时失败"))

        def rate(f, n):
            return f"{pct(f / n, 0)}（{int(f)}/{int(n)}）" if n and not isnan(n) and not isnan(f) else "—"
        p, q = ((f / n * 100 if n and not isnan(n) and not isnan(f) else None) for f, n in ((af, a), (bf, b)))
        fig = ""
        if p is not None and q is not None:
            fig = f'<i class="lq-l" style="left:{min(p, q):.1f}%;width:{abs(p - q):.1f}%"></i>'
        fig += (f'<i class="lq-d" style="left:{p:.1f}%"></i>' if p is not None else "") + (f'<i class="lq-e" style="left:{q:.1f}%"></i>' if q is not None else "")
        out.append(f'<tr role="row"><th role="rowheader" scope="row">{_cond(r["条件"])}<small>{E(r["有数据的段"])} 段</small></th><td role="cell" class="f-g"><span class="lq-ff">{fig}</span></td>'
                   f'<td role="cell">{rate(af, a)}</td><td role="cell">{rate(bf, b)}</td></tr>')
    if not out:
        return ""
    return ('<table role="table" class="lq-fl" aria-label="失效条件"><thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">事先写定的失效条件</th>'
            '<th role="columnheader" scope="col" class="f-g"><span class="sr">图</span><span class="lq-ax" aria-hidden="true"><i style="left:0">0</i><i style="left:50%">50%</i><i style="left:100%">100%</i></span></th>'
            '<th role="columnheader" scope="col"><i class="lq-d"></i>成立时失败率</th><th role="columnheader" scope="col"><i class="lq-e"></i>不成立时</th></tr></thead>'
            f'<tbody role="rowgroup">{"".join(out)}</tbody></table>')


def _figs(lf: LowFreq) -> str:
    """三张白底的矩阵图收在一个折叠里，段名就写在折叠的标题行上；一张图都没有时整段不出。"""
    out = []
    for n, cap in FIGS:
        p = lf.root / n
        if not p.is_file():
            continue
        w, h = _png_wh(p)
        # 图注只留图名，怎么读进提示（12-09 精简）；alt 仍是完整说明
        name, _, how = cap.partition("：")
        out.append(f'<figure class="lq-fig"><a href="{_href(lf, n)}" aria-label="打开大图：{E(n)}">'
                   f'<img src="{_href(lf, n)}" width="{w}" height="{h}" loading="lazy" decoding="async" alt="{E(cap)}"></a>'
                   f'<figcaption>{E(name)}{tip(E(cap), "这张图怎么读") if how else ""}</figcaption></figure>')
    if not out:
        return ""
    return (f'<section class="lq-s lq-mx" aria-labelledby="lq-mx"><details class="disc" id="lq-mxd"><summary>{icon("chevron")}<h3 id="lq-mx" class="st">指标矩阵</h3> '
            f'<span class="hd-s">· {len(out)} 张图</span></summary><p class="lq-key">点图看原图 · 60 日的两张在「文件下载」</p><div class="lq-figs">{"".join(out)}</div></details></section>')


def _files(lf: LowFreq) -> str:
    have = set(lf.manifest["文件"]) | {"manifest.json"}
    cols = []
    for g, items in GROUPS:
        lis = []
        for n, d in items:
            if n not in have:
                continue
            md = n.endswith(".md")
            ext = icon("external") if md else ""
            dl = "" if md or n.endswith(".png") else " download"
            lis.append(f'<li><a class="lk" href="{_href(lf, n)}"{dl}>{E(n)}{ext}</a><span>{E(d)} · {_size(lf, n)}</span></li>')
        if lis:
            cols.append(f'<div><h4>{E(g)}</h4><ul class="links">{"".join(lis)}</ul></div>')
    return f'<div class="lq-files">{"".join(cols)}</div>'


def _method(lf: LowFreq, sigs, combos) -> str:
    ev = lf.events
    nb = sum(r.get("方向") == "底" for r in ev)
    nt = sum(r.get("方向") == "顶" for r in ev)
    fz = lf.freeze
    fh = next((v for k, v in fz.items() if str(k).startswith("哈希")), "")
    sb = sum(s["方向"] == "底" for s in sigs)
    # 做法原文收进折叠（12-09 精简），标题行写三个规模数
    return f"""<details class="disc" id="lq-med"><summary>{icon("chevron")}7 项<span class="st-s">事件 {len(ev)} 个 · 候选 {len(sigs)} 条 · 冻结 {len(fz.get("信号", []))} 条</span></summary>
  <ul class="rules">
    <li><b>事件库</b>：{len(ev)} 个历史极端行情事件（底 {nb} 个、顶 {nt} 个），按当时的新闻给每个事件定主类型（流动性踩踏、政策反转、外部冲击、估值盈利磨底、政策收紧冲击等），每条附来源。</li>
    <li><b>候选信号</b>：从事件前后各指标的读数反推，按「组内七成事件达到的水平 + 区分度 ≥ 3 + 每年 ≤ 1 段」选出 {len(sigs)} 条（底 {sb} 条、顶 {len(sigs) - sb} 条），清单定稿后记哈希 <code>{E(str(lf.summary.get("清单哈希", ""))[:8])}…</code>，之后不往里加。阈值只用固定水平（绝对水平、稳健标准分、事件锚定），不用滚动分位：上一次极端不会抬高下一次的门槛（用户 12-08 的判断）。</li>
    <li><b>触发与结果</b>：越过阈值算触发，60 个交易日内的触发并成一段、只算第一天，次日收盘进场；看之后 20 / 60 / 120 / 250 日的收益和期间最大不利幅度。顶部信号按「避开的跌幅」算，正值表示之后下跌。</li>
    <li><b>保守期望</b>（用户 12-08 选定，排序用）：① 期望 = 胜率 × 平均盈利 − 败率 × 平均亏损，单次盈利封顶在该指数同期限涨幅的 99% 分位，亏损不封；② 减去同一回撤档位里任意一天进场的期望；③ 乘以 n ÷ (n + 5)，n 是触发次数；④ 对触发重复抽样 2000 次，取第 20 百分位作下界。</li>
    <li><b>档</b>（我定）：A = 120 日保守下界为正，且阈值平台、跨指数一致、去掉最好一次后仍为正、60 日保守下界为正全部通过；B = 120 日保守下界为正，但上述检查没全过；C = 120 日保守下界不为正。</li>
    <li><b>组合</b>：{E(lf.summary.get("组合口径", ""))}。共冻结 {len(combos)} 个组合。</li>
    <li><b>冻结</b>：{E(fz.get("冻结日期", ""))} 冻结 {len(fz.get("信号", []))} 条（单信号与组合），哈希 <code>{E(str(fh)[:8])}…</code>。之后只跟踪、不调阈值；监控脚本每次运行都核对哈希。</li>
  </ul></details>"""


def view_lowfreq(lf: LowFreq, n: str, view_header, days=None) -> str:
    """days：全站模型输出的交易日（DatetimeIndex），用来写「本页数据比全站晚几个交易日」；不给就不写。"""
    vid, title = VIEW[0], VIEW[1]
    d = _digest(lf)
    combos, bot, top = lf.summary.get("组合", []), d["bot"], d["top"]
    lbs = [v for v in (_f(s["保守下界120"]) for s in d["sigs"] + combos) if not isnan(v)] + [0.0]
    span = (min(lbs), max(lbs)) if min(lbs) < max(lbs) else (-.01, .01)   # 三张表的条共用一把尺，长短可以互相比
    desc = "反推约两三年触发一次的极端行情信号：事件库 → 候选信号 → 按保守期望检验 → 冻结与监控。研究结果，没有接入市场状态的判断。"
    head = view_header(vid, n, title, desc, lf.asof)
    points = _points(lf, d)
    # 12-09 精简：各段的说明句原文一字不改进提示；页面上留短事实和防误读的短标签。页头描述换成了本页的问句，原描述并进「这一页的性质」提示
    t_callout = desc + "这是研究结果：阈值是用同一批历史事件反推的，期望偏乐观，真正的检验要靠样本外。本页不接入状态判断，也不构成投资建议。"
    t_bot = "保守下界为正，表示扣掉同类环境里随便哪天进场的收益、按次数打折、再取抽样的第 20 百分位之后，仍比随便买好。「离阈值」是最新读数还差多少到触发线。"
    t_ru = ("尺上的位置 = 离阈值 ÷ 阈值的绝对值，竖线是阈值，往右是已经过了，往左是还没到。各信号的单位不同，这样才能排在一起看。"
            "它只说读数还差多少，不说还要多久才到：各指标的快慢不一样，离得近不等于到得快。箭头表示超出了尺子，旁边写着差几倍。")
    t_combo = "带破净率的「且」组合，触发基本就是破净率那几段再筛一遍，不是几个互相独立的好组合。标「第四轮」的是第四轮研究预先指定的组合，用来检验那次的结论能否复现。其余组合是从几百个组合里挑出来的，次数少，有挑选偏差。"
    t_oos = "冻结之后只跟踪、不调整。「样本外」指触发在阈值定稿所用的数据之外；底部信号的收益按涨红跌绿着色，顶部按避开的跌幅计、不着色。同一天触发的进场日相同，结果也相同，并成一行。"
    t_fail = "亏损或期间最大不利幅度超过 15% 的触发算失败。价格类信号集中失败在 2008 年初到年中、2011 年、2015-06 到 07、2018 年上半年。事先写定的失效条件里，只有估值是否便宜有区分度。"
    t_note = "经理 12-04 通知的研究任务；用户 12-08 规划四步并选定保守期望。只陈述研究结果和读数，不构成投资建议。"
    tags = f'<p class="lq-tags">{_q("研究结果")}{_q("候选，未证实")}{_q("没有一条显著")}{_q("期望偏乐观")}{_q("不接入状态判断")}{tip(E(t_callout), "这一页的性质")}</p>'
    late = ('<span><span class="lq-kl">月-日</span>读数比市场数据晚</span>' if any(_f(r.get("比市场数据晚(交易日)")) > 0 for r in d["m_bot"]) else "")
    return (f'<section id="{vid}" class="view" aria-labelledby="h-{vid}" data-title="{title}">' + head + f"""
  <div class="lq">
  <section aria-labelledby="lq-key"><h3 id="lq-key" class="sr">要点</h3>
  {_hero(lf, d, days, tags)}</section>
  <section class="lq-s" aria-labelledby="lq-bot"><div class="hd"><h3 id="lq-bot" class="st">底部信号</h3><span class="hd-s"><b>{len(bot)}</b> 条{tip(E(t_ru), "尺子怎么读")}</span>
  <div class="seg lq-sort" role="group" aria-label="底部和顶部信号的次序"><button type="button" data-s="g" aria-pressed="true">按离阈值</button><button type="button" data-s="e" aria-pressed="false">按期望</button></div>
  <p class="lq-key lq-rk"><span><i class="lq-d"></i>最新读数</span><span><i class="lq-d hit"></i>已到</span><span><i class="lq-e"></i>近 20 日最极端</span>{_q("各条之间不可比")}<span class="lq-kb"><i></i>不足 4 次</span>{late}<span>保守下界为正 = 打完折扣仍比随便买好{tip(E(t_bot), "保守下界和离阈值")}</span></p></div>
  {_singles(bot, d, lf.asof, span, "底部单信号")}{_more(f"看全部 {len(bot)} 条") if len(bot) > PHONE["one"] else ""}</section>
  <section class="lq-s" aria-labelledby="lq-top"><div class="hd"><h3 id="lq-top" class="st">顶部信号</h3><span class="hd-s"><b>{len(top)}</b> 条 · 按避开的跌幅计，不着色</span></div>
  {_singles(top, d, lf.asof, span, "顶部单信号", False)}</section>
  <section class="lq-s" aria-labelledby="lq-combo"><div class="hd"><h3 id="lq-combo" class="st">组合</h3><span class="hd-s"><b>{len(combos)}</b> 个 · 按 120 日保守下界</span>
  <p class="lq-key">{_q("「且」组合不互相独立")}{_q("次数少，有挑选偏差")}<span><span class="lq-tag">第四轮</span>第四轮研究预先指定</span><span><i class="lq-d op"></i>还没满 120 日</span>{tip(E(t_combo), "组合怎么读")}</p></div>
  {_combos(lf, combos, d, span)}</section>
  <div class="lq-s lq-cols">
  <section aria-labelledby="lq-oos"><div class="hd"><h3 id="lq-oos" class="st">样本外跟踪</h3><span class="hd-s">2026 年以来的触发 · 冻结后只跟踪、不调整{tip(E(t_oos), "样本外跟踪怎么读")}</span></div>
  <p class="lq-key lq-ok"><span><i class="lq-d"></i>到目前为止</span><span><i class="lq-d op"></i>60 日还没到期</span><span><i class="lq-e"></i>期间最大不利幅度</span><span>底部涨红跌绿 · 顶部按避开的跌幅计</span></p>
  {_oos(lf)}</section>
  <div>
  <section aria-labelledby="lq-sim"><div class="hd"><h3 id="lq-sim" class="st">现在像哪类事件</h3></div>
  {_similar(lf)}</section>
  <section class="lq-s" aria-labelledby="lq-fail"><div class="hd"><h3 id="lq-fail" class="st">失败案例与失效条件</h3></div>
  <p class="lq-sm">失败 = 亏损或期间最大不利幅度超过 15% {_q("失效条件里只有估值有区分度")}{tip(E(t_fail), "失败怎么算")}</p>
  {_fails(lf)}
  <p class="lq-sm lq-fd"><span>价格类集中失败</span><span>2008 年初到年中</span><span>2011 年</span><span>2015-06 到 07</span><span>2018 年上半年</span></p></section>
  </div></div>
  {_figs(lf)}
  <div class="lq-s lq-half">
  <section aria-labelledby="lq-me"><div class="hd"><h3 id="lq-me" class="st">做法</h3></div>
  {_method(lf, d["sigs"], combos)}
  <details class="disc" id="lq-keyd"><summary>{icon("chevron")}要点原文<span class="st-s">{points.count("<li>")} 条</span></summary>{points}</details></section>
  <section aria-labelledby="lq-lim"><div class="hd"><h3 id="lq-lim" class="st">局限</h3></div>
  <p class="lq-tags">{_q("期望偏乐观")}{_q("整体校正后不显著")}{_q("旧看板面板 2015 年起")}{_q("分档随抽样变动")}{_q("独立样本更少")}</p>
  <details class="disc" id="lq-limd"><summary>{icon("chevron")}局限原文<span class="st-s">5 条</span></summary>
  <ul class="rules">
    <li>阈值是用同一批事件反推的，期望偏乐观；整体校正后都不显著。</li>
    <li>择时系统面板指旧看板 v0.3 的 history.parquet（2015-01 到 2026-11-23），只有 2015 年以后的触发，没经历过 2008 年；本看板三级指标页 12-09 补的 2002 年以来历史没有用到。2005 年到 2014-04 的个股数据来自 tushare 全市场日线（12-08 补齐后重跑了第 2–4 步并重新冻结，第一版存档不用），这一段没有逐日 ST 标记。</li>
    <li>保守下界在 0 附近的信号，分在哪一档会随抽样的随机数变动，不要看得太重。</li>
    <li>「同类环境」基准用全样本算，只作对照。</li>
    <li>很多触发落在同一段行情里，独立样本比表面上的次数少。</li>
  </ul></details></section></div>
  <section class="lq-s" aria-labelledby="lq-files"><div class="hd"><h3 id="lq-files" class="st">文件下载</h3><span class="hd-s">Markdown 按排版显示 · 表格为 UTF-8 CSV</span></div>
  {_files(lf)}</section>
  <p class="lq-ft">只陈述研究结果和读数 · 不构成投资建议{tip(E(t_note), "这项研究的来历")}</p>
  </div>
</section>""")
