"""hist/ 历史段的接缝（用户 12-09 要求补历史）：接缝以前用 hist/，接缝当天起用现有数据，一格不换；
接缝以前的除权参考价用交易所前收盘。全部用构造数据，不依赖真实数据目录。"""
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.data import Data
from mstate.inputs import stock_block

SEAM = pd.Timestamp("2014-04-14")
FUND0 = pd.Timestamp("2014-04-15")
CUR = pd.bdate_range("2014-04-08", "2014-04-22")     # 现有个股文件的日期（接缝以前的行故意写错，应被丢掉）
HIST = pd.bdate_range("2014-04-01", "2014-04-15")    # hist 表的日期（接缝以后的行故意写错，应被丢掉）
N = 520                                              # trading_calendar 要求每天至少 500 只
CODES = [f"{i:06d}" for i in range(1, N + 1)]
GONE = "600999"                                      # 只在 hist 里的退市股


def _w(index, cols, v):
    w = pd.DataFrame(np.float32(v), index=pd.DatetimeIndex(index, name="date"), columns=cols)
    w.columns.name = None
    return w


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("hist")
    (tmp_path / "stocks").mkdir()
    (tmp_path / "meta").mkdir()
    (tmp_path / "fundamentals").mkdir()
    (tmp_path / "bars").mkdir()
    h = tmp_path / "hist"
    (h / "bars").mkdir(parents=True)
    pre_cur = CUR < SEAM
    for c in CODES:
        close = np.where(pre_cur, 99.0, 9.5 if c == "000001" else 10.0)
        pd.DataFrame({"date": CUR, "open": close, "high": close + 0.1, "low": close, "close": close, "volume": 1e5,
                      "amount": 1e6, "turnover": 1.0, "cash": 0.0, "ratio": 0.0}).to_parquet(tmp_path / "stocks" / f"{c}.parquet")
    pd.DataFrame({"date": CUR, "is_st": 0.0, "pe_ttm": 20.0, "pb_mrq": 2.0, "trading": 1.0}).to_parquet(
        tmp_path / "fundamentals" / "000001.parquet")
    pd.DataFrame({"code": CODES, "name": "x", "list_date": pd.Timestamp("2000-01-04"), "delist_date": pd.NaT,
                  "board": "main", "is_st_now": False}).to_parquet(tmp_path / "meta" / "stocks.parquet")
    bd = pd.bdate_range("2015-01-05", periods=3)
    pd.DataFrame({"date": bd, "open": 1.0, "high": 1.0, "low": 1.0, "close": [5.0, 6.0, 7.0], "volume": 1.0, "amount": 1.0}
                 ).to_parquet(tmp_path / "bars" / "000985.parquet", index=False)

    cols = CODES + [GONE]
    close = _w(HIST, cols, 10.0)
    close.loc[HIST >= SEAM] = 77.0
    close.loc[pd.Timestamp("2014-04-09"):, "000001"] = 9.5          # 4-09 除息 0.5 元
    close.loc[pd.Timestamp("2014-04-11"):, GONE] = np.nan            # 4-10 起退市
    pre = close.shift(1)
    pre.loc[pd.Timestamp("2014-04-09"), "000001"] = 9.5             # 交易所前收盘已按除息调整
    hi = close + 0.2
    for k, w in {"close": close, "preclose": pre, "amount": _w(HIST, cols, 1e6).where(close.notna()),
                 "turnover": _w(HIST, cols, 1.0).where(close.notna()), "high": hi}.items():
        w.astype("float32").to_parquet(h / f"panel_{k}.parquet")
    _w(HIST, cols, 0.0).to_parquet(h / "fund_is_st.parquet")
    pb = _w(HIST, cols, 3.0)
    pb.loc[HIST >= FUND0] = 77.0
    pb.to_parquet(h / "fund_pb_mrq.parquet")
    pd.DataFrame({"date": pd.DatetimeIndex(["2014-12-30", "2014-12-31", "2015-01-05"]), "open": 1.0, "high": 1.0,
                  "low": 1.0, "close": [3.0, 4.0, 77.0], "volume": 1.0, "amount": 1.0}).to_parquet(h / "bars" / "000985.parquet", index=False)
    pd.DataFrame({"code": [GONE, "000001"], "name": ["gone", "dup"], "list_date": pd.Timestamp("2000-01-04"),
                  "delist_date": [pd.Timestamp("2014-04-10"), pd.NaT], "board": "main", "is_st_now": False}
                 ).to_parquet(h / "meta_extra.parquet", index=False)
    (h / "source.json").write_text(json.dumps({"seam": str(SEAM.date()), "fund_before": str(FUND0.date())}), "utf-8")
    return tmp_path


