"""三级指标库的独立重算（第二阶段第 4 步「补测试」）。

除最后一项外，不调用 mstate.lib 的任何代码：按 P0-1 的定义（公式、窗口、分位规则）在这里另写一遍，
与 derived/lib_values.parquet、lib_pct.parquet、lib_eval.json 比对。读数据只用 pandas 直接读 parquet
（个股宽表：新目录读 panel/*.parquet 和 fund/is_st.parquet，旧目录读 cache/ms_panel_*.parquet，就是 mstate lib 计算时用的那份）。
本机没有 derived/lib_* 时整份跳过（与 test_lib.py 的 needs_lib 相同）。

覆盖：
1. 时间序列类，全期逐日：均线位置、均线排列、斜率、乖离、布林、RSI（Wilder）、回撤、波动、相对强弱、
   A/D 线变化与位置、背离、放量、6 个右侧确认。
2. 个股类，抽 3 个日期（2018-10-19、2024-02-05、2025-04-07）逐只重算：股票池 U / U^L、等权日收益、上涨家数占比、
   微盘 400 选股及其当日收益、微盘平均相关性、申万一级行业贡献集中度（前 3 / 前 5）和 HHI。
3. 抽 3 个指标（MS-01-04 市场状态、OS-10-01 超跌反弹、MS-27-01 估值）：滚动分位，以及 7 档的天数、事件数、
   上涨概率、Wilson 区间、中位数、平均数、全部日子的基准、当前所在档，两个统计标的 × 三个持有期，与 lib_eval.json 一致。
4. 负向泡沫 OS-06-01：缓存与数值表一致，每日读数是「满足条件的窗口数 ÷ 24」。缓存只存每日置信度，
   不存逐窗口的拟合参数，所以四个条件的计数用构造的拟合结果核对 lppl.confidence_day（这一项调用 mstate.lib，
   测的是它的计数规则本身）。
"""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser()
DER = ROOT / "derived"
EXTRA = Path(os.environ.get("MSTATE_EXTRA", str(ROOT.parent))).expanduser()
CATALOG = Path(__file__).resolve().parents[1] / "config" / "p01_catalog.json"


def _lib_end() -> pd.Timestamp:
    """指标库的截止日：derived/lib_meta.json 的 asof（2026-12-09 起 `mstate lib --end` 可设截止日，不再固定 2026-12-01）。"""
    p = DER / "lib_meta.json"
    if p.exists():
        a = json.loads(p.read_text("utf-8")).get("asof")
        if a:
            return pd.Timestamp(a)
    return pd.Timestamp("2026-12-01")


END = _lib_end()
needs_lib = pytest.mark.skipif(not (DER / "lib_meta.json").exists(), reason="本机没有 derived/lib_* 计算结果")
PANEL = ("close", "cash", "ratio", "amount", "turnover")
WIDE = ("close", "preclose", "amount", "turnover")   # build.py 生成的新目录（tushare）：panel/ 宽表，没有派现送转，用交易所前收盘
IS_WIDE = (ROOT / "panel" / "close.parquet").exists()
needs_panel = pytest.mark.skipif(
    not (all((ROOT / "panel" / f"{f}.parquet").exists() for f in WIDE) if IS_WIDE
         else all((ROOT / "cache" / f"ms_panel_{f}.parquet").exists() for f in PANEL)),
    reason="本机没有个股宽表")
DATES = ["2018-10-19", "2024-02-05", "2025-04-07"]


# ---------------------------------------------------------------------- 读数据（不经 mstate）
def _bars(code: str) -> pd.DataFrame:
    """指数日线：同一日期取最后一行；成交量为 0 的占位行不是交易日；与下一行开高低收量额全同的行
    （中证指数公司下载在 2015-01-01 写的那行，抄自 2015-01-05）不是交易日；截止到指标库的截止日（END）。
    有 hist/bars/{code}.parquet（scripts/build_hist.py，tushare 补的更早历史）时，把它在现有日线第一天以前的行接到前面。"""
    d = pd.read_parquet(ROOT / "bars" / f"{code}.parquet")
    d = d.drop_duplicates("date", keep="last").set_index("date").sort_index()
    hp = ROOT / "hist" / "bars" / f"{code}.parquet"
    if (ROOT / "hist" / "source.json").exists() and hp.exists():
        h = pd.read_parquet(hp).drop_duplicates("date", keep="last").set_index("date").sort_index()
        h = h.loc[h.index < d.index.min(), [c for c in d.columns if c in h.columns]]
        d = pd.concat([h.astype({c: d[c].dtype for c in h.columns if d[c].dtype.kind == "f"}), d])
    if "volume" in d:
        d = d[~(d["volume"] == 0)]
    six = ["open", "high", "low", "close", "volume", "amount"]
    if set(six) <= set(d.columns):
        nxt = d[six].shift(-1)
        d = d[~(d[six] == nxt).all(axis=1)]
    return d[d.index <= END]


@pytest.fixture(scope="module")
def vals():
    return pd.read_parquet(DER / "lib_values.parquet")


@pytest.fixture(scope="module")
def wa_bars():
    return _bars("000985")


