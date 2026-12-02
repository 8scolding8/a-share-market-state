"""生成 GitHub Pages 站点（docs/）：一页静态 HTML（不开脚本也能读全部内容）+ 内联 SVG 时间线 + 少量悬停脚本。

设计沿用旧看板《设计规范》：研究简报风格、颜色只表达含义、不用蓝色作强调、数字右对齐、对比度达标。
状态编码拆成两条色带：趋势档（红 / 灰 / 蓝，发散）和温度档（琥珀单色相，浅 → 深），都经 dataviz 校验脚本检查。
"""
from __future__ import annotations

import hashlib
import html
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .model import CIRCLED, SEMANTIC, TEMP_ITEMS, TREND_SUB_NAMES, label, neutral_name

TREND_COLOR = {2: "#cf4a37", 1: "#8b8f96", 0: "#1f6aa7"}   # 上行 / 走平 / 下行
TEMP_COLOR = {0: "#d6a84a", 1: "#a9740f", 2: "#634103"}    # 低温 / 常温 / 高温
TREND_NAME = {2: "上行", 1: "走平", 0: "下行"}
TEMP_NAME = {0: "低温", 1: "常温", 2: "高温"}
REPO_URL = "https://github.com/8scolding8/a-share-market-state"

E = html.escape


def pct(x, d=1, sign=False):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    s = f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"
    return s.replace("-", "−")


def num(x, d=2, sign=False):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    s = f"{x:+.{d}f}" if sign else f"{x:.{d}f}"
    return s.replace("-", "−")


