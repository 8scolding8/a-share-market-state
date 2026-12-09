import numpy as np
import pandas as pd
import pytest

from mstate.config import load_params
from mstate.model import (ORIGINAL_TREND, Band, br_slope_cols, candidate, cell_no, label, run, scores, trend_cols, trend_sub_names,
                          used_codes, with_params)
from mstate.pct import rolling_pct, rolling_pct_slow

LIVE = load_params()   # 现行参数：趋势分 20 日线（经理 12-09 通知，用户 12-09 定）
# 下面原有的用例照方案原文的 60 日线写列名，所以用原文参数跑；20 日线另有用例
P = with_params(LIVE, **{f"trend.{k}": v for k, v in ORIGINAL_TREND.items()})


def frames(T=60, **kw):
    """合成输入：默认走平·常温、没有任何 override。kw 里给列名 → 常数或数组。60 日、20 日两套趋势列都给。"""
    idx = pd.bdate_range("2020-01-01", periods=T)
    ind = pd.DataFrame(index=idx)
    for c, v in {"MS-01-02": 0.0, "MS-01-06": 0.0, "MS-02-05": 0.0, "MS-02-06": 0.0, "MS-05-02": 0.5,
                 "MS-01-01": 0.0, "MS-01-05": 0.0, "TS-WA-20-5": 0.0, "TS-EW-20-5": 0.0,
                 "MS-05-01": 0.5, "MS-08-03": 0.0, "OS-04-03": 0.05, "OS-01-09": -0.10, "EW_MIN5": 1000.0,
                 "OS-07-01": 0.0, "OS-08-01": 0.0}.items():
        ind[c] = v
    pct = pd.DataFrame(index=idx)
    for c in ["MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04", "OS-01-05", "OS-01-06", "MS-10-01", "MS-11-01", "OS-13-02", "OS-04-02",
              "MS-18-01", "MS-27-01", "MS-04-01", "OS-04-03"]:
        pct[c] = 0.5
    for k, v in kw.items():
        (pct if k.startswith("pct:") else ind)[k.removeprefix("pct:")] = v
    return ind, pct


def test_trend_clip_mapping():
    ind, pct = frames(5, **{"MS-01-02": 0.01, "MS-01-06": 0.05, "MS-02-05": -0.004, "MS-02-06": -0.002,
                            "MS-05-02": 0.30, "pct:MS-03-01": 0.9, "pct:MS-03-02": 0.9, "pct:MS-03-03": 0.9, "pct:MS-03-04": 0.9})
    s = scores(ind, pct, P).iloc[0]
    assert s["t_wa_ma"] == pytest.approx(0.5)
    assert s["t_ew_ma"] == pytest.approx(1.0)          # 截断
    assert s["t_slope"] == pytest.approx(-0.3)
    assert s["t_breadth"] == pytest.approx(-1.0)
    assert s["t_mom"] == pytest.approx(1.0)
    assert s["trend"] == pytest.approx((0.5 + 1 - 0.3 - 1 + 1) / 5)


def test_temperature_items_and_missing():
    ind, pct = frames(3, **{"pct:MS-10-01": 0.9, "pct:MS-11-01": 0.6, "pct:OS-13-02": 0.2, "pct:OS-04-02": 0.95,
                            "pct:MS-18-01": 0.5})
    s = scores(ind, pct, P).iloc[0]
    heat = (0.2 + 0.5 + 0.05) / 3
    panic = (0.95 + 0.8 + 0.5) / 3
    assert s["senti"] == pytest.approx(max(heat, panic))
    assert s["n_temp"] == 3                             # 分位表里没有 IV 品种：按其余 3 项
    assert s["temp"] == pytest.approx((0.9 + 0.6 + panic) / 3)
    ind, pct = frames(3, **{"pct:MS-11-01": np.nan})
    s = scores(ind, pct, P).iloc[0]
    assert s["n_temp"] == 2 and s["temp"] == pytest.approx(0.5)
    out = run(*frames(3, **{"pct:MS-11-01": np.nan}), P)
    assert out["low_conf"].iloc[-1]