# ---------------------------------------------------------------------- 小工具（numpy 写法，不用 pandas 的 rolling）
def sma(x: np.ndarray, n: int) -> np.ndarray:
    """n 日简单平均；窗口里有空值或不满 n 天记空。用精确求和（math.fsum）再除：收盘价恰好等于均线的日子
    （如 2020-12-23 中证全指收盘 = 5 日均线 5480.68）比较「站上」时不能有末位舍入误差。"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    for t in range(n - 1, len(x)):
        w = x[t - n + 1: t + 1]
        if not np.isnan(w).any():
            out[t] = math.fsum(w) / n
    return out


def sstd(x: np.ndarray, n: int) -> np.ndarray:
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).std(axis=1, ddof=1)
    return out


def smin(x, n):
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).min(axis=1)   # 窗口里有空值时 min 为空
    return out


def smax(x, n):
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        out[n - 1:] = np.lib.stride_tricks.sliding_window_view(x, n).max(axis=1)
    return out


def lag(x, k):
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if k < len(x):
        out[k:] = x[:len(x) - k]
    return out


def ret_n(x, n):
    return np.asarray(x, float) / lag(x, n) - 1


def label(cond, *inputs):
    """0/1（或 −1/0/1）信号；任一输入为空的日子记空。"""
    v = np.asarray(cond, float).copy()
    for s in inputs:
        v[np.isnan(np.asarray(s, float))] = np.nan
    return v


def pct_def(x: np.ndarray, w: int) -> np.ndarray:
    """P0-1 符号说明的 Pct(X,W)：窗口 k=0…W−1 内有值的日子里 ≤ 当日值的占比，有效数 < 0.4W 不出值。"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    need = math.ceil(0.4 * w)
    for t in range(len(x)):
        if np.isnan(x[t]):
            continue
        win = x[max(0, t - w + 1): t + 1]
        win = win[~np.isnan(win)]
        if len(win) >= need:
            out[t] = np.count_nonzero(win <= x[t]) / len(win)
    return out


def on_cal(arr: np.ndarray, own: pd.DatetimeIndex, cal: pd.DatetimeIndex) -> np.ndarray:
    """在指数自己的日线上算好，再对齐到交易日历。"""
    return pd.Series(arr, index=own).reindex(cal).to_numpy()


def same(code: str, mine, lib: pd.Series, exact: bool = False):
    a = np.asarray(mine, float)
    b = lib.to_numpy(dtype=float)
    na, nb = np.isnan(a), np.isnan(b)
    bad = np.flatnonzero(na != nb)
    assert bad.size == 0, f"{code} 空值位置不同：{len(bad)} 天，最早 {lib.index[bad[0]].date()}（重算 {a[bad[0]]}，库 {b[bad[0]]}）"
    m = ~na
    if exact:
        diff = np.flatnonzero(a[m] != b[m])
    else:
        diff = np.flatnonzero(~np.isclose(a[m], b[m], rtol=1e-9, atol=1e-12))
    if diff.size:
        i = np.flatnonzero(m)[diff[0]]
        raise AssertionError(f"{code} 有 {diff.size} 天不同，最早 {lib.index[i].date()}：重算 {a[i]!r}，库 {b[i]!r}")


# ---------------------------------------------------------------------- 1. 时间序列类
@needs_lib
def test_wa_trend_and_oversold_series(vals, wa_bars):
    """加权全A（中证全指 000985）上的均线位置、排列、斜率、乖离、布林、RSI、回撤、波动、涨跌幅。"""
    cal = vals.index
    own = wa_bars.index
    wa = wa_bars["close"].to_numpy(dtype=float)
    ma = {n: sma(wa, n) for n in (5, 10, 20, 60, 120, 250)}
    sd20 = sstd(wa, 20)
    lr = np.log(wa / lag(wa, 1))
    exp = {
        "MS-01-01": wa / ma[20] - 1, "MS-01-02": wa / ma[60] - 1, "MS-01-03": wa / ma[120] - 1, "MS-01-04": wa / ma[250] - 1,
        "MS-02-02": ma[20] / ma[120] - 1, "MS-02-05": ma[60] / lag(ma[60], 20) - 1,
        "MS-03-01": ret_n(wa, 60), "MS-03-02": ret_n(wa, 120),
        "MS-10-01": np.sqrt(252) * sstd(lr, 20), "MS-10-02": np.sqrt(252) * sstd(lr, 60),
        "OS-01-05": ret_n(wa, 20), "OS-01-15": ret_n(wa, 5), "OS-01-16": ret_n(wa, 40),
        "OS-01-07": (wa - (ma[20] - 2 * sd20)) / wa,
        "OS-01-09": wa / smax(wa, 250) - 1,
        "OS-01-11": (wa - ma[20]) / ma[20] * 100, "OS-01-12": (wa - ma[60]) / ma[60] * 100,
    }
    for code, a in exp.items():
        same(code, on_cal(a, own, cal), vals[code])

    # 均线排列：20 > 60 > 120 为 1，20 < 60 < 120 为 −1，其余 0；120 日线出来以前记空
    al = np.where((ma[20] > ma[60]) & (ma[60] > ma[120]), 1.0, np.where((ma[20] < ma[60]) & (ma[60] < ma[120]), -1.0, 0.0))
    al[np.isnan(ma[120])] = np.nan
    same("MS-02-01", on_cal(al, own, cal), vals["MS-02-01"], exact=True)

    # OS-09-01 均线确认：站上 5 日线，或连续两天站上 10 日线
    c9 = (wa > ma[5]) | ((wa > ma[10]) & (lag(wa, 1) > lag(ma[10], 1)))
    same("OS-09-01", on_cal(label(c9, lag(ma[10], 1)), own, cal), vals["OS-09-01"], exact=True)

    # RSI14（Wilder 平滑；第 14 日的初值取前 14 个涨跌的简单平均）
    d = np.diff(wa, prepend=np.nan)
    g, lo = np.clip(d, 0, None), np.clip(-d, 0, None)
    rsi = np.full(len(wa), np.nan)
    ag, al_ = g[1:15].sum() / 14, lo[1:15].sum() / 14
    rsi[14] = 100.0 if al_ == 0 else 100 - 100 / (1 + ag / al_)
    for t in range(15, len(wa)):
        ag = (13 * ag + g[t]) / 14
        al_ = (13 * al_ + lo[t]) / 14
        rsi[t] = 100.0 if al_ == 0 else 100 - 100 / (1 + ag / al_)
    same("OS-10-01", on_cal(rsi, own, cal), vals["OS-10-01"])


