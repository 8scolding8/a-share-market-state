"""iFinD 合约级 IV 以后接 tushare 收盘价反推的合约 IV（用户 2026-12-14：「这 4 天用 tushare 反推」）。

- load_ts_contracts 只取 iFinD 最后一天以后的日子，非标准、没有 IV 的不取；没有接缝日时什么都不给。
- scripts/build_iv_ts.py 的反推能还原 Black-Scholes 价格；价格不高于内在价值下限时不出值。
- 网站「方法与数据」里的 IV 来源写明到哪天是 iFinD、哪天起是 tushare 反推。
"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd

from mstate import bridge
from mstate.lib.iv import load_ts_contracts


def test_load_ts_contracts_only_after_seam(tmp_path):
    d = tmp_path / "iv-ts"
    d.mkdir()
    pd.DataFrame({
        "date": pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-08", "2026-12-08", "2026-12-09"]),
        "under": ["510050", "510050", "510050", "510050", "588000"],
        "cp": ["C", "C", "P", "C", "C"], "strike": [2.9, 2.9, 2.9, 2.947, 1.5],
        "exp": pd.to_datetime(["2026-12-23"] * 5), "iv": [0.15, 0.16, np.nan, 0.17, 0.2],
        "std": [True, True, True, False, True]}).to_parquet(d / "ts_contracts.parquet", index=False)
    (d / "ts_contracts_info.json").write_text(json.dumps({"source": "s", "method": "m"}), "utf-8")
    r, info = load_ts_contracts(tmp_path, "2026-12-07")
    assert r["date"].dt.strftime("%Y-%m-%d").tolist() == ["2026-12-08"]   # 12-07 是 iFinD 的；没 IV、非标准、588000 都不取
    assert r["ym"].tolist() == [202612] and r["strike"].tolist() == [2.9]
    assert info["after"] == "2026-12-07" and info["first"] == info["last"] == "2026-12-08"
    assert info["iv_missing_rows"] == 1 and info["nonstd_rows_dropped"] == 1 and info["source"] == "s"
    r0, i0 = load_ts_contracts(tmp_path, None)
    assert r0.empty and i0 == {}
    assert load_ts_contracts(tmp_path, "2026-12-09")[0].empty


def _build_module():
    p = Path(__file__).resolve().parents[1] / "scripts" / "build_iv_ts.py"
    spec = importlib.util.spec_from_file_location("build_iv_ts", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_implied_inverts_bs():
    m = _build_module()
    cp = np.array(["C", "P", "C", "P"])
    S, K = np.full(4, 2.9), np.array([2.8, 2.8, 3.0, 3.0])
    T, r = np.full(4, 16 / 365), np.full(4, 0.016)
    sig = np.array([0.12, 0.15, 0.18, 0.2])
    iv = m.implied(cp, S, K, T, r, m.bs(cp, S, K, T, r, sig))
    assert np.allclose(iv, sig, atol=1e-6)
    low = m.implied(np.array(["C"]), np.array([3.0]), np.array([2.8]), np.array([0.05]), np.array([0.016]), np.array([0.1]))
    assert np.isnan(low[0])   # 低于内在价值下限


def test_bridge_iv_source_names_the_seam(tmp_path):
    idx = pd.to_datetime(["2026-12-07", "2026-12-08"])
    pd.DataFrame({"MS-15-01": [0.18, 0.19]}, index=idx).to_parquet(tmp_path / "lib_values.parquet")
    info = {}
    bridge.from_lib(pd.DataFrame(index=idx), tmp_path, info)
    assert info["iv_source"] == bridge.SOURCES["iv_source"]          # 没有 lib_meta.json：照旧
    assert not bridge.iv_is_substitute(info)
    (tmp_path / "lib_meta.json").write_text(json.dumps({"info": {
        "iv_user_contracts": {"last": "2026-12-07"}, "iv_ts_contracts": {"first": "2026-12-08"}}}), "utf-8")
    bridge.from_lib(pd.DataFrame(index=idx), tmp_path, info)
    assert "（到 2026-12-07）" in info["iv_source"] and "2026-12-08 起用 tushare 期权日线收盘价反推" in info["iv_source"]
    assert bridge.iv_is_substitute(info)   # 网站在 IV 项上标「替代口径」


def test_post_terms_after_exdiv():
    """接缝（12-07）以后 1-19 除息：除息前挂牌的合约从 1-19 起不用；1-19 起挂牌的用合约表；已算过的日子沿用存下的条款。"""
    m = _build_module()
    day = pd.to_datetime
    d = pd.DataFrame({
        "ts_code": ["老", "老", "中", "中", "新"], "under": "510300",
        "date": day(["2027-01-15", "2027-01-19", "2027-01-15", "2027-01-19", "2027-01-19"]),
        "list_date": day(["2026-11-02", "2026-11-02", "2026-12-24", "2026-12-24", "2027-01-19"]),
        "exercise_price": [3.947, 3.947, 4.046, 4.046, 4.0],                 # 除息后合约表里的行权价已经改过
        "std": [False, False, False, False, True], "name": ["老A", "老A", "中A", "中A", "新"]})
    t_last = pd.DataFrame({"ts_code": ["老"], "k_if": [4.0], "std_if": [True], "name_if": ["老"]})
    ex = {"510300": pd.DatetimeIndex(["2027-01-19"])}
    prev = pd.DataFrame({"date": day(["2027-01-15"]), "code": ["中"], "strike": [4.1], "std": [True], "name": ["中"]})
    x, st = m.post_terms(d, t_last, ex, prev)
    got = {(c, str(t.date())): (k, s) for c, t, k, s in zip(x["ts_code"], x["date"], x["exercise_price"], x["std"])}
    assert got[("老", "2027-01-15")] == (4.0, True)                          # 除息前：iFinD 的条款
    assert got[("中", "2027-01-15")] == (4.1, True)                          # 除息前：上次存下的条款，不用改过的合约表
    assert not got[("老", "2027-01-19")][1] and not got[("中", "2027-01-19")][1]
    assert got[("新", "2027-01-19")] == (4.0, True)
    assert st["post_seam_rows_adjusted_dropped"] == 2 and st["post_seam_rows_with_stored_terms"] == 1
    x0, st0 = m.post_terms(d.iloc[[0, 2]], t_last, {"510300": pd.DatetimeIndex([])}, None)      # 没除息：和以前一样
    assert x0["exercise_price"].tolist() == [4.0, 4.046] and st0["post_seam_rows_adjusted_dropped"] == 0


def test_exdiv_days_from_previous_close():
    m = _build_module()
    cal = pd.to_datetime(["2027-01-14", "2027-01-15", "2027-01-18", "2027-01-19", "2027-01-20"])
    f = pd.DataFrame({"close": [3.9, 4.0, 4.1, 4.0, 4.0], "pre_close": [3.8, 3.9, 4.0, 4.05, 4.0]}, index=cal)
    days = lambda x: [str(d.date()) for d in m.exdiv_days(x, cal)]
    assert days(f) == ["2027-01-19"]
    assert days(f.drop(cal[1])) == ["2027-01-19"]          # 日线缺了 1-15 一天：1-18 的前收盘对不上手里最后一个收盘价，不是除息
