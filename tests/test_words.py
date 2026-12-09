"""看板文字规则（用户 12-09：把不必要的描述从看板上删掉，说明收进悬停提示和折叠）。

检查仓库里生成好的 docs/index.html：
- 除「方法与数据」和低频信号以外，各页的默认视图里（提示、收起的折叠、导览、读屏专用文字以外）没有句号和分号。「方法与数据」页是口径的唯一出处、低频信号页是研究结果，不在此列。
- 防误读的短标签（未确认、过渡态、缺数据、样本少、含经确认日、替代口径、部分覆盖、待接入）没有被全部收进提示：一页里出现过，就要在这一页的页面上看得见。
- 「怎么看」导览列出导航里的每一页，问题与页头同一份（views.VIEW_Q）。
- 三级指标页四个「只看这些」按钮读屏念出来各不相同（L3）。
只解析 HTML，不跑浏览器；CSS 决定的显隐（.ec 下藏起的静态退路）按下面 FALLBACK 列明，并核对 style.css 里确有那条规则。
"""
from html.parser import HTMLParser
from pathlib import Path

import pytest

from mstate.site.views import VIEW_Q

DOCS = Path(__file__).resolve().parents[1] / "docs"
STRICT = ("today", "grid", "timeline", "subitems", "eval", "oversold", "lib")
TAGS = ("未确认", "过渡态", "缺数据", "样本少", "含经确认日", "替代口径", "部分覆盖", "待接入")
# 只在没有交互图（关脚本、图表库失败、?static=1）时显示的静态退路：style.css 里 .ec 下藏起
FALLBACK = ("tl-help", "tl-sum", "tl-sum-1y")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
HIDE_TAGS = {"script", "style", "template", "svg", "dialog", "noscript"}


class _Page(HTMLParser):
    """逐个文本节点记下：所在视图、是否在页面上可见（按 HTML 判断）、是否在导览里、所在按钮的文字。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, dict]] = []
        self.texts: list[tuple[str | None, bool, str]] = []   # (视图, 可见, 文字)
        self.guide: list[str] = []
        self.guide_links: list[str] = []
        self.nav_views: list[str] = []
        self.buttons: dict[str, list[str]] = {}
        self._btn: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "a" and self._in("dialog", "help") and a.get("href", "").startswith("#"):
            self.guide_links.append(a["href"][1:])
        if tag == "a" and a.get("data-view") and self._in_class("nav"):
            self.nav_views.append(a["data-view"])
        if tag == "button":
            self._btn = []
            self.buttons.setdefault(self._view() or "", []).append(self._btn)
        if tag in VOID:
            return
        self.stack.append((tag, a))

    def handle_startendtag(self, tag, attrs):
        pass   # <path/>、<circle/> 等：不进栈

    def handle_endtag(self, tag):
        if tag == "button":
            self._btn = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not data.strip():
            return
        if self._btn is not None:
            self._btn.append(data)
        if self._in("dialog", "help"):
            self.guide.append(data)
        self.texts.append((self._view(), self._visible(), data))

    def _in(self, tag, id_):
        return any(t == tag and a.get("id") == id_ for t, a in self.stack)

    def _in_class(self, cls):
        return any(cls in a.get("class", "").split() for _, a in self.stack)

    def _view(self):
        for t, a in self.stack:
            if t == "section" and "view" in a.get("class", "").split():
                return a.get("id")
        return None

    def _visible(self):
        st = self.stack
        for i, (t, a) in enumerate(st):
            cls = a.get("class", "").split()
            if (t in HIDE_TAGS or "popover" in a or "hidden" in a or "sr" in cls or "js-hide" in cls
                    or a.get("id") in FALLBACK or a.get("aria-hidden") == "true"):
                return False
            if t == "details" and "open" not in a:
                if i + 1 < len(st) and st[i + 1][0] == "summary":
                    continue   # 收起的折叠只露出标题行
                return False
        return True


@pytest.fixture(scope="module")
def page():
    p = _Page()
    p.feed((DOCS / "index.html").read_text(encoding="utf-8"))
    return p


def test_fallback_list_matches_css():
    css = (DOCS / "style.css").read_text(encoding="utf-8")
    for i in FALLBACK:
        assert f".ec #{i}" in css, i


def test_no_sentences_on_dashboard_pages(page):
    bad = [(v, t.strip()) for v, vis, t in page.texts if v in STRICT and vis and ("。" in t or "；" in t)]
    assert not bad, bad[:10]


def test_misreading_tags_stay_visible(page):
    miss = []
    for v in {v for v, _, _ in page.texts if v}:
        allt = "".join(t for w, _, t in page.texts if w == v)
        shown = "".join(t for w, vis, t in page.texts if w == v and vis)
        miss += [(v, g) for g in TAGS if g in allt and g not in shown]
    assert not miss, miss


def test_guide_lists_every_page(page):
    assert page.nav_views, "导航里没有页面"
    for v in page.nav_views:
        assert v in page.guide_links, v
    g = "".join(page.guide)
    for v in page.nav_views:
        if v in VIEW_Q:
            assert VIEW_Q[v] in g, v


def test_lib_filter_buttons_have_distinct_names(page):
    names = ["".join(b).strip() for b in page.buttons.get("lib", [])]
    only = [n for n in names if n.startswith("只看这些")]
    assert len(only) >= 2
    assert len(set(only)) == len(only), only