def signed_cls(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return ""
    return "pos" if x > 0 else ("neg" if x < 0 else "")


def table(head, rows, cls="", num_cols=(), caption=None):
    """head: 列名；rows: 每行若干 (文本, 额外 class) 或文本；num_cols: 右对齐的列序号。"""
    h = "".join(f'<th scope="col"{" class=num" if i in num_cols else ""}>{E(c)}</th>' for i, c in enumerate(head))
    body = []
    for r in rows:
        tds = []
        for i, c in enumerate(r):
            txt, extra = (c if isinstance(c, tuple) else (c, ""))
            k = " ".join(x for x in ["num" if i in num_cols else "", extra] if x)
            tag = "th scope=row" if i == 0 else "td"
            tds.append(f'<{tag}{f" class={chr(34)}{k}{chr(34)}" if k else ""}>{txt}</{tag.split()[0]}>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    cap = f"<caption>{E(caption)}</caption>" if caption else ""
    return f'<div class="tw"><table class="{cls}">{cap}<thead><tr>{h}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


# ---------------------------------------------------------------------- 时间线 SVG
def timeline_svg(out: pd.DataFrame, ind: pd.DataFrame, title_id: str) -> str:
    o = out.dropna(subset=["cell"])
    n = len(o)
    W, L, R = 980, 58, 84
    pw = W - L - R
    x = lambda i: L + (i + 0.5) * pw / n  # noqa: E731
    parts = []
    y0 = 8
    # 1. 指数（同一纵轴：起点 = 100）
    wa = ind["WA"].reindex(o.index)
    ew = ind["EW"].reindex(o.index)
    wa_i, ew_i = wa / wa.iloc[0] * 100, ew / ew.iloc[0] * 100
    lo = float(min(wa_i.min(), ew_i.min()))
    hi = float(max(wa_i.max(), ew_i.max()))
    lo, hi = math.floor(lo / 10) * 10, math.ceil(hi / 10) * 10
    h1 = 170
    ys = lambda v: y0 + h1 - (v - lo) / (hi - lo) * h1  # noqa: E731
    step = 20 if hi - lo <= 120 else 50
    for v in range(int(lo), int(hi) + 1, step):
        parts.append(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{ys(v):.1f}" y2="{ys(v):.1f}"/>'
                     f'<text class="ax" x="{L - 8}" y="{ys(v) + 4:.1f}" text-anchor="end">{v}</text>')
    for s, cls, name in ((ew_i, "l-ew", "等权全A"), (wa_i, "l-wa", "加权全A")):
        pts = " ".join(f"{x(i):.1f},{ys(v):.1f}" for i, v in enumerate(s.to_numpy()) if not math.isnan(v))
        parts.append(f'<polyline class="{cls}" points="{pts}"/>')
        parts.append(f'<text class="dl" x="{W - R + 6}" y="{ys(s.iloc[-1]) + 4:.1f}">{name}</text>')
    parts.append(f'<text class="pt" x="{L + 4}" y="{y0 + 12}">指数（起点 = 100）</text>')
    y = y0 + h1 + 14
    # 2. 两条色带
    rb = 14
    for key, colors, names, lab in (("trend_lvl", TREND_COLOR, TREND_NAME, "趋势档"), ("temp_lvl", TEMP_COLOR, TEMP_NAME, "温度档")):
        v = o[key].astype(int).to_numpy()
        start = 0
        for i in range(1, n + 1):
            if i == n or v[i] != v[start]:
                x1 = L + start * pw / n
                x2 = L + i * pw / n
                parts.append(f'<rect x="{x1:.2f}" y="{y}" width="{max(x2 - x1, 0.6):.2f}" height="{rb}" fill="{colors[v[start]]}">'
                             f'<title>{lab} {names[v[start]]}：{o.index[start].date()} ~ {o.index[i - 1].date()}</title></rect>')
                start = i
        parts.append(f'<text class="ax" x="{L - 8}" y="{y + 11}" text-anchor="end">{lab}</text>')
        y += rb + 4
    # 事件：override 与底部修复
    ev_y = y + 2
    for i, (t, r) in enumerate(o.iterrows()):
        if r["override"] == "过热":
            parts.append(f'<rect class="ev-hot" x="{x(i) - 1:.1f}" y="{ev_y}" width="2.5" height="9"><title>{t.date()} 过热 override</title></rect>')
        elif r["override"] == "恐慌":
            parts.append(f'<rect class="ev-pan" x="{x(i) - 1:.1f}" y="{ev_y}" width="2.5" height="9"><title>{t.date()} 恐慌 override</title></rect>')
        elif r["repair"]:
            parts.append(f'<rect class="ev-rep" x="{x(i) - 1:.1f}" y="{ev_y}" width="2.5" height="9"><title>{t.date()} 底部修复</title></rect>')
    parts.append(f'<text class="ax" x="{L - 8}" y="{ev_y + 8}" text-anchor="end">事件</text>')
    y = ev_y + 22
    # 3. 趋势分、温度分
    for key, rng, bands, lab in (("trend", (-1, 1), (-0.33, 0.33), "趋势分"), ("temp", (0, 1), (0.33, 0.66), "温度分")):
        h = 100
        yv = lambda v, y=y, h=h, rng=rng: y + h - (v - rng[0]) / (rng[1] - rng[0]) * h  # noqa: E731
        for b in (rng[0], *bands, rng[1]):
            parts.append(f'<line class="{"band" if b in bands else "grid"}" x1="{L}" x2="{W - R}" y1="{yv(b):.1f}" y2="{yv(b):.1f}"/>'
                         f'<text class="ax" x="{L - 8}" y="{yv(b) + 4:.1f}" text-anchor="end">{num(b, 2) if b in bands else num(b, 0)}</text>')
        pts = " ".join(f"{x(i):.1f},{yv(v):.1f}" for i, v in enumerate(o[key].to_numpy()) if not math.isnan(v))
        parts.append(f'<polyline class="l-score" points="{pts}"/>')
        parts.append(f'<text class="pt" x="{L}" y="{y - 2}">{lab}</text>')
        y += h + 22
    # 年份刻度
    years = o.index.year
    for i in range(n):
        if i == 0 or years[i] != years[i - 1]:
            if i > 0:
                parts.append(f'<line class="yr" x1="{L + i * pw / n:.1f}" x2="{L + i * pw / n:.1f}" y1="{y0}" y2="{y - 18}"/>')
            parts.append(f'<text class="ax" x="{L + i * pw / n + 3:.1f}" y="{y - 4}">{years[i]}</text>')
    H = y + 4
    plot = f'data-l="{L}" data-r="{W - R}" data-n="{n}"'
    return (f'<svg class="tl" viewBox="0 0 {W} {H}" role="img" aria-labelledby="{title_id}" {plot}>'
            + "".join(parts)
            + f'<line class="xh" x1="0" x2="0" y1="{y0}" y2="{y - 18}" visibility="hidden"/>'
            + f'<rect class="hit" x="{L}" y="{y0}" width="{pw}" height="{y - 18 - y0}" fill="transparent"/></svg>')


# ---------------------------------------------------------------------- 页面各块
def why_unconfirmed(r, ind_r, pct_r, p) -> list[str]:
    ov = p["override"]
    c = int(r["cell"])
    out = []
    if c == 3 and not r["confirmed"]:
        out.append(f"点位高位代理（距250日高点回撤 > −5%）：{pct(ind_r['OS-01-09'])}，{'满足' if r['high_pos'] else '不满足'}")
        out.append(f"全A PE 分位 > 85%：{pct(pct_r['MS-27-01'])}，{'满足' if pct_r['MS-27-01'] > ov['hot_pe_pct'] else '不满足'}")
    if c == 9 and not r["confirmed"]:
        out.append(f"恐慌 override：跌停家数占比分位 {pct(pct_r['OS-04-02'])}（需 > 95%），平均相关性分位 {pct(pct_r['MS-11-01'])}（需 > 95%）")
        rise = ind_r.get("pb_rise")
        out.append(f"恐慌辅助确认：破净率分位 {pct(pct_r['OS-04-03'])}（需 > 90%），5 日上升 {pct(rise, 2) if rise is not None else '—'}（需 > 2 个百分点）")
    return out


def today_block(out, ind, pct_df, p, info) -> str:
    o = out.dropna(subset=["cell"])
    r = o.iloc[-1]
    t = o.index[-1]
    ir = ind.loc[t].to_dict()
    ir["pb_rise"] = float(ind["OS-04-03"].diff(p["override"]["aux_pb_days"]).loc[t])
    pr = pct_df.loc[t].to_dict()
    c = int(r["cell"])
    pend = []
    if r["trend_cnt"] > 0:
        pend.append(f"趋势候选「{TREND_NAME[int(r['trend_cand'])]}」已连续 {int(r['trend_cnt'])} 天（满 {p['trend']['confirm_days']} 天切换）")
    if r["temp_cnt"] > 0:
        pend.append(f"温度候选「{TEMP_NAME[int(r['temp_cand'])]}」已连续 {int(r['temp_cnt'])} 天（满 {p['temperature']['confirm_days']} 天切换）")
    raw_t = "上行" if r["trend"] > 0.33 else ("下行" if r["trend"] < -0.33 else "走平")
    raw_m = "高温" if r["temp"] > 0.66 else ("低温" if r["temp"] < 0.33 else "常温")
    warns = [w for w in (r["warnings"] or "").split("；") if w]
    why = why_unconfirmed(r, ir, pr, p)
    semantic_note = ""
    if r["override"]:
        semantic_note = f'<p class="note">由 3.3 {E(r["override"])} override 判定（跨格）。网格本身为 {E(label(int(r["cell_base"])))}。</p>'
    elif why:
        semantic_note = '<p class="note">语义名未生效：' + "；".join(E(w) for w in why) + "。</p>"
    trend_note = f"（按分数为{raw_t}，档位有阈值带和 {p['trend']['confirm_days']} 日确认）" if raw_t != r["trend_band"] else ""
    temp_note = f"（按分数为{raw_m}，档位有阈值带和 {p['temperature']['confirm_days']} 日确认）" if raw_m != r["temp_band"] else ""
    trans = f"是：{E(r['direction'])}" if r["transition"] and r["direction"] else ("是" if r["transition"] else "否")
    return f"""
<section id="today" aria-labelledby="h-today" class="panel today">
  <p class="eyebrow">今日状态 · {t.date()}</p>
  <h2 id="h-today" class="state">{E(label(c))}</h2>
  <p class="semantic">语义状态：<strong>{E(r['semantic'])}</strong></p>
  {semantic_note}
  <dl class="stats">
    <div><dt>趋势分</dt><dd><span class="big">{num(r['trend'], 2, True)}</span> <span class="tag">{E(r['trend_band'])}</span></dd><dd class="sub">{E(trend_note)}</dd></div>
    <div><dt>温度分</dt><dd><span class="big">{num(r['temp'], 2)}</span> <span class="tag">{E(r['temp_band'])}</span></dd><dd class="sub">{E(temp_note)}</dd></div>
    <div><dt>置信度</dt><dd><span class="big">{num(r['confidence'], 2)}</span></dd><dd class="sub">离档边界距离 ÷ 0.33，取两维较小者</dd></div>
    <div><dt>过渡态</dt><dd><span class="big sm">{trans}</span></dd><dd class="sub">任一维度距档边界 ≤ 0.10</dd></div>
    <div><dt>数据质量</dt><dd><span class="big sm">温度 {int(r['n_temp'])}/4 项</span></dd><dd class="sub">期权 IV 未接入{'；低置信' if r['low_conf'] else ''}</dd></div>
  </dl>
  {('<p class="pending">' + '；'.join(E(x) for x in pend) + '。</p>') if pend else ''}
  <h3 class="h3">关键预警</h3>
  {('<ul class="warn">' + ''.join(f'<li>{E(w)}</li>' for w in warns) + '</ul>') if warns else '<p class="muted">无</p>'}
</section>"""


def grid_block(out, ev) -> str:
    o = out.dropna(subset=["cell"])
    today = int(o["cell"].iloc[-1])
    share = o["cell"].value_counts(normalize=True)
    days = o["cell"].value_counts()
    test = {r["cell"]: r for r in ev["cells"]["后段"]}
    rows = []
    for tl in (2, 1, 0):
        tds = []
        for ml in (0, 1, 2):
            c = (2 - tl) * 3 + ml + 1
            cur = c == today
            t = test.get(c, {})
            tds.append(
                f'<td class="cell{" now" if cur else ""}" style="--tc:{TREND_COLOR[tl]};--mc:{TEMP_COLOR[ml]}">'
                f'<span class="cn">{CIRCLED[c - 1]} {E(neutral_name(c))}</span>'
                f'<span class="cs">{E(SEMANTIC[c])}{"（须 3.3 确认）" if c in (3, 9) else ""}</span>'
                f'<span class="cm">历史 {pct(share.get(c, 0), 0)}（{int(days.get(c, 0))} 天）· 2020 年起 20 日后等权全A '
                f'<b class="{signed_cls(t.get("mean20"))}">{pct(t.get("mean20"), 1, True)}</b></span>'
                + ('<span class="badge">今天</span>' if cur else "") + "</td>")
        rows.append(f'<tr><th scope="row"><span class="sw" style="background:{TREND_COLOR[tl]}"></span>{TREND_NAME[tl]}</th>{"".join(tds)}</tr>')
    head = "".join(f'<th scope="col"><span class="sw" style="background:{TEMP_COLOR[m]}"></span>{TEMP_NAME[m]}</th>' for m in (0, 1, 2))
    return f"""
<section id="grid" aria-labelledby="h-grid" class="panel">
  <p class="eyebrow">第四章 · 3×3 状态网格</p>
  <h2 id="h-grid">九格全覆盖</h2>
  <p class="lead">行是趋势档（趋势分 ±0.33 分界），列是温度档（温度分 0.33 / 0.66 分界）。格名中性化；③、⑨ 的语义名经 3.3 二次确认或 override 才生效。
  左边色条 = 趋势档，下边色条 = 温度档，与时间线的两条色带一致。</p>
  <div class="tw"><table class="grid9"><thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>
</section>"""


def timeline_block(out, ind) -> str:
    o = out.dropna(subset=["cell"])
    last = o.tail(250)
    svg_all = timeline_svg(out, ind, "tl-all-t")
    svg_1y = timeline_svg(out.loc[last.index[0]:], ind, "tl-1y-t")
    recent = o.tail(20).iloc[::-1]
    rows = [[str(t.date()), E(r["cell_name"]), E(r["semantic"]), (num(r["trend"], 2, True), ""), (num(r["temp"], 2), ""),
             (num(r["confidence"], 2), ""), E(r["direction"] or "")] for t, r in recent.iterrows()]
    legend = (" ".join(f'<span class="lg"><span class="sw" style="background:{TREND_COLOR[k]}"></span>{TREND_NAME[k]}</span>' for k in (2, 1, 0))
              + '<span class="lg-sep"></span>'
              + " ".join(f'<span class="lg"><span class="sw" style="background:{TEMP_COLOR[k]}"></span>{TEMP_NAME[k]}</span>' for k in (0, 1, 2))
              + '<span class="lg-sep"></span><span class="lg"><span class="sw ev-pan-k"></span>恐慌 override</span>'
              + '<span class="lg"><span class="sw ev-hot-k"></span>过热 override</span><span class="lg"><span class="sw ev-rep-k"></span>底部修复</span>'
              + '<span class="lg-sep"></span><span class="lg"><span class="ln wa"></span>加权全A</span><span class="lg"><span class="ln ew"></span>等权全A</span>')
    return f"""
<section id="timeline" aria-labelledby="h-tl" class="panel">
  <p class="eyebrow">时间线</p>
  <h2 id="h-tl">每日状态与两维得分</h2>
  <div class="tabs" role="tablist" aria-label="时间范围" hidden>
    <button role="tab" id="tab-all" aria-selected="true" aria-controls="tl-all" tabindex="0">全部（{o.index[0].year} 年起）</button>
    <button role="tab" id="tab-1y" aria-selected="false" aria-controls="tl-1y" tabindex="-1">近 250 个交易日</button>
  </div>
  <p class="legend">{legend}</p>
  <figure id="tl-all" role="tabpanel" aria-labelledby="tab-all" class="fig"><figcaption id="tl-all-t" class="sr">全部历史的指数、趋势档、温度档、事件、趋势分与温度分</figcaption>{svg_all}</figure>
  <figure id="tl-1y" role="tabpanel" aria-labelledby="tab-1y" class="fig js-hide"><figcaption id="tl-1y-t" class="sr">近 250 个交易日</figcaption>{svg_1y}</figure>
  <div class="tip" role="status" aria-live="polite" hidden></div>
  <details class="tv"><summary>表格视图：最近 20 个交易日</summary>
  {table(["日期", "网格", "语义状态", "趋势分", "温度分", "置信度", "过渡方向"], rows, num_cols=(3, 4, 5))}
  </details>
</section>"""


def subitems_block(out, ind, pct_df, p) -> str:
    o = out.dropna(subset=["cell"])
    t = o.index[-1]
    r, ir, pr = o.iloc[-1], ind.loc[t], pct_df.loc[t]
    m = p["trend"]["map"]
    tr_rows = [
        ["加权均线位置", "加权全A相对60日线（MS-01-02）", (pct(ir["MS-01-02"], 2, True), ""), "clip(d ÷ 2%)", (num(r["t_wa_ma"], 2, True), signed_cls(r["t_wa_ma"]))],
        ["等权均线位置", "等权全A相对60日线（MS-01-06）", (pct(ir["MS-01-06"], 2, True), ""), "clip(d ÷ 2%)", (num(r["t_ew_ma"], 2, True), signed_cls(r["t_ew_ma"]))],
        ["60日线斜率", "MS-02-05、MS-02-06 均值", (pct(r["slope_mean"], 2, True), ""), "clip(s ÷ 1%)", (num(r["t_slope"], 2, True), signed_cls(r["t_slope"]))],
        ["站上60日线占比", "站上60日线占比（MS-05-02）", (pct(ir["MS-05-02"], 1), ""), "clip((b − 50%) ÷ 20%)", (num(r["t_breadth"], 2, True), signed_cls(r["t_breadth"]))],
        ["中期动量", "MS-03-01～04 四个分位均值", (pct(r["mom_pct"], 1), ""), "clip((m − 50%) ÷ 20%)", (num(r["t_mom"], 2, True), signed_cls(r["t_mom"]))],
        [("<b>趋势分</b>", ""), "五项等权平均", "", "", (f"<b>{num(r['trend'], 2, True)}</b>", signed_cls(r["trend"]))],
    ]
    heat, panic = r["heat"], r["panic"]
    tp_rows = [
        ["RV 分位", "全A RV20（MS-10-01）", (pct(ir["MS-10-01"], 1), ""), (pct(pr["MS-10-01"], 1), "")],
        ["IV 分位", "MS-15-01/02/04", ("未接入", "muted"), ("—", "")],
        ["平均相关性分位", "个股平均相关性（20日）（MS-11-01）", (num(ir["MS-11-01"], 3), ""), (pct(pr["MS-11-01"], 1), "")],
        ["情绪极端度", "max(热合成, 恐慌合成)", (f"热 {pct(heat, 1)} / 恐慌 {pct(panic, 1)}", ""), (pct(r["senti"], 1), "")],
        ["　热合成子项", "涨停家数占比（OS-13-02）、全市场换手率（MS-18-01）、1 − 跌停占比分位", (f"{pct(ir['OS-13-02'], 2)}、{pct(ir['MS-18-01'], 2)}", ""), (f"{pct(pr['OS-13-02'], 0)}、{pct(pr['MS-18-01'], 0)}、{pct(1 - pr['OS-04-02'], 0)}", "")],
        ["　恐慌合成子项", "跌停家数占比（OS-04-02）、1 − 涨停占比分位、换手率分位", (pct(ir["OS-04-02"], 2), ""), (f"{pct(pr['OS-04-02'], 0)}、{pct(1 - pr['OS-13-02'], 0)}、{pct(pr['MS-18-01'], 0)}", "")],
        [("<b>温度分</b>", ""), f"可用 {int(r['n_temp'])} 项等权平均", "", (f"<b>{num(r['temp'], 2)}</b>", "")],
    ]
    ov = p["override"]
    pb_rise = float(ind["OS-04-03"].diff(ov["aux_pb_days"]).loc[t])
    ok = lambda b: ("满足", "ok") if b else ("不满足", "muted")  # noqa: E731
    cond_rows = [
        ["全A PE（TTM）分位（MS-27-01）", (pct(pr["MS-27-01"], 1), ""), "> 85%", ok(pr["MS-27-01"] > ov["hot_pe_pct"])],
        ["热合成", (pct(heat, 1), ""), "> 90%", ok(heat > ov["hot_heat"])],
        ["加权−等权20日收益差分位（MS-04-01）", (pct(pr["MS-04-01"], 1), ""), "> 90%", ok(pr["MS-04-01"] > ov["hot_div_pct"])],
        ["A/D线与指数背离（MS-08-03）", (num(ir["MS-08-03"], 0), ""), "= −1", ok(ir["MS-08-03"] == -1)],
        ["跌停家数占比分位（OS-04-02）", (pct(pr["OS-04-02"], 1), ""), "> 95%", ok(pr["OS-04-02"] > ov["panic_dn_pct"])],
        ["平均相关性分位（MS-11-01）", (pct(pr["MS-11-01"], 1), ""), "> 95%", ok(pr["MS-11-01"] > ov["panic_corr_pct"])],
        ["破净率分位（OS-04-03）", (pct(pr["OS-04-03"], 1), ""), "> 90%", ok(pr["OS-04-03"] > ov["aux_pb_pct"])],
        ["破净率 5 日变化", (pct(pb_rise, 2, True), ""), "> +2 个百分点", ok(pb_rise > ov["aux_pb_rise"])],
        ["距250日高点回撤（OS-01-09）", (pct(ir["OS-01-09"], 1), ""), "> −5%（点位高位代理）", ok(ir["OS-01-09"] > ov["high_dd"])],
    ]
    return f"""
<section id="subitems" aria-labelledby="h-sub" class="panel">
  <p class="eyebrow">子项拆解 · {t.date()}</p>
  <h2 id="h-sub">趋势分与温度分怎么来的</h2>
  <h3 class="h3">维度 A：趋势分（2.1 五项子打分）</h3>
  {table(["子项", "来源指标", "原始量", "映射", "子打分"], tr_rows, num_cols=(2, 4))}
  <h3 class="h3">维度 B：温度分（3.1 四项极端度）</h3>
  {table(["项", "来源指标", "原始值", "分位"], tp_rows, num_cols=(2, 3))}
  <h3 class="h3">3.3 二次确认与 override 条件</h3>
  <p class="muted small">过热 override = PE 分位 &gt; 85% 且 热合成 &gt; 90% 且（趋势上行 或 背离分位 &gt; 90% 或 A/D 顶背离）；恐慌 override = 跌停占比分位 &gt; 95% 且 相关性分位 &gt; 95%；恐慌辅助确认 = 破净率分位 &gt; 90% 且 5 日上升 &gt; 2 个百分点。</p>
  {table(["条件", "当前", "阈值", "是否满足"], cond_rows, num_cols=(1,))}
</section>"""


def eval_block(ev, p, info) -> str:
    tr, te = ev["train"], ev["test"]
    a, b = {r["cell"]: r for r in ev["cells"]["前段"]}, {r["cell"]: r for r in ev["cells"]["后段"]}
    rows = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        rows.append([E(label(c)), (str(x["days"]), ""), (str(y["days"]), ""),
                     (pct(x["mean5"], 2, True), signed_cls(x["mean5"])), (pct(y["mean5"], 2, True), signed_cls(y["mean5"])),
                     (pct(x["mean20"], 2, True), signed_cls(x["mean20"])), (pct(y["mean20"], 2, True), signed_cls(y["mean20"])),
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
                              (num(wu["eta2"], 3), ""), (num(wd["eta2"], 3), ""), (_p(d["p_model"]), ""), (_p(d["p_base"]), "")])
    t_info = table(["区间 · 期限", "η² 九格", "η² 基准", "η² 九格｜60日线上", "η² 九格｜60日线下", "p 九格", "p 基准"], info_rows, num_cols=(1, 2, 3, 4, 5, 6))
    ic = ev["oos_ic"]
    ic_rows = [[f"{h} 日", (num(ic[h]["ic_model"], 3, True), ""), (num(ic[h]["ic_base"], 3, True), ""), (str(ic[h]["n"]), "")] for h in ic]
    t_ic = table(["期限", "九格", "基准", "后段天数"], ic_rows, num_cols=(1, 2, 3))
    st_rows = []
    for k, v in ev["stability"].items():
        x = v["全段"]
        st_rows.append([E(k), (num(x["per_year"], 1), ""), (num(x["mean_days"], 1), ""), (num(x["median_days"], 0), ""), (str(x["flip_back_5d"]), "")])
    t_st = table(["做法", "每年切换次数", "平均持续天数", "持续天数中位数", "5 日内切回次数"], st_rows, num_cols=(1, 2, 3, 4))
    sem_rows = [[E(r["group"]), (str(r["days"]), ""), (str(r.get("episodes", "")), ""), (pct(r["mean5"], 2, True), signed_cls(r["mean5"])), (pct(r["mean20"], 2, True), signed_cls(r["mean20"])), (pct(r["win20"], 0), "")]
                for r in ev["semantic"]]
    t_sem = table(["分组（全样本）", "天数", "段数", "5 日后", "20 日后", "20 日胜率"], sem_rows, num_cols=(1, 2, 3, 4, 5))
    s = ev.get("sensitivity")
    sens = ""
    if s:
        bst = s["best"]
        sens = f"""
  <h3 class="h3">前段定参、后段验证（walk-forward）</h3>
  <p>在前段（{tr[0]} ~ {tr[1]}）对阈值带宽度（×0.5 / ×1 / ×1.5）、映射常数（×0.75 / ×1 / ×1.25）、确认天数（趋势 3/5/8、温度 2/3/5）共 {s['n_grid']} 组做网格，
  目标是前段 20 日 η² 最大、且每年切换次数不多于原参数。前段最优：阈值带 ×{num(bst['g'], 2)}、映射常数 ×{num(bst['m'], 2)}、K = {int(bst['kt'])}/{int(bst['km'])}，
  前段 η² {num(bst['eta2_train'], 3)}（原参数 {num(s['orig_train']['eta2'], 3)}）。</p>
  {table(["参数", "前段 η²（20日）", "后段 η²（20日）", "后段每年切换"], [
      ["方案原参数", (num(s['orig_train']['eta2'], 3), ""), (num(s['test']['orig']['eta2'], 3), ""), (num(s['test']['orig']['sw'], 1), "")],
      ["前段最优参数", (num(bst['eta2_train'], 3), ""), (num(s['test']['best']['eta2'], 3), ""), (num(s['test']['best']['sw'], 1), "")]], num_cols=(1, 2, 3))}"""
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
    reps = ev["repairs"]
    rep_txt = "；".join(f"{r_['start']} ~ {r_['end'] or '进行中'}（{r_['outcome']}）" for r_ in reps) if reps else "没有触发"
    return f"""
<section id="eval" aria-labelledby="h-eval" class="panel">
  <p class="eyebrow">第八章 · 效果评估</p>
  <h2 id="h-eval">九格有没有增量信息、稳不稳</h2>
  <p class="lead">有效区间 {E(ev['first'])} ~ {E(ev['last'])}（分位要有效值满 40% 窗口才出数，加权全A 数据 2015 年起，所以 2017-07 前没有判断）。
  前段 {tr[0]} ~ {tr[1]}，后段 {te[0]} ~ {te[1]}。未来收益用等权全A（自建），按日重叠计算，p 值偏乐观，只作参考。</p>
  <h3 class="h3">各格之后 5 / 20 个交易日的等权全A 收益（均值）</h3>
  {t_cells}
  <h3 class="h3">增量信息：九格 vs “单用 60 日线”</h3>
  <p class="muted small">η² = 组间平方和 ÷ 总平方和，表示分组能解释多少未来收益差异；组越多 η² 天然越大，所以另看“60 日线同一侧内部”九格还能解释多少（右两列）。p 为 Kruskal–Wallis 检验。</p>
  {t_info}
  <p class="muted small">样本外检验：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的秩相关。</p>
  {t_ic}
  <h3 class="h3">③ / ⑨ 确认与否、底部修复</h3>
  {t_sem}
  <p class="small">底部修复：{E(rep_txt)}。全段 override：过热 {cov['override_hot']} 天、恐慌 {cov['override_panic']} 天；过渡态占 {pct(cov['transition_share'], 0)} 的交易日。</p>
  <h3 class="h3">切换稳定性（{E(ev['first'])} 起全段）</h3>
  {t_st}
  <h3 class="h3">转移矩阵（切换事件次数，行 = 切出格，列 = 切入格）</h3>
  <div class="two">{_matrix(m1, "前段")}{_matrix(m2, "后段")}</div>
  <p class="small muted">前后两段都有 ≥ 5 次切出的格，行分布的总变差距离平均 {num(ev['transition']['drift']['mean_tvd'], 2)}（0 = 相同，1 = 完全不同）。</p>
  {sens}
  <h3 class="h3">关键时点</h3>
  {t_kd}
</section>"""


def _p(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return "< 0.001" if x < 0.001 else f"{x:.3f}"


def _matrix(m, title):
    mx = max(max(r) for r in m) or 1
    head = "".join(f'<th scope="col">{CIRCLED[j]}</th>' for j in range(9))
    rows = []
    for i in range(9):
        tds = []
        for j in range(9):
            v = m[i][j]
            a = 0 if v == 0 else 0.08 + 0.5 * v / mx
            tds.append(f'<td class="num" style="background:rgba(27,29,33,{a:.2f})" title="{CIRCLED[i]} → {CIRCLED[j]}：{v} 次">{v or ""}</td>')
        rows.append(f'<tr><th scope="row">{CIRCLED[i]}</th>{"".join(tds)}</tr>')
    return f'<div class="tw"><table class="mx"><caption>{title}</caption><thead><tr><td></td>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def method_block(info, p, ev) -> str:
    src_rows = [
        ["加权全A（WA）", "中证全指 000985 日线，中证指数公司", E(str(info.get("wa_last", "")))],
        ["个股日线（EW、广度、相关性、涨跌停、换手率）", "腾讯行情不复权日线 + 除权信息自算复权", E(str(info.get("panel_start", ""))) + " ~ " + E(str(info.get("panel_end", "")))],
        ["全A PE（MS-27-01）", E(info.get("pe_source", "")), "按公布日"],
        ["破净率（OS-04-03）", E(info.get("pb_source", "")), "按公布日"],
        ["ST 状态（U^L 股票池）", E(info.get("st_source", "")), ""],
        ["国家队 ETF 份额（OS-07/08）", "上交所每日份额：" + E("、".join(info.get("etf_used", []))), "深交所 3 只没有历史"],
    ]
    return f"""
<section id="method" aria-labelledby="h-method" class="panel">
  <p class="eyebrow">方法与数据</p>
  <h2 id="h-method">规则、口径与缺口</h2>
  <ul class="rules">
    <li><b>指标口径</b>：一律按 P0-1 三级指标与符号说明（WA = 中证全指；EW = U_t 等权日收益累乘；U_t 剔除停牌、上市不足 60 个交易日；U^L_t 再剔除 ST 和退市整理期；Pct 为“≤ 当日值”的占比，有效值不足窗口 40% 不出数；分位窗口 1260 日，换手率 756 日，PE 2520 日）。</li>
    <li><b>趋势分</b>：五项 clip 子打分等权（2.1），&gt; +0.33 上行，&lt; −0.33 下行。<b>温度分</b>：RV、相关性、情绪极端度三项分位等权（IV 未接入，按方案缺项规则用其余项），&lt; 0.33 低温，&gt; 0.66 高温。</li>
    <li><b>状态切换</b>：阈值带（上行退出 &lt; +0.25、下行退出 &gt; −0.25、高温退出 &lt; 0.60、低温退出 &gt; 0.40）+ 连续确认（趋势 5 日、温度 3 日，中途回到当前档清零）。</li>
    <li><b>置信度</b> = min(两维距最近档边界 ÷ 0.33)，截到 [0, 1]；任一维距边界 ≤ 0.10 标过渡态并给出方向。</li>
    <li><b>底部修复</b>：趋势在下行档、近 20 日到过 ⑨，且同时满足站上20日线占比 &gt; 30%、RV 分位 5 日内从 &gt; 90% 回落到 &lt; 70%、MIN(EW,5) 抬高、两条 60 日线斜率仍 &lt; 0；趋势分 ≥ −0.33 且斜率均值 ≥ 0 时直接升为走平档；站上20日线占比跌回 &lt; 20% 回退。</li>
  </ul>
  <h3 class="h3">数据来源与截止日</h3>
  {table(["数据", "来源", "区间 / 说明"], src_rows)}
  <h3 class="h3">方案没写明、按以下口径落地（待经理确认）</h3>
  <ul class="rules">
    <li>③ 未触发过热 override 时，语义名“过热冲顶”需同时满足点位高位代理（距250日高点回撤 &gt; −5%）和全A PE 分位 &gt; 85%；⑨ 未触发恐慌 override 时，需满足恐慌辅助确认（破净率分位 &gt; 90% 且 5 日升 &gt; 2 个百分点）。</li>
    <li>override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。</li>
    <li>底部修复的“⑨ 向 ④/⑤ 转换”：要求近 20 个交易日内到过 ⑨；RV“≤ 5 日内回落”取前 5 日最高分位 &gt; 90% 且当日 &lt; 70%；IV 连降条件因无 IV 数据跳过（标在数据质量里），否则底部修复永远不会触发。</li>
    <li>过渡方向：取离边界更近的维度；分数已越界但档位未切换时，方向指向分数所在的档。</li>
    <li>个股均线占比：均线用后复权价，窗口内有效价不少于 75% 才算；退市整理期按摘牌前最后 15 个交易日近似。</li>
  </ul>
  <h3 class="h3">已知缺口</h3>
  <ul class="rules">
    <li>期权 IV（MS-15-01/02/04）未接入（用户 12-02 决定先不用），温度为 3 项。</li>
    <li>个股总市值、归母净利润没有，全A PE 用中证全指官方滚动市盈率代替；PE 分位要满 1008 个有效日，{E(str(ev['coverage'].get('pe_pct_start') or '—'))} 起才有，此前过热 override 不可能触发。</li>
    <li>加权全A 只有 2015 年起的数据，所以 120 日动量的 5 年分位 2017-07 才满足 40% 门槛，前段只有约两年半。</li>
  </ul>
  <p class="small muted">详细数字：<a href="{REPO_URL}/blob/main/docs/评估报告.md">评估报告</a>；指标实现与旧系统 v0.3、与按 P0-1 公式独立复算的对照：<a href="{REPO_URL}/blob/main/docs/口径核对.md">口径核对</a>。</p>
  <p class="small muted">代码与复现步骤：<a href="{REPO_URL}">{REPO_URL}</a>（原始数据不在仓库里）。</p>
</section>"""


def build_site(docs: Path, ind, pct_df, out, ev, info, p):
    docs.mkdir(parents=True, exist_ok=True)
    o = out.dropna(subset=["cell"])
    asof = o.index[-1].date()
    # 悬停用的数据（全部历史）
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
    body = today_block(out, ind, pct_df, p, info) + grid_block(out, ev) + timeline_block(out, ind) + subitems_block(out, ind, pct_df, p) + eval_block(ev, p, info) + method_block(info, p, ev)
    ver = {n: hashlib.sha1((docs / n).read_bytes()).hexdigest()[:8] if (docs / n).exists() else "0" for n in ("style.css", "app.js")}
    page = TEMPLATE.replace("{{CSSV}}", ver["style.css"]).replace("{{JSV}}", ver["app.js"]).replace("{{ASOF}}", str(asof)).replace("{{BODY}}", body).replace("{{HOVER}}", hover.replace("</", "<\\/")).replace("{{REPO}}", REPO_URL)
    (docs / "index.html").write_text(page, encoding="utf-8")
    (docs / ".nojekyll").write_text("", encoding="utf-8")


TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light">
<title>A股全市场状态 · {{ASOF}}</title>
<link rel="stylesheet" href="style.css?v={{CSSV}}">
</head>
<body>
<a class="skip" href="#main">跳到正文</a>
<header class="top">
  <div class="wrap hdr">
    <h1>A股全市场状态 <span class="ver">方案 v3.1 · 3×3 网格</span></h1>
    <p class="meta">数据截至 <b>{{ASOF}}</b> · 一次性快照，不自动更新 · <a href="{{REPO}}">代码与说明</a></p>
  </div>
  <nav class="wrap nav" aria-label="页内导航">
    <a href="#today">今日状态</a><a href="#grid">九格</a><a href="#timeline">时间线</a><a href="#subitems">子项拆解</a><a href="#eval">效果评估</a><a href="#method">方法与数据</a>
  </nav>
</header>
<main id="main" class="wrap">
{{BODY}}
</main>
<footer class="wrap foot"><p>按《A股全市场状态全覆盖择时体系优化方案（v3.1）》与 P0-1 三级指标口径计算。仅为研究用的状态描述，不构成投资建议。</p></footer>
<script id="hover-data" type="application/json">{{HOVER}}</script>
<script src="app.js?v={{JSV}}"></script>
</body>
</html>
"""
