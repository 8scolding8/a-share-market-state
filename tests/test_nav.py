"""导航分四块（用户 12-09：「目录太乱」）：市场状态（01 市场总览、02 历史时间线、03 依据与验证）、超跌分级、三级指标、低频信号。

检查仓库里生成好的 docs/index.html：
- 侧栏四块的顺序；市场状态里 01、02、03，03「依据与验证」一格管状态矩阵、指标拆解、模型验证、方法与数据四页（四页的页签在正文顶上）；只有 01–03 编号（用户 12-09 选）。
- 每个视图从侧栏或页签都到得了，不重复；正文按导航顺序排；页面地址（#today、#grid …）不变。
- 手机底栏四格、子导航；页头编号。
- 页面文字里不再用旧页码（「08 页」「01–06」这类）指别的页，改写页名。
只解析 HTML，不跑浏览器（浏览器里的开合、当前项由 review/2026-12-09-目录/tools/qa-nav.mjs 测）。
"""
import re
from pathlib import Path

import pytest

from mstate.site.views import BASIS, STATE, VIEWS

DOCS = Path(__file__).resolve().parents[1] / "docs"
GROUP = ["grid", "subitems", "eval", "method"]


@pytest.fixture(scope="module")
def html():
    return (DOCS / "index.html").read_text(encoding="utf-8")


def _side(html):
    return html.split('<ul class="nav">')[1].split("</nav>")[0]


def _sub(html):
    return html.split('<nav class="subnav"')[1].split("</nav>")[0]


def test_constants():
    assert [v[0] for v in VIEWS] == ["today", "timeline"] + GROUP
    assert [v[1] for v in VIEWS] == ["01", "02", "", "", "", ""]
    assert STATE[1] == "市场状态" and BASIS[1:3] == ("03", "依据与验证") and list(BASIS[4]) == GROUP


def test_sidebar_four_sections(html):
    side = _side(html)
    secs = re.findall(r'<li class="nv-sec nv-(\w+)">', side)
    assert secs[:3] == ["state", "oversold", "lib"] and secs[3:] in ([], ["lowfreq"])
    state = side.split('<li class="nv-sec nv-state">')[1].split('<li class="nv-sec nv-oversold">')[0]
    assert "<details open><summary>" in state and ">市场状态</span>" in state
    assert re.findall(r'data-view="(\w+)"', state) == ["today", "timeline"]
    grp = re.search(r'<a href="#grid" data-part="basis" data-ids="([\w ]+)"><span>依据与验证</span>', state)
    assert grp and grp.group(1).split() == GROUP
    assert re.search(r'class="hx-ro" href="#today" data-part="state" data-ids="([\w ]+)"', state).group(1).split() == ["today", "timeline"] + GROUP   # 窄栏里的那一格
    assert re.findall(r'<i class="nv-n">(\d\d)</i>', side) == ["01", "02", "03"]


def test_side_badges_only_when_something_needs_attention(html):
    """右边的数只在需要留意时出现（荧光黄），读屏念得出是什么数。"""
    for b in re.findall(r'<b class="hx-hot"[^>]*>(.*?)</b>', _side(html)):
        assert re.search(r'<span aria-hidden="true">\d+<small> [级个]</small></span><span class="sr">，\S+', b), b


def test_every_view_once_and_body_in_nav_order(html):
    side_views = re.findall(r'data-view="(\w+)"', _side(html))
    side_views[2:2] = re.findall(r'data-view="(\w+)"', _sub(html).split('<div class="sn-2"')[1])   # 03 的四页在页签上
    body_views = re.findall(r'<section (?:id="(\w+)" class="view[ "]|class="view[^"]*" id="(\w+)")', html)
    body_views = [a or b for a, b in body_views]
    assert len(side_views) == len(set(side_views))
    assert side_views == body_views
    for v in side_views:
        assert f'href="#{v}"' in html


def test_tabbar_four_parts(html):
    tabs = html.split('<ol class="tabs">')[1].split("</ol>")[0]
    items = re.findall(r"<li>(.*?)</li>", tabs)
    assert len(items) == len(re.findall(r'<li class="nv-sec ', _side(html))) in (3, 4)
    assert 'data-part="state"' in items[0] and 'href="#today"' in items[0]
    ids = re.search(r'data-ids="([\w ]+)"', items[0]).group(1).split()
    assert ids == ["today", "timeline"] + GROUP
    assert 'popover' not in tabs and "更多" not in html.split('<nav class="tabbar"')[1].split("</nav>")[0]


def test_subnav(html):
    sub = _sub(html)
    assert " hidden" not in sub.split(">")[0]   # 打开总览时第一次画就在位；带锚点打开由页内脚本先收起（.deep）
    assert re.findall(r'data-view="(\w+)" aria-current="page"', sub) == ["today"]
    row1 = sub.split('<div class="sn-1">')[1].split("</div>")[0]
    assert re.findall(r'href="#(\w+)"', row1) == ["today", "timeline", "grid"]
    assert 'data-part="basis"' in row1
    row2 = sub.split('<div class="sn-2"')[1].split("</div>")[0]
    assert re.findall(r'data-view="(\w+)"', row2) == GROUP


def test_page_headers(html):
    def num(v):
        sec = re.search(rf'<header class="vh"><div class="vh-t">((?:(?!</header>).)*?)<h2 id="h-{v}"', html)
        assert sec, v
        m = re.search(r'<span class="vh-n">(.*?)</span>', sec.group(1))
        return re.sub(r"<.*?>", "", m.group(1)).replace(" ", " ").strip() if m else ""   # 生成器在数字和中文之间放不换行空格
    assert num("today") == "01" and num("timeline") == "02"
    for v in GROUP:
        assert num(v).startswith("03 依据与验证"), v
    for v in ("oversold", "lib", "lowfreq"):
        if f'id="h-{v}"' in html:
            assert num(v) == "", v


# 旧页码：「08 页」「07 超跌分级」「01–06」这类。01 总览、02 时间线、03 依据与验证是现在的编号，可以写
_OLD = re.compile(r"(?<![\d\-./:#])(0[1-9]\s?页|0[4-9]\s?(?:超跌|三级|低频|指标|方法|模型|状态矩阵)|0[1-9]\s?[–～~]\s?0[1-9](?!\d))")


def test_no_old_page_numbers_in_text(html):
    body = re.sub(r"<script\b.*?</script>|<style\b.*?</style>|<svg\b.*?</svg>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", "\n", body)
    attrs = " ".join(re.findall(r'(?:title|aria-label|data-tip)="([^"]*)"', body))
    bad = sorted({m.group(0) for t in (text, attrs) for m in _OLD.finditer(t)})
    assert not bad, bad
    assert "与 三级指标库" not in body and "08 页三级指标库" not in body   # 旧 info.json 的来源说明在显示时改写（bridge.fix_old_sources）


def test_report_sources_renamed():
    # 评估报告也由 python -m mstate site 写出，来源说明同样经过 bridge.fix_old_sources
    rep = (DOCS / "评估报告.md").read_text(encoding="utf-8")
    assert "08 页" not in rep and "与 三级指标库" not in rep
    assert rep.count("与三级指标库同一份") == 3