def test_candidate_hysteresis():
    # 趋势：上行档回落到 0.28 仍是上行（退出阈值 0.25），回落到 0.2 候选走平；进入上行要 > 0.33
    assert candidate(0.28, 2, -0.33, 0.33, -0.25, 0.25) == 2
    assert candidate(0.20, 2, -0.33, 0.33, -0.25, 0.25) == 1
    assert candidate(-0.40, 2, -0.33, 0.33, -0.25, 0.25) == 0
    assert candidate(0.30, 1, -0.33, 0.33, -0.25, 0.25) == 1
    assert candidate(0.34, 1, -0.33, 0.33, -0.25, 0.25) == 2
    assert candidate(-0.28, 0, -0.33, 0.33, -0.25, 0.25) == 0
    # 温度：高温回落到 0.62 仍高温；低温回升到 0.38 仍低温
    assert candidate(0.62, 2, 0.33, 0.66, 0.40, 0.60) == 2
    assert candidate(0.38, 0, 0.33, 0.66, 0.40, 0.60) == 0
    assert candidate(0.45, 0, 0.33, 0.66, 0.40, 0.60) == 1


def test_confirm_days_and_reset():
    b = Band(-0.33, 0.33, -0.25, 0.25, 5)
    b.step(0.0)
    assert b.cur == 1
    for _ in range(4):
        assert not b.step(0.5)
    assert b.cur == 1 and b.cnt == 4
    b.step(0.1)                       # 回到当前档：清零
    assert b.cnt == 0 and b.cur == 1
    for k in range(5):
        sw = b.step(0.5)
    assert sw and b.cur == 2


def test_grid_numbering():
    assert cell_no(2, 0) == 1 and cell_no(2, 2) == 3 and cell_no(1, 1) == 5 and cell_no(0, 2) == 9
    assert label(1) == "① 上行·低温" and label(9) == "⑨ 下行·高温"


def test_hot_override_cross_cell():
    # 走平·常温，但 PE 分位 > 85%、热合成 > 90%、加权−等权背离分位 > 90% → ③ 过热冲顶（override）
    ind, pct = frames(10, **{"pct:MS-27-01": 0.9, "pct:OS-13-02": 0.99, "pct:MS-18-01": 0.99, "pct:OS-04-02": 0.01,
                             "pct:MS-04-01": 0.95})
    out = run(ind, pct, P).iloc[-1]
    assert out["cell_base"] in (5, 6) and out["cell"] == 3
    assert out["semantic"] == "过热冲顶" and out["override"] == "过热"


def test_unconfirmed_names():
    # 上行·高温但不在高位、估值不高 → 未确认
    ind, pct = frames(10, **{"MS-01-02": 0.05, "MS-01-06": 0.05, "MS-02-05": 0.02, "MS-02-06": 0.02, "MS-05-02": 0.9,
                             "pct:MS-03-01": 0.95, "pct:MS-03-02": 0.95, "pct:MS-03-03": 0.95, "pct:MS-03-04": 0.95,
                             "pct:MS-10-01": 0.95, "pct:MS-11-01": 0.95, "pct:OS-04-02": 0.9, "pct:OS-13-02": 0.1,
                             "pct:MS-27-01": 0.3})
    out = run(ind, pct, P).iloc[-1]
    assert out["cell"] == 3 and out["semantic"] == "上行·高温（未确认）" and not out["confirmed"]
    # 下行·高温，没有恐慌 override、也没有破净率辅助确认 → 未确认
    ind, pct = frames(10, **{"MS-01-02": -0.05, "MS-01-06": -0.05, "MS-02-05": -0.02, "MS-02-06": -0.02, "MS-05-02": 0.1,
                             "pct:MS-03-01": 0.05, "pct:MS-03-02": 0.05, "pct:MS-03-03": 0.05, "pct:MS-03-04": 0.05,
                             "pct:MS-10-01": 0.95, "pct:MS-11-01": 0.90, "pct:OS-04-02": 0.92, "pct:OS-13-02": 0.1})
    out = run(ind, pct, P).iloc[-1]
    assert out["cell"] == 9 and out["semantic"] == "下行·高温（未确认）"
    # 加上恐慌 override 条件 → ⑨ 恐慌出清
    ind, pct = frames(10, **{"MS-01-02": -0.05, "MS-01-06": -0.05, "MS-02-05": -0.02, "MS-02-06": -0.02, "MS-05-02": 0.1,
                             "pct:MS-03-01": 0.05, "pct:MS-03-02": 0.05, "pct:MS-03-03": 0.05, "pct:MS-03-04": 0.05,
                             "pct:MS-10-01": 0.95, "pct:MS-11-01": 0.97, "pct:OS-04-02": 0.97, "pct:OS-13-02": 0.1})
    out = run(ind, pct, P).iloc[-1]
    assert out["cell"] == 9 and out["semantic"] == "恐慌出清" and out["override"] == "恐慌"


