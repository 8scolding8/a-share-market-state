"""超跌分级页：方向统一、各级条件、并段与统计、不带未来信息、页面，以及脚本与 Python 的计算一致。"""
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
from mstate.site import oversold_page as P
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
    h = OV.view_oversold(o, "", view_header, {"OS-01-05"})
    assert h.startswith('<section id="oversold" class="view"') and 'class="vh-n"' not in h   # 用户 12-09 分四块：超跌分级一块不编号
    assert 'href="#lib/OS-01-05"' in h and 'href="#lib/OS-01-06"' not in h
    assert "一级·预警" in h and "仅观察" in h and "加主仓" in h     # 框架原文
    assert 'id="ovs-ctl" hidden' in h                              # 试算器没有脚本时不出现
    assert f'id="ovs-rg" data-def="{OV.RANGE0}" hidden' in h        # 区间按钮也是开脚本后才出现，静态内容停在默认区间
    assert 'data-r="5y" aria-pressed="true">近 5 年<' in h and h.count('aria-pressed="true">近') == 1
    assert f'data-n="{len(o.dates)}" data-i0="{OV.win_start(o.dates, OV.RANGE0)}"' in h
    p = OV.payload(o)
    assert len(p["dates"]) == len(o.dates) and all(len(s) == len(o.dates) for t in p["k"].values() for s in t)
    assert p["cfg"]["xs"] == O.load_cfg()["calc"]["level3_min"]
    assert o.ov is None and p["ov"] is None and "ovs-ov" not in h and "右侧刻度" not in h   # 没有叠加曲线的数据：不画


def test_overlay_on_the_price_chart():
    """叠加曲线（12-10 会议要求叠加股债性价比）：只对齐、不向后填；没有值的日子断开；0–100% 对应价格图的下沿到上沿；
    读数行写当天的值，当天没有值时写之前最近一天的值并注明日期，之前都没有值时不写。"""
    pc, close = _data()
    d = pc.index
    ov = pd.Series(np.linspace(0.1, 0.9, 200), index=d[100:300])
    ov.iloc[50:60] = np.nan
    o = O.compute(pc, close, O.load_cfg(), _items(), ov=ov)
    assert o.ov.index.equals(o.dates) and int(o.ov.notna().sum()) == 190 and o.ov.loc[: d[99]].isna().all() and o.ov.loc[d[300]:].isna().all()
    assert O.compute(pc, close, O.load_cfg(), _items(), ov=ov * np.nan).ov is None
    assert OV.overlay([np.nan, 0.0, 1.0, np.nan, 0.5, 1.4], 6) == (
        f"M{OV._x(1, 6):.1f} {OV.PB:.1f}L{OV._x(2, 6):.1f} {OV.BT:.1f}M{OV._x(4, 6):.1f} {(OV.BT + OV.PB) / 2:.1f}L{OV._x(5, 6):.1f} {OV.BT:.1f}")
    svg = OV._chart(o, OV.window(o, "all"))
    assert re.search(r'class="ovs-ov" d="([^"]*)"', svg).group(1).count("M") == 2   # 中间 10 天没有值：断成两段
    assert svg.index('class="ovs-ov"') < svg.index('class="ovs-px"')                  # 画在价格线下面
    assert [t for t in re.findall(r'class="ovs-yr"[^>]*>([^<]*)<', svg)] == ["0%", "50%", "100%"]
    def rd(i):   # 读数是 dl（一项一行）：去掉标签再比，看到的仍是「名字 值（截至 日期）」；读屏用的逗号换成「 · 」，每项到哪里为止也查得到
        return re.sub(r"<[^>]+>", "", OV._readout(o, i).replace('<span class="sr">，</span>', " · "))
    h = OV.view_oversold(o, "", view_header)
    assert "股债性价比（右侧刻度 0–100%）" in h and "股债性价比（右侧刻度）" in h and "12-10 会议要求" in h
    i_last, i_on, i_before = len(o.dates) - 1, int(o.dates.get_loc(d[200])), int(o.dates.get_loc(d[50]))
    assert f"股债性价比 {OV.pct(0.9, 1)}（截至 {d[299].date()}） · " in rd(i_last)
    assert f"股债性价比 {OV.pct(float(ov[d[200]]), 1)} · " in rd(i_on)
    gap = int(o.dates.get_loc(d[155]))                                               # 缺口里的一天：写缺口前最后一天
    assert f"（截至 {d[149].date()}） · " in rd(gap)
    assert "股债性价比" not in rd(i_before)
    p = OV.payload(o)
    assert p["ov"]["name"] == "股债性价比" and len(p["ov"]["v"]) == len(o.dates) and sum(v is not None for v in p["ov"]["v"]) == 190


