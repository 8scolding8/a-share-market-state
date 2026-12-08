"""超跌分级（07 页）：方向统一、各级条件、并段与统计、不带未来信息、页面，以及脚本与 Python 的计算一致。"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.lib import oversold as O
from mstate.lib.evidence import target_paths
from mstate.site import oversold_view as OV
from mstate.site.views import view_header

ROOT = Path(__file__).resolve().parents[1]
DER = Path(__import__("os").environ.get("MSTATE_DATA", str(Path.home() / "data" / "a-share-market-state"))).expanduser() / "derived"
needs_lib = pytest.mark.skipif(not (DER / "lib_pct.parquet").exists(), reason="本机没有三级指标库的结果")


def _items():
    def it(code, cat, d, name=None):
        return {"code": code, "src_code": code, "l2_code": cat, "name": name or code, "direction": d}
    return [
        it("OS-01-05", "OS-01", "越低越超跌"), it("OS-01-06", "OS-01", "越低越超跌"), it("OS-01-07", "OS-01", "越低越超跌（< 0 为跌破下轨）"),
        it("OS-02-01", "OS-02", "越低越超跌"), it("OS-02-03", "OS-02", "越高越超跌"), it("OS-02-04", "OS-02", "越低越超跌"),
        it("OS-03-01", "OS-03", "越高越超跌"), it("OS-03-04", "OS-03", "越低越超跌（分化度骤降）"),
        it("OS-04-02", "OS-04", "越高越超跌"), it("OS-04-05", "OS-04", "越高放量越明显（不分涨跌；下跌日放量见 OS-04-06）"),
        it("OS-04-06", "OS-04", "越高越超跌（恐慌性放量）"),
        it("MS-01-01", "MS-01", "越高越偏多"),
    ]


def _data(n=420, seed=3):
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2020-01-01", periods=n)
    codes = [x["code"] for x in _items() if x["code"] not in ("OS-02-04",)]   # OS-02-04 没有分位
    pc = pd.DataFrame(rng.uniform(0.2, 0.8, (n, len(codes))), index=dates, columns=codes)
    pc.iloc[:30, pc.columns.get_loc("OS-03-01")] = np.nan   # 前 30 天波动类只有一个指标有分位，仍算有分位
    pc.iloc[:20, [pc.columns.get_loc("OS-03-01"), pc.columns.get_loc("OS-03-04")]] = np.nan   # 前 20 天波动类没有分位：不在计算区间内
    close = pd.DataFrame({"WA": 1000 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), "EW": 2000 * np.exp(np.cumsum(rng.normal(0, 0.012, n)))}, index=dates)
    return pc, close


def _hit(pc, day, low=(), high=()):
    for c in low:
        pc.loc[day, c] = 0.005
    for c in high:
        pc.loc[day, c] = 0.995


def test_side_reads_the_start_of_direction():
    assert O.side("越低越超跌") == "low"
    assert O.side("越高越超跌（恐慌齐跌时冲高）") == "high"
    assert O.side("越高放量越明显（不分涨跌；下跌日放量见 OS-04-06）") is None
    assert O.side("越高越偏多") is None


def test_members_and_exclusions():
    cfg = O.load_cfg()
    pc, _ = _data()
    use, skip = O.members(cfg, pc.columns, _items())
    got = {m["code"] for m in use}
    assert "MS-01-01" not in got and not ({"OS-02-04", "OS-04-05"} & got)
    why = {s["code"]: s["why"] for s in skip}
    assert "不做分位" in why["OS-02-04"] and "不分涨跌" in why["OS-04-05"]
    assert {m["code"]: m["side"] for m in use}["OS-02-03"] == "high"


def test_orientation_puts_extremes_at_the_small_end():
    cfg = O.load_cfg()
    pc, _ = _data()
    use, _ = O.members(cfg, pc.columns, _items())
    U = O.oriented(pc, use)
    assert np.allclose(U["OS-02-03"], 1 - pc["OS-02-03"]) and np.allclose(U["OS-01-05"], pc["OS-01-05"])


def test_levels_each_condition_on_its_own():
    cfg = {**O.load_cfg(), "level1_min": 2, "level2_cats": ["OS-01", "OS-02", "OS-03"], "level3_min": 5}
    k = pd.DataFrame([[0, 0, 0, 0], [2, 0, 0, 0], [1, 1, 1, 0], [0, 0, 0, 0], [1, 1, 0, 3]], columns=["OS-01", "OS-02", "OS-03", "OS-04"])
    ne = pd.Series([0, 0, 0, 5, 4])
    lv = O.levels(k, ne, cfg)
    assert lv["level"].tolist() == [0, 1, 2, 3, 1]         # 第 4 天：三级不要求先满足二级；第 5 天：情绪类 3 个也算一级
    assert lv["l2"].tolist() == [False, False, True, False, False]


def test_episodes_merge_within_gap():
    m = np.zeros(80, bool)
    m[[3, 4, 10, 31, 52, 53]] = True
    assert O.episodes(m, 20) == [(3, 10, 3), (31, 31, 1), (52, 53, 2)]   # 10 → 31 相隔 21 天，另起一段


def test_compute_counts_levels_and_no_lookahead():
    cfg = O.load_cfg()
    pc, close = _data()
    d = pc.index
    _hit(pc, d[100], low=["OS-01-05", "OS-01-06", "OS-02-01", "OS-03-04"], high=["OS-02-03", "OS-04-02"])   # 6 个进 1%
    _hit(pc, d[200], low=["OS-01-05", "OS-01-07"])                                                       # 一级
    o = O.compute(pc, close, cfg, _items())
    assert o.dates[0] == d[20]                                 # 四类都有分位的第一天
    assert int(o.n_ext().loc[d[100]]) == 6 and o.lv.loc[d[100], "level"] == 3
    assert o.lv.loc[d[200], "level"] == 1 and int(o.k[0.05].loc[d[200], "OS-01"]) == 2
    cut = O.compute(pc.loc[: d[250]], close.loc[: d[250]], cfg, _items())
    assert cut.lv.equals(o.lv.loc[: d[250]])                   # 截到某天重算，之前的级别完全相同


def test_stats_match_an_independent_calculation():
    cfg = O.load_cfg()
    pc, close = _data()
    d = pc.index
    for i in (60, 70, 150, 300):
        _hit(pc, d[i], low=["OS-01-05", "OS-01-06", "OS-01-07", "OS-02-01", "OS-03-04"])
    o = O.compute(pc, close, cfg, _items())
    s = o.st[3]
    assert [e["start"] for e in s["eps"]] == [str(d[i].date()) for i in (60, 150, 300)]   # 60、70 并成一段
    c = close["WA"].to_numpy()
    want = [c[i + 1 + 20] / c[i + 1] - 1 for i in (60, 150, 300)]
    assert np.isclose(s["by"]["WA20"]["mean"], np.mean(want)) and np.isclose(s["by"]["WA20"]["win"], np.mean(np.array(want) > 0))
    tp = target_paths(close["WA"], [60])[60]
    assert np.isclose(s["by"]["WA60"]["mae"], tp["mae"].iloc[[60, 150, 300]].mean())


def test_view_renders_and_links_only_known_cards():
    pc, close = _data()
    _hit(pc, pc.index[-1], low=["OS-01-05", "OS-01-06"])
    o = O.compute(pc, close, O.load_cfg(), _items())
    h = OV.view_oversold(o, "07", view_header, {"OS-01-05"})
    assert h.startswith('<section id="oversold" class="view"') and '<span class="vh-n">07</span>' in h
    assert 'href="#lib/OS-01-05"' in h and 'href="#lib/OS-01-06"' not in h
    assert "一级·预警" in h and "仅观察" in h and "加主仓" in h     # 框架原文
    assert 'id="ovs-ctl" hidden' in h                              # 试算器没有脚本时不出现
    p = OV.payload(o)
    assert len(p["dates"]) == len(o.dates) and all(len(s) == len(o.dates) for t in p["k"].values() for s in t)


@needs_lib
def test_real_site_order_and_numbers(tmp_path):
    from mstate.config import load_params
    from mstate.site import build_site
    from mstate.site.lib_payload import load_lib
    from mstate.site.lowfreq_view import load_lowfreq
    ind = pd.read_parquet(DER / "indicators.parquet")
    o = O.load(DER)
    build_site(tmp_path, ind, pd.read_parquet(DER / "percentiles.parquet"), pd.read_parquet(DER / "daily.parquet"),
               json.loads((DER / "eval.json").read_text(encoding="utf-8")), json.loads((DER / "info.json").read_text(encoding="utf-8")),
               load_params(), lib=load_lib(DER, ind.columns), lowfreq=load_lowfreq(DER), oversold=o)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    nav = re.findall(r'<span class="nv-n">(\d\d)</span>.*?<span class="nv-t">(.*?)</span>', html.split('<ol class="nav">')[1].split("</ol>")[0])
    assert nav[6:] == [("07", "超跌分级"), ("08", "三级指标")] + ([("09", "低频信号")] if load_lowfreq(DER) else [])
    assert html.index('id="oversold"') < html.index('id="lib"')
    assert (tmp_path / "oversold-data.js").exists()
    assert len(o.mem) == 28 and {s["code"] for s in o.skip} == {"OS-02-04", "OS-04-01", "OS-04-05"}


@needs_lib
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_matches_python(tmp_path):
    """docs/oversold.js 的计算与 Python 逐项相同：现行、x = 2、x = 8 和 2% / 10% 门槛。"""
    o = O.load(DER)
    data = tmp_path / "d.json"
    data.write_text(json.dumps(OV.payload(o), ensure_ascii=False), encoding="utf-8")
    rules = [{"x": 5, "ext": "0.01", "tail": "0.05"}, {"x": 2, "ext": "0.01", "tail": "0.05"}, {"x": 8, "ext": "0.02", "tail": "0.1"}]
    js = (f"const M=require({json.dumps(str(ROOT / 'docs' / 'oversold.js'))});const D=require({json.dumps(str(data))});"
          "const K=M.decode(D),P=M.allPaths(D);const out=" + json.dumps(rules) + ".map(r=>{const c=M.levels(D,K,r);"
          "return {lv:Array.from(c.lv),s:[1,2,3].map(k=>M.stats(D,P,c['l'+k]))}});out.push(M.baseline(D,P));"
          "process.stdout.write(JSON.stringify(out));")
    res = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    cfg = o.cfg
    for r, got in zip(rules, res):
        c2 = {**cfg, "level3_min": r["x"], "extreme_tail": float(r["ext"]), "tail": float(r["tail"])}
        lv = O.levels(o.k[float(r["tail"])], o.k[float(r["ext"])].sum(axis=1), c2)
        assert got["lv"] == lv["level"].tolist()
        for k in (1, 2, 3):
            want = O.stats(lv[f"l{k}"].to_numpy(), o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"])
            g = got["s"][k - 1]
            assert (g["days"], g["episodes"], [e["start"] for e in g["eps"]]) == (want["days"], want["episodes"], [e["start"] for e in want["eps"]])
            assert np.isclose(g["per_year"], want["per_year"])
            for key, w in want["by"].items():
                for part in ("mean", "win", "mae"):
                    for a, b in ((g["by"][key][part], w[part]), (g["by"][key]["early"][part], w["early"][part]), (g["by"][key]["late"][part], w["late"][part])):
                        # 数据文件里的收盘价取到 0.01 点，收益差在 1e-6 量级；页面显示到 0.1%
                        assert (a is None and b is None) or np.isclose(a, b, rtol=0, atol=1e-5), (r, k, key, part)
    base = res[-1]
    for key, w in o.st["base"].items():
        assert np.isclose(base[key]["mean"], w["mean"], rtol=0, atol=1e-5) and np.isclose(base[key]["late"]["mean"], w["late"]["mean"], rtol=0, atol=1e-5)
