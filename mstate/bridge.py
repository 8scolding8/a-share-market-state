"""方案 v3.1 改用三级指标库里按 P0-1 算好的几列（用户 2026-12-09 要求：IV 接进温度分，「方法与数据」页「已知缺口」里有数据的都补上）。

指标库（python -m mstate lib → derived/lib_values.parquet）已经用补抓的数据按 P0-1 算了下面几列，v3.1 原来的口径是替代或缺项：

  MS-15-01 / 02 / 04  300ETF、50ETF、500ETF 期权 30 日平值 IV（tushare 期权日线收盘价反推的合约 IV，
                      2015 年起整段同一个来源，用户 2026-12-24 定；按 P0-1 插值）。
                      原来 v3.1 不用 IV（用户 12-02 定），现在进温度分的 IV 项（方案 3.1：三者可用项分位等权）
                      和底部修复的 IV 条件（第六章）。
  MS-27-01            全A PE（TTM）：tushare 个股总市值 + 归母净利润，按 P0-1 含亏损公司计算。
                      原来用中证全指公布的滚动市盈率代替。
  OS-07-01 / OS-08-01 国家队 ETF 净申赎：tushare 10 只 ETF 的全部历史份额（含深交所 3 只）。
                      原来深交所 3 只只有 2 天份额，没有用。

两边用同一份数值，市场状态各页与超跌分级、三级指标页的读数不再分叉。没有指标库结果时什么都不改，保持原来的口径。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

LIB_COLS = ("MS-15-01", "MS-15-02", "MS-15-04", "MS-27-01", "OS-07-01", "OS-08-01")
IV_CODES = ("MS-15-01", "MS-15-02", "MS-15-04")   # 方案 3.1：IV 分位 = 三者可用项分位的等权平均

SOURCES = {
    "iv_source": "tushare 期权日线收盘价反推的合约 IV（2015-02-09 起整段同一个来源），按 P0-1 插值成 30 日平值（与三级指标库同一份）",
    "pe_source": "tushare 个股总市值 + 归母净利润，按 P0-1 计算（含亏损公司，与三级指标库同一份）",
    "etf_source": "tushare 场内 ETF 每日份额 × 收盘价（与三级指标库同一份）",
}


def fix_old_sources(info: dict) -> dict:
    """导航分四块（用户 12-09）以前写的 derived/info.json，来源说明是「与 08 页三级指标库同一份」：读的时候改成上面 SOURCES 的写法。
    网站和评估报告都经过这里（`python -m mstate site` 不重跑计算，info.json 要到下次 `mstate run` 才换成新写法）。"""
    return {k: re.sub(r"\s?08 页三级指标库", "三级指标库", v) if isinstance(v, str) else v for k, v in info.items()}


def from_lib(ind: pd.DataFrame, der: str | Path, info: dict) -> pd.DataFrame:
    """把指标库的 LIB_COLS 换进（或加进）v3.1 的指标表，按日期对齐；info 记下来源。没有 lib_values.parquet 时原样返回。"""
    f = Path(der) / "lib_values.parquet"
    if not f.is_file():
        return ind
    lib = pd.read_parquet(f)
    cols = [c for c in LIB_COLS if c in lib.columns]
    if not cols:
        return ind
    ind = ind.copy()
    for c in cols:
        ind[c] = lib[c].reindex(ind.index)
    info["lib_cols"] = cols
    if any(c in cols for c in IV_CODES):
        info["iv_source"] = SOURCES["iv_source"]
    if "MS-27-01" in cols:
        info["pe_source"] = SOURCES["pe_source"]
    if "OS-07-01" in cols:
        from .lib.extra import NT_ETFS
        info["etf_source"] = SOURCES["etf_source"]
        info["etf_used"] = list(NT_ETFS)
    return ind
