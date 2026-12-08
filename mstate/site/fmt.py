"""数字格式化与通用表格。数字一律用 U+2212 负号；四舍五入为 0 的不带正负号、不着色。"""
from __future__ import annotations

import html
import math

E = html.escape


def isnan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def pct(x, d=1, sign=False):
    if isnan(x):
        return "—"
    if abs(x * 100) < 0.5 * 10 ** -d:  # 四舍五入后为 0 的不带正负号
        x, sign = 0.0, False
    s = f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%"
    return s.replace("-", "−")


def num(x, d=2, sign=False):
    if isnan(x):
        return "—"
    if abs(x) < 0.5 * 10 ** -d:
        x, sign = 0.0, False
    s = f"{x:+.{d}f}" if sign else f"{x:.{d}f}"
    return s.replace("-", "−")


def pp(x, d=2):
    """百分点变化（输入为比例差，如 0.0099 → +0.99 个百分点）。"""
    if isnan(x):
        return "—"
    return num(x * 100, d, True) + " 个百分点"


def ret_cls(x, eps=5e-5):
    """收益涨跌着色（A 股习惯：涨红跌绿）；绝对值小于 eps（按显示精度四舍五入为 0）的不着色。默认对应两位小数的百分数。"""
    if isnan(x):
        return ""
    return "up" if x > eps else ("dn" if x < -eps else "")


def table(head, rows, cls="", num_cols=(), caption=None, first_sticky=True, label=None, labelledby=None, blank_head=None):
    """head: 列名；rows: 每行若干 (文本, 额外 class) 或文本；num_cols: 右对齐的列序号。表放在可横向滚动的容器里，首列固定。
    blank_head：列名为空的表头格给读屏的文字（只读屏可见，页面上仍是空格），避免空表头。"""
    nc = ' class="num"'

    def th(c):  # 列名里的换行：第二行是小字说明（如区间）
        a, _, b = str(c).partition("\n")
        if not a and not b and blank_head:
            return f'<span class="sr">{E(blank_head)}</span>'
        return E(a) + (f'<span class="th-s">{E(b)}</span>' if b else "")
    h = "".join(f'<th scope="col"{nc if i in num_cols else ""}>{th(c)}</th>' for i, c in enumerate(head))
    body = []
    for r in rows:
        tds = []
        for i, c in enumerate(r):
            txt, extra = (c if isinstance(c, tuple) else (c, ""))
            k = " ".join(x for x in ["num" if i in num_cols else "", extra, "nil" if txt == "—" else ""] if x)
            tag = "th scope=row" if i == 0 else "td"
            tds.append(f'<{tag}{f" class={chr(34)}{k}{chr(34)}" if k else ""}>{txt}</{tag.split()[0]}>')
        body.append("<tr>" + "".join(tds) + "</tr>")
    cap = f"<caption>{E(caption)}</caption>" if caption else ""
    # 表的名称：读屏按名称列出表格；有标题元素就指向它，否则给一句简短的 aria-label
    nm = (f' aria-labelledby="{labelledby}"' if labelledby else f' aria-label="{E(label)}"' if label and not caption else "")
    sticky = " sticky1" if first_sticky else ""
    fit = " fit" if "narrow" in cls.split() else ""  # 窄表的外框贴合表宽，不拉满整行
    return (f'<div class="tw{fit}" tabindex="0" role="region" aria-label="{E(caption or str(head[0]).split(chr(10))[0] or "表格")}">'
            f'<table class="tbl{sticky} {cls}"{nm}>{cap}<thead><tr>{h}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def p_value(x):
    if isnan(x):
        return "—"
    return "< 0.001" if x < 0.001 else f"{x:.3f}"
