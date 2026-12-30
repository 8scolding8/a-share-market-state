"""主图（用户 12-10 要求：01 市场总览、02 历史时间线、超跌分级三页共用、可勾选「叠加」「副图」）：勾选框的标记、触发点、数据包、静态图、页面。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from mstate.site import mainchart as MC
from mstate.site.payload import main_cols

DER = Path(__import__("os").environ.get("MSTATE_DATA", str(Path.home() / "data" / "a-share-market-state"))).expanduser() / "derived"
needs_lib = pytest.mark.skipif(not (DER / "lib_pct.parquet").exists(), reason="本机没有三级指标库的结果")


def test_trigger_days_mark_only_the_first_day_of_a_run():
    ov = ["", "恐慌", "恐慌", "", "过热", "恐慌", np.nan, "恐慌", "过热", "过热"]
    assert MC.trigger_days(ov) == {"恐慌": [1, 5, 7], "过热": [4, 8]}
    assert MC.trigger_days(["恐慌"]) == {"恐慌": [0], "过热": []}


def test_runs_merge_equal_days_and_skip_missing():
    assert MC.runs(np.array([1, 1, 0, np.nan, 0, 2, 2, 2], float)) == [(0, 1, 1), (2, 2, 0), (4, 4, 0), (5, 7, 2)]


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_lines_with_missing_days_never_reach_the_sampler_with_gaps():
    """图表库抽稀遇到没有数据的日子会画出横穿全图的斜线：两头的空日子要去掉、点上带着第几天，中间有缺口就不抽稀。"""
    js = (Path(__file__).resolve().parents[1] / "docs" / "charts.js").read_text(encoding="utf-8")
    fn = re.search(r"    function feed\(a\) \{.*?\n    \}\n", js, re.S).group(0)
    cases = "[[1,2,3],[null,null,5,6,null],[1,null,3],[null,null],[null,NaN,7]]"
    got = json.loads(subprocess.run(["node", "-e", fn + "console.log(JSON.stringify(" + cases + ".map(feed)))"],
                                    capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    assert got == [{"data": [1, 2, 3], "sampling": "lttb"}, {"data": [[2, 5], [3, 6]], "sampling": "lttb"}, {"data": [1, None, 3], "sampling": "none"},
                   {"data": [], "sampling": "lttb"}, {"data": [[2, 7]], "sampling": "lttb"}]
    assert js.count('sampling: "lttb"') == 1, "抽稀只能经过 feed() 打开"


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_span_change_and_max_drawdown():
    """选的一段：涨跌从这段第一天算到最后一天；最大回撤是从前面最高点跌得最深的那次，带起止；没有数就给空，不当成 0。"""
    js = (Path(__file__).resolve().parents[1] / "docs" / "charts.js").read_text(encoding="utf-8")
    fn = re.search(r"  function spanStat\(a, s, e\) \{.*?\n  \}\n", js, re.S).group(0)
    cases = "[[[100,120,90,130,104,117],0,5],[[100,120,90,130,104,117],3,5],[[1,2,3],0,2],[[null,100,80],0,2],[[null,null,5],0,2],[[null,null],0,1]]"
    got = json.loads(subprocess.run(["node", "-e", fn + "console.log(JSON.stringify(" + cases + ".map(x=>spanStat(...x))))"],
                                    capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    val = [(None if g["r"] is None else round(g["r"], 4), None if g["dd"] is None else round(g["dd"], 4), g["p"], g["q"]) for g in got]
    assert val == [(0.17, -0.25, 1, 2), (-0.1, -0.2, 3, 4), (2.0, 0, -1, -1), (None, -0.2, 1, 2), (None, None, -1, -1), (None, None, -1, -1)]


def test_controls_markup():
    h = MC.controls("x-ly", ["ew", "trend", "evt", "cell"], {"trend": (True, False), "cell": (False, True)}, "trend")
    assert h.startswith('<fieldset class="mc-ly ec-only" id="x-ly">') and '<legend class="sr">' in h
    boxes = re.findall(r'<input type="checkbox" data-k="(\w+)" data-m="(\w)"( checked)?>', h)
    assert boxes == [("ew", "o", ""), ("trend", "o", " checked"), ("trend", "s", ""), ("evt", "o", ""), ("evt", "s", ""), ("cell", "s", " checked")]
    assert h.count('role="group"') == 4 and 'aria-labelledby="x-ly-trend"' in h and 'id="x-ly-trend"' in h
    assert h.endswith('<p class="legend mch-lg ec-only" id="x-lg"></p>')       # 图例由脚本按勾选填（用户 12-10）
    assert "叠加：走势图的背景色（上行 / 走平 / 下行）" in h and "▲ 恐慌在线下、尖朝上" in h and "▼ 过热在线上、尖朝下" in h
    h2 = MC.controls("y", ["temp", "ovs"], {})
    assert "叠加：指数线按温度档上色" in h2 and "叠加：走势图的背景色（一级 / 二级 / 三级" in h2 and "细色带" not in h2   # 叠加都画进走势图里，不另放色带


def _oversold(idx):
    n = len(idx)
    lv = pd.DataFrame({"level": np.r_[np.zeros(n - 3), [1, 2, 3]].astype(int)}, index=idx)
    ne = pd.Series(np.r_[np.zeros(n - 3), [0, 5, 28]], index=idx)
    ov = pd.Series(np.r_[np.full(n - 2, np.nan), [0.6123456, 0.9]], index=idx)
    return SimpleNamespace(cfg={"level3_min": 5, "extreme_tail": 0.01, "overlay": {"name": "股债性价比"}}, lv=lv, mem=list(range(28)), ov=ov,
                           n_ext=lambda: ne)


def test_main_cols_align_to_the_v31_dates():
    idx = pd.bdate_range("2024-01-01", periods=10)
    ctx = SimpleNamespace(o=pd.DataFrame(index=idx[2:]))                       # 方案 v3.1 的日期轴比超跌分级短
    m = main_cols(ctx, _oversold(idx))
    assert m["ovs"]["lv"] == "00000123" and m["ovs"]["ne"] == "000000" + "5s"    # 28 → 36 进制的 s
    assert (m["ovs"]["nmax"], m["ovs"]["x"], m["ovs"]["ext"]) == (28, 5, 0.01)
    assert m["erp"] == [None] * 6 + [0.6123, 0.9] and m["erpName"] == "股债性价比"
    o = _oversold(idx)
    o.ov = None
    assert "erp" not in main_cols(ctx, o)
    assert main_cols(ctx, None) == {}
    late = SimpleNamespace(o=pd.DataFrame(index=pd.bdate_range("2023-12-28", periods=3)))   # 超跌分级还没有读数的日子写「-」
    assert main_cols(late, _oversold(idx))["ovs"]["lv"] == "--0"


def test_static_svg():
    idx = pd.bdate_range("2023-01-02", periods=400)
    o = pd.DataFrame({"trend_lvl": np.r_[np.full(150, 2), np.full(100, 1), np.full(150, 0)],
                      "override": [""] * 400}, index=idx)
    o.iloc[[10, 11, 12, 300], o.columns.get_loc("override")] = ["过热", "过热", "", "恐慌"]
    ind = pd.DataFrame({"WA": 4000 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, 400)))}, index=idx)
    svg = MC.static_svg(SimpleNamespace(o=o, ind=ind), n=300)                   # 只画最后 300 天
    assert svg.startswith('<svg class="mcs"') and 'role="img"' in svg
    assert [svg.count(f'class="mcs-t{k}"') for k in (2, 1, 0)] == [1, 1, 1]     # 三段趋势档各一块
    assert svg.count('class="mcs-pan"') == 1 and svg.count('class="mcs-hot"') == 0   # 最后 300 天里只有一次恐慌（过热在前 100 天）
    assert re.search(r'class="mcs-pan" d="M[\d.]+ [\d.]+h12l-6 -11z"', svg)        # 恐慌 ▲：底边在下、尖朝上（用户 12-10）
    assert "恐慌（1 次）和过热（0 次）" in svg and "2024" in svg


@needs_lib
def test_real_site_has_the_three_main_charts(tmp_path):
    from mstate.config import load_params
    from mstate.lib import oversold as O
    from mstate.site import build_site
    from mstate.site.lib_payload import load_lib
    from mstate.site.lowfreq_view import load_lowfreq
    ind = pd.read_parquet(DER / "indicators.parquet")
    o = O.load(DER)
    build_site(tmp_path, ind, pd.read_parquet(DER / "percentiles.parquet"), pd.read_parquet(DER / "daily.parquet"),
               json.loads((DER / "eval.json").read_text(encoding="utf-8")), json.loads((DER / "info.json").read_text(encoding="utf-8")),
               load_params(), lib=load_lib(DER, ind.columns), lowfreq=load_lowfreq(DER), oversold=o)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")

    def checked(pid):
        f = re.search(rf'<fieldset class="mc-ly ec-only" id="{pid}">(.*?)</fieldset>', html, re.S).group(1)
        return [k + m for k, m, c in re.findall(r'data-k="(\w+)" data-m="(\w)"( checked)?>', f) if c], re.findall(r'data-k="(\w+)" data-m="(\w)"', f)

    on, allb = checked("ovm-ly")   # 01：默认叠加趋势档背景和恐慌 / 过热触发点
    assert on == ["trendo", "evto"] and {k for k, _ in allb} == {"ew", "trend", "temp", "evt", "ovs", "erp"}
    on, allb = checked("tlx-ly")   # 02：与改版前画的内容对应
    assert on == ["ewo", "trendo", "temps", "evto", "cells"] and ("cell", "s") in allb
    on, allb = checked("ovs-ly")   # 超跌分级页：超跌分级背景 + 副图，股债性价比叠加
    assert on == ["ovso", "ovss", "erpo"]
    assert html.index('id="ovm-ly"') < html.index('id="ovm-lg"') < html.index('id="ovm-chart"') < html.index('class="mcs"')
    assert 'id="tlx-lg"' in html and 'id="ovs-lg"' in html                    # 三页都有按勾选列的图例
    assert html.index('id="today"') < html.index('id="ovm-chart"') < html.index('id="timeline"')
    # 放大（用户 12-24）：三页的主图各一个按钮，指向的那一块真的在页面上，图也在那一块里
    assert re.findall(r'data-full="([\w-]+)"', html) == ["ovm-pane", "timeline", "ovs-hist"]
    for t, c in (("ovm-pane", "ovm-chart"), ("timeline", "tlx-chart"), ("ovs-hist", "ovs-mc")):
        assert html.count(f'id="{t}"') == 1 and html.index(f'id="{t}"') < html.index(f'data-full="{t}"') < html.index(f'id="{c}"')
    assert 'id="i-expand"' in html and 'id="i-shrink"' in html
    js = (tmp_path / "chart-data.js").read_text(encoding="utf-8")
    M = json.loads(js[len("window.__MS="):-2])
    n = len(json.loads(re.search(r'<script id="hover-data" type="application/json">(.*?)</script>', html, re.S).group(1))["date"])
    assert len(M["ovs"]["lv"]) == n and len(M["ovs"]["ne"]) == n and len(M["erp"]) == n
    assert set(M["ovs"]["lv"]) <= set("0123-") and M["ovs"]["nmax"] == len(o.mem)
    assert M["ovs"]["lv"][-1] == str(int(o.lv["level"].iloc[-1]))   # 截止日的级别与超跌分级页相同
    assert M["ovs"]["names"] == {"1": "一级·预警", "2": "二级·共振超跌", "3": "三级·极端+确认"}   # 图例里的级别名同超跌分级页