@needs_lib
def test_ew_series(vals, wa_bars):
    """等权全A（数值表里的 EW 列）上的同一批写法，以及加权减等权的相对强弱。"""
    cal = vals.index
    ew = vals["EW"].to_numpy(dtype=float)
    ma = {n: sma(ew, n) for n in (20, 60, 120, 250)}
    sd20 = sstd(ew, 20)
    r20_wa = on_cal(ret_n(wa_bars["close"].to_numpy(dtype=float), 20), wa_bars.index, cal)
    exp = {
        "MS-01-05": ew / ma[20] - 1, "MS-01-06": ew / ma[60] - 1, "MS-01-07": ew / ma[120] - 1, "MS-01-08": ew / ma[250] - 1,
        "MS-02-04": ma[20] / ma[120] - 1, "MS-02-06": ma[60] / lag(ma[60], 20) - 1,
        "MS-03-03": ret_n(ew, 60), "MS-03-04": ret_n(ew, 120), "MS-04-01": r20_wa - ret_n(ew, 20),
        "OS-01-06": ret_n(ew, 20), "OS-01-18": ret_n(ew, 5), "OS-01-19": ret_n(ew, 40),
        "OS-01-08": (ew - (ma[20] - 2 * sd20)) / ew, "OS-01-10": ew / smax(ew, 250) - 1,
        "OS-01-13": (ew - ma[20]) / ma[20] * 100, "OS-01-14": (ew - ma[60]) / ma[60] * 100,
    }
    for code, a in exp.items():
        same(code, a, vals[code])
    al = np.where((ma[20] > ma[60]) & (ma[60] > ma[120]), 1.0, np.where((ma[20] < ma[60]) & (ma[60] < ma[120]), -1.0, 0.0))
    al[np.isnan(ma[120])] = np.nan
    same("MS-02-03", al, vals["MS-02-03"], exact=True)


@needs_lib
def test_relative_strength(vals, wa_bars):
    """指数之间 20 日涨跌幅之差（各指数在自己的日线上算，再对齐）。"""
    cal = vals.index
    r20 = {k: on_cal(ret_n(_bars(f).loc[:, "close"].to_numpy(dtype=float), 20), _bars(f).index, cal)
           for k, f in {"WA": "000985", "000016": "000016", "000300": "000300", "000852": "000852", "399303": "sz399303",
                        "932000": "932000", "399370": "sz399370", "399371": "sz399371", "000918": "000918", "000919": "000919"}.items()}
    exp = {"MS-04-02": r20["WA"] - r20["399303"], "MS-04-03": r20["WA"] - r20["932000"],
           "MS-33-01": r20["000016"] - r20["000852"], "MS-33-02": r20["000300"] - r20["399303"],
           "MS-34-01": r20["399370"] - r20["399371"], "MS-34-02": r20["000918"] - r20["000919"]}
    for code, a in exp.items():
        same(code, a, vals[code])


