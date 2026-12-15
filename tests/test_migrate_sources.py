"""12-14 换 tushare 时定的几处口径（用户 12-14：采集换 tushare、只算新增的几天）。

- 期权 PCR：有原始层时成交量（MS-14-01）和持仓量（MS-14-04）都用 tushare 逐合约汇总（持仓量 12-16 起，用户 12-16 定「全部用 tushare」）；
  持仓量不计当天到期的合约（我定 12-16）。没有原始层时用交易所每日统计。
- scripts/fetch_lib.py 整段重取的表只追加不覆盖：旧文件里这次没取到的日子留着（12-14 sw_style 整份覆盖丢过两天）。
- 申万一级行业类指标：有行情的行业不足 SW_MIN_IND 个的日子不出值（tushare 申万日线 2014-02-21 以前只有 4～20 个行业）。
"""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

from mstate.lib import compute as LC
from mstate.lib import extra as X

REPO = Path(__file__).resolve().parents[1]


def _ex_stats(d: Path, name: str, rows: list[dict]) -> None:
    (d / "lib-extra" / "raw").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).astype(str).to_parquet(d / "lib-extra" / "raw" / f"{name}_2026.parquet", index=False)


def test_option_pcr_volume_and_oi_from_tushare(tmp_path):
    cal = pd.DatetimeIndex(["2026-12-10", "2026-12-11"])
    # 交易所统计故意和 tushare 不同：有原始层时两个 PCR 都不用它
    _ex_stats(tmp_path, "opt_stats_sse", [
        {"date": "2026-12-10", "合约标的代码": "510050", "认购成交量": "999", "认沽成交量": "1", "未平仓认购合约数": "100", "未平仓认沽合约数": "50"},
        {"date": "2026-12-11", "合约标的代码": "510050", "认购成交量": "999", "认沽成交量": "1", "未平仓认购合约数": "100", "未平仓认沽合约数": "80"}])
    q = tmp_path / "p2-raw" / "tushare"
    (q / "trade_cal").mkdir(parents=True)
    (q / "opt_basic").mkdir()
    (q / "opt_daily").mkdir()
    # 第三个合约（认沽）12-11 到期：12-10 的持仓量计入，12-11 收盘后已了结不计；成交量两天都计
    pd.DataFrame({"ts_code": ["10000001.SH", "10000002.SH", "10000003.SH"], "opt_code": ["OP510050.SH"] * 3,
                  "call_put": ["C", "P", "P"], "maturity_date": ["20270624", "20270624", "20261211"]}
                 ).to_parquet(q / "opt_basic" / "opt_basic_SSE.parquet", index=False)
    pd.DataFrame({"ts_code": ["10000001.SH", "10000002.SH", "10000003.SH"] * 2, "trade_date": ["20261210"] * 3 + ["20261211"] * 3,
                  "vol": [200.0, 60.0, 40.0, 400.0, 60.0, 40.0], "oi": [10.0, 4.0, 3.0, 10.0, 5.0, 3.0]}
                 ).to_parquet(q / "opt_daily" / "opt_daily_SSE_2026.parquet", index=False)
    o = X.option_pcr(tmp_path, cal)
    assert o["MS-14-01"].tolist() == [0.5, 0.25]          # tushare 成交量：(60+40)/200、(60+40)/400
    assert o["MS-14-04"].tolist() == [0.7, 0.5]           # tushare 持仓量：(4+3)/10；12-11 到期的 3 张不计，5/10


def test_option_pcr_without_p2_uses_exchange(tmp_path):
    cal = pd.DatetimeIndex(["2026-12-11"])
    _ex_stats(tmp_path, "opt_stats_sse", [
        {"date": "2026-12-11", "合约标的代码": "510050", "认购成交量": "200", "认沽成交量": "50", "未平仓认购合约数": "100", "未平仓认沽合约数": "80"}])
    o = X.option_pcr(tmp_path, cal)
    assert o["MS-14-01"].tolist() == [0.25] and o["MS-14-04"].tolist() == [0.8]


def _fetch_lib():
    spec = importlib.util.spec_from_file_location("fetch_lib", REPO / "scripts" / "fetch_lib.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_append_only_keeps_days_missing_from_refetch(tmp_path):
    fl = _fetch_lib()
    p = tmp_path / "sw_style.parquet"
    pd.DataFrame({"代码": ["801271"] * 3, "日期": ["2026-12-02", "2026-12-03", "2026-12-04"], "收盘": [1.0, 2.0, 3.0]}).to_parquet(p, index=False)
    # 这次接口漏了 12-02、12-04，12-03 有修订，12-05 是新的
    fl._append_only(p, pd.DataFrame({"代码": ["801271"] * 2, "日期": ["2026-12-03", "2026-12-05"], "收盘": [2.5, 5.0]}), "代码")
    x = pd.read_parquet(p)
    assert x["日期"].tolist() == ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05"]
    assert x["收盘"].tolist() == [1.0, 2.5, 3.0, 5.0]


def test_release_sum_point_in_time():
    cal = pd.bdate_range("2026-01-01", periods=12)
    d = lambda i: cal[i]  # noqa: E731
    df = pd.DataFrame({
        "period_end": [d(0), d(0), d(1), d(1), d(2)],
        "release_date": [d(1), d(3), d(2), d(9), d(4)],     # 第 0 期 d3 修订（窗口内），第 1 期 d9 修订（已出 3 日窗口）
        "value": [0.0, 5.0, 2.0, 100.0, 1.0]})
    s = LC.release_sum(df, cal, 3)
    # 覆盖期从 d1 开始，满 3 天（d3）才出数
    assert s.iloc[:3].isna().all()
    # d3：第 0 期（d1 公布，d3 修订为 5）+ 第 1 期（d2，2）= 7；d4：第 0 期出窗口，第 1 期 2 + 第 2 期 1 = 3
    assert s.iloc[3] == 7.0 and s.iloc[4] == 3.0
    # d5：第 1 期（d2 公布，窗口 d2～d4）出窗口，只剩第 2 期 1；d9 的修订（出窗口以后）不计
    assert s.iloc[5] == 1.0 and s.iloc[9] == 0.0 and s.iloc[10] == 0.0


def test_sw_min_industries():
    assert LC.SW_MIN_IND == 24
    # 与 compute_lib 里 MS-09-02 同一写法：行业数不足门槛的日子不出值
    r = pd.DataFrame(0.01, index=range(2), columns=range(31))
    r.iloc[1, 20:] = np.nan                                  # 第二天只有 20 个行业有行情
    have = r.notna()
    nh = have.sum(axis=1)
    v = (((r > 0) & have).sum(axis=1) / nh).where(nh >= LC.SW_MIN_IND)
    assert v.iloc[0] == 1.0 and np.isnan(v.iloc[1])
