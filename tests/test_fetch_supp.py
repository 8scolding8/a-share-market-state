"""补充来源（scripts/fetch_supp.py）的写入规则：新的追加，变了的记修订，不写截止日以后和没收盘的日子。不联网。"""
import importlib.util
from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture(scope="module")
def m():
    p = Path(__file__).resolve().parents[1] / "scripts" / "fetch_supp.py"
    spec = importlib.util.spec_from_file_location("fetch_supp", p)
    x = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(x)
    return x


def rows(root, name="s"):
    d = pd.read_parquet(root / "series" / f"{name}.parquet")
    return [(str(a.date()), str(b.date()), v) for a, b, v in zip(d["period_end"], d["release_date"], d["value"])]


def test_series_appends_and_records_revisions(m, tmp_path):
    s = m.Supp(tmp_path, "2026-12-21", pd.Timestamp("2026-12-22 20:00"))
    assert s.series("s", ["2026-12-17", "2026-12-18"], [1.0, 2.0], ["2026-12-17", "2026-12-18"], "x") == 2
    assert s.series("s", ["2026-12-18", "2026-12-21", "2026-12-22"], [2.5, 3.0, 4.0], ["2026-12-18", "2026-12-21", "2026-12-22"], "x") == 2
    assert rows(tmp_path) == [("2026-12-17", "2026-12-17", 1.0), ("2026-12-18", "2026-12-18", 2.0),
                              ("2026-12-18", "2026-12-22", 2.5), ("2026-12-21", "2026-12-21", 3.0)]     # 旧值还在；12-22 超过截止日没写
    assert s.series("s", ["2026-12-18", "2026-12-21"], [2.5, None], ["2026-12-18", "2026-12-21"], "x") == 0      # 和最新的修订一样：不动
    assert len(rows(tmp_path)) == 4 and s.last("series", "s") == pd.Timestamp("2026-12-21") and s.last("series", "没有") is None


def test_unsettled_day_is_not_written(m, tmp_path):
    s = m.Supp(tmp_path, "2026-12-22", pd.Timestamp("2026-12-22 11:00"))      # 盘中
    s.series("s", ["2026-12-21", "2026-12-22"], [1.0, 9.0], ["2026-12-21", "2026-12-22"], "x")
    assert [r[0] for r in rows(tmp_path)] == ["2026-12-21"]


def test_bars_replace_same_day_and_drop_empty_volume(m, tmp_path):
    s = m.Supp(tmp_path, "2026-12-21", pd.Timestamp("2026-12-22 20:00"))
    b = lambda ds, c, v: pd.DataFrame({"date": ds, "open": c, "high": c, "low": c, "close": c, "volume": v, "amount": 1.0})
    s.bars("000985", b(["2026-12-17", "2026-12-18"], [1.0, 2.0], [5.0, 5.0]), "csindex")
    assert s.bars("000985", b(["2026-12-18", "2026-12-20", "2026-12-21"], [2.2, 2.2, 3.0], [5.0, 0.0, 6.0]), "csindex") == 3
    d = pd.read_parquet(tmp_path / "bars" / "000985.parquet")
    assert [str(x.date()) for x in d["date"]] == ["2026-12-17", "2026-12-18", "2026-12-21"] and d["close"].tolist() == [1.0, 2.2, 3.0]


@pytest.mark.parametrize("day, ok", [("2026-12-18", True), ("2026-11-30", False), (None, False)])
def test_stale_or_empty_source_is_reported(m, tmp_path, monkeypatch, capsys, day, ok):
    """接口不报错但给空表、或只给到三周前：要报成没取到。"""
    import sys
    import types
    c = ["日期", "开盘", "最高", "最低", "收盘", "成交量", "成交金额", "滚动市盈率"]
    ak = types.SimpleNamespace(index_hist_csindex=lambda **k: pd.DataFrame([[day, 1, 1, 1, 1, 5, 1, 15.0]] if day else [], columns=c))
    monkeypatch.setitem(sys.modules, "akshare", ak)
    monkeypatch.setattr(m, "default_timeout", lambda *a: None)
    assert m.main(["--supp", str(tmp_path), "--end", "2026-12-21", "--tasks", "csi_pe"]) == 0
    assert f'"ok": {str(ok).lower()}' in capsys.readouterr().out


def test_two_revisions_on_one_day_do_not_pile_up(m, tmp_path):
    s = m.Supp(tmp_path, "2026-12-22", pd.Timestamp("2026-12-22 20:00"))
    ds = list(pd.bdate_range("2026-06-01", "2026-12-22"))
    for add in (1.0, 1.1, 1.2):
        s.series("s", ds, [i + add for i in range(len(ds))], ds, "x")
    assert [s.series("s", ds, [i + 1.2 for i in range(len(ds))], ds, "x") for _ in range(3)] == [0, 0, 0]
