"""生成 GitHub Pages 站点（docs/）：一个静态 HTML。导航分四块（用户 12-09）：
市场状态（01 市场总览、02 历史时间线、03 依据与验证：状态矩阵、指标拆解、模型验证、方法与数据）、超跌分级、三级指标、低频信号。

- 开脚本时按 URL hash 只显示一个视图（app.js），浏览器前进后退可用；不开脚本时各视图按导航顺序依次全部显示，内容完整可读。
- 藕灰纸、白图底、墨线（用户 12-23 要求重配）；颜色只表达数据含义，令牌与规则见仓库根目录 DESIGN.md 与 docs/style.css。
- 所有数字取自模型输出、指标、评估结果和方案参数，不写死；语义名与确认与否一律取模型输出。
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import quote

from ..model import CIRCLED, neutral_name
from .fmt import E, reset_tips
from .icons import icon, sprite
from .views import (BASIS, LIB_VIEW, REPO_URL, STATE, VIEWS, guide_html, make_ctx, sections, semantic_status, set_lib_links, small_groups,
                    view_breakdown, view_eval, view_header, view_matrix, view_method, view_overview, view_timeline)

from .lib_payload import LIB_ASSETS, card_models, write_lib_assets
from .lib_view import _key as lib_key, counts as lib_counts, view_lib
from .lowfreq_view import VIEW as LOWFREQ_VIEW, view_lowfreq, write_lowfreq_assets
from .oversold_view import ASSETS as OVS_ASSETS, VIEW as OVS_VIEW, view_oversold, write_oversold_assets
from .payload import chart_payload, main_cols, to_js

__all__ = ["build_site", "ASSETS", "ECHARTS"]

ECHARTS = "vendor/echarts.common.min.js"   # Apache ECharts 6.1.0 的 common 包，放在仓库里同源加载（用户 12-03 定）
ASSETS = ("style.css", "app.js", "charts.js", "chart-data.js", ECHARTS) + LIB_ASSETS + OVS_ASSETS   # 页面按文件内容哈希引用它们

_SVG = re.compile(r"(<svg\b.*?</svg>)", re.S)
_TXT = re.compile(r"(?:(?<=>)|^)([^<]+)(?=<)")  # 文字节点；紧跟在 </svg> 后的文字在切分后位于段首，也要处理
_UNIT = re.compile(r"(\d%?) (?=[\u4e00-\u9fff])")  # 数字与紧随的中文单位之间用不换行空格，避免“20 / 日”拆行
_CODE = re.compile(r"((?:MS|OS)-\d{2}-\d{2}(?:/\d{2})*|RV20|MIN\(EW,5\)|η²)")  # 指标编号与记号不交给网页翻译


def _typeset(html: str) -> str:
    """只改正文文字节点（跳过 SVG）：数字与单位不拆行；指标编号加 translate="no"。不改任何数字。"""
    def txt(m):
        t = _UNIT.sub("\\1\u00a0", m.group(1))
        t = _CODE.sub(r'<span translate="no">\1</span>', t)
        return t
    parts = _SVG.split(html)
    return "".join(x if i % 2 else _TXT.sub(txt, x) for i, x in enumerate(parts))


def _now_chip(ctx) -> str:
    """顶栏右边：截止日在哪一格（小九宫亮一格）、格名、确认与否。总览页有大字答案，CSS 不显示它。"""
    c = ctx.c
    kind, ptxt, _ = semantic_status(ctx)
    on = ' class="on"'   # 属性值要带引号：SVG 里 class=on/> 会把斜杠吃进值里，后面的方块就嵌进这一块不见了
    g = "".join(f'<rect x="{1 + 5.5 * ((k - 1) % 3)}" y="{1 + 5.5 * ((k - 1) // 3)}" width="4.5" height="4.5"{on if k == c else ""}/>' for k in range(1, 10))
    # 读屏名称由可见文字生成（不用 aria-label，免得与可见文字不一致）；「截止日状态」和逗号只给读屏
    st = (f'<span class="sr">，{E(ptxt)}</span>' if ptxt else "") if kind == "plain" else f'<span class="nc-s nc-{kind}"><span class="sr">，</span>{E(ptxt)}</span>'
    return (f'<a class="nowchip" href="#today"><svg class="nc-g{" wait" if kind == "wait" else ""}" viewBox="0 0 17.5 17.5" aria-hidden="true" focusable="false">{g}</svg>'
            f'<span class="sr">截止日状态：</span><b>{CIRCLED[c - 1]} <span class="nc-nm">{E(neutral_name(c))}</span></b>{st}</a>')


def _favicon(c: int) -> str:
    """浏览器标签页的图标：小九宫，截止日所在格亮、其余暗。data URI 读不到样式表：底色照抄 :root 的 --ink，亮格用白，暗格用中灰（16 像素下才看得见）。"""
    g = "".join(f'<rect x="{1.5 + 4.5 * ((k - 1) % 3)}" y="{1.5 + 4.5 * ((k - 1) // 3)}" width="4" height="4" rx=".6" fill="{"#ffffff" if k == c else "#736c80"}"/>' for k in range(1, 10))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><rect width="16" height="16" rx="3" fill="#1b1822"/>{g}</svg>'
    return "data:image/svg+xml," + quote(svg, safe=" =:/.'()").replace("'", "%27")


def _badge(b) -> str:
    """导航角标（12-09 我提议、用户审批计划时同意）：(看得见的数字, 读屏读的话, 是否需要注意)。需要注意的用洋红，与页内同一个数同源。"""
    if not b:
        return ""
    txt, say, hot, key = b
    # title：鼠标停在角标上看得到它是什么数（12-09 复核 A：「1」「28」没有单位）
    return (f'<span class="nv-b{" is-hot" if hot else ""}" data-badge="{key}" title="{E(say)}"><span aria-hidden="true">{E(txt)}</span>'
            f'<span class="sr">，{E(say)}</span></span>')


def _a(v, badges=None, num=True) -> str:
    vid, n, t, s, ic = v
    return (f'<a href="#{vid}" data-view="{vid}">' + (f'<span class="nv-n">{n}</span>' if num and n else "")
            + f'{icon(ic, "ic nv-i")}<span class="nv-t">{E(t)}</span>{_badge((badges or {}).get(vid))}</a>')


def _nav(views, badges=None) -> str:
    """顶栏导航分四块（用户 12-09：「目录太乱」）。市场状态是块标题，下面 01 总览、02 时间线、03 依据与验证；
    03 是原生折叠（<details>）：点开是一张四页的小菜单，选了或点到别处就收起；不开脚本时也能点开。其余三块每块一页，块名就是链接。"""
    out = []
    for pid, name, ic, items in sections(views):
        if pid != STATE[0]:
            out.append(f'<li class="nv-sec nv-{pid}">{_a(items[0], badges)}</li>')
            continue
        rows = []
        for it in items:
            if it[0] == "group":
                g = it[1]
                rows.append(f'<li class="nv-grp"><details data-group="{g[0]}"><summary><span class="nv-n">{g[1]}</span>{icon(g[3], "ic nv-i")}'
                            f'<span class="nv-t">{E(g[2])}</span>{icon("chevron", "ic nv-c")}</summary>'
                            f'<ol>{"".join(f"<li>{_a(v, badges)}</li>" for v in it[2])}</ol></details></li>')
            else:
                rows.append(f"<li>{_a(it, badges)}</li>")
        out.append(f'<li class="nv-sec nv-{pid}"><p class="nv-h" id="nv-h-{pid}">{icon(ic, "ic nv-i")}<span>{E(name)}</span></p>'
                   f'<ol aria-labelledby="nv-h-{pid}">{"".join(rows)}</ol></li>')
    return f'<ol class="nav">{"".join(out)}</ol>'


def _state_ids(views) -> list:
    return [v[0] for v in views if v[0] in {k[0] for k in VIEWS}]


def _tabs(views, badges) -> str:
    """手机底栏：四块各一格（用户 12-09 分四块；原来 4 页 + 「更多」）。「市场状态」带上这一块的页（data-ids），
    app.js 让它在这些页上亮起、并指向上次看的那一页；不开脚本时指向 01 总览。"""
    out = []
    for pid, name, ic, items in sections(views):
        if pid == STATE[0]:
            out.append(f'<li><a href="#today" data-part="{pid}" data-ids="{" ".join(_state_ids(views))}">{icon(ic, "ic nv-i")}'
                       f'<span class="nv-t">{E(name)}</span></a></li>')
        else:
            vid, _, t, _, vic = items[0]
            out.append(f'<li><a href="#{vid}" data-view="{vid}">{icon(vic, "ic nv-i")}<span class="nv-t">{E(t)}</span>{_badge(badges.get(vid))}</a></li>')
    return f'<ol class="tabs">{"".join(out)}</ol>'


def _subnav(views) -> str:
    """窄屏（顶栏导航收起时）市场状态各页顶上的一行：01 总览 · 02 时间线 · 03 依据与验证；在 03 组的页上再多一行，列出组里四页。
    宽屏有顶栏导航，不显示；不开脚本时不显示（各页依次排开，底栏和导览能到每一页）。app.js 管显隐和当前项。"""
    row1, row2 = [], []
    for it in sections(views)[0][3]:
        if it[0] == "group":
            g, vs = it[1], it[2]
            row1.append(f'<a href="#{vs[0][0]}" data-part="{g[0]}" data-ids="{" ".join(v[0] for v in vs)}"><span class="nv-n">{g[1]}</span>{E(g[2])}</a>')
            row2 = [f'<a href="#{v[0]}" data-view="{v[0]}">{E(v[2])}</a>' for v in vs]
        else:
            row1.append(f'<a href="#{it[0]}" data-view="{it[0]}"><span class="nv-n">{it[1]}</span>{E(it[3])}</a>')
    return (f'<nav class="subnav" id="subnav" aria-label="{E(STATE[1])}" data-ids="{" ".join(_state_ids(views))}" hidden>'
            f'<div class="sn-1">{"".join(row1)}</div><div class="sn-2" data-ids="{" ".join(BASIS[4])}" hidden>{"".join(row2)}</div></nav>')


def _badges(oversold, cards) -> dict:
    b = {}
    if oversold is not None:
        from .oversold_view import lv_name
        lv = int(oversold.lv["level"].iloc[-1])
        # 读屏文字和 title 写截止日，不写「今天」（用户 12-09 定截止日问法）
        b[OVS_VIEW[0]] = (str(lv), f"截至 {oversold.asof} {lv_name(oversold.cfg, lv)}" if lv else f"截至 {oversold.asof} 未到超跌一级", lv > 0, "ovs")
    if cards:
        k = lib_counts(cards, lib_key())
        b[LIB_VIEW[0]] = (str(k["hot"]), f"极端档 {k['hot']} 个", k["hot"] > 0, "lib")
    return b


def build_site(docs: Path, ind, pct_df, out, ev, info, p, lib=None, lowfreq=None, oversold=None):
    """页序：市场状态（方案 v3.1 的六页），之后按有无数据依次加「超跌分级」「三级指标」「低频信号」（用户 12-08 定超跌分级排在三级指标前面）。
    这三块不编号（用户 12-09 分四块时选：只编市场状态里的 01–03）。
    oversold：mstate.lib.oversold.load 的结果（读三级指标库的分位）；没有时不加这一页。
    lib：mstate.site.lib_payload.load_lib 的结果；没有时网站与以前相同。
    lowfreq：mstate.site.lowfreq_view.load_lowfreq 的结果；有它时在最后加「低频信号」页（用户 12-08 要求上线），没有时不加。"""
    docs.mkdir(parents=True, exist_ok=True)
    reset_tips()   # 提示的 id 从 tip-1 起编，同样的输入每次生成逐字节相同
    ctx = make_ctx(out, ind, pct_df, ev, info, p)
    views = list(VIEWS)
    cards = card_models(lib) if lib is not None else []
    ovs_html = ""
    if oversold is not None:
        views.append((OVS_VIEW[0], "") + tuple(OVS_VIEW[1:]))
        write_oversold_assets(docs, oversold)
        ovs_html = view_oversold(oversold, "", view_header, {c["code"] for c in cards})
    lib_html = ""
    if lib is not None:
        set_lib_links({c["code"] for c in cards})
        views.append((LIB_VIEW[0], "") + tuple(LIB_VIEW[1:]))
        write_lib_assets(docs, lib, cards)
        lib_html = view_lib(lib, cards, lib.asof, view_header, "")
    else:
        set_lib_links(())   # docs/lib.js 是手写的源文件，不删；生成的 lib-index.js 和 docs/lib/ 留着也不会被引用
    lf_html = ""
    if lowfreq is not None:
        views.append((LOWFREQ_VIEW[0], "") + tuple(LOWFREQ_VIEW[1:]))
        write_lowfreq_assets(docs, lowfreq)
        lf_html = view_lowfreq(lowfreq, "", view_header, ctx.o.index)
    o = ctx.o
    asof = str(o.index[-1].date())
    # 时间线悬停用的数据（全部历史）
    d = {
        "date": [str(t.date()) for t in o.index],
        "cell": [CIRCLED[int(c) - 1] + " " + neutral_name(int(c)) for c in o["cell"]],
        "sem": o["semantic"].tolist(),
        "trend": [round(float(v), 3) for v in o["trend"]],
        "temp": [round(float(v), 3) for v in o["temp"]],
        "conf": [round(float(v), 2) for v in o["confidence"]],
        "wa": [round(float(v), 1) for v in ind["WA"].reindex(o.index)],
        "ew": [round(float(v), 1) for v in ind["EW"].reindex(o.index)],
        "dir": o["direction"].fillna("").tolist(),
    }
    hover = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    # 正文按导航顺序排（不开脚本时依次显示）：01 总览、02 时间线、03 组四页，再是其余三块。
    # 生成仍按原来的先后（提示的编号 tip-N 按生成顺序给），只是拼接时把时间线排到矩阵前面
    main = main_cols(ctx, oversold)   # 主图的超跌分级、股债性价比两维（12-10 用户要求）；没有超跌分级的结果时主图不给这两项勾选
    v_ov, v_mx, v_tl = view_overview(ctx, asof, main, oversold, cards, lib_key() if cards else ""), view_matrix(ctx, asof), view_timeline(ctx, asof, main)
    body = _typeset(v_ov + v_tl + v_mx + view_breakdown(ctx, asof) + view_eval(ctx, asof) + view_method(ctx, asof) + ovs_html + lib_html + lf_html)
    # 交互图另外要用的数据单独成文件，进到有交互图的视图时才随图表库一起加载（首屏不带它）
    extra = {"small": sorted(small_groups(ev["semantic"]))}   # 与表格同一套「样本少」标记
    # newline="\n"：在 Windows 上生成也写 LF，两侧生成的文件逐字节相同（版本戳按文件字节算）
    (docs / "chart-data.js").write_text(to_js(chart_payload(ctx, extra, main)), encoding="utf-8", newline="\n")
    ver = {n: hashlib.sha1((docs / n).read_bytes()).hexdigest()[:8] if (docs / n).exists() else "0" for n in ASSETS}
    badges = _badges(oversold, cards)
    page = (TEMPLATE.replace("{{SPRITE}}", sprite())
            .replace("{{NOW}}", _now_chip(ctx)).replace("{{FAV}}", _favicon(ctx.c))
            .replace("{{NAV}}", _nav(views, badges)).replace("{{TABS}}", _tabs(views, badges)).replace("{{SUBNAV}}", _subnav(views))
            .replace("{{GUIDE}}", guide_html(views)).replace("{{HELP}}", icon("help"))
            .replace("{{THEME}}", icon("moon", "ic th-d") + icon("sun", "ic th-l"))
            .replace("{{LIBJS}}", (f'<script src="lib.js?v={ver["lib.js"]}" data-idx="lib-index.js?v={ver["lib-index.js"]}" '
                                   f'data-dir="lib/" defer onerror="document.documentElement.classList.add(\'lib-off\')"></script>')
                         if lib is not None else "")   # lib.js 加载失败：收起工具条，清单里露出公式（同关掉脚本）
            .replace("{{OVSJS}}", (f'<script src="oversold.js?v={ver["oversold.js"]}" data-d="oversold-data.js?v={ver["oversold-data.js"]}" defer></script>')
                     if oversold is not None else "")   # 试算器：进到超跌分级页才加载数据；加载失败时停在静态内容
            .replace("{{EXT}}", icon("external")).replace("{{MX}}", icon("matrix", "ic brand-i"))
            .replace("{{CSSV}}", ver["style.css"]).replace("{{JSV}}", ver["app.js"])
            .replace("{{ECV}}", ver[ECHARTS]).replace("{{CDV}}", ver["chart-data.js"]).replace("{{CJV}}", ver["charts.js"])
            .replace("{{ASOF}}", asof).replace("{{REPO}}", REPO_URL)
            .replace("{{BODY}}", body).replace("{{HOVER}}", hover.replace("</", "<\\/")))
    (docs / "index.html").write_text(page, encoding="utf-8", newline="\n")
    (docs / ".nojekyll").write_text("", encoding="utf-8")


TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ffffff">
<meta name="description" content="按方案 v3.1 计算的 A股全市场 3×3 状态（趋势 × 温度），数据截至 {{ASOF}}，每个交易日晚上自动更新。">
<title>A股全市场状态 · {{ASOF}}</title>
<link rel="icon" href="{{FAV}}">
<link rel="preload" href="vendor/fonts/glow-head-0.93.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="vendor/fonts/barlow-500-5.3.1.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="style.css?v={{CSSV}}">
<script>(function(d){var t;try{t=localStorage.getItem("ms-theme")}catch(e){}if(t!=="dark"&&t!=="light")t=window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";d.setAttribute("data-theme",t);d.classList.add("js");if(location.hash.length>1)d.classList.add("deep");if(!/[?&]static=1(&|$)/.test(location.search)&&!(window.matchMedia&&matchMedia("(forced-colors: active)").matches))d.classList.add("ec")})(document.documentElement)</script>
</head>
<body>
{{SPRITE}}
<a class="skip" href="#main">跳到正文</a>
<div class="app">
  <header class="top">
    <div class="top-in">
      <a class="brand" href="#today">{{MX}}<h1>A股全市场状态</h1></a>
      <nav aria-label="视图">{{NAV}}</nav>
      <div class="top-r">{{NOW}}<span class="top-d">截至 <b>{{ASOF}}</b></span><a class="side-help" href="#help" data-guide>{{HELP}}<span>怎么看</span></a><button type="button" class="th-b" id="theme" aria-label="换成黑夜版" title="换成黑夜版">{{THEME}}</button></div>
    </div>
  </header>
  <main id="main" class="main" tabindex="-1">
{{GUIDE}}
{{SUBNAV}}
{{BODY}}
  </main>
  <script>(function(){var d=document.documentElement;try{var t=document.getElementById(decodeURIComponent(location.hash.slice(1))),v=t&&t.closest(".view"),a=document.querySelector(".view.is-active");if(v&&a&&v!==a){a.classList.remove("is-active");v.classList.add("is-active")}}catch(e){}d.classList.remove("deep")})()</script>
  <footer class="foot"><span>方案 v3.1 · 3×3 网格 · 截至 {{ASOF}} · 每个交易日晚上自动更新</span><span>只陈述状态和证据，不构成投资建议<span class="foot-l"> · <a class="lk" href="{{REPO}}">代码与说明{{EXT}}</a></span></span></footer>
  <nav class="tabbar" aria-label="视图">{{TABS}}</nav>
</div>
<script id="hover-data" type="application/json">{{HOVER}}</script>
<script src="app.js?v={{JSV}}" data-ec="vendor/echarts.common.min.js?v={{ECV}}" data-cd="chart-data.js?v={{CDV}}" data-cj="charts.js?v={{CJV}}" onerror="document.documentElement.classList.remove('js','ec')"></script>
{{LIBJS}}
{{OVSJS}}
</body>
</html>
"""