@needs_lib
def test_breadth_volume_and_right_side(vals, wa_bars):
    """A/D 线变化与位置、背离、炸板率、放量，以及 6 个右侧确认（OS-09-01 在上面）。"""
    cal = vals.index
    own = wa_bars.index
    wa = wa_bars["close"].to_numpy(dtype=float)
    min10, max10 = on_cal(smin(wa, 10), own, cal), on_cal(smax(wa, 10), own, cal)
    min50l, max50l = on_cal(lag(smin(wa, 50), 10), own, cal), on_cal(lag(smax(wa, 50), 10), own, cal)
    ad = vals["AD"].to_numpy(dtype=float)

    same("MS-08-02", ad - lag(ad, 20), vals["MS-08-02"])
    lo250, hi250 = smin(ad, 250), smax(ad, 250)
    pos = (ad - lo250) / (hi250 - lo250)
    pos[~(hi250 > lo250)] = np.nan
    same("OS-02-04", pos, vals["OS-02-04"])

    bottom = (min10 < min50l) & (smin(ad, 10) > lag(smin(ad, 50), 10))
    top = (max10 > max50l) & (smax(ad, 10) < lag(smax(ad, 50), 10))
    div = np.where(bottom, 1.0, np.where(top, -1.0, 0.0))
    same("MS-08-03", label(div, min50l, lag(ad, 59)), vals["MS-08-03"], exact=True)

    same("MS-07-02", sma(vals["MS-07-01"].to_numpy(dtype=float), 20), vals["MS-07-02"])
    br5, tc5 = (np.lib.stride_tricks.sliding_window_view(vals[k].to_numpy(dtype=float), 5).sum(axis=1) for k in ("break_n", "touch_n"))
    brr = np.full(len(cal), np.nan)
    brr[4:] = np.where(tc5 > 0, br5 / np.where(tc5 > 0, tc5, 1), np.nan)
    same("OS-04-04", brr, vals["OS-04-04"])

    A = vals["A"].to_numpy(dtype=float)
    A = np.where(A > 0, A, np.nan)
    pa = lag(sma(A, 20), 1)
    r1 = on_cal(wa / lag(wa, 1) - 1, own, cal)
    same("MS-17-03", sma(A, 5) / sma(A, 20), vals["MS-17-03"])
    same("OS-04-05", A / pa, vals["OS-04-05"])
    same("OS-04-06", label(r1 < 0, r1) * (A / pa), vals["OS-04-06"])

    # OS-10-02 新低背离：指数 10 日内创 60 日新低，而 A/D 线、站上 20 日线占比、RSI 三者至少一个没有创新低
    b20, rsi = vals["MS-05-01"].to_numpy(dtype=float), vals["OS-10-01"].to_numpy(dtype=float)
    nl = lambda s: smin(s, 10) > lag(smin(s, 50), 10)  # noqa: E731
    conf = (min10 < min50l) & (nl(ad) | nl(b20) | nl(rsi))
    same("OS-10-02", label(conf, min50l, lag(ad, 59), lag(b20, 59), lag(rsi, 59)), vals["OS-10-02"], exact=True)

    # OS-11-01 反转 K 线：放量长阳、阳包阴、长下影三者之一
    O, H, L = (on_cal(wa_bars[k].to_numpy(dtype=float), own, cal) for k in ("open", "high", "low"))
    C = vals["WA"].to_numpy(dtype=float)
    c1 = (C > O) & (r1 > 0.01) & (A > 1.2 * pa)
    c2 = (lag(C, 1) < lag(O, 1)) & (C > O) & (O <= lag(C, 1)) & (C >= lag(O, 1))
    rng = H - L
    with np.errstate(invalid="ignore", divide="ignore"):
        c3 = ((np.minimum(O, C) - L) / np.where(rng > 0, rng, np.nan) > 0.6) & (rng / lag(C, 1) > 0.02)
    same("OS-11-01", label(c1 | c2 | c3, O, H, L, lag(C, 1), pa), vals["OS-11-01"], exact=True)

    # OS-12-02 宽度推力：上涨家数占比 > 60%，且站上 5 日线占比一天增加 10 个百分点以上
    up, a5 = vals["MS-07-01"].to_numpy(dtype=float), vals["OS-12-01"].to_numpy(dtype=float)
    same("OS-12-02", label((up > 0.6) & (a5 - lag(a5, 1) > 0.10), up, lag(a5, 1)), vals["OS-12-02"], exact=True)

    # OS-13-03 情绪修复：涨停占比 3 日均值抬升、跌停占比降到 5 日高点一半以下、炸板率回落
    lu, ldn, br = (vals[k].to_numpy(dtype=float) for k in ("OS-13-02", "OS-04-02", "OS-04-04"))
    mlu = sma(lu, 3)
    mxd = smax(ldn, 5)
    cnd = (mlu > lag(mlu, 3)) & (ldn < 0.5 * mxd) & (mxd >= 0.01) & (br - lag(br, 3) < 0)
    same("OS-13-03", label(cnd, lag(mlu, 3), mxd, lag(br, 3)), vals["OS-13-03"], exact=True)

    # OS-14-01 恐慌回落：50ETF 30 日 IV 的 5 年分位 10 日内到过 0.9 以上、现已回落 0.1 以上，且个股平均相关性 5 日下降
    piv = pct_def(vals["MS-15-02"].to_numpy(dtype=float), 1260)
    mx10 = smax(piv, 10)
    rho = vals["MS-11-01"].to_numpy(dtype=float)
    cnd = (mx10 > 0.9) & (piv < mx10 - 0.1) & (rho - lag(rho, 5) < 0)
    same("OS-14-01", label(cnd, piv, mx10, lag(rho, 5)), vals["OS-14-01"], exact=True)


# ---------------------------------------------------------------------- 2. 个股类：3 个日期逐只重算
SW21 = {"11": "801010", "22": "801030", "23": "801040", "24": "801050", "27": "801080", "28": "801880", "33": "801110",
        "34": "801120", "35": "801130", "36": "801140", "37": "801150", "41": "801160", "42": "801170", "43": "801180",
        "45": "801200", "46": "801210", "48": "801780", "49": "801790", "51": "801230", "61": "801710", "62": "801720",
        "63": "801730", "64": "801890", "65": "801740", "71": "801750", "72": "801760", "73": "801770", "74": "801950",
        "75": "801960", "76": "801970", "77": "801980"}   # 申万行业代码前两位 → 2021 版一级行业指数（申万 2021 版行业表）；这里只用它的 31 个指数代码


