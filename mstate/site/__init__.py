"""生成 GitHub Pages 站点（docs/）：一个静态 HTML，六个视图（01 市场总览 … 06 方法与数据）。

- 开脚本时按 URL hash 只显示一个视图（app.js），浏览器前进后退可用；不开脚本时六个视图依次全部显示，内容完整可读。
- 深色终端风格；颜色只表达数据含义，令牌与规则见 docs/设计规范.md 与 docs/style.css。
- 所有数字取自模型输出、指标、评估结果和方案参数，不写死；语义名与确认与否一律取模型输出。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..model import CIRCLED, cell_levels, neutral_name
from .fmt import E
from .icons import icon, sprite, temp_mark, trend_mark
from .views import (REPO_URL, VIEWS, make_ctx, semantic_status, view_breakdown, view_eval, view_matrix, view_method,
                    view_overview, view_timeline)

__all__ = ["build_site"]


def _now_chip(ctx, compact=False) -> str:
    c = ctx.c
    tl, ml = cell_levels(c)
    kind, ptxt, _ = semantic_status(ctx)
    st = "" if kind == "plain" else f'<span class="nc-s nc-{kind}">{E(ptxt)}</span>'
    return (f'<a class="nowchip{" compact" if compact else ""}" href="#today" aria-label="截止日状态：{CIRCLED[c - 1]} {neutral_name(c)}，{ptxt}">'
            f'<span class="nc-k">截止日</span><span class="nc-c">{trend_mark(tl)}{temp_mark(ml)}<b>{CIRCLED[c - 1]} {E(neutral_name(c))}</b></span>{st}</a>')


def _nav(cls: str, short=False) -> str:
    items = "".join(
        f'<li><a href="#{vid}" data-view="{vid}">'
        + (f'<span class="nv-n">{n}</span>' if not short else "")
        + f'{icon(ic, "ic nv-i")}<span class="nv-t">{E(s if short else t)}</span></a></li>'
        for vid, n, t, s, ic in VIEWS)
    return f'<ol class="{cls}">{items}</ol>'


def build_site(docs: Path, ind, pct_df, out, ev, info, p):
    docs.mkdir(parents=True, exist_ok=True)
    ctx = make_ctx(out, ind, pct_df, ev, info, p)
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
    body = (view_overview(ctx, asof) + view_matrix(ctx, asof) + view_timeline(ctx, asof)
            + view_breakdown(ctx, asof) + view_eval(ctx, asof) + view_method(ctx, asof))
    ver = {n: hashlib.sha1((docs / n).read_bytes()).hexdigest()[:8] if (docs / n).exists() else "0" for n in ("style.css", "app.js")}
    page = (TEMPLATE.replace("{{SPRITE}}", sprite())
            .replace("{{NOW}}", _now_chip(ctx)).replace("{{NOW_M}}", _now_chip(ctx, compact=True))
            .replace("{{NAV}}", _nav("nav")).replace("{{TABS}}", _nav("tabs", short=True))
            .replace("{{CAL}}", icon("calendar")).replace("{{EXT}}", icon("external")).replace("{{MX}}", icon("matrix", "ic brand-i"))
            .replace("{{CSSV}}", ver["style.css"]).replace("{{JSV}}", ver["app.js"])
            .replace("{{ASOF}}", asof).replace("{{REPO}}", REPO_URL)
            .replace("{{BODY}}", body).replace("{{HOVER}}", hover.replace("</", "<\\/")))
    (docs / "index.html").write_text(page, encoding="utf-8")
    (docs / ".nojekyll").write_text("", encoding="utf-8")


TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="dark">
<meta name="theme-color" content="#0d0f12">
<meta name="description" content="按方案 v3.1 计算的 A股全市场 3×3 状态（趋势 × 温度），数据截至 {{ASOF}} 的一次性快照。">
<title>A股全市场状态 · {{ASOF}}</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 16 16%27%3E%3Crect width=%2716%27 height=%2716%27 rx=%273%27 fill=%27%230d0f12%27/%3E%3Cpath d=%27M3 3h10v10H3zM3 6.33h10M3 9.67h10M6.33 3v10M9.67 3v10%27 fill=%27none%27 stroke=%27%23e6e8eb%27 stroke-width=%271.2%27/%3E%3C/svg%3E">
<link rel="stylesheet" href="style.css?v={{CSSV}}">
</head>
<body>
{{SPRITE}}
<a class="skip" href="#main">跳到正文</a>
<div class="app">
  <aside class="side" aria-label="导航与数据说明">
    <div class="brand">{{MX}}<div><h1>A股全市场状态</h1><p>方案 v3.1 · 3×3 网格</p></div></div>
    {{NOW}}
    <nav aria-label="视图">{{NAV}}</nav>
    <div class="side-foot">
      <p class="sf-d">{{CAL}}数据截至 <b>{{ASOF}}</b></p>
      <p>一次性快照，不自动更新</p>
      <p><a class="lk" href="{{REPO}}">代码与说明{{EXT}}</a></p>
    </div>
  </aside>
  <header class="mtop">
    <div class="mtop-r"><span class="mtop-b">{{MX}}<b>A股全市场状态</b></span><span class="mtop-d">截至 {{ASOF}} · 快照</span></div>
    {{NOW_M}}
  </header>
  <main id="main" class="main" tabindex="-1">
{{BODY}}
  </main>
  <nav class="tabbar" aria-label="视图">{{TABS}}</nav>
</div>
<script id="hover-data" type="application/json">{{HOVER}}</script>
<script src="app.js?v={{JSV}}"></script>
</body>
</html>
"""
