"""首页（01 市场总览，2026-12-28 改版）：近 20 日每天的说法在 Python 里算好，网页只负责换。核三件事：

- docs/home-data.js 的 20 天和模型结果逐天一致，是严格 JSON（没有 NaN、Infinity）。
- 页面上写死的那一天就是最后一天，和脚本换回来时的内容同一份：关掉脚本读到的不会是另一套话。
- 更新记录：盖上去只动该动的两处；同一天重新生成时沿用，换了天就不沿用。
浏览器里的点选、拖动、键盘、返回由任务单里的 Playwright 脚本测，这里不跑浏览器。
"""
import json
import os
import re
from html import unescape
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.site import shell
from mstate.site.home import N_DAY, tape

DOCS = Path(__file__).resolve().parents[1] / "docs"
DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")


def _no(x):
    raise ValueError(x)


@pytest.fixture(scope="module")
def html():
    return (DOCS / "index.html").read_text("utf-8")


@pytest.fixture(scope="module")
def days():
    t = (DOCS / "home-data.js").read_text("utf-8").strip()
    assert t.startswith("window.MSHome=") and t.endswith(";")
    return json.loads(t[len("window.MSHome="):-1], parse_constant=_no)["days"]


def _css():
    return re.sub(r"/\*.*?\*/", "", (DOCS / "style.css").read_text("utf-8"), flags=re.S)


def _num(v, nd=2, sign=False):
    return f"{v:{'+' if sign else ''}.{nd}f}".replace("-", "−")


@needs_data
def test_twenty_days_match_the_model(days):
    o = pd.read_parquet(DER / "daily.parquet").dropna(subset=["cell"])
    assert len(days) == N_DAY == 20 and [d["d"] for d in days] == [str(t.date()) for t in o.index[-N_DAY:]]
    cell = o["cell"].astype(int)
    run = cell.groupby((cell != cell.shift()).cumsum()).cumcount() + 1
    for d, (t, r) in zip(days, o.iloc[-N_DAY:].iterrows()):
        assert (d["c"], d["tl"], d["ml"], d["run"]) == (int(r["cell"]), int(r["trend_lvl"]), int(r["temp_lvl"]), str(run[t])), d["d"]
        assert d["t"]["v"] == _num(r["trend"], 2, True) and d["m"]["v"] == _num(r["temp"]) and d["conf"] == _num(r["confidence"]), d["d"]
        assert abs(d["br"] - r["breadth20"]) < 1e-9 and "一二三四五六日"[t.weekday()] == d["wd"]


def test_static_page_is_the_last_day(html, days):
    d = days[-1]
    for k in ("facts", "conds", "due"):
        assert d[k] in html, k
    assert f'<span id="hx-no">{d["no"]}</span><span id="hx-nm">{d["nm"]}</span>' in html and f'<p class="hx-cf is-{d["k"]}" id="hx-cf">{d["cf"]}</p>' in html
    marks = re.findall(r'data-i="(\d+)"', html.split('id="hx-grid"')[1].split("</section>")[0])
    assert set(marks) == {str(i) for i in range(len(days))}


def test_every_day_is_short_labels_with_signed_returns(days):
    """默认看得见的字里没有句号和分号；涨跌带正负号。"""
    for d in days:
        seen = unescape(re.sub(r"<[^>]+>", " ", d["facts"] + d["conds"] + d["due"] + d["nm"] + d["cf"]))
        assert not re.search("[。；]", seen), (d["d"], seen)
        assert re.search(r"中证全指 [+−]?\d+\.\d\d%", d["sayv"]) and re.fullmatch(r"[+−]\d\.\d\d", d["t"]["v"]), d["d"]


def _strip(dates):
    """拿一串交易日画日带，返回每天日期标签的类名。"""
    f = {"no": "⑧", "c": 8, "k": "plain", "raw": 8, "trend": -0.5, "temp": 0.5, "heat": 0.4, "panic": 0.3, "chg": 0.01}
    h = tape([{**f, "d": str(t.date()), "wd": "一二三四五六日"[t.weekday()]} for t in dates])
    return [set(c.split()) for c in re.findall(r'<span class="hx-c dt([^"]*)" data-i', h)]