def test_win_start_rules():
    d = pd.bdate_range("2019-01-01", "2024-02-29")                 # 最后一天是闰日
    first = {r: d[OV.win_start(d, r)] for r, _ in OV.RANGES}
    assert OV.win_start(d, "all") == 0 and OV.win_start(d, "10y") == 0   # 往前推到数据开始以前：从第一天起
    assert first["ytd"] == pd.Timestamp("2024-01-01")
    assert first["1y"] == pd.Timestamp("2023-03-01")               # 推到 2023-02-28（那年没有 29 日），取之后的交易日
    assert first["3y"] == pd.Timestamp("2021-03-01")               # 2021-02-28 是周日
    assert first["5y"] == pd.Timestamp("2019-03-01")
    cfg = O.load_cfg()                                             # oos_split 2021-12-31：前一年或更早开始才分前后两段
    assert OV.has_early(cfg, "2020-12-31") and not OV.has_early(cfg, "2021-01-04")


def test_x_ticks_by_year_or_month():
    d = pd.bdate_range("2020-01-01", periods=420)                  # 约 1.6 年：按月
    lab = [t for _, t in OV.x_ticks(d, 0)]
    assert lab[0] == "2月" and "2021" in lab and "2020" not in lab  # 第一天不标；1 月标年份
    i0 = int(d.searchsorted(pd.Timestamp("2020-03-10")))
    assert OV.x_ticks(d, i0)[0][1] == "4月"                         # 区间第一天不在月初：不标
    y = pd.bdate_range("2004-03-16", "2026-12-01")                 # 超过 730 天：按年
    t = OV.x_ticks(y, 0)
    assert t[0][1] == "2005" and t[-1][1] == "2026" and len(t) == 22
    j = int(y.searchsorted(pd.Timestamp("2021-12-02")))
    assert [x for _, x in OV.x_ticks(y, j)] == ["2022", "2023", "2024", "2025", "2026"]


