"""状态矩阵页（mstate/site/grid_page.py）：图上的位置、长度和格间的次数都能从模型输出和评估结果重算出来；缺数、换一格都不崩。"""
import copy
import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.model import CIRCLED
from mstate.site import grid_page as G

DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")


@pytest.fixture(scope="module")
def ctx():
    from mstate.config import load_params
    from mstate.site.views import make_ctx
    rd = lambda n: pd.read_parquet(DER / f"{n}.parquet")  # noqa: E731
    js = lambda n: json.loads((DER / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
    return make_ctx(rd("daily"), rd("indicators"), rd("percentiles"), js("eval"), js("info"), load_params())


@pytest.fixture(scope="module")
def html(ctx):
    return G.page(ctx, str(ctx.t.date()))


def _cell(html, c):
    return re.search(rf'<button type="button" class="mc[^>]*id="grid-c{c}".*?</button>', html, re.S).group(0)


def _md(html, c):
    return re.search(rf'<section class="md[^>]*data-cell="{c}".*?(?=<section class="md|</div></div></section>$)', html, re.S).group(0)


def test_both_signs_agrees_with_the_reversed_tag():
    from mstate.site.views import reversed_sign
    nan = float("nan")
    want = {(.01, .02): "up", (-.01, -.02): "dn", (.01, -.02): "rev", (.01, 4e-4): "flat", (0.0, -.01): "flat", (nan, .01): "na", (None, .01): "na"}
    for (x, y), k in want.items():
        assert G.both_signs(x, y) == k
        assert reversed_sign(x, y) == (k == "rev")


def test_adjacent_cells():
    pairs = {(a, b) for a in range(1, 10) for b in range(a + 1, 10) if G.adjacent(a, b)}
    assert len(pairs) == 12 and (3, 4) not in pairs and (3, 9) not in pairs and {(1, 2), (1, 4), (6, 9)} <= pairs


def test_half_path_is_the_histogram():
    p = G.half_path([0, 1, 0, 3, 0], .75, True)
    assert p == "M1 0V-33.3H2V-0.0H3V-100.0H4V0Z"            # 四天里各占 1/4、3/4；上限 75%
    assert G.half_path([0, 1, 0, 3, 0], .75, False).count("V100.0") == 1
    assert G.half_path([0, 0], .5, True) == ""                 # 一天都没有：不画，不当 0 画


@needs_data
def test_switch_counts_match_the_transition_matrix(ctx, html):
    """格间和「切出去向」里的全部历史，数法与 evaluate.transition_matrix 相同；相邻 + 不相邻 = 全部。"""
    from mstate.evaluate import transition_matrix
    n, k = G.switches(ctx.o)
    want = transition_matrix(ctx.out["cell"], (ctx.o.index[0], ctx.o.index[-1])).to_numpy()
    assert (n == want).all() and (k <= n).all()
    for s in G.SEGS:
        assert (n >= np.asarray(ctx.ev["transition"][s])).all()     # 前段、后段都在全部历史里面
    doors = re.findall(r'data-a="(\d)" data-b="(\d)"[^>]*><b[^>]*>(\d+)</b>.*?<b[^>]*>(\d+)</b></span>', html, re.S)
    assert len(doors) == 12
    for a, b, x, y in ((int(v) for v in d) for d in doors):
        assert (x, y) == (n[a - 1, b - 1], n[b - 1, a - 1])
        assert f'<th scope="row"><a href="#grid-c{b}">{CIRCLED[b - 1]}</a></th><td class="gx-br"' in _md(html, a) or not x
    jp = re.search(r'class="gx-jp">.*?</div>', html, re.S).group(0)
    near = sum(int(x) + int(y) for _, _, x, y in doors)
    assert [int(v) for v in re.findall(r"<b>(\d+)</b>", jp)][:3] == [n.sum(), near, n.sum() - near]


@needs_data
def test_cells_draw_the_evaluation_numbers(ctx, html):
    """每格：占比、三个可切换的数、均值短竖线的位置，都等于评估结果；同一把横尺。"""
    from mstate.site.fmt import pct
    from mstate.site.payload import distributions
    d = distributions(ctx)
    share = ctx.o["cell"].value_counts(normalize=True)
    a, b = ({r["cell"]: r for r in ctx.ev["cells"][s]} for s in G.SEGS)
    for c in range(1, 10):
        h = _cell(html, c)
        got = dict(re.findall(r'mv-(\w+)"><b[^>]*>([^<]+)</b>', h))
        assert got == {"share": pct(float(share.get(c, 0)), 0), "m20": pct(b[c]["mean20"], 1, True), "w20": pct(b[c]["win20"], 0), "m5": pct(b[c]["mean5"], 1, True)}
        ticks = [float(x) for x in re.findall(r'class="m" x1="([\d.]+)"', h)]
        assert ticks == [round(G.bin_x(d, r[c]["mean20"]), 2) for r in (a, b) if r[c]["mean20"] == r[c]["mean20"]]
        assert f'viewBox="0 -100 {d["n"]} 200"' in h
        assert ("前后段反向</span>" in h) == (G.both_signs(a[c]["mean20"], b[c]["mean20"]) == "rev")
        assert ("样本含经确认日" in h) == ("须确认</span>" in h) == (c in (3, 9))


@needs_data
def test_page_survives_missing_numbers_and_every_cell(ctx):
    """截止日落在九格里的任何一格、某格前段一天都没有、均值缺失：页面都能生成，缺的写「—」不画，确认与否只在 ③ ⑨ 出现。"""
    seen = set()
    for i in range(len(ctx.o) - 1, 0, -1):
        c = int(ctx.o["cell"].iloc[i])
        key = (c, bool(ctx.o["confirmed"].iloc[i]) if c in (3, 9) else None)
        if key in seen:
            continue
        seen.add(key)
        x = copy.copy(ctx)
        x.o = ctx.o.iloc[:i + 1]
        h = G.page(x, str(x.t.date()))
        assert len(re.findall(r'class="mc now[^"]*"', h)) == 1 and f'id="grid-c{c}" data-cell="{c}" role="radio"' in h
        cell = _cell(h, c)
        assert ("mc now wait" in cell) == ("未确认</span>" in cell) == (key[1] is False)
        assert h.count("回到截止日格") == 8
    assert {c for c, _ in seen} == set(range(1, 10))
    x = copy.copy(ctx)
    x.ev = copy.deepcopy(ctx.ev)
    for k in ("mean5", "median5", "win5", "mean20", "median20", "win20"):
        x.ev["cells"]["前段"][3][k] = None
        x.ev["cells"]["后段"][5][k] = float("nan")
    h = G.page(x, "2026-12-22")
    assert "缺数据</dt>" in h and "nan" not in h.lower().replace("nanum", "") and "None" not in h
    assert '前段<b>—</b>' in _cell(h, 4) and _cell(h, 4).count('class="m"') == 1
