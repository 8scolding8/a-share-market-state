"""总览页（第三版 2026-12-23）：换一个市场页面也要对。取一份真实结果，再造几种极端情形：没有极端指标、极端指标很多、贴边的位置。"""
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.site import overview as OV
from mstate.site import plane as PL

DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")


def _card(i, pos, k, hot=True, **kw):
    c = {"code": f"MS-01-{i:02d}", "l1": "a", "l2": f"g{i % 7}", "name": f"加权全A相对{i}日线的偏离程度（第{i}项）", "value": "1", "pct": pos, "pos": pos, "kind": "pct",
         "stale": None, "status": "ok", "status_cn": "", "reuse": False, "pending": False, "facts": {"WA_20": {"k": k, "hot": "hot" if hot else ""}}}
    c.update(kw)
    return c


def test_extremes_none_many_and_missing():
    cn = lambda cs: {"n": len(cs), "hot": 0}  # noqa: E731
    none = [_card(i, .1 + i / 100, 3, hot=False) for i in range(40)]
    h = OV.extremes(none, "WA_20", cn(none), "2026-12-22")
    assert "没有指标到极端档" in h and "hot-n" not in h and 'class="fl ' not in h
    many = [_card(i, i / 1000, 0) for i in range(30)] + [_card(50 + i, 1 - i / 1000, 6) for i in range(30)]
    h = OV.extremes(many, "WA_20", cn(many), "2026-12-22")
    assert h.count('class="fl fl-lo"') == h.count('class="fl fl-hi"') == OV.MAX_FLAG
    assert f"低端另 {30 - OV.MAX_FLAG} 个" in h and f"高端另 {30 - OV.MAX_FLAG} 个" in h and ">60</b> 个" in h
    # 同一行两边的名字分到的宽度加起来不超过两根竖线之间的空当
    x = {(s, int(r)): (float(p), int(w)) for s, p, r, w in re.findall(r'fl fl-(lo|hi)" style="(?:left|right):([\d.]+)%;--r:(\d+);--mw:(\d+)"', h)}
    for r in range(OV.MAX_FLAG):
        (a, wa), (b, wb) = x[("lo", r)], x[("hi", r)]
        assert wa + wb <= 100 - a - b + 1
    # 没有分位的（取值类、缺数据）不画到尺子上
    odd = [_card(1, None, 0), _card(2, .01, 0), _card(3, .5, 0, kind="label", value="顶背离"), _card(4, .02, 0, reuse=True), _card(5, None, 0, hot=False, kind=None, pending=True)]
    h = OV.extremes(odd, "WA_20", cn(odd), "2026-12-22")
    assert h.count('class="fl fl-lo"') == 1 and "顶背离" in h


def test_ruler_is_monotonic_and_ends_fixed():
    q = np.linspace(0, 1, 201)
    x = [OV.ruler_x(v) for v in q]
    assert x[0] == 0 and abs(x[-1] - 100) < 1e-9 and all(b >= a for a, b in zip(x, x[1:]))


def test_contour_levels_hold_the_stated_share():
    """等深线圈住的就是最密的那几成日子。"""
    rng = np.random.default_rng(0)
    d = PL.density(pd.Series(rng.normal(.5, .15, 3000).clip(0, 1)), pd.Series(rng.normal(0, .4, 3000).clip(-1, 1)))
    lv = PL.mass_levels(d)
    assert list(lv) == sorted(lv)
    for q, v in zip(PL.MASS, lv):
        assert abs(d[d >= v].sum() / d.sum() - q) < .02


@needs_data
@pytest.mark.parametrize("day", ["last", "过热", "恐慌", "edge"])
def test_plane_labels_stay_inside(day):
    """截止日落在任何位置（含四角）图上的字都在画布里，只有 ③ ⑨ 未确认时才画虚线圈。"""
    from mstate.config import load_params
    o, p = pd.read_parquet(DER / "daily.parquet").dropna(subset=["cell"]), load_params()
    if day == "edge":
        o = o.iloc[-60:].copy()
        o.iloc[-1, o.columns.get_loc("trend")], o.iloc[-1, o.columns.get_loc("temp")] = -1.0, 1.0
        for k, v in (("trend_lvl", 0.0), ("temp_lvl", 2.0), ("cell", 9.0)):
            o.iloc[-1, o.columns.get_loc(k)] = v
    elif day != "last":
        o = o.loc[:o.index[o["override"] == day][-1]]
    for wait in (True, False):
        h = PL.state_plane(o, p, wait)
        assert ('class="sp-rg wait"' in h) == wait
        for x, y in re.findall(r'<text [^>]*x="(-?[\d.]+)" y="(-?[\d.]+)"', h):
            assert -2 <= float(x) <= PL.W + 2 and 4 <= float(y) <= PL.H + 2, (day, x, y)
    assert len(re.findall(r'href="#grid-c[1-9]"', h)) == 9
    assert json.dumps(h).count("nan") == 0