def _cents(x):
    return np.floor(np.asarray(x, float) * 100 + 0.5 + 1e-6) / 100


@pytest.fixture(scope="module")
def stock_state(vals):
    """个股宽表在交易日历上的收益、股票池、流通市值（逐只、逐日按定义算一遍）。"""
    cal = vals.index
    if IS_WIDE:
        P = {f: pd.read_parquet(ROOT / "panel" / f"{f}.parquet") for f in WIDE}
    else:
        P = {f: pd.read_parquet(ROOT / "cache" / f"ms_panel_{f}.parquet") for f in PANEL}
    first = P["close"].index[P["close"].index < cal[0]]
    rows = cal.union(first[-1:]) if len(first) else cal                    # 日历起点前一行作前收
    codes = P["close"].columns
    P = {f: d.reindex(index=rows, columns=codes) for f, d in P.items()}
    meta = pd.read_parquet(ROOT / "meta" / "stocks.parquet")
    meta["code"] = meta["code"].astype(str)
    meta = meta.set_index("code").reindex(codes)
    ld, dd = pd.to_datetime(meta["list_date"]), pd.to_datetime(meta["delist_date"])

    c = _cents(P["close"].to_numpy(dtype=float))
    prev = _cents(pd.DataFrame(c).ffill().shift(1).to_numpy())
    prev[np.isnan(c)] = np.nan
    cash = np.nan_to_num(P["cash"].to_numpy(dtype=float)) if "cash" in P else 0.0
    ratio = np.nan_to_num(P["ratio"].to_numpy(dtype=float)) if "ratio" in P else 0.0
    ex = _cents((prev - cash) / (1 + ratio))
    if "preclose" in P:   # 交易所前收盘价（已含除权除息）直接作除权参考价，缺的格子才按前一日收盘
        pc = P["preclose"].to_numpy(dtype=float)
        ex = np.where(np.isnan(pc), ex, _cents(pc))
    with np.errstate(invalid="ignore", divide="ignore"):
        r = c / ex - 1
    gem20 = np.asarray(rows >= pd.Timestamp("2020-08-24"))[:, None]
    board = meta["board"].fillna("main").to_numpy()[None, :]
    lp = np.where(board == "star", 0.20, np.where(board == "gem", np.where(gem20, 0.20, 0.10), 0.10))
    r[np.abs(r) > lp + 0.015] = np.nan
    keep = np.isin(rows, cal)
    c, r, ex, lp = c[keep], r[keep], ex[keep], np.broadcast_to(lp, (len(rows), len(codes)))[keep]
    amt = P["amount"].to_numpy(dtype=float)[keep]
    tov = P["turnover"].to_numpy(dtype=float)[keep] / 100

    trading = ~np.isnan(c) & (amt > 0)
    pos_ld = np.where(ld.isna().to_numpy(), 10**9,
                      np.where((ld < cal[0]).to_numpy(), -10**6, cal.searchsorted(ld.fillna(cal[-1]).to_numpy())))
    listed_days = np.arange(len(cal))[:, None] - pos_ld[None, :] + 1
    U = trading & (listed_days >= 60)
    st_now = meta["is_st_now"].fillna(False).to_numpy(dtype=bool)[None, :]
    fp = ROOT / "fund" / "is_st.parquet" if IS_WIDE else ROOT / "cache" / "ms_fund_is_st.parquet"
    if fp.exists():   # 当日 ST 标记（新目录 tushare stock_st，旧目录 baostock isST），向前最多沿用 5 个交易日；没有数据的日子用当前名称
        st_f = pd.read_parquet(fp).reindex(index=cal, columns=codes).ffill(limit=5).to_numpy(dtype=float)
        st = (st_f == 1) | (np.isnan(st_f) & st_now)
    else:
        st = np.broadcast_to(st_now, (len(cal), len(codes)))
    dl = np.zeros_like(U)
    tui = meta["name"].astype(str).str.contains("退").to_numpy() | dd.notna().to_numpy()
    for j in np.flatnonzero(tui):
        rr = np.flatnonzero(~np.isnan(c[:, j]))
        dl[rr[-15:], j] = True                                              # 退市整理期近似：最后 15 个有行情的日子
    UL = U & ~st & ~dl
    with np.errstate(invalid="ignore", divide="ignore"):
        fmv = np.where((tov > 0) & (amt > 0), amt / np.where(tov > 0, tov, 1), np.nan)
    listed = (ld.to_numpy()[None, :] <= cal.to_numpy()[:, None]) & (dd.fillna(pd.Timestamp("2262-01-01")).to_numpy()[None, :] > cal.to_numpy()[:, None])
    fmv_ff = np.where(listed, pd.DataFrame(fmv).ffill().to_numpy(), np.nan)
    return {"cal": cal, "codes": codes, "r": r, "U": U, "UL": UL, "fmv_ff": fmv_ff}


def _micro(S, i, n=400):
    cand = np.flatnonzero(S["UL"][i] & (S["fmv_ff"][i - 1] > 0))
    order = cand[np.argsort(S["fmv_ff"][i - 1, cand], kind="stable")]
    return order[:n]


