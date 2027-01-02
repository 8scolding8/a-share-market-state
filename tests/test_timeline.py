"""02 历史时间线的年历（mstate/site/timeline_page.py）：位置、涨跌、触发点和数据对得上；缺数据、刚开年、换了别的格都不崩。"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.site import timeline_page as TP

DER = Path(os.environ.get("MSTATE_DATA", str(Path.home() / "data" / "a-share-market-state"))).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")


def _o(idx, cells, confirmed=None, override=None):
    n = len(idx)
    return pd.DataFrame({"cell": np.asarray(cells, float), "confirmed": confirmed if confirmed is not None else [None] * n,
                         "override": override if override is not None else [""] * n}, index=idx)


def test_runs_need_both_neighbouring_days_and_the_same_value():
    assert TP.runs([0, 1, 2, 4, 5], [3, 3, 9, 9, 9]) == [(0, 2, 3), (2, 1, 9), (4, 2, 9)]   # 第 3 天没有数据：两段 ⑨ 不接上
    assert TP.runs([0, 1, 2], [1, None, 1]) == [(0, 1, 1), (2, 1, 1)] and TP.runs([], []) == []


def test_years_position_return_and_trigger():
    cal = pd.bdate_range("2024-12-02", "2026-01-06")
    idx = cal[cal >= "2025-03-03"]                                            # 数据从 2025 年中开始：前面留空，位置仍按全年数
    cells = [9] * 5 + [3] * (len(idx) - 5)
    cf = [True, False] + [None] * (len(idx) - 2)
    ov = ["恐慌", "恐慌", ""] + [""] * (len(idx) - 5) + ["过热", "过热"]
    wa = pd.Series(np.linspace(100, 200, len(cal)), index=cal)
    rows, cols = TP.years(_o(idx, cells, cf, ov), cal, wa)
    a, b = rows
    full = int((cal.year == 2025).sum())
    assert cols == full == a["len"] and [a["y"], b["y"]] == [2025, 2026]
    assert a["pos"][0] == int(((cal.year == 2025) & (cal < "2025-03-03")).sum()) and a["cells"][0] == (a["pos"][0], 5, 9)
    assert a["ret"] == pytest.approx(wa[wa.index.year == 2025].iloc[-1] / wa[wa.index.year == 2024].iloc[-1] - 1) and a["since"] is None
    assert a["till"] is None and b["till"] == cal[-1]                          # 只有最后一年标「至」
    assert a["trig"] == {"恐慌": [(a["pos"][0], 9)], "过热": []}                # 连续几天只标第一天
    assert b["trig"]["过热"] == [(len(b["pos"]) - 2, 3)]
    assert a["sure"] == [(a["pos"][0], 1, 9)] and a["top"] == [3] and a["top_n"] == a["n"] - 5
    assert sum(n for r in rows for _, n, _ in r["cells"]) == len(idx)


@pytest.mark.parametrize("cells, wa", [([5, 5], [100.0, 101.0]), ([7, 6], [np.nan, np.nan]), ([1], [100.0])])
def test_almanac_survives_a_new_year_missing_prices_and_any_cell(cells, wa):
    """刚开年（一两天）、没有收盘价、九格里的任何一格：不崩；缺的写「—」，不当 0；一样多的两格都列。"""
    idx = pd.bdate_range("2027-01-04", periods=len(cells))
    out = _o(idx, cells)
    rows, cols = TP.years(out, idx, pd.Series(wa, index=idx))
    r = rows[0]
    h = TP._row(r, cols, cols)
    assert "nan" not in h.lower() and "None" not in h
    if np.isnan(wa[0]):
        assert r["ret"] is None and ">—</b>" in h and "%</b>" not in h
        assert r["top"] == [6, 7] and "<b>⑥⑦</b> 各 1 天" in h
    else:
        assert r["since"] == idx[0] and f"01-04 起 至 {idx[-1].strftime('%m-%d')}</small>" in h
    assert TP._month_labels(rows, cols) == ""                                    # 没有一整年的日历时不标月份


def test_cell_drawing_tells_all_nine_cells_apart():
    """九格的画法两两不同：高矮分趋势档，上沿 / 下沿的线分高温 / 低温（不只靠颜色）。"""
    assert len({re.sub(r"\bc\d\b", "", TP.glyph(c)) for c in range(1, 10)}) == 9
    for c in range(1, 10):
        g = TP.glyph(c)
        assert ('class="yc-hi"' in g) == (c in (3, 6, 9)) and ('class="yc-lo"' in g) == (c in (1, 4, 7))
        assert f'class="yc-t{2 - (c - 1) // 3}"' in g


@needs_data
def test_almanac_covers_every_day_once_and_matches_the_chart():
    """真数据：每天正好画一次，触发点的个数等于主图上的个数，读数行是截止日；整块不超过 150 KB。"""
    from mstate.config import load_params
    from mstate.site.mainchart import trigger_days
    from mstate.site.views import make_ctx
    out, ind = pd.read_parquet(DER / "daily.parquet"), pd.read_parquet(DER / "indicators.parquet")
    ctx = make_ctx(out, ind, pd.read_parquet(DER / "percentiles.parquet"), json.loads((DER / "eval.json").read_text(encoding="utf-8")),
                   json.loads((DER / "info.json").read_text(encoding="utf-8")), load_params())
    rows, cols = TP.years(ctx.o, ctx.out.index, ind["WA"])
    assert sum(r["n"] for r in rows) == len(ctx.o) == sum(n for r in rows for _, n, _ in r["cells"])
    h = TP.almanac(ctx)
    assert len(h.encode()) < 150_000
    t = trigger_days(ctx.o["override"].to_numpy(object))
    body = h[h.index('class="yc-t"'):]                                          # 图例里各有一个，不算
    assert body.count('href="#yc-pan"') == len(t["恐慌"]) and body.count('href="#yc-hot"') == len(t["过热"])
    ys = re.findall(r'role="row" data-y="(\d+)"', h)
    assert ys == sorted(ys, reverse=True) and len(ys) == len(rows) == ctx.o.index.year.nunique()
    assert f"<b>{ctx.t.date()}</b>" in h and h.count('class="yc-cur"') == 1
    # 脚本靠 data-d 把鼠标位置换成日期：位置和「全部历史里第几天」逐段对得上
    for r, d in zip(reversed(rows), re.findall(r'data-d="([^"]+)"', h)):
        k = [tuple(map(int, x.split(","))) for x in d.split(";")]
        assert [p for a, _, n in k for p in range(a, a + n)] == r["pos"] and k[0][1] == r["first"] and sum(n for _, _, n in k) == r["n"]


@pytest.mark.parametrize("cells, sure, want", [([9] * 25 + [8, 8], [], "③ / ⑨ 未确认 18 天"), ([3] * 30, [29], "③ / ⑨ 未确认 19 天"),
                                               ([9] * 5 + [8] * 20, [], ""), ([9] * 20, range(20), "")])
def test_folded_table_says_how_many_days_are_unconfirmed(cells, sure, want):
    """收起的表里有「未确认」，标题行就写几天。截止日离开 ③ ⑨ 以后，页面上别处不再写这三个字（2026-12-31 起遇到）。"""
    from types import SimpleNamespace

    from mstate.site.views import label
    from test_words import _Page
    idx = pd.bdate_range("2026-11-02", periods=len(cells))
    sem = [{3: "上行·高温", 9: "下行·高温"}[c] + ("" if i in sure else "（未确认）") if c in (3, 9) else "熊市主跌" for i, c in enumerate(cells)]
    o = _o(idx, cells, [i in sure if c in (3, 9) else None for i, c in enumerate(cells)]).assign(semantic=sem, cell_name=[label(c) for c in cells], trend=-0.9, temp=0.5, confidence=0.4, direction=None, trend_lvl=0.0, temp_lvl=1.0, repair=False)
    h = TP._folds(SimpleNamespace(o=o, ind=pd.DataFrame({"WA": 100.0, "EW": 100.0}, index=idx)))
    assert re.search(r"最近 20 个交易日(.*?)</summary>", h)[1] == (f'<span class="st-s">{want}</span>' if want else "")
    p = _Page()
    p.feed(f'<section id="timeline" class="view">{h}</section>')
    assert ("未确认" in "".join(t for _, _, t in p.texts)) == ("未确认" in "".join(t for _, vis, t in p.texts if vis)) == bool(want)


def test_year_window_summary_keeps_the_words_the_script_writes():
    """文字摘要：生成器和 docs/charts.js 的 summary() 同一套句式（指数用中证全指这一个名字）。"""
    idx = pd.bdate_range("2025-01-01", periods=30)
    o = _o(idx, [2] * 30).assign(trend_lvl=2.0, temp_lvl=1.0, repair=False)
    s = TP.window_summary(o, pd.DataFrame({"WA": np.linspace(100, 110, 30), "EW": np.linspace(50, 60, 30)}, index=idx))
    assert "中证全指到 110.0，等权全A 到 120.0" in s and "趋势 上行 30 / 走平 0 / 下行 0 天" in s
    js = (Path(__file__).resolve().parents[1] / "docs" / "charts.js").read_text(encoding="utf-8")
    assert "以区间起点 = 100 计，中证全指到 " in js