@needs_data
def test_plane_labels_do_not_cover_each_other():
    """截止日落在边上、角上、档界旁边时，图上的字互不叠住，也不压在今天的圆圈下面（12-23 测试工程师查出过热、恐慌触发日压字）。"""
    from mstate.config import load_params
    from mstate.model import cell_no
    o, p = pd.read_parquet(DER / "daily.parquet").dropna(subset=["cell"]), load_params()
    tb, mb = p["trend"]["bands"], p["temperature"]["bands"]
    cases = [o.loc[:o.index[o["override"] == k][-1]] for k in ("过热", "恐慌") if (o["override"] == k).any()]
    for t in (1, .97, .36, -.02, -.6, -1):
        for m in (0, .2, .35, .5, .7, .88, 1):
            d = o.iloc[-60:].copy()
            tl, ml = 2 if t > tb[1] else 0 if t < tb[0] else 1, 2 if m > mb[1] else 0 if m < mb[0] else 1
            for k, v in (("trend", t), ("temp", m), ("trend_lvl", float(tl)), ("temp_lvl", float(ml)), ("cell", float(cell_no(tl, ml)))):
                d.iloc[-1, d.columns.get_loc(k)] = v
            cases.append(d)
    for d in cases:
        h, at = PL.state_plane(d, p, False), (float(d["trend"].iloc[-1]), float(d["temp"].iloc[-1]))
        bx = []
        for tag, txt in re.findall(r"<text ([^>]*)>([^<]*)</text>", h):
            g = lambda k: (re.search(rf'\b{k}="([^"]*)"', tag) or [0, ""])[1]  # noqa: B023, E731
            x0, y0, x1, y1 = PL._box(float(g("x")), float(g("y")), txt, g("text-anchor") or "start")
            c, w = (x0 + x1) / 2, (x1 - x0) * .43   # 估宽按窄屏的大字号，这里收回到 1440 宽的字号
            bx.append((txt, (c - w, y0 + 2, c + w, y1 - 2)))
        cx, cy = map(float, re.search(r'id="hx-dot"[^>]*style="transform:translate\(([\d.]+)px,\s*([\d.]+)px\)"', h).groups())
        for i, (a, q) in enumerate(bx):
            for b, r in bx[i + 1:]:
                assert PL._hit(q, r) < 12, (at, a, b)
            nx, ny = max(q[0], min(cx, q[2])), max(q[1], min(cy, q[3]))
            assert ((nx - cx) ** 2 + (ny - cy) ** 2) ** .5 > PL.R - 2, (at, a)


@needs_data
def test_plane_distances_step_around_the_current_frame():
    """尺寸线的两个数不被当前格的白框穿过，换了地方也不压别的字和圆圈。判定和分数不在同一格、挨着档界的日子最容易压到。"""
    from mstate.config import load_params
    o, p = pd.read_parquet(DER / "daily.parquet").dropna(subset=["cell"]), load_params()
    xs, ys = [PL._x(v) for v in (0.0, *p["temperature"]["bands"], 1.0)], [PL._y(v) for v in (1.0, *p["trend"]["bands"][::-1], -1.0)]
    share = o["cell"].value_counts(normalize=True)
    tx = lambda h, k: [PL._box(float(x), float(y), t, a or "start") for x, y, a, t in  # noqa: E731
                       re.findall(rf'<text class="{k}[^"]*" x="([-\d.]+)" y="([-\d.]+)"(?: text-anchor="(\w+)")?>([^<]*)</text>', h)]
    for i in range(len(o) - 1, 20, -37):
        d = o.iloc[i - 20:i + 1]
        m = PL.plane_day(d, p, False, share)
        r, q = divmod(int(d["cell"].iloc[-1]) - 1, 3)
        num, at = tx(m["dims"], "sp-dt"), d.index[-1].date()
        for b in num:
            assert not any(PL._hit(b, e) for e in PL._edges(xs[q], ys[r], xs[q + 1], ys[r + 1])), at
            assert not any(PL._hit(b, e) > 6 for e in tx(m["lab"], "sp-(?:no|sh)")), at
            assert PL._hit(b, (m["x"] - PL.R, m["y"] - PL.R, m["x"] + PL.R, m["y"] + PL.R)) < 6, at
        assert len(num) < 2 or not PL._hit(*num), at


@needs_data
def test_stays_match_the_model_runs():
    """历次停留：段数、天数与模型判定序列直接数出来的一致。"""
    o = pd.read_parquet(DER / "daily.parquet").dropna(subset=["cell"])
    cell = o["cell"].astype(int)
    seg = (cell != cell.shift()).cumsum()
    c = int(cell.iloc[-1])
    want = cell.groupby(seg).agg(["first", "size"])
    want = want[want["first"] == c]["size"].tolist()
    s = OV.stays(o, c)
    assert [r["n"] for r in s["runs"]] == want and s["cur"]["n"] == want[-1] and sum(k for _, k in s["to"]) == len(want) - 1
