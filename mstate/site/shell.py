"""九页共用的外壳（2026-12-28 主人定）：左边一条侧栏（导航、换档进度、水位），右上角搜索和「数据到哪天」，手机上是顶部一行加底栏。

- 导航仍是用户 12-09 定的四块：市场状态（01 总览、02 时间线、03 依据与验证）、超跌分级、三级指标、低频信号，只编 01–03。
- 侧栏 1280 以上默认展开，961–1279 默认收成 64px 的窄栏，960 以下没有侧栏；读的人自己收放过就照他的（localStorage 的 hx-rail）。
- 更新记录、换档进度、水位都由数据算出；没有更新记录时右上角只写数据到哪天，不能点开。
"""
from __future__ import annotations

import json
import re

from .fmt import E, num
from .icons import icon
from .views import BASIS, STATE, sections

TITLE = "A股全市场状态"
SW_TIP = "分数越过退出线以后，要连续满这么多天才换档：趋势 {t} 天，温度 {m} 天。中间有一天回到线内，就从 0 重新数。"


def _hot(b, unit: str) -> str:
    """侧栏里的数字：需要注意的用荧光黄字，后面带单位；没有要注意的不写。底栏仍用 _badge 的小方块。"""
    if not b:
        return ""
    txt, say, hot, key = b
    if not hot:
        return f'<span class="sr">，{E(say)}</span>'
    return f'<b class="hx-hot" data-badge="{key}" title="{E(say)}"><span aria-hidden="true">{E(txt)}<small> {unit}</small></span><span class="sr">，{E(say)}</span></b>'


UNIT = {"ovs": "级", "lib": "个"}


def nav(views, badges=None) -> str:
    badges, out = badges or {}, []
    for pid, name, ic, items in sections(views):
        if pid != STATE[0]:
            v = items[0]
            b = badges.get(v[0])
            tipv = f' data-tipv="{E(b[1])}"' if b else ""
            out.append(f'<li class="nv-sec nv-{pid}"><a href="#{v[0]}" data-view="{v[0]}" data-tip="{E(v[2])}"{tipv}>{icon(v[4])}<span>{E(v[2])}</span>{_hot(b, UNIT.get(b[3], "") if b else "")}</a></li>')
            continue
        rows = []
        for it in items:
            if it[0] == "group":   # 03 是一组四页：点开到上次看的那一页，四页的页签在正文顶上（#subnav）
                g, vs = it[1], it[2]
                rows.append(f'<li><a href="#{vs[0][0]}" data-part="{g[0]}" data-ids="{" ".join(v[0] for v in vs)}"><span>{E(g[2])}</span><i class="nv-n">{g[1]}</i></a></li>')
            else:
                rows.append(f'<li><a href="#{it[0]}" data-view="{it[0]}"><span>{E(it[2])}</span><i class="nv-n">{it[1]}</i></a></li>')
        # 窄栏里子项收起来，这一格本身就是链接（回到这一块上次看的页），所以另放一个只在窄栏出现的 a
        ids = " ".join(v[0] for v in views if v[0] in ("today", "timeline", *BASIS[4]))
        out.append(f'<li class="nv-sec nv-{pid}"><a class="hx-ro" href="#today" data-part="{pid}" data-ids="{ids}" data-tip="{E(name)}">{icon("overview")}<span>{E(name)}</span></a>'
                   f'<details open><summary>{icon("overview")}<span>{E(name)}</span>{icon("chevron", "ic hx-chev")}</summary><ul class="hx-tree">{"".join(rows)}</ul></details></li>')
    return f'<ul class="nav">{"".join(out)}</ul>'


def side(views, badges, day: dict, p: dict) -> str:
    """侧栏。day：home.day_models 的最后一天；开脚本后首页选了别的天，环和水位跟着换。"""
    kt, km = p["trend"]["confirm_days"], p["temperature"]["confirm_days"]
    br = day["br"]
    tide = ""
    if br is not None:
        tide = (f'<div class="hx-tide" id="hx-tide" data-tip="站上 20 日线" data-tipv="{num(br * 100, 1)}% 的股票"><div class="hx-water" id="hx-water" style="--w:{br:.4f}">'
                '<svg viewBox="0 0 480 12" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="M0 7C40 1 80 1 120 6s80 6 120 1 80-6 120-1 80 6 120 1V12H0z"/></svg></div>'
                f'<span class="hx-half" aria-hidden="true">50%</span><p>{icon("wave")}<span>站上 20 日线</span><b><span id="hx-br">{num(br * 100, 1)}</span><small>%</small></b></p></div>')
    return (f'<aside class="hx-side" id="hx-side" aria-label="导航和换档进度"><div class="hx-brand"><a href="#today">{icon("matrix")}<b>{TITLE}</b></a>'
            f'<button type="button" class="hx-ib" id="hx-rail" aria-pressed="false" aria-label="收成窄栏">{icon("side")}</button></div>'
            f'<section class="hx-due" aria-labelledby="hx-due-t"><p class="hx-gh" id="hx-due-t">换档进度<button type="button" class="ti" popovertarget="hx-tip-sw" aria-label="换档进度怎么数">{icon("info")}</button></p>'
            f'<ul id="hx-due">{day["due"]}</ul></section>'
            f'<nav class="hx-nav" aria-label="页面"><i class="hx-pill" id="hx-pill" aria-hidden="true"></i>{nav(views, badges)}</nav>{tide}</aside>'
            f'<span class="tpi" id="hx-tip-sw" popover>{E(SW_TIP.format(t=kt, m=km))}</span>')


