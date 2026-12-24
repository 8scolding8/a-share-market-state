"""期权合约 IV 整段由 tushare 收盘价反推（用户 2026-12-24 定，不再前段 iFinD、后段反推）。

- load_ts_contracts 把早段和之后每天的接成一段，非标准、没有 IV 的不取；早段还没算时报错，不拿别的来源顶上。
- scripts/build_iv_ts.py 的早段只算一次，规则版本或接缝变了才重算；反推能还原 Black-Scholes 价格；价格不高于内在价值下限时不出值。
- 网站上的 IV 来源只写一个来源。
"""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate import bridge
from mstate.lib.iv import load_ts_contracts


def _contracts(rows):
    d = pd.DataFrame(rows, columns=["date", "under", "cp", "strike", "iv", "std"])
    return d.assign(date=pd.to_datetime(d["date"]), exp=pd.Timestamp("2026-12-23"))


def test_load_ts_contracts_joins_history_and_daily(tmp_path):
    assert load_ts_contracts(tmp_path)[0].empty
    d = tmp_path / "iv-ts"
    d.mkdir()
    _contracts([("2026-12-07", "510050", "C", 2.9, 0.99, True), ("2026-12-08", "510050", "C", 2.9, 0.16, True),
                ("2026-12-08", "510050", "P", 2.9, np.nan, True), ("2026-12-08", "510050", "C", 2.947, 0.17, False),
                ("2026-12-09", "588000", "C", 1.5, 0.2, True)]).to_parquet(d / "ts_contracts.parquet", index=False)
    with pytest.raises(FileNotFoundError):              # 早段还没算：报错，不悄悄用别的来源
        load_ts_contracts(tmp_path)
    _contracts([("2026-12-04", "510050", "C", 2.9, 0.14, True), ("2026-12-07", "510050", "C", 2.9, 0.15, True)]).to_parquet(d / "ts_hist.parquet", index=False)
    (d / "ts_contracts_info.json").write_text(json.dumps({"source": "s", "method": "m"}), "utf-8")
    r, info = load_ts_contracts(tmp_path)
    assert r["date"].dt.strftime("%m-%d").tolist() == ["12-04", "12-07", "12-08"] and r["iv"].tolist() == [0.14, 0.15, 0.16]   # 重叠那天以早段为准
    assert set(r["ym"]) == {202612} and set(r["strike"]) == {2.9}
    assert info["first"] == "2026-12-04" and info["last"] == "2026-12-08" and info["source"] == "s"
    assert info["iv_missing_rows"] == 1 and info["nonstd_rows_dropped"] == 1


def test_history_is_built_once(tmp_path, monkeypatch):
    m = _build_module()
    src, out = tmp_path / "src", tmp_path / "iv-ts"
    src.mkdir()
    (src / "f").write_bytes(b"1")
    (tmp_path / "iv-user").mkdir()
    day = pd.Timestamp("2016-01-05")
    pd.DataFrame({"date": [day], "under": ["510050"], "code": ["x"], "name": ["n"], "strike": [2.0], "std": [True]}).to_parquet(tmp_path / "iv-user" / "user_contracts.parquet")
    calls = []

    def fake(src_, a, b, terms, seam):
        calls.append((str(a.date()), str(b.date()), len(terms)))
        return _contracts([(str(b.date()), "510050", "C", 2.0, 0.2, True)]), [src_ / "f"], {}
    monkeypatch.setattr(m, "contracts", fake)
    m.history(src, out, tmp_path, day, log=lambda *a, **k: None)
    assert calls == [("2015-02-09", "2015-12-31", 0), ("2016-01-01", "2016-01-05", 1)]
    m.history(src, out, tmp_path, day, log=lambda *a, **k: None)
    assert len(calls) == 2                              # 第二次直接用存好的
    monkeypatch.setattr(m, "HIST_RULES", "new")
    m.history(src, out, tmp_path, day, log=lambda *a, **k: None)
    assert len(calls) == 4                              # 规则变了重算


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


def test_bridge_iv_source_is_one_source(tmp_path):
    idx = pd.to_datetime(["2026-12-07", "2026-12-08"])
    pd.DataFrame({"MS-15-01": [0.18, 0.19]}, index=idx).to_parquet(tmp_path / "lib_values.parquet")
    info = {}
    bridge.from_lib(pd.DataFrame(index=idx), tmp_path, info)
    assert info["iv_source"] == bridge.SOURCES["iv_source"]
    assert "tushare" in info["iv_source"] and "iFinD" not in info["iv_source"]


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