def test_strip_dates_never_overlap_on_phones():
    """手机上「近 20 个交易日」的日期不叠：截止日是星期几、中间有没有长假都一样（用户 2027-01-02；改前 390 宽 12-04 压着 12-07）。"""
    css, text, bold, used = _css(), 27.7, 28.8, 92      # 日期的宽、加粗时的宽；页边、卡片内边距和行名列一共占掉的宽
    for top, rule in ((700, ".nr"), (389, '[data-i="16"]'), (359, '[data-i="15"]')):
        assert any(f".hx-c.dt{rule} {{ visibility: hidden; }}" in b for b in re.findall(rf"@media \(max-width: {top}px\) \{{(.*?)\n(?=@media|\}})", css, re.S)), rule
    cal = pd.bdate_range("2025-01-01", "2026-12-31")
    off = [("2025-01-28", "2025-02-04"), ("2025-05-01", "2025-05-05"), ("2025-10-01", "2025-10-08"), ("2026-02-16", "2026-02-23"), ("2026-09-25", "2026-09-25"), ("2026-10-01", "2026-10-07")]
    cal = cal[~np.logical_or.reduce([(cal >= a) & (cal <= b) for a, b in off])]
    for end in range(N_DAY, len(cal) + 1):
        got = _strip(cal[end - N_DAY:end])
        assert len(got) == N_DAY and not got[-1] & {"lo", "nr"}, "截止日一直写着"
        for width, gone in ((390, ()), (360, (16,)), (320, (15, 16))):
            col = (width - used) / N_DAY      # 列比日期窄，日期从列的左边写起；截止日靠右
            left = [(i * col, text) for i, c in enumerate(got[:-1]) if not c & {"lo", "nr"} and i not in gone] + [(N_DAY * col - bold, bold)]
            assert len(left) >= 4 and all(b[0] - a[0] - a[1] >= 3 for a, b in zip(left, left[1:])), (str(cal[end - 1].date()), width, left)


def test_distance_numbers_are_not_cut_by_the_current_cell_frame(days):
    """状态平面上两个距离数字，20 天里每一天都不被当前格的白框穿过（用户 2026-12-30；改前 12-07、12-29 两天压着）。"""
    from mstate.config import load_params
    from mstate.site import plane as PL
    p = load_params()
    xs = [PL._x(v) for v in (0.0, *p["temperature"]["bands"], 1.0)]
    ys = [PL._y(v) for v in (1.0, *p["trend"]["bands"][::-1], -1.0)]
    for d in days:
        r, q = divmod(d["c"] - 1, 3)
        frame = PL._edges(xs[q], ys[r], xs[q + 1], ys[r + 1])
        num = re.findall(r'<text class="sp-dt" x="([\d.]+)" y="([\d.]+)"(?: text-anchor="(\w+)")?>([\d.]+)</text>', d["p"]["dims"])
        assert len(num) == d["p"]["dims"].count("<text"), d["d"]
        for x, y, a, t in num:
            assert not any(PL._hit(PL._box(float(x), float(y), t, a or "start"), e) for e in frame), (d["d"], t)


@pytest.mark.parametrize("cells, sure, note, tail", [
    ([9] * 12 + [3] * 7 + [3], [19], "另有 19 天未确认", "其中 1 天经确认（实心点），19 天未确认（空心点）"),     # 截止日已确认：大字写「已确认」，空心点靠这里说明
    ([8] * 15 + [9] * 5, [18, 19], "另有 3 天未确认", "其中 2 天经确认（实心点），3 天未确认（空心点）"),          # ⑧ 没有确认这回事，不算未确认
    ([9] * 20, range(20), "最近一次 01-29", "其中 20 天经确认（实心点）"),
    ([9] * 20, [3], "最近一次 01-07", "其中 1 天经确认（实心点），19 天未确认（空心点）")])                        # 截止日未确认：大字已写「未确认」