def test_confidence_and_transition():
    ind, pct = frames(5, **{"MS-01-02": 0.0055, "MS-01-06": 0.0055, "MS-02-05": 0.0, "MS-02-06": 0.0, "MS-05-02": 0.5})
    out = run(ind, pct, P).iloc[-1]
    # 趋势分 = (0.275 + 0.275 + 0 + 0 + 0)/5 = 0.11，离 0.33 有 0.22；温度 0.5 离 0.33/0.66 有 0.16
    assert out["trend"] == pytest.approx(0.11)
    assert out["confidence"] == pytest.approx(0.16 / 0.33)
    assert not out["transition"]
    ind, pct = frames(5, **{"MS-01-02": 0.024, "MS-01-06": 0.024, "MS-05-02": 0.62})
    out = run(ind, pct, P).iloc[-1]     # 趋势分 0.24 + 0.12 = (1+1+0+0.6+0)/5 = 0.52? 见下
    assert out["transition"] == (min(abs(out["trend"] - 0.33), abs(out["trend"] + 0.33), abs(out["temp"] - 0.33),
                                     abs(out["temp"] - 0.66)) <= 0.10)


def test_bottom_repair_trigger_upgrade_rollback():
    T = 40
    tr = np.r_[np.full(10, -0.6), np.full(30, -0.5)]
    ind, pct = frames(T)
    # 用 clip 子分数构造趋势分：五项同值时趋势分 = 该值
    v = tr
    ind["MS-01-02"] = v * 0.02
    ind["MS-01-06"] = v * 0.02
    ind["MS-02-05"] = v * 0.01
    ind["MS-02-06"] = v * 0.01
    ind["MS-05-02"] = 0.5 + v * 0.2
    for c in ["MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04"]:
        pct[c] = 0.5 + v * 0.2
    # 前 10 天恐慌高温：RV 分位 0.95、相关性 0.95、跌停分位 0.97 → ⑨
    rv = np.r_[np.full(12, 0.95), np.full(28, 0.6)]
    pct["MS-10-01"] = rv
    pct["MS-11-01"] = np.r_[np.full(12, 0.97), np.full(28, 0.5)]
    pct["OS-04-02"] = np.r_[np.full(12, 0.97), np.full(28, 0.5)]
    pct["OS-13-02"] = np.r_[np.full(12, 0.05), np.full(28, 0.5)]
    ind["MS-05-01"] = np.r_[np.full(12, 0.1), np.full(28, 0.35)]
    ind["EW_MIN5"] = np.r_[np.linspace(1000, 900, 12), np.linspace(950, 990, 28)]
    out = run(ind, pct, P)
    assert out["cell"].iloc[5] == 9
    starts = out.index[out["events"].str.contains("底部修复开始", na=False)]
    assert len(starts) == 1 and starts[0] == out.index[12]
    assert out["repair"].iloc[13] and out["direction"].iloc[13].endswith("底部修复")
    # 回退：站上20日线占比跌回 < 20%
    ind2 = ind.copy()
    ind2.iloc[20:, ind2.columns.get_loc("MS-05-01")] = 0.15
    out2 = run(ind2, pct, P)
    assert out2["events"].iloc[20].startswith("底部修复回退") and not out2["repair"].iloc[21]
    # 升级：趋势分 ≥ −0.33 且斜率均值 ≥ 0 → 直接升到走平档
    ind3, pct3 = ind.copy(), pct.copy()
    ind3.iloc[25:, ind3.columns.get_loc("MS-01-02")] = 0.0
    ind3.iloc[25:, ind3.columns.get_loc("MS-01-06")] = 0.0
    ind3.iloc[25:, ind3.columns.get_loc("MS-02-05")] = 0.0
    ind3.iloc[25:, ind3.columns.get_loc("MS-02-06")] = 0.0
    out3 = run(ind3, pct3, P)
    assert "升级为走平档" in out3["events"].iloc[25] and out3["trend_band"].iloc[25] == "走平"