def _avg_corr_def(R: np.ndarray) -> float:
    """所有股票对 20 日收益相关系数的平均（收益齐全、波动不为 0 的个股）。"""
    R = R[:, ~np.isnan(R).any(axis=0)]
    R = R[:, R.std(axis=0, ddof=1) > 0]
    C = np.corrcoef(R, rowvar=False)
    N = C.shape[0]
    return float((C.sum() - np.trace(C)) / (N * (N - 1)))


@needs_lib
@needs_panel
@pytest.mark.parametrize("day", DATES)
def test_stock_level_on_three_dates(vals, stock_state, day):
    S = stock_state
    t = pd.Timestamp(day)
    i = S["cal"].get_loc(t)
    r, U, UL = S["r"], S["U"], S["UL"]
    assert U[i].sum() == vals.at[t, "N_U"] and UL[i].sum() == vals.at[t, "N_UL"]
    ru = np.where(U[i], r[i], np.nan)
    assert np.isclose(np.nanmean(ru), vals["EW"].iloc[i] / vals["EW"].iloc[i - 1] - 1, rtol=1e-9)
    assert np.isclose((ru > 0).sum() / U[i].sum(), vals.at[t, "MS-07-01"], rtol=1e-12)

    # 微盘 400：U^L 中前一交易日流通市值最小的 400 只，当日等权收益
    M = _micro(S, i)
    assert len(M) == 400
    r_m = np.nanmean(r[i, M])
    assert np.isclose(r_m, vals["MICRO"].iloc[i] / vals["MICRO"].iloc[i - 1] - 1, rtol=1e-9, atol=1e-12), day
    # MS-36-08 微盘平均相关性：今天的 400 只、近 20 日收益
    rho = _avg_corr_def(r[i - 19: i + 1][:, M])
    assert np.isclose(rho, vals.at[t, "MS-36-08"], rtol=1e-7, atol=1e-10), (day, rho, vals.at[t, "MS-36-08"])


SW_MEMBERS = EXTRA / "p2-raw" / "tushare" / "index_member_all" / "index_member_all_SW2021.parquet"


def _sw_members(codes: pd.Index, day: pd.Timestamp) -> np.ndarray:
    """个股在 day 所属的申万一级（2021 版），12-16 起按 tushare index_member_all（用户 12-16 定「全部用 tushare」）：
    纳入日不晚于 day 的最后一条记录的一级行业；day 早于个股第一条记录时用第一条（我定 12-16）。"""
    x = pd.read_parquet(SW_MEMBERS, columns=["l1_code", "ts_code", "in_date"])
    x["code"] = x["ts_code"].astype(str).str[:6]
    x["start"] = pd.to_datetime(x["in_date"].astype(str), format="%Y%m%d", errors="coerce")
    x = x.dropna(subset=["start"]).sort_values(["code", "start"])
    out = np.full(len(codes), "", dtype=object)
    pos = {c: j for j, c in enumerate(codes)}
    for code, g in x.groupby("code"):
        j = pos.get(code)
        if j is None:
            continue
        h = g[g["start"] <= day]
        out[j] = str((h if len(h) else g)["l1_code"].iloc[-1 if len(h) else 0])[:6]
    return out


def _sw_close() -> pd.DataFrame:
    """申万一级收盘：bars/SW*.parquet（tushare 申万日线）。12-16 起不再用申万官网一级日报补缺口（以前也一格没补过）。"""
    inds = sorted(set(SW21.values()))
    return pd.DataFrame({j: _bars(f"SW{j}")["close"].astype(float) for j in inds if (ROOT / "bars" / f"SW{j}.parquet").exists()})


@needs_lib
@needs_panel
@pytest.mark.skipif(not SW_MEMBERS.exists(), reason="本机没有申万行业归属（tushare index_member_all）")
@pytest.mark.parametrize("day", DATES)
def test_industry_contribution_on_three_dates(vals, stock_state, day):
    """MS-35-06 / 07 / 08：20 日前各行业流通市值权重 × 行业 20 日涨幅；正贡献里涨幅前 3、前 5 的占比和 HHI。"""
    S = stock_state
    t = pd.Timestamp(day)
    i = S["cal"].get_loc(t)
    d20 = S["cal"][i - 20]
    mem = _sw_members(S["codes"], d20)
    fw = np.nan_to_num(S["fmv_ff"][i - 20])
    inds = sorted(set(SW21.values()))
    W = pd.Series({j: fw[mem == j].sum() for j in inds})
    w = W / W.sum()
    swc = _sw_close()
    r20 = (swc / swc.shift(20) - 1).reindex([t]).iloc[0]
    cs = (w * r20).dropna()
    csp = cs.clip(lower=0)
    tot = csp.sum()
    rank = r20[cs.index].rank(ascending=False, method="first")
    exp = {"MS-35-06": csp[rank <= 3].sum() / tot, "MS-35-07": csp[rank <= 5].sum() / tot, "MS-35-08": ((csp / tot) ** 2).sum()}
    for code, a in exp.items():
        assert np.isclose(a, vals.at[t, code], rtol=1e-9, atol=1e-12), (day, code, a, vals.at[t, code])


