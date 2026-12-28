"""指标拆解页（第三版 2026-12-23）：点、横线、门槛画的位置和模型的数对得上；缺数据不画点、不当 0；别的页链过来的锚点都在。
取真实结果的几个不同日子（过热触发、恐慌触发、常温走平、没有期权 IV），再造一天几项缺数据的。"""
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from mstate.model import TEMP_ITEMS, trend_sub_names
from mstate.site import subitems_page as SP
from mstate.site.fmt import isnan
from mstate.site.logic import Leaf, Rule

DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")
NAN = float("nan")


def _left(h, cls):
    return [float(x) for x in re.findall(rf'<{cls} style="left:(-?[\d.]+)%', h)]


def test_ruler_draws_what_the_condition_compares():
    h = SP.ruler(Rule(0, 1, .85, (.623,)))
    assert _left(h, "b") == [62.3] and _left(h, 'i class="si-g"') == [85.0]
    assert 'class="si-z" style="left:85.00%;width:15.00%"' in h and 'class="si-d" style="left:62.30%;width:22.70%"' in h
    h = SP.ruler(Rule(-.2, .2, 0, (-.05, -.1), False, ("−20%", "+20%")))   # 小于门槛满足、两条线一起看：横线画到远的那个
    assert _left(h, "b") == [37.5, 25.0] and 'class="si-z" style="left:0.00%;width:50.00%"' in h and 'class="si-d" style="left:25.00%;width:25.00%"' in h
    assert "−20%" in h and "+20%" in h
    assert _left(SP.ruler(Rule(0, 1, .9, (1.2,))), "b") == [100.0]      # 越界停在尺的一端
    for now in ((NAN,), (NAN, .3)):                                    # 缺一个就不画点：斜纹
        h = SP.ruler(Rule(0, 1, .9, now))
        assert "si-r na" in h and "<b" not in h
    assert "si-p0" not in SP.ruler(Rule(0, 1, .7, (.8,), False, since=(NAN, .9)))


def test_drift_skips_missing_and_ties():
    ctx = SimpleNamespace(r={"a": .9, "b": NAN, "c": .1, "d": .502, "e": .7})
    items = [dict(k=k, name=k.upper()) for k in "abcde"]
    assert SP.drift(ctx, items, SimpleNamespace(mean=.5)) == (["A", "E"], ["C"])
    assert SP.drift(SimpleNamespace(r={"a": -1.0, "b": -1.0}), items[:2], SimpleNamespace(mean=-1.0)) == ([], [])


@pytest.fixture(scope="module")
def frames():
    from mstate.config import load_params
    rd = lambda n: pd.read_parquet(DER / f"{n}.parquet")  # noqa: E731
    js = lambda n: json.loads((DER / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
    return rd("indicators"), rd("percentiles"), rd("daily"), js("eval"), js("info"), load_params()


def _ctx(frames, day):
    from mstate.site.views import make_ctx
    ind, pc, out, ev, info, p = frames
    o = out.dropna(subset=["cell"])
    pick = {"last": o.index[-1:], "缺": o.index[-1:], "过热": o.index[o["override"] == "过热"], "恐慌": o.index[o["override"] == "恐慌"],
            "常温走平": o.index[o["cell"] == 5], "没有IV": o.index[o["iv"].isna()]}[day]
    if not len(pick):
        pytest.skip(f"历史上没有「{day}」的日子")
    t = pick[-1]
    ind, pc, out = (x.loc[:t].copy() for x in (ind, pc, out))
    if day == "缺":
        out.loc[t, ["rv", "senti"]] = np.nan
        pc.loc[t, ["MS-27-01", "OS-04-03"]] = np.nan
        ind.loc[t, ["OS-01-09", "OS-04-03", "MS-08-03"]] = np.nan
    return make_ctx(out, ind, pc, ev, info, p)


@needs_data
@pytest.mark.parametrize("day", ["last", "过热", "恐慌", "常温走平", "没有IV", "缺"])
def test_page_matches_the_model_on_any_day(frames, day):
    from mstate.site.home import due
    from mstate.site.views import WARN_HREF, confirm_groups
    ctx = _ctx(frames, day)
    h = SP.view(ctx, str(ctx.t.date()))
    assert "nan" not in h.lower().replace("lnan", "")
    # A / B：每个子项的点画在自己的打分上，缺的画斜纹；平均分就是有数的子项的平均
    for dim, keys in (("trend", trend_sub_names(ctx.p)), ("temp", TEMP_ITEMS)):
        ax = SP.Axis(ctx, dim)
        sec = h[h.index(f'<section id="subitems-{dim}"'):]
        sec = sec[: sec.index("</section>")]
        v = [float(ctx.r[k]) for k in keys]
        ok = [x for x in v if not isnan(x)]
        assert _left(sec, "b") == [round(ax.pos(x), 2) for x in ok] and sec.count("si-t na") == len(v) - len(ok)
        assert f"--m:{ax.pos(ax.mean):.2f}%" in sec and f"<b>{ax.total(ax.mean)}</b>" in sec
        if day != "缺":
            assert abs(sum(ok) / len(ok) - ax.mean) < 1e-9
    # 分数越了线、档还没换：几天、指向哪一档，和总览换档进度的环同一个数、同一种说法；没有越线的那个分数不写
    want = [f"{x}，{y}" for x, y in re.findall(r'data-tip="([^"]+)" data-tipv="(指向[^"]+)"', due(ctx))]
    assert re.findall(r"<dt>换档</dt><dd><span>([^<]+)</span></dd>", h) == want and "候选" not in h
    if day == "last":
        assert len(want) == (int(ctx.r["trend_cnt"]) > 0) + (int(ctx.r["temp_cnt"]) > 0)
    # C：每条的尺和判定同向（点在满足的那一侧，当且仅当判定为满足）
    def leaves(n):
        for x in n.items:
            yield from ([x] if isinstance(x, Leaf) else leaves(x))
    for g in confirm_groups(ctx):
        for x in leaves(g["node"]):
            if x.rule is None:
                continue
            assert x.rule.lo < x.rule.hi and x.rule.lo <= x.rule.thr <= x.rule.hi, x.label
            if x.ok is None:
                assert "si-r na" in SP.ruler(x.rule), x.label
                continue
            side = all((v > x.rule.thr) if x.rule.above else (v < x.rule.thr) for v in x.rule.now)
            if x.rule.since:
                side = side and x.rule.since[0] > x.rule.since[1]
            assert side == x.ok, x.label
    # 总览的预警和条件链到这里的锚点；其余页链过来的四个分区
    ids = set(re.findall(r'\bid="([^"]+)"', h))
    assert {a[1:] for _, a in WARN_HREF} | {"subitems", "subitems-trend", "subitems-temp", "subitems-confirm", "si-iv"} | {f"cg-{k}" for k in ("hot_ovr", "hot_cf", "pan_ovr", "pan_aux", "repair")} <= ids
    assert len(re.findall(r'\bid="', h)) == len(ids)   # 同一个指标在几组里都用到，锚点不重名
    # 防误读的标签看得见
    assert h.count("口径待确认</a>") == 3 and ("缺数据</em>" in h) == (day in ("缺", "没有IV"))