def test_iv_item_mean_of_available():
    """方案 3.1：IV 分位 = MS-15-01/02/04 三者可用项分位的等权平均，某品种没有分位时按其余品种，不补值（用户 12-09 要求接入）。"""
    assert P["temperature"]["use_iv"]
    ind, pct = frames(3, **{"pct:MS-15-01": np.nan, "pct:MS-15-02": 0.4, "pct:MS-15-04": 0.8})
    s = scores(ind, pct, P).iloc[0]
    assert s["iv"] == pytest.approx(0.6) and s["n_temp"] == 4
    assert s["temp"] == pytest.approx((0.5 + 0.6 + 0.5 + 0.5) / 4)      # RV、IV、相关性、情绪极端度
    ind, pct = frames(3, **{"pct:MS-15-01": np.nan, "pct:MS-15-02": np.nan, "pct:MS-15-04": np.nan})
    s = scores(ind, pct, P).iloc[0]
    assert np.isnan(s["iv"]) and s["n_temp"] == 3 and s["temp"] == pytest.approx(0.5)


def _repair_frames(T=40):
    """与 test_bottom_repair_trigger_upgrade_rollback 同一套：前 12 天 ⑨，第 12 天起广度、RV、等权低点都满足底部修复。"""
    v = np.r_[np.full(10, -0.6), np.full(T - 10, -0.5)]
    ind, pct = frames(T)
    for c, k in (("MS-01-02", 0.02), ("MS-01-06", 0.02), ("MS-02-05", 0.01), ("MS-02-06", 0.01)):
        ind[c] = v * k
    ind["MS-05-02"] = 0.5 + v * 0.2
    for c in ["MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04"]:
        pct[c] = 0.5 + v * 0.2
    pct["MS-10-01"] = np.r_[np.full(12, 0.95), np.full(T - 12, 0.6)]
    pct["MS-11-01"] = np.r_[np.full(12, 0.97), np.full(T - 12, 0.5)]
    pct["OS-04-02"] = np.r_[np.full(12, 0.97), np.full(T - 12, 0.5)]
    pct["OS-13-02"] = np.r_[np.full(12, 0.05), np.full(T - 12, 0.5)]
    ind["MS-05-01"] = np.r_[np.full(12, 0.1), np.full(T - 12, 0.35)]
    ind["EW_MIN5"] = np.r_[np.linspace(1000, 900, 12), np.linspace(950, 990, T - 12)]
    return ind, pct