# ---------------------------------------------------------------------- 3. 三个指标的分位与分档统计
EDGES = [0.05, 0.20, 0.40, 0.60, 0.80, 0.95]
PICK = ["MS-01-04", "OS-10-01", "MS-27-01"]          # 市场状态 · 超跌反弹 · 估值


def _pct_window(code: str) -> int:
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    it = next(x for x in cat["items"] if x["code"] == code)
    return int(re.search(r"(\d+)\s*个交易日", it["pct_window"]).group(1))


def _wilson(k, n, z=1.96):
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return mid - half, mid + half


def _tiers(pct: np.ndarray, close: np.ndarray, h: int):
    """T 日收盘后知道读数，T+1 收盘买入、持有 h 日。同一档里相隔不超过 10 个交易日的日子算一次事件。"""
    ok_c = ~np.isnan(close)
    c = close[ok_c]
    fwd_c = np.full(len(c), np.nan)
    fwd_c[: len(c) - 1 - h] = c[1 + h:] / c[1: len(c) - h] - 1
    fwd = np.full(len(close), np.nan)
    fwd[ok_c] = fwd_c
    b = np.where(np.isnan(pct), np.nan, sum((pct >= e).astype(float) for e in EDGES))
    keep = ~np.isnan(b) & ~np.isnan(fwd)
    b, f = b[keep], fwd[keep]
    base = {"n": len(f), "win": (f > 0).mean(), "median": np.median(f), "mean": f.mean()}
    rows = []
    for k in range(7):
        m = b == k
        n = int(m.sum())
        idx = np.flatnonzero(m)
        ep = 0 if n == 0 else 1 + int((np.diff(idx) > 10).sum())
        if n == 0:
            rows.append({"n": 0, "ep": 0})
            continue
        win = (f[m] > 0).mean()
        ne = max(ep, n / h)
        lo, hi = _wilson(win * ne, ne)
        rows.append({"n": n, "ep": ep, "win": win, "lo": lo, "hi": hi, "median": np.median(f[m]), "mean": f[m].mean()})
    return rows, base


def _close4(a, b, code):
    assert b is not None and abs(a - b) <= 6e-5, f"{code}：重算 {a}，库 {b}"     # 库里四舍五入到 4 位


@needs_lib
@pytest.mark.parametrize("code", PICK)
def test_pct_and_tier_stats(vals, code):
    pc = pd.read_parquet(DER / "lib_pct.parquet")
    ev = json.loads((DER / "lib_eval.json").read_text(encoding="utf-8"))
    w = _pct_window(code)
    pct = pct_def(vals[code].to_numpy(dtype=float), w)
    same(f"{code} 分位", pct, pc[code])
    ind = ev["indicators"][code]
    assert ind["kind"] == "pct"
    asof = pd.Timestamp(ev["meta"]["asof"])
    for tk in ("WA", "EW"):
        close = vals[tk].to_numpy(dtype=float)
        for h in (5, 20, 60):
            rows, base = _tiers(pct, close, h)
            res = ind["res"][tk][str(h)]
            assert res["base"]["n"] == base["n"], (code, tk, h)
            for k in ("win", "median", "mean"):
                _close4(base[k], res["base"][k], f"{code} {tk} {h} 基准 {k}")
            for k, (mine, lib) in enumerate(zip(rows, res["buckets"])):
                tag = f"{code} {tk} {h}日 第{k}档"
                assert (mine["n"], mine["ep"]) == (lib["n"], lib["ep"]), tag
                assert lib.get("enough", False) == (mine["ep"] >= 3) or mine["n"] == 0, tag
                if mine["n"]:
                    for f in ("win", "lo", "hi", "median", "mean"):
                        _close4(mine[f], lib[f], f"{tag} {f}")
            # 当前所在档：截止日以前最后一个有分位的日子
            s = pd.Series(pct, index=vals.index).loc[:asof].dropna()
            now = ind["now"][f"{tk}_{h}"]
            kk = int(sum(s.iloc[-1] >= e for e in EDGES))
            assert now["bucket"] == kk and now["asof"] == str(s.index[-1].date()), (code, tk, h)
            assert (now["n"], now["ep"]) == (rows[kk]["n"], rows[kk]["ep"])
            _close4(rows[kk]["win"], now["win"], f"{code} {tk} {h} 当前档胜率")


# ---------------------------------------------------------------------- 4. 负向泡沫 OS-06-01
N_WIN = len(range(60, 751, 30))   # P0-1：24 个窗口，60、90 … 750 个交易日


@needs_lib
def test_user_file_values(vals):
    """12-10 起 OS-06-01 取用户提供的文件（scripts/import_user_xlsx.py 写到 <extra>/user-xlsx/）：
    文件里有的日子逐值相同；文件第一天以前、最后一天以后都是空值，不向后填。"""
    from mstate.lib import user_files as U
    s = U.lppls_neg(EXTRA)
    if s is None:
        pytest.skip("本机没有 user-xlsx/ 里的用户文件")
    meta = json.loads((DER / "lib_meta.json").read_text("utf-8"))
    assert "lppls" in meta["info"]["user_files"]
    v = vals["OS-06-01"]
    s = s[s.index <= v.index[-1]]
    assert s.index.isin(v.index).all()
    assert np.array_equal(v.loc[s.index].to_numpy(), s.to_numpy())
    assert v.loc[(v.index > s.index[-1]) | (v.index < s.index[0])].isna().all()