def bar(chip: str, asof: str) -> str:
    """右上角：小九宫（总览以外的页）、搜索、数据到哪天（有更新记录时由 shell.js 变成能点开的按钮）。手机上左边是站名。"""
    md = asof[5:]
    btn = (f'<button type="button" class="hx-upd" id="hx-upd" disabled><i class="hx-dm" aria-hidden="true"></i><span id="hx-upd-t">数据到 <b>{md}</b><span class="w">{NO_PASS}</span></span>'
           f'{icon("chevron", "ic hx-chev")}</button>')
    return (f'<header class="hx-top"><h1 class="sr">{TITLE}</h1><a class="hx-mb" href="#today">{icon("matrix")}<b>{TITLE}</b></a>{chip}'
            f'<a class="hx-hp" href="#help" data-guide>{icon("help")}怎么看</a><div class="hx-tools">'
            f'<button type="button" class="hx-find" id="hx-find" aria-label="搜页面和指标" aria-keyshortcuts="Control+K">{icon("search")}<span>搜页面和指标</span><kbd>Ctrl K</kbd></button>{btn}</div></header>')


def panels() -> str:
    """更新面板、搜索、窄栏气泡。内容由 docs/shell.js 填；更新记录先空着，由 stamp 盖上去。"""
    panel = (f'<div class="hx-panel" id="hx-panel" role="dialog" aria-labelledby="hx-pt" hidden><header><div><p class="hx-pt" id="hx-pt">数据更新</p><p class="hx-pv"><b id="hx-pd1"></b><span id="hx-ps"></span></p></div>'
             f'<button type="button" class="hx-ib" id="hx-pc" aria-label="关闭（Esc）">{icon("close")}</button></header>'
             '<div class="hx-stage" aria-hidden="true"><canvas id="hx-cv" width="424" height="150"></canvas><p id="hx-ct"></p><span id="hx-c0"></span><span id="hx-c1"></span></div>'
             '<ol class="hx-steps" id="hx-steps"></ol>'
             f'<footer><span id="hx-try"></span><button type="button" class="hx-play" id="hx-play"><span class="hx-swap" aria-hidden="true">{icon("play")}{icon("stop")}</span><span id="hx-play-t">回放这一次</span></button></footer></div>')
    return (panel + '<dialog class="hx-cmd" id="hx-cmd" aria-label="搜页面和指标"><div class="hx-cb">' + icon("search")
            + '<input id="hx-in" type="text" role="combobox" aria-expanded="true" aria-controls="hx-ls" aria-autocomplete="list" aria-label="搜页面和指标" autocomplete="off" spellcheck="false" placeholder="页面、指标名或编号"><kbd>Esc</kbd>'
            + f'<button type="button" class="hx-ib" id="hx-qx" aria-label="关闭">{icon("close")}</button></div><div class="hx-ls" id="hx-ls" role="listbox" aria-label="结果"></div></dialog>'
            + '<div class="hx-tip" id="hx-tipbox" role="tooltip" hidden></div>'
            + f'{OPEN}null</script>')


# ---------------------------------------------------------------- 更新记录：每日流程过完检查才知道结果，所以页面生成以后再盖上去（ops/page.py），重新生成时沿用同一天的那份
OPEN, NO_PASS = '<script id="update-data" type="application/json">', "<!--upd-->"
_REC, _PASS = re.compile(re.escape(OPEN) + r"(.*?)</script>", re.S), re.compile(r'(<span id="hx-upd-t">.*?<span class="w">).*?(</span>)', re.S)


def stamp(page: str, upd: dict | None) -> str:
    """把更新记录写进整页：内嵌的那份 JSON（shell.js 用），和右上角「几项通过」那几个字（没有脚本也看得见）。"""
    txt = json.dumps(upd, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c") if upd else "null"
    say = f' · {upd["test"]["ok"]} / {upd["test"]["n"]} 项通过' if upd else NO_PASS
    page, a = _REC.subn(lambda _: f"{OPEN}{txt}</script>", page)
    page, b = _PASS.subn(lambda m: m[1] + say + m[2], page, count=1)
    if (a, b) != (1, 1):
        raise ValueError("首页里找不到放更新记录的地方")
    return page


def kept(page: str, asof: str) -> dict | None:
    """旧页面里的更新记录。只在它说的就是这个截止日时才沿用：改版面重新生成时面板不会空，数据换了天又不会张冠李戴。"""
    m = _REC.search(page)
    try:
        r = json.loads(m[1]) if m else None
    except ValueError:
        return None
    return r if r and r.get("to") == asof else None