def test_bottom_repair_iv_condition():
    """第六章：有 IV 时还要 IV 分位均值连续 3 日下降；IV 分位重新 > 90% 回退。"""
    T = 40
    ind, pct = _repair_frames(T)
    falling = np.r_[np.full(9, 0.99), np.linspace(0.85, 0.30, T - 9)]     # 第 9 天起每天都在降，且一直 < 90%
    for c in ("MS-15-01", "MS-15-02", "MS-15-04"):
        pct[c] = falling
    out = run(ind, pct, P)
    starts = out.index[out["events"].str.contains("底部修复开始", na=False)]
    assert len(starts) == 1 and starts[0] == out.index[12]
    # IV 走平：IV 条件不满足，底部修复不开始
    for c in ("MS-15-01", "MS-15-02", "MS-15-04"):
        pct[c] = 0.5
    assert not run(ind, pct, P)["events"].str.contains("底部修复开始", na=False).any()
    # IV 分位重新 > 90%：回退
    rb = falling.copy()
    rb[20:] = 0.95
    for c in ("MS-15-01", "MS-15-02", "MS-15-04"):
        pct[c] = rb
    out2 = run(ind, pct, P)
    assert out2["events"].iloc[20].startswith("底部修复回退") and "IV 分位 > 90%" in out2["events"].iloc[20]


def test_no_lookahead():
    rng = np.random.default_rng(1)
    T = 200
    ind, pct = frames(T)
    for c in ["MS-01-02", "MS-01-06"]:
        ind[c] = np.cumsum(rng.normal(0, 0.004, T))
    for c in pct.columns:
        pct[c] = rng.uniform(0, 1, T)
    full = run(ind, pct, P)
    part = run(ind.iloc[:150], pct.iloc[:150], P)
    pd.testing.assert_frame_equal(full.iloc[:150], part, check_dtype=False)


def test_pct_definition_and_gate():
    rng = np.random.default_rng(0)
    x = pd.Series(rng.normal(size=500))
    x[rng.random(500) < 0.3] = np.nan
    x[100:110] = 0.25
    a, b = rolling_pct(x, 120), rolling_pct_slow(x, 120)
    assert np.allclose(a.fillna(-1), b.fillna(-1))
    first = a.first_valid_index()
    assert x.iloc[: first + 1].notna().sum() >= 48     # 0.4 × 120
    # 截断未来不改变过去
    assert np.allclose(rolling_pct(x.iloc[:300], 120).fillna(-1), a.iloc[:300].fillna(-1))


def test_with_params():
    q = with_params(P, **{"trend.confirm_days": 1})
    assert q["trend"]["confirm_days"] == 1 and P["trend"]["confirm_days"] == 5


# ---------------------------------------------------------------- 趋势分 20 日线（经理 12-09 通知，用户 12-09 定 20 / 5 / [20]）
def test_trend_spec_live_and_original():
    t = LIVE["trend"]
    assert (t["ma"], t["slope_lag"], t["mom"]) == (20, 5, [20])
    assert trend_cols(LIVE) == {"wa_ma": "MS-01-01", "ew_ma": "MS-01-05", "slope": ["TS-WA-20-5", "TS-EW-20-5"],
                                "breadth": "MS-05-01", "mom": ["OS-01-05", "OS-01-06"]}
    assert trend_cols(P) == {"wa_ma": "MS-01-02", "ew_ma": "MS-01-06", "slope": ["MS-02-05", "MS-02-06"],
                             "breadth": "MS-05-02", "mom": ["MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04"]}
    assert trend_sub_names(LIVE)["t_slope"] == "20日线斜率" and trend_sub_names(P)["t_mom"] == "中期动量"
    # 底部修复的斜率照原文看 60 日线，两套参数都一样
    assert br_slope_cols(LIVE) == br_slope_cols(P) == ["MS-02-05", "MS-02-06"]