def test_panel_seam_takes_hist_before_and_current_after(root):
    P = Data(root).panel()
    c = P["close"]
    assert c.index.min() == HIST[0] and c.index.max() == CUR[-1]
    assert (c.loc[c.index < SEAM, "000002"] == 10.0).all()           # hist 段，不是现有文件里的 99
    assert (c.loc[c.index >= SEAM, "000002"] == 10.0).all()          # 现有段，不是 hist 里的 77
    assert GONE in c.columns and c.loc[c.index >= SEAM, GONE].isna().all()
    assert P["preclose"].loc[c.index >= SEAM].isna().all().all()     # 现有段没有前收盘，照旧由前收、派现、送转算
    assert P["preclose"].loc[pd.Timestamp("2014-04-09"), "000001"] == np.float32(9.5)
    assert P["cash"].loc[c.index < SEAM].isna().all().all()          # hist 没有派现表：前段为空


def test_use_hist_false_is_untouched(root):
    c = Data(root, use_hist=False).panel()["close"]
    assert c.index.min() == CUR[0] and (c.loc[c.index < SEAM, "000002"] == 99.0).all()
    assert GONE not in c.columns
    assert len(Data(root, use_hist=False).meta()) == N


def test_stock_wide_fundamentals_bars_meta(root):
    d = Data(root)
    hi = d.stock_wide(("high",))["high"]
    assert hi.loc[pd.Timestamp("2014-04-01"), "000002"] == np.float32(10.2)
    assert hi.loc[SEAM, "000002"] == np.float32(10.1)
    F = d.fundamentals()
    assert (F["pb_mrq"].loc[F["pb_mrq"].index < FUND0, "000002"] == 3.0).all()
    assert (F["pb_mrq"].loc[F["pb_mrq"].index >= FUND0, "000001"] == 2.0).all()
    assert F["pb_mrq"].loc[F["pb_mrq"].index >= FUND0, "000002"].isna().all()   # 现有 fundamentals 里没有这只
    b = d.bars("000985")["close"]
    assert list(b) == [3.0, 4.0, 5.0, 6.0, 7.0]                        # hist 只接到现有日线之前
    m = d.meta()
    assert GONE in m.index and m.loc["000001", "name"] == "x"          # 现有名单里已有的代码不被覆盖


def test_bars_drops_copied_placeholder_row(tmp_path):
    """中证指数公司下载在起始日 2015-01-01（元旦）多写一行，开高低收量额全抄自 2015-01-05：去掉。
    相邻两天收盘相同但成交量不同的是真交易日，保留。"""
    (tmp_path / "stocks").mkdir()
    (tmp_path / "bars").mkdir()
    dates = pd.DatetimeIndex(["2014-12-31", "2015-01-01", "2015-01-05", "2015-01-06", "2015-01-07"])
    px = [1.0, 2.0, 2.0, 3.0, 3.0]
    pd.DataFrame({"date": dates, "open": px, "high": px, "low": px, "close": px, "volume": [5.0, 6.0, 6.0, 7.0, 8.0],
                  "amount": [5.0, 6.0, 6.0, 7.0, 8.0]}).to_parquet(tmp_path / "bars" / "000985.parquet", index=False)
    b = Data(tmp_path).bars("000985")
    assert [t.strftime("%m-%d") for t in b.index] == ["12-31", "01-05", "01-06", "01-07"]
    assert b["close"].pct_change().loc["2015-01-05"] == 1.0     # 01-05 的涨幅不再落在元旦那天


@pytest.mark.skipif(not (Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser()
                         / "derived" / "indicators.parquet").exists(), reason="本机没有 derived/indicators.parquet")
def test_real_bars_have_no_rows_off_the_calendar():
    """真实数据：每个指数日线在指标表日历范围内的日子都是指标表的交易日（指标表日历由个股面板定）。"""
    root = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser()
    cal = pd.read_parquet(root / "derived" / "indicators.parquet", columns=[]).index
    d, bad = Data(root), {}
    for p in sorted((root / "bars").glob("*.parquet")):
        b = d.bars(p.stem)
        x = b.index[(b.index >= cal.min()) & (b.index <= cal.max())].difference(cal)
        if len(x):
            bad[p.stem] = [t.date().isoformat() for t in x[:3]]
    assert not bad, bad


def test_preclose_handles_ex_dividend_before_seam(root):
    out, info = stock_block(Data(root), log=lambda *_: None, use_fund=False)
    assert out.index.min() == HIST[0]
    # 4-09 除息：按交易所前收盘算收益为 0；若按前一日收盘算是 −5%
    assert np.allclose(out["EW"], 1000.0)
    assert np.allclose(out["AD"], 0.0)
    assert info["hist"]["seam"] == str(SEAM.date())
