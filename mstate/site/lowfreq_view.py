"""「低频信号」页（导航第四块，用户 12-09 分四块后不编号）：低频信号研究（事件库，第 1–4 步）的结果与文件下载。

- 用户 12-08 要求把这项研究的结果和文件上线到网站。研究本身是经理 12-04 通知的任务：反推约两三年触发一次的低频、高质量信号。
- 数据来自 <data>/derived/lowfreq/（scripts/sync_lowfreq.py 从研究目录和作业目录复制，带 manifest.json）。没有这个目录时网站与以前相同。
- 本页只展示研究结果：没有接入市场状态的判断，也不改方案 v3.1 的任何口径。数字一律取自结果文件，不写死。
- 文字（12-09 精简，用户要求删掉不必要的描述）：要点改成几行短事实（数字和措辞取自原文），要点、做法、局限的原文一字不改收进折叠；
  各段的说明句进提示（fmt.tip），页面上留防误读的短标签。研究结论和数字不变。
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .fmt import E, isnan, num, pct, ret_cls, table, tip
from .icons import icon
from .views import REPO_URL, pill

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
    ("事件库", [
        ("事件库.csv", "极端行情事件与每个事件的体检表"),
        ("事件增删.csv", "按当时新闻定的类型与来源链接"),
        ("政策与外部事件.csv", "极值日前后的政策与外部事件"),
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
TIER = {"A": ("ok", "A 重点看"), "B": ("wait", "B 观察"), "C": ("na", "C 只记录")}
_NEG = re.compile(r"(?<=[\s≤≥<>(（=])-(?=[\d.])")   # 条件里的负号换成 U+2212（不动 MS-24 这类编号）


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
    return _NEG.sub("−", E(str(s)))


def _val(x) -> str:
    v = _f(x)
    if isnan(v):
        return "—"
    a = abs(v)
    return num(v, 1 if a >= 10 else 2 if a >= 1 else 3)


def _tier(s) -> str:
    k = str(s or "")[:1]
    if k not in TIER:
        return "—"
    kind, t = TIER[k]
    return pill(kind, t)


def _date(x) -> str:
    s = str(x or "").strip()
    return f'<span class="nw">{E(s)}</span>' if s else "—"


def _yes(x) -> bool:
    return str(x).strip().lower() in ("true", "1", "是")


def _q(t) -> str:
    """防误读的短标签（同其余各页的 .tag-q）。"""
    return f'<span class="tag-q">{E(t)}</span>'


def _sig_cell(code, cond, tag="") -> str:
    t = f'<span class="lq-tag">{E(tag)}</span>' if tag else ""
    return f'<b class="lq-id">{E(code)}</b><span class="lq-c">{_cond(cond)}</span>{t}'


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


# ---------------------------------------------------------------------- 各块
def _key_points(lf: LowFreq, sigs, mon) -> tuple[str, str]:
    """要点：返回 (页面上的短事实, 原文列表)。短事实的数字与原文同源同格式，原文一字不改放进折叠（12-09 精简）。"""
    bot = [s for s in sigs if s["方向"] == "底"]
    top = [s for s in sigs if s["方向"] == "顶"]
    best = max(bot, key=lambda s: _key(s["保守下界120"]))
    n, w = int(_f(best["已满期120"])), _f(best["胜率120"])
    by = {s["编号"]: s for s in sigs}
    pts = [f'<li><b>底部</b>：120 日保守期望排第一的是 {E(best["编号"])} {_cond(best["条件"])}，保守下界 {pct(_f(best["保守下界120"]), 1, True)}，'
           f'已满期 {n} 次里 {round(n * w)} 次上涨，平均每年触发 {num(_f(best["每年触发"]), 2)} 次。估值很便宜类的信号整体好于跌得很深类。</li>']
    facts = [("底部", f'<span>{E(best["编号"])} {_cond(best["条件"])} · 120 日保守下界 <b>{pct(_f(best["保守下界120"]), 1, True)}</b></span>'
                      f'<span>已满期 {n} 次里 {round(n * w)} 次上涨 · 每年 {num(_f(best["每年触发"]), 2)} 次</span>'
                      f'<span>{_q("估值很便宜类好于跌得很深类")}</span>')]
    four = [c for c in lf.summary.get("组合", []) if c.get("第四轮预先指定")]
    for c in four:
        m = [by[x] for x in c.get("成员", []) if x in by]
        price = [s for s in m if _f(s["保守下界120"]) <= 0]
        if price:
            p = price[0]
            pts.append(f'<li><b>只看价格的深度超跌</b>：{E(p["编号"])} {_cond(p["条件"])} 单独用时，120 日保守下界 {pct(_f(p["保守下界120"]), 1, True)}，'
                       f'因为在下跌中途也会触发；加上估值条件（{E(c["编号"])}）后为 {pct(_f(c["保守下界120"]), 1, True)}，'
                       f'已满期 {_wins(c["已满期120"], c["胜率120"]).replace(" · ", "，胜率 ")}。</li>')
            facts.append(("只看价格的深度超跌",
                          f'<span>{E(p["编号"])} 单独 <b>{pct(_f(p["保守下界120"]), 1, True)}</b> · 加估值条件（{E(c["编号"])}）<b>{pct(_f(c["保守下界120"]), 1, True)}</b></span>'
                          f'<span>已满期 {_wins(c["已满期120"], c["胜率120"]).replace(" · ", " · 胜率 ")} {_q("下跌中途也会触发")}</span>'))
    neg = sum(_f(s["保守下界120"]) <= 0 for s in top)
    pts.append(f'<li><b>顶部</b>：{len(top)} 条候选里 {neg} 条的 120 日保守下界不为正，都在上涨中途就触发，按现有指标做不出能用的低频顶部信号。</li>')
    facts.append(("顶部", f'<span>{neg} / {len(top)} 条 120 日保守下界不为正 {_q("现有指标做不出能用的顶部信号")}</span>'))
    bp = min(sigs, key=lambda s: _key(s.get("整体校正p120")) if not isnan(_f(s.get("整体校正p120"))) else 9)
    pts.append(f'<li><b>证据强度</b>：每条信号只有几次到二十几次触发。按一共检验了多少条做整体校正后，最好的一条（{E(bp["编号"])}）校正 p＝{num(_f(bp["整体校正p120"]), 2)}，'
               f'没有一条显著。所以这份清单是值得跟踪的候选，不是已经证实的规则。</li>')
    facts.append(("证据强度", f'<span>最好一条 {E(bp["编号"])} 整体校正 p＝{num(_f(bp["整体校正p120"]), 2)} {_q("没有一条显著")}{_q("候选，未证实")}</span>'))
    singles = [r for r in lf.monitor if r.get("类型") == "单"]
    hb = sum(_yes(r["近20日到过阈值"]) for r in singles if r["方向"] == "底")
    ht = sum(_yes(r["近20日到过阈值"]) for r in singles if r["方向"] == "顶")
    nb = sum(r["方向"] == "底" for r in singles)
    nt = sum(r["方向"] == "顶" for r in singles)
    m = mon.get(best["编号"], {})
    pts.append(f'<li><b>现在</b>（数据到 {E(lf.asof)}）：近 20 日到过阈值的底部信号 {hb} / {nb} 条，顶部 {ht} / {nt} 条；'
               f'{E(best["编号"])} 最新读数 {_val(m.get("最新读数"))}（{E(m.get("读数日期", ""))}），最近一次触发 {E(m.get("最近一次触发段的首日") or "—")}。'
               f'这一批是第一个样本外案例，到期后复盘（见「样本外跟踪」）。</li>')
    facts.append(("现在", f'<span>数据到 {E(lf.asof)} · 近 20 日到过阈值：底部 {hb} / {nb} 条 · 顶部 {ht} / {nt} 条</span>'
                          f'<span>{E(best["编号"])} 最新读数 {_val(m.get("最新读数"))}（{E(m.get("读数日期", ""))}）</span>'
                          f'<span>最近一次触发 {E(m.get("最近一次触发段的首日") or "—")} {_q("第一个样本外案例")}<a class="lk" href="#lq-oos">样本外跟踪</a></span>'))
    dl = '<dl class="lq-kp">' + "".join(f"<dt>{E(k)}</dt><dd>{v}</dd>" for k, v in facts) + "</dl>"
    return dl, f'<ul class="rules">{"".join(pts)}</ul>'


def _single_table(sigs, mon, label) -> str:
    rows = []
    for s in sorted(sigs, key=lambda s: -_key(s["保守下界120"])):
        m = mon.get(s["编号"], {})
        hit = _yes(m.get("当前已到"))
        gap = "<b>已到</b>" if hit else _val(abs(_f(m.get("还差"))))
        rd = _val(m.get("最新读数"))
        rdd = f'<span class="lq-d">{E(m.get("读数日期", ""))}</span>' if rd != "—" else ""
        rows.append([
            _sig_cell(s["编号"], s["条件"]),
            _tier(m.get("档")),
            pct(_f(s["保守下界120"]), 1, True),
            pct(_f(s["保守下界60"]), 1, True),
            _wins(s["已满期120"], s["胜率120"]),
            num(_f(s["每年触发"]), 2),
            rd + rdd,
            gap,
            "是" if _yes(m.get("近20日到过阈值")) else "—",
            _date(m.get("最近一次触发段的首日")),
        ])
    head = ["信号", "档", "120 日\n保守下界", "60 日\n保守下界", "已满期 · 胜率\n120 日", "每年\n触发", "最新读数", "离阈值", "近 20 日\n到过", "最近一次\n触发"]
    return table(head, rows, cls="lq-t", num_cols=(2, 3, 4, 5, 6, 7), label=label)


def _combo_table(combos, mon) -> str:
    rows = []
    for c in sorted(combos, key=lambda c: -_key(c["保守下界120"])):
        m = mon.get(c["编号"], {})
        # 成员状态原文用分号隔开（「B15 未到；B22 未到」），显示时换成「 · 」（12-09 精简，内容不变）
        st = f'<span class="lq-d">{E(m.get("成员状态", "")).replace("；", " · ")}</span>' if m.get("成员状态") else ""
        rows.append([
            _sig_cell(c["编号"], c["条件"], "第四轮" if c.get("第四轮预先指定") else ""),
            E(c.get("运算", "")),
            pct(_f(c["保守下界120"]), 1, True),
            pct(_f(c["保守下界60"]), 1, True),
            _wins(c["已满期120"], c["胜率120"]),
            num(_f(c["每年触发"]), 2),
            ("是" if _yes(m.get("近20日到过阈值")) else "—") + st,
            f'<span class="lq-dates">{"、".join(_date(x) for x in c.get("历次触发", []))}</span>',
        ])
    head = ["组合", "运算", "120 日\n保守下界", "60 日\n保守下界", "已满期 · 胜率\n120 日", "每年\n触发", "近 20 日到过", "历次触发"]
    return table(head, rows, cls="lq-t", num_cols=(2, 3, 4, 5), label="组合的保守期望")


def _oos_table(lf: LowFreq) -> str:
    rows = []
    for r in sorted(lf.oos, key=lambda r: (r["触发日"], r["编号"]), reverse=True):
        bottom = r["方向"] == "底"

        def ret(x):
            v = _f(x)
            if isnan(v):
                return "—"
            c = ret_cls(v) if bottom else ""   # 顶部按「避开的跌幅」计，不按涨跌着色
            return (pct(v, 1, True), c) if c else pct(v, 1, True)
        t = str(r.get("档", "") or "")
        tier = (_tier(t) if t[:1] in TIER else
                f'<span class="lq-tag">组合{" · 第四轮" if "第四轮" in t else ""}</span>' if t.startswith("组合") else E(t or "—"))
        r60 = ret(r.get("60日结果")) if str(r.get("60日结果", "")).strip() else "未到期"
        rows.append([
            _sig_cell(r["编号"], r["条件"]), tier, _date(r["触发日"]), "是" if _yes(r["样本外"]) else "否", E(r["已过交易日"]),
            ret(r["到目前为止(带方向)"]), ret(r["期间最大不利"]), r60, _date(r.get("60日到期", "")), _date(r.get("120日到期", "")),
        ])
    head = ["信号", "档", "触发日", "样本外", "已过\n交易日", "到目前为止", "期间最大\n不利幅度", "60 日结果", "60 日到期", "120 日到期"]
    return table(head, rows, cls="lq-t", num_cols=(4, 5, 6, 7), label="2026 年以来的触发")


def _similar(lf: LowFreq) -> str:
    rows = [r for r in lf.similar if r.get("方向") == "底" and not _yes(r.get("样本外"))]
    if not rows:
        return ""
    rows.sort(key=lambda r: -_key(r["相似度"]))
    by: dict = {}
    for r in rows:
        by.setdefault(r["类型"], []).append(_f(r["相似度"]))
    avg = sorted(((sum(v) / len(v), k, len(v)) for k, v in by.items()), reverse=True)
    t = table(["事件", "类型", "相似度", "两边都到位 / 任一边到位"],
              [[E(r["事件"]), E(r["类型"]), num(_f(r["相似度"]), 2), f'{E(r["两边都到位"])} / {E(r["任一边到位"])}'] for r in rows[:5]],
              cls="narrow", num_cols=(2, 3), label="与当前最相似的历史事件")
    a0 = avg[0]
    long = (f'近 20 日到位的底部信号，与历次底部事件前后到位的信号比重合度（两边都到位 ÷ 任一边到位）。'
            f'按类型平均，最像「{a0[1]}」（{a0[2]} 个事件，平均 {num(a0[0], 2)}）。第 1 步按新闻给这一轮定的类型与此不一定相同，待确认。')
    return (f'<p class="fig-sum">按类型平均最像「{E(a0[1])}」 · {a0[2]} 个事件 · 平均 {num(a0[0], 2)} {_q("待确认")}{tip(E(long), "相似度怎么算")}</p>{t}')


def _fail_table(lf: LowFreq) -> str:
    rows = []
    for r in lf.fail:
        if r.get("方向") != "底":
            continue
        a, af, b, bf = (_f(r[k]) for k in ("成立", "成立时失败", "不成立", "不成立时失败"))

        def rate(f, n):
            return f"{pct(f / n, 0)}（{int(f)}/{int(n)}）" if n and not isnan(n) else "—"
        rows.append([_cond(r["条件"]), E(r["有数据的段"]), rate(af, a), rate(bf, b)])
    return table(["事先写定的失效条件", "有数据的段", "成立时失败率", "不成立时失败率"], rows, num_cols=(1, 2, 3), label="失效条件")


def _figs(lf: LowFreq) -> str:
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
    return f'<div class="lq-figs">{"".join(out)}</div>'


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


def view_lowfreq(lf: LowFreq, n: str, view_header) -> str:
    vid, title = VIEW[0], VIEW[1]
    sigs = lf.summary.get("信号", [])
    combos = lf.summary.get("组合", [])
    mon = {r["编号"]: r for r in lf.monitor}
    bot = [s for s in sigs if s["方向"] == "底"]
    top = [s for s in sigs if s["方向"] == "顶"]
    desc = "反推约两三年触发一次的极端行情信号：事件库 → 候选信号 → 按保守期望检验 → 冻结与监控。研究结果，没有接入市场状态的判断。"
    head = view_header(vid, n, title, desc, lf.asof)
    kp_facts, kp_list = _key_points(lf, sigs, mon)
    # 12-09 精简：各段的说明句原文一字不改进提示；页面上留短事实和防误读的短标签。页头描述换成了本页的问句，原描述并进「这一页的性质」提示
    t_callout = desc + "这是研究结果：阈值是用同一批历史事件反推的，期望偏乐观，真正的检验要靠样本外。本页不接入状态判断，也不构成投资建议。"
    t_bot = "保守下界为正，表示扣掉同类环境里随便哪天进场的收益、按次数打折、再取抽样的第 20 百分位之后，仍比随便买好。「离阈值」是最新读数还差多少到触发线。"
    t_combo = "带破净率的「且」组合，触发基本就是破净率那几段再筛一遍，不是几个互相独立的好组合。标「第四轮」的是第四轮研究预先指定的组合，用来检验那次的结论能否复现。"
    t_oos = "冻结之后只跟踪、不调整。「样本外」指触发在阈值定稿所用的数据之外；底部信号的收益按涨红跌绿着色，顶部按避开的跌幅计、不着色。"
    t_fail = "亏损或期间最大不利幅度超过 15% 的触发算失败。价格类信号集中失败在 2008 年初到年中、2011 年、2015-06 到 07、2018 年上半年。事先写定的失效条件里，只有估值是否便宜有区分度。"
    t_note = "经理 12-04 通知的研究任务；用户 12-08 规划四步并选定保守期望。只陈述研究结果和读数，不构成投资建议。"
    return (f'<section id="{vid}" class="view" aria-labelledby="h-{vid}" data-title="{title}">' + head + f"""
  <div class="doc lq">
  <section class="sec" aria-labelledby="lq-key"><h3 id="lq-key" class="st">要点</h3>
  {kp_facts}
  <p class="note lq-caveat">{_q("研究结果")}{_q("期望偏乐观")}{_q("不接入状态判断")}{tip(E(t_callout), "这一页的性质")}</p>
  <details class="disc" id="lq-keyd"><summary>{icon("chevron")}要点原文<span class="st-s">{kp_list.count("<li>")} 条</span></summary>{kp_list}</details></section>
  <section class="sec" aria-labelledby="lq-bot"><h3 id="lq-bot" class="st">底部信号<span class="lq-n">{len(bot)} 条 · 按 120 日保守下界从高到低</span></h3>
  <p class="fig-sum">保守下界为正 = 打完折扣后仍比随便买好 · 离阈值 = 还差多少到触发线{tip(E(t_bot), "保守下界和离阈值")}</p>
  {_single_table(bot, mon, "底部单信号")}</section>
  <section class="sec" aria-labelledby="lq-combo"><h3 id="lq-combo" class="st">组合<span class="lq-n">{len(combos)} 个</span></h3>
  <p class="fig-sum">{_q("「且」组合不互相独立")}<span class="lq-tag">第四轮</span> = 第四轮研究预先指定{tip(E(t_combo), "组合怎么读")}</p>
  {_combo_table(combos, mon)}</section>
  <section class="sec" aria-labelledby="lq-top"><h3 id="lq-top" class="st">顶部信号<span class="lq-n">{len(top)} 条</span></h3>
  {_single_table(top, mon, "顶部单信号")}</section>
  <section class="sec" aria-labelledby="lq-oos"><h3 id="lq-oos" class="st">样本外跟踪<span class="lq-n">2026 年以来的触发</span></h3>
  <p class="fig-sum">冻结后只跟踪、不调整 · 底部按涨红跌绿着色 · 顶部按避开的跌幅计{tip(E(t_oos), "样本外跟踪怎么读")}</p>
  {_oos_table(lf)}</section>
  <section class="sec" aria-labelledby="lq-sim"><h3 id="lq-sim" class="st">现在像哪类事件</h3>
  {_similar(lf)}</section>
  <section class="sec" aria-labelledby="lq-mx"><h3 id="lq-mx" class="st">指标矩阵<span class="lq-n">点图看原图 · 60 日的两张在「文件下载」</span></h3>
  {_figs(lf)}</section>
  <section class="sec" aria-labelledby="lq-fail"><h3 id="lq-fail" class="st">失败案例与失效条件</h3>
  <p class="fig-sum md-ln"><span>失败 = 亏损或期间最大不利幅度超过 15%</span><span>价格类集中失败：</span><span>2008 年初到年中 · 2011 年 · 2015-06 到 07 · 2018 年上半年</span><span>{_q("失效条件里只有估值有区分度")}{tip(E(t_fail), "失败怎么算")}</span></p>
  {_fail_table(lf)}</section>
  <section class="sec" aria-labelledby="lq-me"><h3 id="lq-me" class="st">做法</h3>
  {_method(lf, sigs, combos)}</section>
  <section class="sec" aria-labelledby="lq-lim"><h3 id="lq-lim" class="st">局限</h3>
  <p class="note lq-caveat">{_q("期望偏乐观")}{_q("整体校正后不显著")}{_q("旧看板面板 2015 年起")}{_q("分档随抽样变动")}{_q("独立样本更少")}</p>
  <details class="disc" id="lq-limd"><summary>{icon("chevron")}局限原文<span class="st-s">5 条</span></summary>
  <ul class="rules">
    <li>阈值是用同一批事件反推的，期望偏乐观；整体校正后都不显著。</li>
    <li>择时系统面板指旧看板 v0.3 的 history.parquet（2015-01 到 2026-11-23），只有 2015 年以后的触发，没经历过 2008 年；本看板三级指标页 12-09 补的 2002 年以来历史没有用到。2005 年到 2014-04 的个股数据来自 tushare 全市场日线（12-08 补齐后重跑了第 2–4 步并重新冻结，第一版存档不用），这一段没有逐日 ST 标记。</li>
    <li>保守下界在 0 附近的信号，分在哪一档会随抽样的随机数变动，不要看得太重。</li>
    <li>「同类环境」基准用全样本算，只作对照。</li>
    <li>很多触发落在同一段行情里，独立样本比表面上的次数少。</li>
  </ul></details></section>
  <section class="sec" aria-labelledby="lq-files"><h3 id="lq-files" class="st">文件下载<span class="lq-n">Markdown 按排版显示 · 表格为 UTF-8 CSV</span></h3>
  {_files(lf)}</section>
  <p class="note">只陈述研究结果和读数 · 不构成投资建议{tip(E(t_note), "这项研究的来历")}</p>
  </div>
</section>""")
