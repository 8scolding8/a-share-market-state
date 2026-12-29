"""三级指标页右上的趋势线（用户 2026-12-29）：近 1 年每天有几个到了极端，和页面自己的规则一致、不用未来数据。

最要紧的三条：
- 最后一天和页头的个数相同，换持有期或标的也相同；
- 随便挑过去的某一天，把数据截到那天、用页面原来的函数从头算一遍，个数相同；
- 分位换成只用截到那天的读数重算，结果不变。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from mstate.lib import catalog as C
from mstate.lib import evidence as EV
from mstate.pct import SIGNED_PE, pe_order, rolling_pct
from mstate.site import lib_hist as LH
from mstate.site import lib_payload as LP

ROOT = Path(__file__).resolve().parents[1]
DER = Path(__import__("os").environ.get("MSTATE_DATA", str(Path.home() / "data" / "a-share-market-state"))).expanduser() / "derived"
needs_lib = pytest.mark.skipif(not (DER / "lib_pct.parquet").exists(), reason="本机没有三级指标库的结果")
KEYS = [f"{t}_{h}" for t in EV.TARGETS for h in EV.HORIZONS]


# ---------------------------------------------------------------------- 真实数据
@pytest.fixture(scope="module")
def lib():
    if not (DER / "lib_pct.parquet").exists():
        pytest.skip("本机没有三级指标库的结果")
    return LP.load_lib(DER)


@pytest.fixture(scope="module")
def hist(lib):
    return LH.build(lib)


@needs_lib
def test_last_day_is_the_number_in_the_page_header(lib, hist):
    """页头的个数会跟着选的持有期和标的变：六种都要对得上。"""
    cards = LP.card_models(lib)
    assert str(hist.days[-1].date()) == lib.asof and list(hist.by) == KEYS
    assert {k: int(v[-1]) for k, v in hist.by.items()} == {k: LP.counts(cards, k)["hot"] for k in KEYS}


def _from_scratch(lib, t, full=True, tgt="WA", h=20):
    """把数据截到 t 那天，用页面原来的函数（分档、数次数、当前档、是否极端）从头算有几个到了极端。
    full：整张分档统计表照页面那样算一遍（慢）；否则只算当前这一档有过几次，数次数仍用页面的 episode_count。"""
    vals, pct = lib.vals.loc[:t], lib.pct.loc[:t]
    path = EV.target_paths(vals[tgt], [h])[h].reindex(vals.index)
    n = 0
    for it in lib.items:
        code = it["code"]
        if it.get("reuse_of") or it["status"] in C.NO_VALUE or code not in vals:
            continue
        sp = EV.spec_for(code, vals[code], pct[code] if code in pct else None)
        if sp is None:
            continue
        if full:
            rows, base = EV.bucket_table(sp["b"], path, h, sp["labels"])
        else:
            b, last = sp["b"], sp["b"].dropna().iloc[-1]
            ep = EV.episode_count(b[b.notna() & path["fwd"].notna()].to_numpy() == last)
            rows, base = [{"k": k, "label": x, "ep": ep, "enough": ep >= EV.MIN_EP} for k, x in enumerate(sp["labels"])], {"win": None, "median": None}
        f = LP._fact(EV.now_state({"spec": sp, "res": {tgt: {h: {"buckets": rows, "base": base, "stars": 0}}}}, t, tgt, h))
        n += f["k"] is not None and LP._hot(code, sp["kind"], f, vals[code].dropna().iloc[-1]) == "hot"
    return n


@needs_lib
@pytest.mark.parametrize("day", ["2024-10-08", "2026-11-20"])
def test_past_day_equals_the_page_run_on_data_cut_at_that_day(lib, hist, day):
    t = pd.Timestamp(day)
    assert hist.by["WA_20"][hist.days.get_loc(t)] == _from_scratch(lib, t), t


@needs_lib
def test_many_past_days_match(lib, hist):
    """画出来的近 1 年里抽 12 天，更早的抽 5 天（按固定种子）。"""
    rng, n, i0 = np.random.default_rng(20261229), len(hist.days), LH.last_year(hist)
    pick = sorted({i0, n - 2, n - 1} | set((i0 + rng.choice(n - i0, 9, replace=False)).tolist()) | set((900 + rng.choice(i0 - 900, 5, replace=False)).tolist()))
    bad = {str(hist.days[i].date()): (int(hist.by["WA_20"][i]), w) for i in pick if (w := _from_scratch(lib, hist.days[i], full=False)) != hist.by["WA_20"][i]}
    assert not bad, bad


@needs_lib
@pytest.mark.parametrize("key", [k for k in KEYS if k != "WA_20"])
def test_other_settings_match_where_they_differ(lib, hist, key):
    """别的持有期、标的：专挑和默认那份不同的日子核对，前中后各一天。"""
    diff = np.flatnonzero(hist.by[key] != hist.by["WA_20"])
    assert len(diff) > 100
    for i in (diff[0], diff[len(diff) // 2], diff[-1]):
        assert hist.by[key][i] == _from_scratch(lib, hist.days[i], full=False, tgt=key[:2], h=int(key[3:])), hist.days[i]


@needs_lib
def test_percentiles_use_only_that_day_and_before(lib):
    win = {it["code"]: it["pct_w"] for it in lib.items if it.get("pct_w")}
    t = pd.Timestamp("2026-06-12")
    codes = ["MS-01-01", "MS-05-01", "MS-17-02", "MS-27-01", "MS-36-13", "OS-04-03", "OS-10-01"]
    assert set(codes) <= set(lib.pct.columns)
    for c in codes:
        x = lib.vals[c].loc[:t]
        p = rolling_pct(pe_order(x) if c in SIGNED_PE else x, win[c], snap_sig=12)
        pd.testing.assert_series_equal(p, lib.pct[c].loc[:t], check_names=False, check_exact=False, rtol=0, atol=1e-9)


# ---------------------------------------------------------------------- 造的数据：次数哪天开始算数、断更多久不再算
def _tiny(b, code="OS-02-04", items=None):
    """一个取值类指标（0–1，直接按取值分档）：b 是逐日读数。"""
    idx = pd.bdate_range("2010-01-04", periods=len(b))
    return SimpleNamespace(items=items or [{"code": code, "name": "A/D线位置", "status": "computed"}], asof=str(idx[-1].date()), cal=idx, ev={},
                           vals=pd.DataFrame({code: b, "WA": np.linspace(100, 200, len(b))}, index=idx), pct=pd.DataFrame(index=idx))


def _count(lib, key="WA_20"):
    return LH.build(lib).by[key]


def test_third_event_counts_only_once_its_outcome_is_known():
    x = np.full(600, 0.5)
    x[[300, 340, 380, 420]] = 0.01    # 四次进最低一档，各 1 天，相隔 40 天
    x[430:] = 0.01                    # 第五次：一直留在最低一档
    v = _count(_tiny(x))
    # 第 3 次（第 380 天）的 20 日后收盘是第 401 天才有（次日买入再持有 20 日），所以第 420 天已经数得到 3 次
    assert [int(v[i]) for i in (300, 340, 380, 420, 430, 599)] == [0, 0, 0, 1, 1, 1]
    y = np.full(600, 0.5)
    y[[300, 320, 340]] = 0.01
    y[350:] = 0.01                    # 从第 350 天起一直在最低一档，但离上一次不到 11 天，和第 3 次算同一次
    assert int(np.flatnonzero(_count(_tiny(y)))[0]) == 340 + 1 + 20     # 第 3 次的结果正好在这一天收盘时知道
    assert int(np.flatnonzero(_count(_tiny(y), "WA_5"))[0]) == 350      # 持有 5 日早就知道结果，一进最低一档就算
    assert _count(_tiny(1 - x)).tolist() == v.tolist()                  # 高端同一套规则


def test_short_and_stale_series():
    x = np.full(700, np.nan)
    x[:400] = 0.5
    x[[260, 300, 340]] = 0.01
    x[395:400] = 0.01                 # 断更前正在最低一档
    lib = _tiny(x)
    on = LH.build(lib).days[np.flatnonzero(_count(lib))]
    last = lib.cal[399]
    assert on[0] == lib.cal[395] and last + pd.Timedelta(days=115) < on[-1] <= last + pd.Timedelta(days=120)   # 断更 120 天内沿用最近的读数，过了就不算
    x = np.full(240, 0.5)
    x[[20, 60, 100, 140, 180, 239]] = 0.01
    assert _count(_tiny(x)).max() == 0                                  # 不到 250 个读数的指标从不计入


def test_label_kinds():
    flip = np.zeros(600)
    flip[[260, 300, 340, 380, 420]] = 1
    items = [{"code": "OS-11-01", "name": "确认·价量", "status": "computed"}, {"code": "MS-02-01", "name": "加权全A均线排列", "status": "computed"},
             {"code": "OS-13-01", "name": "涨停家数", "status": "computed"}, {"code": "OS-01-17", "name": "复用", "status": "computed", "reuse_of": "OS-11-01"},
             {"code": "MS-99-01", "name": "还没有的", "status": "pending"}]
    lib = _tiny(flip, "OS-11-01", items)
    lib.vals["MS-02-01"], lib.vals["OS-13-01"], lib.vals["OS-01-17"] = 1.0, 30.0, flip
    v = _count(lib)
    assert np.flatnonzero(v).tolist() == [380, 420] and v.max() == 1    # 出现规定的取值才算；没有极端档的、家数、复用行、待接入的都不数


def test_no_index_gives_nothing():
    lib = _tiny(np.full(300, 0.5))
    del lib.vals["WA"]
    assert LH.build(lib) is None


# ---------------------------------------------------------------------- 画出来的线和给脚本的数据
def _toy():
    d = pd.bdate_range("2023-01-02", "2024-12-31")
    v = np.random.default_rng(3).integers(2, 40, len(d))
    v[-100], v[-50] = 51, 0
    w = v.copy()
    w[-7] += 1
    old = v.copy()
    old[3] += 1                       # 只在一年以前不同
    return LH.Hist(d, {"WA_20": v, "WA_60": w, "EW_20": old})


def test_line_and_data():
    h = _toy()
    t, s = LH.trend(h), LH.line_html(h)
    assert t["d"][0] == "2024-01-01" and t["d"][-1] == "2024-12-31" and set(t["v"]) == {"WA_20", "WA_60"}   # 近 1 年里和默认相同的不带
    assert json.loads(json.dumps(t, allow_nan=False)) == t and all(len(x) == len(t["d"]) for x in t["v"].values())
    n, m = map(int, re.search(r'viewBox="0 0 (\d+) (\d+)"', s).groups())
    pts = [tuple(map(int, p.split())) for p in re.search(r'class="lx-l" d="M([^"]+)"', s).group(1).split("L")]
    assert m == 51 and [i for i, _ in pts] == list(range(n + 1)) and [m - y for _, y in pts] == t["v"]["WA_20"]   # 一天一点，一个不少
    assert f'class="lx-e" d="M{n} {m - t["v"]["WA_20"][-1]}h0"' in s and ">最高 51</span>" in s and f'--x:{(n - 99) / n * 100:.1f}%' in s
    assert f'最多 51 个（{t["d"][-100]}），最少 0 个（{t["d"][-50]}），现在 {t["v"]["WA_20"][-1]} 个' in s
    flat = LH.line_html(LH.Hist(h.days, {"WA_20": np.zeros(len(h.days), int)}))
    assert 'viewBox="0 0 ' in flat and ' 1"' in flat and "最高 0" in flat                # 一直是 0 也画得出来


@needs_lib
def test_generated_site_agrees_with_the_header():
    """仓库里生成好的 docs/：线的末点和页头大字是同一个数；六种设置给脚本的数据，末日也都和页头换过去的数相同。"""
    html = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    I = json.loads((ROOT / "docs" / "lib-index.js").read_text(encoding="utf-8")[len("window.MSLibIdx="):-2])
    hot = int(re.search(r'<b data-kv>(\d+)</b><span>个到了极端</span>', html).group(1))
    fig = re.search(r'<figure class="lx".*?</figure>', html, re.S).group(0)
    m, y = int(re.search(r'viewBox="0 0 \d+ (\d+)"', fig).group(1)), int(re.search(r'class="lx-e" d="M\d+ (\d+)h0"', fig).group(1))
    assert m - y == hot == I["trend"]["v"][I["default"]][-1] and I["trend"]["d"][-1] == I["asof"]
    assert {k: I["trend"]["v"].get(k, I["trend"]["v"][I["default"]])[-1] for k in I["counts"]} == {k: v["hot"] for k, v in I["counts"].items()}
    assert html.index('class="lb-an"') < html.index('<figure class="lx"') < html.index('data-k="strong"') < html.index('class="lb-tools"')
