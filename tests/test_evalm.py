"""模型验证、方法与数据（第三版 2026-12-23）：图上的位置要和旁边写的数一致；没有值不画、不报错；换成别的格、少几块评估结果，页面照样能出。"""
import copy
import dataclasses
import json
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from mstate.site import evalm_page as EP

DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")
NAN = float("nan")


@pytest.fixture(scope="module")
def ctx():
    from mstate.config import load_params
    from mstate.site.views import make_ctx
    ind, pc, out = (pd.read_parquet(DER / f"{k}.parquet") for k in ("indicators", "percentiles", "daily"))
    ev, info = (json.loads((DER / f"{k}.json").read_text(encoding="utf-8")) for k in ("eval", "info"))
    return make_ctx(out, ind, pc, ev, info, load_params())


def _val(s):
    """「+1.22%」「−0.10」「0」这类文字变成数；写着「—」或空的是 None。"""
    m = re.search(r"[+−-]?\d[\d,]*(?:\.\d+)?%?", re.sub(r"<[^>]+>", "", s))
    if not m:
        return None
    t = m.group(0).replace("−", "-").replace(",", "")
    return float(t.rstrip("%")) / (100 if t.endswith("%") else 1)


def _half(s):
    """这个数写到第几位，就允许差半个末位。"""
    t = re.search(r"\d[\d,]*(?:\.(\d+))?(%?)", re.sub(r"<[^>]+>", "", s))
    return .5 * 10 ** -len(t.group(1) or "") / (100 if t.group(2) else 1)


def _tables(html):
    """每张带图的表：[(各图的刻度 [(左边百分比, 值)], [(行名, [格 …])])]。"""
    for t in re.findall(r'<table class="vx-tb.*?</table>', html, re.S):
        axes = [[(float(x), _val(v)) for x, v in re.findall(r"<i[^>]*style=left:([\d.]+)%>(.*?)</i>", a)] for a in re.findall(r'<td class="vx-ax".*?</td>', t, re.S)]
        rows = [(n, re.findall(r'<td class="([^"]*)"[^>]*>(.*?)</td>', b, re.S)) for n, b in re.findall(r'<th scope="row">(.*?)</th>(.*?)</tr>', t, re.S)]
        yield axes, rows


def test_axis_covers_data_and_zero_sits_on_a_tick():
    for vs in ([.0762, -.0605, None, NAN], [3.1, 41.6, 69.6], [-.4, -.1], [0.0], [], [.001, .002]):
        ax = EP.axis(vs)
        assert any(abs(t) < 1e-12 for t in ax.ticks) and ax.x(ax.lo) == 0 and ax.x(ax.hi) == 100
        got = [v for v in vs if v is not None and v == v]
        assert all(ax.lo - 1e-12 <= v <= ax.hi + 1e-12 for v in got)
        assert len({EP.f_num(ax)(t) for t in ax.ticks}) == len(ax.ticks), "相邻刻度写出来不能是同一个数"
    ax = EP.axis([1, 2])
    assert "vx-" not in EP.pair(ax, NAN, None) and EP.pair(ax, 1, NAN).count("<") == 2   # 没有值：不画点；只有一端：只画那个点，不连线


@needs_data
def test_dots_sit_where_the_numbers_say(ctx):
    """带图的每一行：点的位置按表头刻度换算回去，等于同一行里写的数（前段对第一个数、后段对第二个数）。"""
    n = 0
    for axes, rows in _tables(EP.eval_page(ctx, "2026-01-01")):
        for name, cells in rows:
            k = -1
            for i, (cls, body) in enumerate(cells):
                if "vx-x" not in cls:
                    continue
                k += 1
                (x0, v0), (x1, v1) = axes[k][0], axes[k][-1]
                dots = [v0 + (float(x) - x0) / (x1 - x0) * (v1 - v0) for x in re.findall(r'<b class="vx-d[^"]*" style="left:([\d.]+)%', body)]
                nums = re.findall(r"<span>(.*?)</span>", cells[i + 1][1]) if "vx-two" in cells[i + 1][0] else [c[1] for c in cells[i + 1:i + 1 + len(dots)]]
                assert len(nums) == len(dots) and all(abs(a - _val(b)) <= _half(b) + (v1 - v0) * 2e-4 for a, b in zip(dots, nums)), (name, dots, nums)
                n += len(dots)
    assert n > 60


@needs_data
def test_pages_survive_other_markets_and_missing_results(ctx):
    base = EP.eval_page(ctx, "2026-01-01")
    assert "截止日" in base
    # 截止日换成九格里的任一格，③ ⑨ 再分确认与否
    for c in range(1, 10):
        for done in ((False, True) if c in (3, 9) else (False,)):
            o = ctx.o.copy()
            o.loc[o.index[-1], ["cell", "confirmed", "override"]] = [c, done, ""]
            x = dataclasses.replace(ctx, o=o)
            h = EP.answers(x) + EP.cells_block(x) + EP.sem_block(x)
            assert h.count("截止日属此组") == (2 if c in (3, 9) else 0), c
            assert "nan" not in re.sub(r"<[^>]+>", "", h).lower()
    # 评估里缺值、缺整块、原参数就是前段最优
    ev = copy.deepcopy(ctx.ev)
    ev["cells"]["前段"][3].update(mean20=NAN, win20=NAN, mean5=None)
    for g in ev["semantic"]:
        g.update(mean20=None, win20=None, mean5=None, days=0, episodes=0)
    ev["oos_ic"]["20"].update(ic_model=NAN, ic_base=NAN)
    ev["sensitivity"]["best_is_original"] = True
    ev.pop("trend", None)
    h = EP.eval_page(dataclasses.replace(ctx, ev=ev), "2026-01-01")
    txt = re.sub(r"<[^>]+>", " ", h)
    assert "nan" not in txt.lower() and "None" not in txt and 'id="ev-ma"' not in h and "也是前段最优" in h
    row = next(r for _, rows in _tables(h) for r in rows if r[0].startswith("④"))
    assert row[1][0][1].count("vx-d") == 1 and "vx-ln" not in row[1][0][1] and row[1][1][1] == "—"
    ev.pop("sensitivity")
    assert 'id="eval-sens"' not in EP.eval_page(dataclasses.replace(ctx, ev=ev), "2026-01-01")


@needs_data
def test_method_rulers_show_model_output(ctx):
    g, r, p = EP.rulers(ctx), ctx.r, ctx.p
    for k, v, lo, hi in (("trend", r["trend"], -1, 1), ("temp", r["temp"], 0, 1), ("conf", r["confidence"], 0, 1)):
        x, t = re.search(r'class="me-v[^"]*" style="left:([\d.]+)%">(.*?)<', g[k]).groups()
        assert abs(lo + float(x) / 100 * (hi - lo) - float(v)) < 1e-3 and abs(_val(t) - float(v)) <= 5.1e-3
    cuts = [float(x) / 100 for x in re.findall(r'class="me-ct" style="left:([\d.]+)%', g["temp"])]
    assert all(abs(a - b) < 1e-3 for a, b in zip(cuts, p["temperature"]["bands"], strict=True))
    for v in (NAN, None):   # 没有读数：不画读数牌，写明缺数据
        h = EP.gauge("趋势分", -1, 1, v, (-.33, .33), ["下行", "走平", "上行"], sign=True)
        assert "缺数据" in h and "me-v" not in h and "me-dt" not in h