def test_confirmed_day_still_says_how_many_days_are_not(cells, sure, note, tail):
    """总览：轨迹的读屏说明里有「未确认」，看得见的地方也要有，天数一致。"""
    from types import SimpleNamespace

    from mstate.config import load_params
    from mstate.site import home
    from mstate.site.charts import trail_summary
    idx = pd.bdate_range(end="2027-01-29", periods=20)
    o = pd.DataFrame({"cell": np.asarray(cells, float), "confirmed": [i in sure if c in (3, 9) else None for i, c in enumerate(cells)],
                      "direction": None, "transition": False, "confidence": 0.5, "low_conf": False, "n_temp": 4}, index=idx)
    cx = SimpleNamespace(o=o, r=o.iloc[-1], c=int(cells[-1]), p=load_params())
    hit = o[(o["cell"] == cx.c) & (o["confirmed"] == True)]  # noqa: E712
    h = home.facts(cx, run=1, n_cf=len(hit), last_cf=hit.index[-1], miss=[], n_iv=None, n_iv_all=0, cd={"dim": "趋势分", "d": 0.1})
    assert f'<dd class="n">{note}</dd>' in h
    v = pd.Series(np.linspace(0.1, 0.6, 20), index=idx)
    full = trail_summary(o, v, v, None, 2, cx.c)[1]
    assert full.split("；")[-1] == tail + "。"


def test_names_are_never_cut_with_an_ellipsis():
    """分项、确认条件、搜索里的名字：按最长的定宽，放不下就折行，不用省略号（2026-12-29 验收时提的）。
    真截没截、压没压到旁边由浏览器量，这里只防有人把省略号加回来。"""
    rules = re.findall(r"([^{}]+)\{([^{}]*)\}", _css())
    for box in (".hx-lo", ".hx-lf", ".hx-op"):
        mine = [(a.strip(), b) for a, b in rules if re.search(re.escape(box) + r"(?![\w-])", a)]
        assert mine and not [a for a, b in mine if "ellipsis" in b], box


def _rule(css, sel):
    return re.search(r"(?:^|[};\s])" + re.escape(sel) + r"\s*\{([^{}]*)\}", css)[1]


def _rgb(css, token):
    h = re.search(re.escape(token) + r":\s*#([0-9a-f]{6});", css)[1]   # 只认六位实色：带透明的混色在这里就会报错
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def test_sidebar_is_one_solid_colour_with_nothing_behind_it(html):
    """侧栏背后的太阳 2026-12-29 用户看过后让删，毛玻璃跟着换成不透明的实色。首屏底光留着。"""
    css = _css()
    for name, text in (("index.html", html), ("style.css", css), ("home.js", (DOCS / "home.js").read_text("utf-8"))):
        assert "hx-sun" not in text and "backdrop-filter" not in text, name
    assert _rgb(css, re.search(r"background:\s*var\((--[\w-]+)\);", _rule(css, ".hx-side"))[1])
    assert 'class="hx-sky"' in html


REC = {"to": "2026-12-28", "test": {"ok": 17, "n": 17}, "x": "</script><b>"}


def test_stamp_touches_only_two_places_and_is_kept_for_the_same_day(html):
    a = shell.stamp(html, None)
    b = shell.stamp(a, REC)
    assert shell.stamp(b, REC) == b and shell.stamp(b, None) == a                         # 盖几次都一样，拿掉就还原
    assert " · 17 / 17 项通过" in b and "</script><b>" not in b.split(shell.OPEN)[1][:200]  # 内容不会提前结束脚本
    assert shell.kept(b, "2026-12-28") == REC
    assert shell.kept(b, "2026-12-29") is None and shell.kept(a, "2026-12-28") is None and shell.kept("", "2026-12-28") is None
    with pytest.raises(ValueError):
        shell.stamp("<p>没有放的地方</p>", REC)