@needs_lib
def test_erp3_by_definition(vals):
    """12-23 起 MS-30-01 按兴证 3.0 的公式自己算。读数、利差、两端从分项逐天按定义重算；分位直接数名次，不用 rolling().rank()。"""
    p = DER / "lib_erp3.parquet"
    if not p.is_file():
        pytest.skip("还没算过股债性价比 3.0")
    z = pd.read_parquet(p)
    v = vals["MS-30-01"]
    assert np.array_equal(v.reindex(z.index).to_numpy(), z["q"].to_numpy(), equal_nan=True)
    assert v.loc[: "2015-01-04"].isna().all() and v.index[v.notna()][0] == pd.Timestamp("2015-01-05")
    assert np.allclose(z["dy"], 100 * z["cash"] / z["cap"], equal_nan=True)
    E_ = z["dy"] * (1 + 0.1 * z["dloan"])
    w = 0.4 + 0.2 * z["fx_rank"]
    B = (1 - w) * z["cn10"] + w * z["us10"]
    assert np.allclose(E_ - B, z["spread"], atol=1e-9, equal_nan=True)

    def place(x: np.ndarray) -> float:                      # 最后一个数从小到大排第几（同名次取平均）÷ 总数
        return ((x < x[-1]).sum() + ((x == x[-1]).sum() + 1) / 2) / len(x)
    s, f, n = z["spread"].to_numpy(), z["fx_ema"].to_numpy(), len(z)
    for i in (1200, n // 2, n - 300, n - 1):
        assert z["q"].iloc[i] == pytest.approx(place(s[i - 999: i + 1]), abs=1e-12), i
        assert z["fx_rank"].iloc[i] == pytest.approx(place(f[i - 249: i + 1]), abs=1e-12), i
    # 贷款：次月 15 日起用上个月的；报告晚出时最多再往前一个月
    m = pd.PeriodIndex(z["loan_month"], freq="M")
    want = pd.PeriodIndex([d.to_period("M") - (1 if d.day >= 15 else 2) for d in z.index], freq="M")
    late = np.array([(a - b).n for a, b in zip(want, m)])
    assert ((late == 0) | (late == 1)).all() and (late[:-40] == 0).all()
    assert (z["us_date"].dropna() <= z.index[z["us_date"].notna()]).all()


@needs_lib
def test_lppl_cache_matches_values_and_counts(vals, wa_bars):
    """没有用户文件时 OS-06-01 自己拟合（退路）：缓存与数值表一致。"""
    from mstate.lib import user_files as U
    if U.lppls_neg(EXTRA) is not None:
        pytest.skip("12-10 起 OS-06-01 用用户文件（test_user_file_values），不用自己拟合的缓存")
    p = DER / "lib_lppl.parquet"
    if not p.exists():
        pytest.skip("没有负向泡沫缓存")
    c = pd.read_parquet(p)
    key = c["key"].value_counts().index[0]
    s = c[c["key"] == key].set_index("date")["value"].sort_index()
    v = vals["OS-06-01"]
    both = v.dropna().index
    assert np.allclose(s.reindex(both).to_numpy(), v.loc[both].to_numpy(), rtol=0, atol=0)
    x = s.dropna().to_numpy()
    assert ((x >= 0) & (x <= 1)).all()
    assert np.allclose(x * N_WIN, np.round(x * N_WIN), atol=1e-9)          # 读数 = 满足条件的窗口数 ÷ 24
    wa = wa_bars["close"].dropna()
    assert v.first_valid_index() >= wa.index[749]                          # 最长窗口 750 天，凑满以前没有读数


def test_lppl_counts_four_conditions(monkeypatch):
    """构造每个窗口的拟合结果，核对 confidence_day 只数满足 B>0、0.1≤m≤0.9、6≤ω≤13、t≤tc≤t+0.2L 的窗口，
    拟合失败的窗口算进分母。"""
    from mstate.lib import lppl as L
    assert list(L.WINDOWS) == list(range(60, 751, 30))
    i = 1000
    fits = {}
    expect = 0
    for k, Lw in enumerate(L.WINDOWS):
        kind = k % 8
        tc, m, w, B = i + 0.1 * Lw, 0.5, 9.0, 1.0
        if kind == 1:
            m, ok = 0.1, True                       # 边界值算满足
        elif kind == 2:
            w, tc, ok = 13.0, i + 0.2 * Lw, True
        elif kind == 3:
            B, ok = -0.01, False
        elif kind == 4:
            m, ok = 0.95, False
        elif kind == 5:
            w, ok = 5.9, False
        elif kind == 6:
            tc, ok = i + 0.2 * Lw + 0.5, False
        elif kind == 7:
            fits[Lw] = None                         # 拟合失败
            continue
        else:
            ok = True
        fits[Lw] = (tc, m, w, B)
        expect += ok
    monkeypatch.setattr(L, "fit_window", lambda y, t_end, Lw: fits[Lw])
    _, conf, n = L.confidence_day((i, np.zeros(i + 1)))
    assert n == N_WIN and conf == pytest.approx(expect / N_WIN)