def test_stats_in_a_window():
    """区间：段仍按全部历史并，只算区间内开始的段；天数只数区间内；平时只取区间内。"""
    cfg = O.load_cfg()
    pc, close = _data()
    d = pc.index
    for i in (60, 70, 150, 300, 310):
        _hit(pc, d[i], low=["OS-01-05", "OS-01-06", "OS-01-07", "OS-02-01", "OS-03-04"])
    o = O.compute(pc, close, cfg, _items())
    m = o.lv["l3"].to_numpy()
    i0 = int(o.dates.get_loc(d[65]))                               # 60–70 那段从区间起点以前开始：不算
    s = O.stats(m, o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"], i0)
    assert [e["start"] for e in s["eps"]] == [str(d[150].date()), str(d[300].date())]
    assert s["days"] == 4 and o.st[3]["days"] == 5 and o.st[3]["episodes"] == 3
    assert np.isclose(s["per_year"], 2 / ((o.dates[-1] - o.dates[i0]).days / 365.25))
    c = close["WA"].to_numpy()
    assert np.isclose(s["by"]["WA20"]["mean"], np.mean([c[i + 21] / c[i + 1] - 1 for i in (150, 300)]))
    b = O.baseline(o.paths, o.dates, cfg["oos_split"], i0)
    f = o.paths[("WA", 20)]["fwd"].to_numpy()[i0:]
    assert np.isclose(b["WA20"]["mean"], np.nanmean(f)) and b["WA20"]["n"] == int(np.isfinite(f).sum())
    assert O.stats(m, o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"], 0) == o.st[3]   # start = 0 与原来相同
    w = OV.window(o, "all")
    assert w["i0"] == 0 and w["st"][3] == o.st[3] and w["base"] == o.st["base"]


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
    nav = html.split('<ul class="nav">')[1].split("</nav>")[0]
    views = re.findall(r'data-view="(\w+)"', nav)
    assert views[:2] == ["today", "timeline"] and views[2:] == ["oversold", "lib"] + (["lowfreq"] if load_lowfreq(DER) else [])   # 市场状态之后（03 的四页在正文顶上的页签里）：超跌分级在三级指标前面（用户 12-08）
    assert re.findall(r'<i class="nv-n">(\d\d)</i>', nav) == ["01", "02", "03"]   # 只编市场状态里的 01–03（用户 12-09）
    assert html.index('id="oversold"') < html.index('id="lib"')
    assert (tmp_path / "oversold-data.js").exists()
    assert len(o.mem) == 28 and {s["code"] for s in o.skip} == {"OS-02-04", "OS-04-01", "OS-04-05"}


@needs_lib
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_matches_python(tmp_path):
    """docs/oversold.js 的计算与 Python 逐项相同：现行、x = 2、x = 8 和 2% / 10% 门槛，各在全部、近 5 年、今年以来三个区间。"""
    o = O.load(DER)
    data = tmp_path / "d.json"
    data.write_text(json.dumps(OV.payload(o), ensure_ascii=False), encoding="utf-8")
    rules = [{"x": 5, "ext": "0.01", "tail": "0.05"}, {"x": 2, "ext": "0.01", "tail": "0.05"}, {"x": 8, "ext": "0.02", "tail": "0.1"}]
    wins = ["all", "5y", "ytd"]
    js = (f"const M=require({json.dumps(str(ROOT / 'docs' / 'oversold.js'))});const D=require({json.dumps(str(data))});"
          "const K=M.decode(D),P=M.allPaths(D);const W=" + json.dumps(wins) + ".map(r=>M.winStart(D,r));const out=" + json.dumps(rules) +
          ".map(r=>{const c=M.levels(D,K,r);return {lv:Array.from(c.lv),s:W.map(s0=>[1,2,3].map(k=>M.stats(D,P,c['l'+k],s0)))}});"
          "process.stdout.write(JSON.stringify({W,out,base:W.map(s0=>M.baseline(D,P,s0))}));")
    res = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    cfg = o.cfg
    starts = [OV.win_start(o.dates, r) for r in wins]
    assert res["W"] == starts
    for r, got in zip(rules, res["out"]):
        c2 = {**cfg, "level3_min": r["x"], "extreme_tail": float(r["ext"]), "tail": float(r["tail"])}
        lv = O.levels(o.k[float(r["tail"])], o.k[float(r["ext"])].sum(axis=1), c2)
        assert got["lv"] == lv["level"].tolist()
        for s0, gs in zip(starts, got["s"]):
            for k in (1, 2, 3):
                want = O.stats(lv[f"l{k}"].to_numpy(), o.paths, o.dates, cfg["episode_gap"], cfg["oos_split"], s0)
                g = gs[k - 1]
                assert (g["days"], g["episodes"], [e["start"] for e in g["eps"]]) == (want["days"], want["episodes"], [e["start"] for e in want["eps"]])
                assert (g["per_year"] is None and want["per_year"] is None) or np.isclose(g["per_year"], want["per_year"])
                for key, w in want["by"].items():
                    for part in ("mean", "win", "mae"):
                        for a, b in ((g["by"][key][part], w[part]), (g["by"][key]["early"][part], w["early"][part]), (g["by"][key]["late"][part], w["late"][part])):
                            # 数据文件里的收盘价取到 0.01 点，收益差在 1e-6 量级；页面显示到 0.1%
                            assert (a is None and b is None) or np.isclose(a, b, rtol=0, atol=1e-5), (r, s0, k, key, part)
    for s0, base in zip(starts, res["base"]):
        for key, w in O.baseline(o.paths, o.dates, cfg["oos_split"], s0).items():
            for part in ("mean", "win"):
                for a, b in ((base[key][part], w[part]), (base[key]["early"][part], w["early"][part]), (base[key]["late"][part], w["late"][part])):
                    assert (a is None and b is None) or np.isclose(a, b, rtol=0, atol=1e-5), (s0, key, part)


@needs_lib
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_stats_in_a_custom_period(tmp_path):
    """自定义时间段（用户 12-10）：脚本的 stats / baseline 多一个区间最后一天 e1。只留 s0 … e1 里开始的段（段仍按全部历史并），天数只数 s0 … e1，
    每年段数按 s0 … e1 的长度算，「平时」只取 s0 … e1；段的之后 20 / 60 日照常可以越过 e1。不给 e1 时与原来相同（上面的对账）。"""
    o = O.load(DER)
    cfg = o.cfg
    data = tmp_path / "d.json"
    data.write_text(json.dumps(OV.payload(o), ensure_ascii=False), encoding="utf-8")
    d = o.dates
    s0, e1 = int(d.searchsorted(pd.Timestamp("2015-06-01"))), int(d.searchsorted(pd.Timestamp("2019-01-31"), side="right")) - 1
    js = (f"const M=require({json.dumps(str(ROOT / 'docs' / 'oversold.js'))});const D=require({json.dumps(str(data))});"
          "const K=M.decode(D),P=M.allPaths(D),c=M.levels(D,K,{tail:String(D.cfg.tail),ext:String(D.cfg.ext),x:D.cfg.x});"
          f"process.stdout.write(JSON.stringify({{s:[1,2,3].map(k=>M.stats(D,P,c['l'+k],{s0},{e1})),b:M.baseline(D,P,{s0},{e1})}}));")
    res = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    for k, got in zip((1, 2, 3), res["s"]):
        m = o.lv[f"l{k}"].to_numpy()
        eps = [e for e in O.episodes(m, cfg["episode_gap"]) if s0 <= e[0] <= e1]
        assert got["days"] == int(m[s0:e1 + 1].sum()) and got["episodes"] == len(eps), k
        assert [e["start"] for e in got["eps"]] == [str(d[e[0]].date()) for e in eps]
        assert np.isclose(got["per_year"], len(eps) / ((d[e1] - d[s0]).days / 365.25))
        f = o.paths[("WA", 20)]["fwd"].to_numpy()
        want = np.nanmean([f[e[0]] for e in eps]) if eps else None
        assert (want is None and got["by"]["WA20"]["mean"] is None) or np.isclose(got["by"]["WA20"]["mean"], want, atol=1e-5)
    f = o.paths[("WA", 20)]["fwd"].to_numpy()[s0:e1 + 1]
    assert res["b"]["WA20"]["n"] == int(np.isfinite(f).sum()) and np.isclose(res["b"]["WA20"]["mean"], np.nanmean(f), atol=1e-5)


def _nums(s: str) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", s)]


@needs_lib
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_chart_matches_python(tmp_path):
    """每个区间：脚本画的底色、竖线、价格线、纵横刻度与生成器写进 HTML 的同一张图相同（坐标差 ≤ 0.1，来自收盘价取到 0.01 点和末位舍入）。"""
    o = O.load(DER)
    data = tmp_path / "d.json"
    data.write_text(json.dumps(OV.payload(o), ensure_ascii=False), encoding="utf-8")
    g = {"l": OV.L, "r": OV.R, "bt": OV.BT, "pb": OV.PB, "nt": OV.NT, "nb": OV.NB, "ax": OV.AX, "nmax": len(o.mem)}
    keys = [k for k, _ in OV.RANGES]
    js = (f"const M=require({json.dumps(str(ROOT / 'docs' / 'oversold.js'))});const D=require({json.dumps(str(data))});const G={json.dumps(g)};"
          "const K=M.decode(D),c=M.levels(D,K,{tail:String(D.cfg.tail),ext:String(D.cfg.ext),x:D.cfg.x});const out={};"
          f"for(const r of {json.dumps(keys)}){{const i0=M.winStart(D,r),g=Object.assign({{}},G,{{i0,w:D.dates.length-i0}}),p=M.price(g,D.close.WA);"
          "out[r]={i0,early:M.hasEarly(D,D.dates[i0]),bands:M.bands(g,c.lv),bars:M.bars(g,c.ne),pts:p.pts,yt:p.yt,xt:M.xTicks(g,D.dates),"
          "ov:D.ov?M.overlay(g,D.ov.v):''};}"
          "process.stdout.write(JSON.stringify(out));")
    res = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    assert (o.ov is not None) == (o.cfg.get("overlay") is not None)   # 真数据里有股债性价比：叠加曲线要画出来
    for r in keys:
        w = OV.window(o, r)
        svg = OV._chart(o, w)
        got = res[r]
        assert (got["i0"], got["early"]) == (w["i0"], w["early"]), r
        m = re.search(r'class="ovs-ov" d="([^"]*)"', svg)
        want = {"bands": re.search(r'<g class="ovs-bands">(.*?)</g>', svg).group(1), "yt": re.search(r'<g class="ovs-ty">(.*?)</g>', svg).group(1),
                "xt": re.search(r'<g class="ovs-tx">(.*?)</g>', svg).group(1), "pts": re.search(r'class="ovs-px" points="([^"]*)"', svg).group(1),
                "bars": re.search(r'class="ovs-n1" d="([^"]*)"', svg).group(1), "ov": m.group(1) if m else ""}
        for k, v in want.items():
            a, b = _nums(got[k]), _nums(v)
            assert len(a) == len(b) and np.allclose(a, b, rtol=0, atol=0.1 + 1e-9), (r, k, len(a), len(b))
        assert re.sub(r"[\d.]+", "", got["xt"]) == re.sub(r"[\d.]+", "", want["xt"]), r   # 刻度的写法（年份、「M月」）相同


# ---------------------------------------------------------------- 第三版的画法（mstate/site/oversold_page.py）
def _rows(html: str) -> list[str]:
    return re.findall(r'<td class="ovs-rt">(.*?)</td>', html, re.S)


def test_ruler_dots_sit_where_the_data_says():
    """分位尺：每个指标一个点，位置由分位算出（0–5% 放大到 ZONE 宽）；统一方向后进 5% 的变黄、写名字，进 1% 的加圈。"""
    t = 0.05
    assert [round(P.rx(q, t), 6) for q in (0, t, 1, -0.2, 1.3)] == [0, round(P.ZONE * 100, 6), 100, 0, 100]
    assert np.all(np.diff([P.rx(q, t) for q in np.linspace(0, 1, 201)]) > 0)          # 越大越靠右，过门槛处不折回
    pc, close = _data()
    day = pc.index[-1]
    _hit(pc, day, low=["OS-01-05"], high=["OS-02-03"])                               # 0.005 与 1 − 0.995：两个方向都进 1%
    pc.loc[day, "OS-01-06"] = 0.03                                                   # 只进 5%
    o = O.compute(pc, close, O.load_cfg(), _items())
    u = o.U.iloc[-1]
    rows = _rows(P.matrix(o))
    assert len(rows) == len(o.cats) + 1                                              # 每类一行，加合计
    for c, h in zip(o.cats, rows):
        want = sorted(float(u[m["code"]]) for m in o.mem if m["cat"] == c)
        dots = re.findall(r'class="ovs-dot([^"]*)" style="left:([\d.]+)%', h)
        assert np.allclose(sorted(float(x) for _, x in dots), [P.rx(v, t) for v in want], atol=0.006), c
        assert sum("hot" in k for k, _ in dots) == int(o.k[t][c].iloc[-1]) and sum("ex" in k.split() for k, _ in dots) == int(o.k[0.01][c].iloc[-1]), c
        assert h.count('class="ovs-fl"') == sum(v <= t for v in want), c
    assert [int(o.k[t][c].iloc[-1]) for c in o.cats] == [2, 1, 0, 0]


def test_ruler_with_no_hits_or_missing_values():
    """一个都没进、整类没有值、一类进了很多个：不崩；没有值的写「缺数据」，不当 0 画成点。"""
    pc, close = _data()
    o = O.compute(pc, close, O.load_cfg(), _items())
    n = len(o.mem)
    h = P.matrix(o) + P.matrix_section(o) + P.all_list(o) + P.answer(o) + P.ladder(o)
    assert "未到一级" in P.answer(o) and "ovs-fl" not in h and "ovs-dot hot" not in h and "缺数据" not in h
    assert '<b class="">0</b> 个' in P.matrix_section(o)
    cat = o.cats[2]
    gone = [m["code"] for m in o.mem if m["cat"] == cat]
    o.U.loc[o.U.index[-1], gone] = np.nan
    row = _rows(P.matrix(o))[2]
    assert "ovs-dot" not in row and "缺数据" in row and "nan" not in row.lower()
    assert P.matrix(o).count("ovs-dot") == n - len(gone)
    assert P.all_list(o).count("<b>—</b>") == len(gone)
    many = [(0.001 * i, {"code": f"X{i}", "name": f"名{i}"}) for i in range(60)]
    r = P._row_plot(many, 0.05, 0.01, ())
    assert r.count("ovs-dot") == 60 and r.count('class="ovs-fl"') == P.N_FLAG and f"另 {51 - P.N_FLAG} 个" in r
    none = {h: {"mean": None, "win": None, "n": 0} for h in (20, 60)}                 # 还没有满期的段，平时也没有：只写「—」，不画点
    q = P.perf([("一级", "条件", none)], none, [20, 60])
    assert "—" in q and "<b style=" not in q and "平时 " not in q and "nan" not in q.lower()


@needs_lib
@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_draws_the_same_performance_chart():
    """「之后表现」：同一批数交给脚本和生成器，画出来的 HTML 一字不差（各区间、两个标的，另加没有满期的段、恰好一半的舍入）。"""
    o = O.load(DER)
    hs = [o.cfg["horizons"][0], o.cfg["horizons"][-1]]
    part = lambda d: {k: d[k] for k in ("mean", "win", "n")}  # noqa: E731
    cases = []
    for r, _ in OV.RANGES:
        w = OV.window(o, r)
        for t in o.cfg["targets"]:
            pick = lambda by: {h: part(by[f"{t}{h}"]) for h in hs}  # noqa: E731, B023
            cases.append(([[OV.lv_name(o.cfg, k), OV.cond_short(o.cfg, k), pick(w["st"][k]["by"])] for k in (1, 2, 3)], pick(w["base"])))
    none, half = {"mean": None, "win": None, "n": 0}, {"mean": -0.0625, "win": 0.625, "n": 8}
    cases += [([["<甲>", "a & b", {h: d for h in hs}]], {h: b for h in hs}) for d in (none, half) for b in (none, half)]
    pcts = [(k / 8, d) for k in range(-9, 10) for d in (0, 1)] + [(k / 800, d) for k in range(-9, 10) for d in (0, 1)]
    js = (f"const M=require({json.dumps(str(ROOT / 'docs' / 'oversold.js'))});const I=JSON.parse(require('fs').readFileSync(0,'utf8'));"
          "process.stdout.write(JSON.stringify({h:I.c.map(c=>M.perf(c[0],c[1],I.hs,I.few)),p:I.p.map(a=>M.pct(a[0],a[1],true))}));")
    res = json.loads(subprocess.run(["node", "-e", js], input=json.dumps({"c": cases, "hs": hs, "few": P.FEW, "p": pcts}),
                                    capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    assert res["p"] == [OV.pct(v, d, True) for v, d in pcts]
    for (rows, base), got in zip(cases, res["h"]):
        assert got == P.perf(rows, base, hs)
