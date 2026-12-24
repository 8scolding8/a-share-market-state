"""增量计算的拼接（mstate/incr.py）：累计类对齐、替换段改动报告、结构变了报错。不需要数据目录。"""
import numpy as np
import pandas as pd
import pytest

from mstate import incr


def _frames(n=40, new_from=10, extra_days=3):
    idx = pd.bdate_range("2026-01-01", periods=n)
    rng = np.random.default_rng(1)
    r = rng.normal(0, 0.01, n + extra_days)
    full_idx = pd.bdate_range("2026-01-01", periods=n + extra_days)
    ew = 1000 * np.cumprod(1 + r)
    ad = np.cumsum(rng.normal(0, 0.1, n + extra_days))
    x = rng.normal(size=n + extra_days)
    full = pd.DataFrame({"EW": ew, "EW_MA60": ew * 0.98, "AD": ad, "MS-08-01": ad, "X": x}, index=full_idx)
    stored = full.iloc[:n].copy()
    # 窗口重算：从 new_from 行起，累计类从窗口第一天重新起算（比例、差值不同），普通列相同
    w = full.iloc[new_from:].copy()
    w["EW"] = w["EW"] / w["EW"].iloc[0] * 1000
    w["EW_MA60"] = w["EW"] * 0.98
    w["AD"] = w["AD"] - w["AD"].iloc[0]
    w["MS-08-01"] = w["AD"]
    return idx, full, stored, w


def test_splice_rebases_cumulative_and_matches_full():
    idx, full, stored, w = _frames()
    r0 = idx[-15]
    out, rep = incr.splice(stored, w, r0)
    assert rep["new_days"] == 3 and rep["changed_cols"] == 0
    pd.testing.assert_frame_equal(out, full, rtol=1e-12, check_freq=False)


def test_splice_reports_revisions():
    idx, full, stored, w = _frames()
    w.loc[idx[-2], "X"] += 1.0                     # 原始层修订：替换段里某天的值变了
    out, rep = incr.splice(stored, w, idx[-15])
    assert rep["changed"]["X"]["n"] == 1 and rep["changed"]["X"]["first"] == str(idx[-2].date())
    assert out.loc[idx[-2], "X"] == w.loc[idx[-2], "X"]


def test_splice_structure_change_raises():
    idx, full, stored, w = _frames()
    with pytest.raises(ValueError):
        incr.splice(stored, w.drop(columns=["X"]), idx[-15])
    with pytest.raises(ValueError):
        incr.splice(stored, w.assign(Y=1.0), idx[-15])


def test_window_bounds():
    idx = pd.bdate_range("2020-01-01", periods=1000)
    t0, r0 = incr.window(idx)
    assert t0 == idx[1000 - incr.WINDOW] and r0 == idx[1000 - incr.REPLACE]
    t0, r0 = incr.window(idx[:100])
    assert t0 == idx[0] and r0 == idx[0]


def test_old_rules_force_full(tmp_path):
    """历史口径改过（incr.RULES 变了）：已存结果不能再接着用，要整段重算。"""
    import json
    f = tmp_path / "info.json"
    assert not incr.same_rules(f)
    f.write_text("{}", "utf-8")
    assert not incr.same_rules(f)
    f.write_text(json.dumps({"rules": incr.RULES}), "utf-8")
    assert incr.same_rules(f)
    f.write_text(json.dumps({"info": {"rules": incr.RULES}}), "utf-8")       # lib_meta.json 的写法
    assert incr.same_rules(f)
    f.write_text(json.dumps({"info": {"rules": "2026-12-01"}}), "utf-8")
    assert not incr.same_rules(f)