def test_scores_follow_trend_ma():
    """20 日参数只读 20 日的列：60 日的列取什么值都不影响趋势分。"""
    kw = {"MS-01-01": 0.01, "MS-01-05": -0.01, "TS-WA-20-5": 0.005, "TS-EW-20-5": 0.005, "MS-05-01": 0.6,
          "pct:OS-01-05": 0.6, "pct:OS-01-06": 0.8}
    a = scores(*frames(5, **kw), LIVE).iloc[0]
    assert a["t_wa_ma"] == pytest.approx(0.5) and a["t_ew_ma"] == pytest.approx(-0.5)
    assert a["t_slope"] == pytest.approx(0.5) and a["t_breadth"] == pytest.approx(0.5)
    assert a["mom_pct"] == pytest.approx(0.7) and a["t_mom"] == pytest.approx(1.0)
    b = scores(*frames(5, **kw, **{"MS-01-02": 0.9, "MS-01-06": -0.9, "MS-02-05": 0.3, "MS-02-06": -0.3, "MS-05-02": 0.0,
                                   "pct:MS-03-01": 0.0, "pct:MS-03-04": 1.0}), LIVE).iloc[0]
    for c in ("t_wa_ma", "t_ew_ma", "t_slope", "t_breadth", "t_mom", "trend"):
        assert a[c] == pytest.approx(b[c]), c
    # 6.2 用的斜率均值来自 60 日线，与趋势分的斜率分开
    assert b["br_slope_mean"] == pytest.approx(0.0) and b["slope_mean"] == pytest.approx(0.005)


def test_bottom_repair_ignores_trend_ma():
    """趋势分用 20 日线时，底部修复的「两条 60 日线斜率 < 0」仍看 MS-02-05/06：20 日线斜率已转正也照样触发。"""
    T = 40
    ind, pct = _repair_frames(T)
    v = np.r_[np.full(10, -0.6), np.full(T - 10, -0.5)]
    ind["MS-01-01"], ind["MS-01-05"] = v * 0.02, v * 0.02
    ind["TS-WA-20-5"] = ind["TS-EW-20-5"] = 0.001            # 20 日线斜率为正（子打分 +0.1），趋势分仍在下行档
    pct["OS-01-05"] = pct["OS-01-06"] = 0.5 + v * 0.2
    ind["MS-05-01"] = np.r_[np.full(12, 0.1), np.full(T - 12, 0.35)]
    for c in ("MS-15-01", "MS-15-02", "MS-15-04"):
        pct[c] = np.r_[np.full(9, 0.99), np.linspace(0.85, 0.30, T - 9)]
    out = run(ind, pct, LIVE)
    assert out["cell"].iloc[5] == 9
    starts = out.index[out["events"].str.contains("底部修复开始", na=False)]
    assert len(starts) == 1 and starts[0] == out.index[12]
    # 60 日线斜率转正：条件不满足，不开始（证明看的是 60 日线）
    ind2 = ind.copy()
    ind2["MS-02-05"] = ind2["MS-02-06"] = 0.001
    assert not run(ind2, pct, LIVE)["events"].str.contains("底部修复开始", na=False).any()


def test_no_lookahead_live():
    rng = np.random.default_rng(2)
    T = 200
    ind, pct = frames(T)
    for c in ["MS-01-01", "MS-01-05", "TS-WA-20-5", "TS-EW-20-5"]:
        ind[c] = np.cumsum(rng.normal(0, 0.003, T))
    for c in pct.columns:
        pct[c] = rng.uniform(0, 1, T)
    full = run(ind, pct, LIVE)
    part = run(ind.iloc[:150], pct.iloc[:150], LIVE)
    pd.testing.assert_frame_equal(full.iloc[:150], part, check_dtype=False)


def test_used_codes_follow_trend_ma():
    """三级指标页「v3.1 用到」：20 日线时，只留作对照的 60 日趋势列不算用到；底部修复照原文用的 60 日线斜率、站上20日线占比仍算。"""
    cols = ["MS-01-01", "MS-01-02", "MS-01-05", "MS-01-06", "MS-02-05", "MS-02-06", "MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04",
            "MS-05-01", "MS-05-02", "OS-01-05", "OS-01-06", "TS-WA-20-5", "TS-EW-20-5", "MS-10-01", "OS-01-09", "MS-27-01"]
    u = used_codes(LIVE, cols)
    assert u == set(cols) - {"MS-01-02", "MS-01-06", "MS-03-01", "MS-03-02", "MS-03-03", "MS-03-04", "MS-05-02"}
    assert used_codes(P, cols) == set(cols)
