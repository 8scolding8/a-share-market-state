"""口径核对：生成 docs/口径核对.md。

1. 与旧系统 v0.3 的 output/history.parquet 逐列对照（同一指标的相关系数、新/旧中位比值、中位绝对差、抽样值）。
2. 从原始个股文件按 P0-1 公式独立复算若干日期。这里不调用 mstate 的任何代码，逐只股票、逐日按定义算，
   用来核对宽表向量化实现。
3. 破净率的来源对照：个股日度 PB 自算 vs 乐咕乐股序列。
4. 三级指标（derived/lib_values.parquet）与 v0.3 逐列对照：只配公式对得上的，配不上的单列并写明原因。
   没有 lib_values.parquet 时不出这一节。

用法：
  python -I scripts/compare_v03.py --data <工作数据目录> --old <v0.3 的 output/history.parquet> \
      [--dates 2018-10-19 2024-02-05 2025-04-07] [--out docs/口径核对.md]

工作数据目录两种都认：build.py 生成的新目录（panel/、fund/ 宽表，tushare）和旧目录（stocks/、fundamentals/ 逐只文件）。
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

pd.set_option("compute.use_numexpr", False)   # 与 mstate/__init__.py 同：大表运算交给 numexpr 多线程时偶尔算错

# （P0-1 编号, v0.3 列名, 差异说明）
PAIRS = [
    ("MS-01-02", "wa_ma60_pos", "相同"),
    ("MS-01-06", "ew_ma60_pos", "EW 成分：P0-1 要求上市满 60 个交易日，v0.3 为 20 日"),
    ("MS-02-05", "wa_ma60_slope", "相同"),
    ("MS-02-06", "ew_ma60_slope", "同 MS-01-06"),
    ("MS-03-01", "wa_mom60", "相同"),
    ("MS-03-03", "ew_mom60", "同 MS-01-06"),
    ("MS-04-01", "wa_ew_spread20", "同 MS-01-06"),
    ("MS-05-01", "above_ma20", "细微：成分股上市天数门槛、窗口内有效价门槛"),
    ("MS-05-02", "above_ma60", "同上"),
    ("MS-10-01", "rv20_wa", "相同"),
    ("MS-11-01", "avg_corr20", "P0-1 为两两相关系数等权平均（精确）；v0.3 用波动率加权的近似式，系统性偏低"),
    ("OS-13-02", "limit_up_ratio", "ST 识别方式不同时会有个别差异"),
    ("OS-04-02", "limit_down_ratio", "同上"),
    ("OS-01-09", "drawdown_wa", "相同"),
    ("MS-27-01", "pe_all", "口径不同：v3.1 自 2026-12-09 起用三级指标库按 P0-1 整体法由 tushare 个股总市值和归母净利润 TTM 自算（亏损公司计入）；v0.3 用中证指数公司公布的中证全指滚动市盈率"),
    ("OS-04-03", "pb_below_one", "{pb}"),
    ("MS-08-03", "ad_divergence", "相同"),
]


def round_cents(x):
    return np.floor(np.asarray(x, dtype="float64") * 100 + 0.5 + 1e-6) / 100


def fmt(x, d=4):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{x:.{d}g}".replace("-", "−")


def table(head, rows, right=()):
    al = ["---:" if i in right else "---" for i in range(len(head))]
    return "\n".join(["| " + " | ".join(head) + " |", "| " + " | ".join(al) + " |"] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


# ---------------------------------------------------------------- 1. 与 v0.3 对照
def pb_src(pb_source: str) -> str | None:
    """破净率由哪家的个股 PB 自算；None 表示没有个股 PB、直接用乐咕乐股序列。"""
    for s in ("tushare", "baostock"):
        if s in pb_source:
            return s
    return None


def compare_old(new: pd.DataFrame, old: pd.DataFrame, dates: list[str], pb_source: str) -> str:
    rows = []
    src = pb_src(pb_source)
    pb_note = f"新：{src} 个股 PB 按 P0-1 公式自算；v0.3：乐咕乐股序列" if src else "两边都用乐咕乐股序列（个股 PB 未取齐时的替代）"
    for code, col, note in PAIRS:
        note = note.format(pb=pb_note)
        if code not in new or col not in old:
            rows.append([code, col, "—", "—", "—", "缺列", note])
            continue
        j = pd.concat([new[code], old[col]], axis=1, keys=["new", "old"], sort=True).dropna()
        j = j[j.index >= "2016-01-01"]
        corr = j["new"].corr(j["old"])
        ratio = (j["new"] / j["old"]).replace([np.inf, -np.inf], np.nan).median()
        mad = (j["new"] - j["old"]).abs().median()
        samples = "；".join(f"{d[2:]} {fmt(new[code].get(pd.Timestamp(d)))} / {fmt(old[col].get(pd.Timestamp(d)))}" for d in dates)
        rows.append([code, f"`{col}`", fmt(corr, 4), fmt(ratio, 4), fmt(mad, 3), samples, note])
    return table(["P0-1", "v0.3 列", "相关系数", "新/旧 中位比值", "中位绝对差", "抽样（新 / 旧）", "差异来源"], rows, right=(2, 3, 4))


# ---------------------------------------------------------------- 2. 独立复算
def _in_wins(x, wins) -> np.ndarray:
    x = pd.DatetimeIndex(x)  # 已按日期排序
    m = np.zeros(len(x), dtype=bool)
    for lo, hi in wins:
        m |= (x >= lo) & (x <= hi)
        k = x.searchsorted(lo) - 1  # 窗口前一行也留着：停牌后复牌首日的收益要用停牌前的收盘价
        if k >= 0:
            m[k] = True
    return m


def _is_wide(root: Path) -> bool:
    return (root / "panel" / "close.parquet").exists()


def load_raw_wide(root: Path, meta: pd.DataFrame, wins, use_fund: bool):
    """新目录（build.py 生成，tushare）：panel/ 宽表里逐只取出与旧目录同样的切片。
    没有派现送转两列，除权参考价直接用交易所前收盘价（preclose 列）。"""
    close = pd.read_parquet(root / "panel" / "close.parquet")
    amount = pd.read_parquet(root / "panel" / "amount.parquet").reindex_like(close)
    pre = pd.read_parquet(root / "panel" / "preclose.parquet").reindex_like(close)
    cnt = (amount > 0).sum(axis=1)
    cal = pd.DatetimeIndex(sorted(cnt.index[cnt >= 500]))
    idx = close.index
    C, A, P = (x.to_numpy(dtype="float64") for x in (close, amount, pre))
    slices = {}
    for j, code in enumerate(close.columns):
        ok = np.flatnonzero(~np.isnan(C[:, j]))
        r = ok[_in_wins(idx[ok], wins)]
        if len(r):
            slices[str(code)] = pd.DataFrame({"close": C[r, j], "preclose": P[r, j], "amount": A[r, j]},
                                             index=pd.DatetimeIndex(idx[r], name="date"))
    fund = {}
    if use_fund and (root / "fund" / "is_st.parquet").exists():
        st = pd.read_parquet(root / "fund" / "is_st.parquet")
        st = st[_in_wins(st.index, wins)]
        pb = pd.read_parquet(root / "fund" / "pb_mrq.parquet").reindex(index=st.index)
        for code in st.columns.union(pb.columns):
            f = pd.DataFrame({"is_st": st[code] if code in st else np.nan, "pb_mrq": pb[code] if code in pb else np.nan},
                             index=st.index).astype("float64")
            if f.notna().any().any():
                fund[str(code)] = f
    return slices, cal, fund


def load_raw(root: Path, dates: list[pd.Timestamp], use_fund: bool = True):
    """逐只读原始日线，只保留每个复算日之前约 150 个自然日的切片；同时统计交易日历。"""
    meta = pd.read_parquet(root / "meta" / "stocks.parquet")
    meta["code"] = meta["code"].astype(str)
    meta = meta.set_index("code")
    wins = [(t - pd.Timedelta(days=150), t) for t in dates]
    if _is_wide(root):
        return (meta, *load_raw_wide(root, meta, wins, use_fund))

    def in_wins(x):
        return _in_wins(x, wins)
    slices, all_dates = {}, []
    fund_dir = root / "fundamentals"
    for fp in sorted((root / "stocks").glob("*.parquet")):
        d = pd.read_parquet(fp, columns=["date", "close", "cash", "ratio", "amount"])
        d = d.drop_duplicates("date", keep="last").sort_values("date")
        all_dates.append(d.loc[d["amount"] > 0, "date"].to_numpy())
        w = d[in_wins(d["date"])]
        if len(w):
            slices[fp.stem] = w.set_index("date")
    cnt = pd.Series(np.concatenate(all_dates)).value_counts()
    cal = pd.DatetimeIndex(sorted(cnt.index[cnt >= 500]))
    fund = {}
    if use_fund and fund_dir.is_dir():
        for fp in fund_dir.glob("*.parquet"):
            f = pd.read_parquet(fp)
            f = f[in_wins(f["date"])]
            if len(f):
                fund[fp.stem] = f.set_index("date")
    return meta, slices, cal, fund


def last_rows_before_delist(root: Path, meta: pd.DataFrame, n=15) -> dict[str, set]:
    """退市整理期近似：已摘牌或名称含“退”的个股，最后 15 个有行情的日子。"""
    out = {}
    pick = meta.index[meta["delist_date"].notna() | meta["name"].astype(str).str.contains("退")]
    if _is_wide(root):
        close = pd.read_parquet(root / "panel" / "close.parquet")
        close.columns = close.columns.astype(str)
        for code in pick:
            if code in close:
                out[code] = set(close[code].dropna().index[-n:])
        return out
    for code in pick:
        fp = root / "stocks" / f"{code}.parquet"
        if fp.exists():
            d = pd.read_parquet(fp, columns=["date", "close"]).dropna().drop_duplicates("date").sort_values("date")
            out[code] = set(d["date"].iloc[-n:])
    return out


def recompute_one(t, meta, slices, cal, fund, delist):
    ci = cal.get_loc(t)
    win20 = cal[ci - 19: ci + 1]
    win60 = cal[ci - 59: ci + 1]
    gem20 = t >= pd.Timestamp("2020-08-24")
    ew_r, above60, valid60, R, up, dn, nUL, n_st = [], 0, 0, [], 0, 0, 0, 0
    pb_pos = pb_lt1 = 0
    nU = 0
    lo = t - pd.Timedelta(days=150)
    for code, d in slices.items():
        d = d[d.index <= t]
        d = d.iloc[max(d.index.searchsorted(lo) - 1, 0):]  # 本日期的窗口，外加窗口前一行作前收
        if t not in d.index or not (d.at[t, "amount"] > 0) or pd.isna(d.at[t, "close"]):
            continue
        ld = meta.at[code, "list_date"] if code in meta.index else pd.NaT
        if pd.isna(ld) or ((cal >= ld) & (cal <= t)).sum() < 60:
            continue
        nU += 1  # i ∈ U_t：当日有成交、上市满 60 个交易日
        board = meta.at[code, "board"]
        lp = 0.20 if board == "star" or (board == "gem" and gem20) else 0.10
        # 逐日收益：c_t ÷ 除权参考价 − 1；除权参考价 =（前收 − 每股派现）÷（1 + 送转比例），均四舍五入到分
        c = d["close"].astype("float64")
        prev = round_cents(c.shift(1).to_numpy())
        cash = d["cash"].fillna(0).to_numpy() if "cash" in d else 0.0
        ratio = d["ratio"].fillna(0).to_numpy() if "ratio" in d else 0.0
        exref = round_cents((prev - cash) / (1 + ratio))
        if "preclose" in d:   # 新目录：有交易所前收盘价就直接用（已含除权除息），缺的格子才按前一日收盘
            pc = d["preclose"].to_numpy(dtype="float64")
            exref = np.where(np.isnan(pc), exref, round_cents(pc))
        ret = pd.Series(c.to_numpy() / exref - 1, index=d.index)
        ret[(ret.abs() > lp + 0.015)] = np.nan  # 数据异常（超出涨跌幅限制）的日子不用
        rt = ret.get(t, np.nan)
        if not np.isnan(rt):
            ew_r.append(rt)
        # 站上 60 日线：后复权价与近 60 个交易日后复权价均值比较（窗口内有效价 ≥ 45 个）
        adj = (1 + ret.fillna(0)).cumprod()
        a60 = adj.reindex(win60).dropna()
        if len(a60) >= 45:
            valid60 += 1
            above60 += adj.at[t] > a60.mean()
        # 平均相关性：t−19…t 收益齐全
        r20 = ret.reindex(win20)
        if r20.notna().all() and r20.std(ddof=1) > 0:
            R.append(r20.to_numpy())
        # ST（个股日度 ST 标记，向前最多沿用 5 个交易日；没有数据时用当前名称）与退市整理期
        f = fund.get(code)
        st = None
        if f is not None:
            s = f["is_st"].reindex(cal[ci - 5: ci + 1]).ffill().iloc[-1]
            st = None if pd.isna(s) else bool(s == 1)
        if st is None:
            st = bool(meta.at[code, "is_st_now"])
        n_st += st
        if not st and t not in delist.get(code, ()):
            nUL += 1
            e = exref[d.index.get_loc(t)]
            if not np.isnan(rt):
                up += c.at[t] >= round_cents(e * (1 + lp)) - 0.001
                dn += c.at[t] <= round_cents(e * (1 - lp)) + 0.001
        if f is not None and t in f.index and pd.notna(f.at[t, "pb_mrq"]) and f.at[t, "pb_mrq"] > 0:
            pb_pos += 1
            pb_lt1 += f.at[t, "pb_mrq"] < 1
    # 平均相关性按定义：所有股票对相关系数的平均
    X = np.array(R).T
    C = np.corrcoef(X, rowvar=False)
    N = C.shape[0]
    rho = (C.sum() - np.trace(C)) / (N * (N - 1))
    return {
        "N_U": nU, "N_UL": nUL, "ST 只数（U_t 内）": n_st,
        "EW 当日收益": float(np.mean(ew_r)),
        "MS-05-02": above60 / valid60,
        "MS-11-01": float(rho),
        "OS-13-02": up / nUL, "OS-04-02": dn / nUL,
        "OS-04-03": (pb_lt1 / pb_pos) if pb_pos else np.nan,
        "_n_corr": N, "_pb_pos": pb_pos,
    }


def recompute(root: Path, dates: list[str], ind: pd.DataFrame, use_fund: bool) -> str:
    ts = [pd.Timestamp(d) for d in dates]
    meta, slices, cal, fund = load_raw(root, ts, use_fund)
    delist = last_rows_before_delist(root, meta)
    pipe = {
        "N_U": ind["N_U"], "N_UL": ind["N_UL"], "EW 当日收益": ind["EW"].pct_change(),
        "MS-05-02": ind["MS-05-02"], "MS-11-01": ind["MS-11-01"], "OS-13-02": ind["OS-13-02"],
        "OS-04-02": ind["OS-04-02"], "OS-04-03": ind["OS-04-03"],
    }
    res = {t: recompute_one(t, meta, slices, cal, fund, delist) for t in ts}
    rows = []
    for k in ("N_U", "N_UL", "ST 只数（U_t 内）", "EW 当日收益", "MS-05-02", "MS-11-01", "OS-13-02", "OS-04-02", "OS-04-03"):
        r = [k]
        for t in ts:
            a = res[t][k]
            b = pipe[k].get(t, np.nan) if k in pipe else None
            r.append(f"{fmt(float(a), 5)} / {fmt(float(b), 5)}" if b is not None else fmt(float(a), 5))
        rows.append(r)
    extra = "；".join(f"{t.date()} 参与相关性 {res[t]['_n_corr']} 只、PB>0 {res[t]['_pb_pos']} 只" for t in ts)
    return table(["项目"] + [f"{t.date()}（复算 / 管线）" for t in ts], rows, right=tuple(range(1, len(ts) + 1))) + f"\n\n{extra}。"


# ---------------------------------------------------------------- 3. ST 与破净率来源
def source_checks(root: Path, ind: pd.DataFrame, pb_source: str) -> str:
    L = []
    src = pb_src(pb_source)
    if src is None:
        return "- 本次破净率直接用乐咕乐股序列、ST 用当前名称近似，没有第二来源可对照。"
    s = root / "series" / "pb_below_one_ratio.parquet"
    if s.exists() and "OS-04-03" in ind:
        lg = pd.read_parquet(s).dropna(subset=["value"]).drop_duplicates("period_end", keep="last").set_index("period_end")["value"]
        lg.index = pd.to_datetime(lg.index)
        j = pd.concat([ind["OS-04-03"], lg], axis=1, keys=["bs", "lg"], sort=True).dropna()
        j = j[j.index >= "2016-01-01"]
        if len(j):
            diff = j["bs"] - j["lg"]
            L.append(f"- 破净率：{src} 个股 PB 自算 vs 乐咕乐股序列，{j.index[0].date()} ~ {j.index[-1].date()} 共 {len(j)} 天；"
                     f"相关系数 {fmt(j['bs'].corr(j['lg']), 4)}，差值中位数 {fmt(diff.median(), 3)}，"
                     f"差值绝对值 90% 分位 {fmt(diff.abs().quantile(0.9), 3)}。乐咕乐股的分母口径未公开，两者水平略有差异属正常；看走势是否一致。")
    return "\n".join(L)


# ---------------------------------------------------------------- 4. 三级指标与 v0.3
_SAME = "相同"
_EW = "EW 成分：P0-1 要求上市满 60 个交易日，v0.3 为 20 日"
_MA = "窗口内有效价门槛：08 为 75%，v0.3 为 80%；股票池细节"
_HL = "窗口内有效价门槛：08 为 75%，v0.3 要求满窗口，窗口越长差别越大"
_ND = "分母：08 为 U_t 的全部个股（P0-1 的 N_t），v0.3 只算当日收益有效的个股，而且把平盘股算成了涨或跌（08 在 12-24 修正）"
_UA = "股票池：08 按 P0-1 为当日有成交的全部 A 股（含上市不满 60 日的新股），v0.3 只算上市满 60 日的个股"
_ST = "ST：08 用逐日 ST 标记（tushare stock_st 当日名单），v0.3 用当前名称近似"
_BASIS = ("近月合约都取距到期不少于 7 天的；v0.3 在约 2019 年底以前没有逐合约数据，用主力连续合约近似，"
          "08 全程用 tushare 逐合约日线；到期日 08 遇节假日顺延")
_PCT100 = "08 按 P0-1 乘 100，表中已除以 100"
_MICRO = "微盘 400 都按前一日流通市值选：08 在 U^L 里选（上市满 60 日，剔除当日 ST 和退市整理期），v0.3 在上市满 60 日的个股里选、不剔除 ST"
_NT = ("单位：08 为元，表中已换算成亿元；v0.3 只有上交所份额，缺深交所 159919、159845、159915 三只，"
       "08 按 P0-1 计入全部 10 只")
_UNCHECKED = "个别日子不同，未逐日核对"

# （08 编号, v0.3 列, 把 08 读数换算成 v0.3 单位的系数, 差异来源）。只放公式对得上的。
LIB_PAIRS = [
    ("MS-01-01", "wa_ma20_pos", 1, _SAME), ("MS-01-02", "wa_ma60_pos", 1, _SAME),
    ("MS-01-03", "wa_ma120_pos", 1, _SAME), ("MS-01-04", "wa_ma250_pos", 1, _SAME),
    ("MS-01-05", "ew_ma20_pos", 1, _EW), ("MS-01-06", "ew_ma60_pos", 1, _EW),
    ("MS-01-07", "ew_ma120_pos", 1, _EW), ("MS-01-08", "ew_ma250_pos", 1, _EW),
    ("MS-02-01", "wa_ma_align", 1, _SAME), ("MS-02-02", "wa_ma_spread", 1, _SAME),
    ("MS-02-03", "ew_ma_align", 1, _EW), ("MS-02-04", "ew_ma_spread", 1, _EW),
    ("MS-02-05", "wa_ma60_slope", 1, _SAME), ("MS-02-06", "ew_ma60_slope", 1, _EW),
    ("MS-03-01", "wa_mom60", 1, _SAME), ("MS-03-02", "wa_mom120", 1, _SAME), ("MS-03-03", "ew_mom60", 1, _EW),
    ("MS-04-01", "wa_ew_spread20", 1, _EW), ("MS-04-02", "wa_gz2000_spread20", 1, _SAME),
    ("MS-04-03", "wa_csi2000_spread20", 1, _SAME),
    ("MS-05-01", "above_ma20", 1, _MA), ("MS-05-02", "above_ma60", 1, _MA), ("MS-05-03", "above_ma120", 1, _MA),
    ("MS-06-01", "new_high_20", 1, _HL), ("MS-06-02", "new_high_60", 1, _HL), ("MS-06-03", "new_high_250", 1, _HL),
    ("MS-06-04", "new_low_20", 1, _HL), ("MS-06-05", "new_low_60", 1, _HL), ("MS-06-06", "new_low_250", 1, _HL),
    ("MS-07-01", "adv_ratio_1", 1, _ND), ("MS-07-02", "adv_ratio_20", 1, "同 MS-07-01"),
    ("MS-08-01", "ad_line", 1, "累计起点不同：08 从 {ad08} 起算（P0-1：数据起始日 AD = 0），v0.3 从 {ad03} 起算，"
                               "两条线差一个近似常数（2016 年起 5%～95% 分位 {adoff}）；每日增量的差别同 MS-07-01"),
    ("MS-08-02", "ad_line_mom20", 1, "每日增量的分母同 MS-07-01"),
    ("MS-08-03", "ad_divergence", 1, "相同（v0.3 参数写作 n = 60、近段 10，即前段 50 日，与 P0-1 一致）"),
    ("MS-09-02", "industry_up_ratio", 1, "行业指数来源不同（08：申万宏源研究；v0.3：万得静态导入）；v0.3 当日至少 15 个行业有行情才出值"),
    ("MS-10-01", "rv20_wa", 1, _SAME), ("MS-10-02", "rv60_wa", 1, _SAME),
    ("MS-11-01", "avg_corr20", 1, "P0-1 为两两相关系数等权平均（精确）；v0.3 用波动率加权的近似式"),
    ("MS-12-01", "dispersion20", 1, "08 按 P0-1 先把当日收益截尾到 1%、99% 分位，用总体标准差；v0.3 不截尾，用样本标准差"),
    ("MS-16-01", "basis_if20", 1, _BASIS), ("MS-16-03", "basis_ic20", 1, _BASIS),
    ("MS-16-04", "basis_im20", 1, "IM 2022 年才上市，两边都用逐合约数据；差在数据来源（08：tushare；v0.3：新浪）和到期日遇节假日是否顺延"),
    ("MS-17-01", "amount_1d", 1, _UA), ("MS-17-02", "amount_ma20", 1, _UA),
    ("MS-18-02", "turnover20", 1, "股票池同 MS-17-01（分子、分母都是全部 A 股）"),
    ("MS-19-01", "margin_balance", 1, _SAME),
    ("MS-19-02", "margin_bal_chg20", 1, "同一来源（交易所两融汇总）；" + _UNCHECKED),
    ("MS-19-03", "margin_buy_share5", 1, "分母成交额的股票池同 MS-17-01"),
    # MS-21-01 北向、MS-21-02 南向资金净买入：P0-1 12-16 版删除（用户 12-16 定），不再对照
    ("MS-23-01", "insider_net20", 1, "来源不同：v0.3 用东方财富股东增减持明细；08 自 12-16 起用 tushare 股东增减持明细（用户 12-16 定全部用 tushare），"
                                     "剔除不是二级市场买卖的变动（同一笔多次公告只计一次、累计股数改成差、单笔 ≥ 5% 总股本不计、"
                                     "没有均价且 ≥ 1% 不计，我定 12-16）；明细没有成交均价时，08 按 P0-1 12-15 版用变动公告日收盘价"
                                     "（v0.3 用明细里的收盘价，那是变动截止日附近的）；08 不含北交所、周末公告计入下一个交易日（v0.3 丢掉）"),
    ("MS-29-01", "erp", 1, "市盈率来源不同：v0.3 用中证指数公司公布的，2021-05-06、2024-05-06 换过口径；08 整段用 tushare 指数每日指标（用户 12-24 定）"),
    ("MS-32-01", "div_minus_10y", 1, "股息率来源不同：v0.3 用中证指数公司公布的中证全指股息率，08 按 P0-1 对全部 A 股自算（tushare 个股股息率和总市值）"),
    ("MS-33-01", "sz50_csi1000_rs20", 1, _SAME), ("MS-33-02", "hs300_gz2000_rs20", 1, _SAME),
    ("MS-34-01", "growth_value_rs20", 1, _SAME), ("MS-34-02", "g300_v300_rs20", 1, _SAME),
    ("MS-36-07", "micro_turnover20", 1, _MICRO),
    ("MS-36-15", "micro_mom20", 1, "微盘指数成分：08 同 MS-36-07；v0.3 在上市满 20 日的个股里选、按当前名称剔除 ST"),
    ("OS-01-06", "ret20_ew", 1, _EW), ("OS-01-08", "boll_dev_ew", 1, _EW),
    ("OS-01-09", "drawdown_wa", 1, _SAME), ("OS-01-10", "drawdown_ew", 1, _EW),
    ("OS-01-11", "bias20_wa", 0.01, _PCT100 + "；其余相同"), ("OS-01-13", "bias20_ew", 0.01, _PCT100 + "；" + _EW),
    ("OS-01-14", "bias60_ew", 0.01, _PCT100 + "；" + _EW), ("OS-01-18", "ret5_ew", 1, _EW),
    ("OS-02-03", "dec_ratio", 1, _ND),
    ("OS-04-01", "limit_down_count", 1, _ST), ("OS-04-02", "limit_down_ratio", 1, _ST),
    ("OS-04-03", "pb_below_one", 1, "08：tushare 个股 PB（daily_basic）按 P0-1 公式自算；v0.3：乐咕乐股序列"),
    ("OS-04-04", "broken_board5", 1, _ST + "；触板数少，个别股票的差别会放大"),
    ("OS-04-05", "amount_spike", 1, "成交额的股票池同 MS-17-01，比值抵消了大部分差别"),
    ("OS-07-01", "nt_flow1", 1e-8, _NT), ("OS-08-01", "nt_flow20", 1e-8, _NT),
    ("OS-10-01", "rsi14_wa", 1, _SAME), ("OS-12-01", "above_ma5", 1, _MA),
    ("OS-13-01", "limit_up_count", 1, _ST), ("OS-13-02", "limit_up_ratio", 1, _ST),
]

# （08 编号或空, v0.3 列, 不配对的原因）。名字相近或走势相近、但公式不同的列。
LIB_UNPAIRED = [
    ("MS-14-01", "pcr1", "品种不同：v0.3 为上交所全部 ETF 期权，P0-1 固定 50ETF 和沪、深两只 300ETF 期权"),
    ("MS-14-02", "pcr5", "同 MS-14-01"),
    ("MS-17-03", "amount_trend", "窗口不同：v0.3 为 20 日均 ÷ 120 日均，P0-1 为 5 日均 ÷ 20 日均"),
    ("MS-24-01", "etf_flow5", "对象不同：v0.3 只算国家队重仓的宽基 ETF（上交所份额），P0-1 为跟踪 7 个宽基指数的全部 ETF"),
    ("MS-27-01", "pe_all", "v0.3 用中证指数公司公布的中证全指滚动市盈率；08 按 P0-1 整体法由个股总市值和归母净利润 TTM 自算（亏损公司计入）"),
    ("MS-28-01", "mv_gdp", "v0.3 用乐咕乐股的序列，GDP 的取法未公开；08 按 P0-1 由个股总市值和已公布的最近四个季度 GDP 自算"),
    ("MS-36-06", "small_amount_share", "定义不同：v0.3 为流通市值最小 20% 个股的成交额占比，P0-1 为微盘 400 只的成交额占全 A 比例"),
    ("", "lg_high60_count", "乐咕乐股的创 60 日新高家数（个数，口径未公开）；P0-1 的 MS-06 是占比"),
    ("", "lg_low60_count", "同上，新低"),
    ("", "erp_hs300", "沪深300 股债利差（乐咕乐股）；P0-1 只有中证全指 ERP（MS-29-01）"),
    ("", "pe_median_all", "全 A 个股 PE 中位数；P0-1 没有中位数口径"),
    ("", "pb_median_all", "全 A 个股 PB 中位数；P0-1 没有中位数口径"),
    ("", "style_sync20", "7 个指数里 20 日上涨的比例；P0-1 的 MS-35-02、MS-35-10 指数组不同"),
    ("", "hs300_micro_rs20", "沪深300 − 微盘的 20 日收益差；P0-1 的 MS-33 没有这一对"),
    ("", "congestion", "成交额前 5% 个股的成交额占比（乐咕乐股）；P0-1 没有这个指标"),
    ("", "decline_days_wa", "距 250 日高点的交易日数；P0-1 没有这个指标"),
    ("", "ret1_ew", "等权全 A 当日涨跌幅；P0-1 的涨跌幅最短 5 日（OS-01-18）"),
]


def lib_section(root: Path, old: pd.DataFrame, catalog: Path, day: str = "2026-11-23") -> str | None:
    lp = root / "derived" / "lib_values.parquet"
    if not lp.exists():
        return None
    lib = pd.read_parquet(lp)
    old = old.apply(pd.to_numeric, errors="coerce")
    items = json.loads(catalog.read_text(encoding="utf-8"))["items"]
    name = {x["code"]: x["name"] for x in items}
    d = pd.Timestamp(day)
    since = lambda j: j[j.index >= "2016-01-01"]

    ad = since(pd.concat([lib["MS-08-01"], old["ad_line"]], axis=1, keys=["n", "o"], sort=True).dropna())
    off = (ad["n"] - ad["o"]).quantile([0.05, 0.95])
    ctx = {"ad08": lib["MS-08-01"].first_valid_index().date(), "ad03": old["ad_line"].first_valid_index().date(),
           "adoff": f"{off.iloc[0]:.1f}～{off.iloc[1]:.1f}"}

    rows, n_same = [], 0
    for code, col, k, note in LIB_PAIRS:
        if code not in lib or col not in old:
            rows.append([code, name.get(code, ""), f"`{col}`", "—", "—", "—", "缺列"])
            continue
        n, o = lib[code] * k, old[col]
        j = since(pd.concat([n, o], axis=1, keys=["n", "o"], sort=True).dropna())
        corr = j["n"].corr(j["o"])
        same = float(((j["n"] - j["o"]).abs() <= 1e-6 * np.maximum(1, j["o"].abs())).mean()) if len(j) else math.nan
        n_same += same == 1
        same_s = "—" if math.isnan(same) else ("100%" if same == 1 else f"{min(same, 0.999):.1%}")
        rows.append([code, name.get(code, ""), f"`{col}`", f"{fmt(n.get(d))} / {fmt(o.get(d))}",
                     fmt(corr, 4), same_s, note.format(**ctx)])
    t1 = table(["08 编号", "名称", "v0.3 列", f"{day}（08 / v0.3）", "相关系数", "逐日相同", "差异来源"], rows, right=(4, 5))

    paired = {c for _, c, _, _ in LIB_PAIRS}
    urows = []
    for code, col, why in LIB_UNPAIRED:
        corr = "—"
        if code and code in lib and col in old:
            j = since(pd.concat([lib[code], old[col]], axis=1, keys=["n", "o"], sort=True).dropna())
            corr = fmt(j["n"].corr(j["o"]), 4) if len(j) > 2 else "—"
        urows.append([code or "—", f"`{col}`", corr, why.format(**ctx)])
    t2 = table(["08 编号", "v0.3 列", "相关系数", "不配对的原因"], urows, right=(2,))
    listed = paired | {c for _, c, _ in LIB_UNPAIRED}
    rest = [c for c in old.columns if c not in listed]
    return "\n".join([
        "\n## 4. 三级指标与旧看板 v0.3 对照\n",
        "三级指标库（看板「三级指标」页，原来的 08 页，下文简称 08）（`derived/lib_values.parquet`）与 v0.3 的 `history.parquet` 逐列对照。只把公式对得上的配成一对；"
        f"名字或走势相近、但公式不同的单列在后面，不凑。{day} 是 v0.3 的最后一天。相关系数和“逐日相同”只算 2016 年起两边都有值的日子，"
        "“逐日相同”指两边之差不超过 1e−6（读数绝对值大于 1 时按相对差）。单位不同的，已把 08 的读数换算成 v0.3 的单位。\n",
        t1,
        f"\n公式对得上的 {len(rows)} 对里，{n_same} 对 2016 年起逐日相同；其余的差别都在数据范围或细节口径上，见最后一列。\n",
        "### 没有配对的列\n",
        t2,
        f"\nv0.3 其余 {len(rest)} 列在 P0-1 表里没有公式相同的指标（海外、宏观、日历、事件等），不列入："
        + "、".join(f"`{c}`" for c in rest) + "。",
    ])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--old", required=True, help="v0.3 的 output/history.parquet")
    ap.add_argument("--dates", nargs="+", default=["2018-10-19", "2024-02-05", "2025-04-07"])
    ap.add_argument("--no-fund", action="store_true", help="不读个股日度 ST / PB（与 run --no-fund 的结果对照时用）")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "docs" / "口径核对.md"))
    a = ap.parse_args(argv)
    root = Path(a.data).expanduser()
    ind = pd.read_parquet(root / "derived" / "indicators.parquet")
    info = pd.read_json(root / "derived" / "info.json", typ="series")
    old = pd.read_parquet(a.old)
    L = ["# 口径核对\n",
         f"指标数据截至 {ind.index[-1].date()}。ST 来源：{info.get('st_source', '—')}；破净率来源：{info.get('pb_source', '—')}。"
         "本文件由 `scripts/compare_v03.py` 生成。\n",
         "## 1. 与旧系统 v0.3 对照\n",
         "2016 年起两边都有值的日子。v0.3 的数据截至 2026-11-23。新系统一律按 P0-1 的公式；有差异的地方在最后一列说明原因。\n",
         compare_old(ind, old, ["2018-10-19", "2020-03-23", "2024-02-05", "2025-04-07"], str(info.get("pb_source", ""))),
         "\n## 2. 按 P0-1 公式独立复算\n",
         "直接读原始个股日线，逐只股票按 P0-1 的定义计算，不经过管线的宽表代码。“复算 / 管线”两数一致说明向量化实现无误。"
         "EW 当日收益 = U_t 内个股当日收益的等权平均；平均相关性按“所有股票对的相关系数取平均”直接算，没有用等价公式。\n",
         recompute(root, a.dates, ind, not a.no_fund),
         "\n## 3. 数据来源对照\n",
         source_checks(root, ind, str(info.get("pb_source", "")))]
    sec4 = lib_section(root, old, Path(__file__).resolve().parents[1] / "config" / "p01_catalog.json")
    if sec4:
        L.append(sec4)
    L.append("")
    Path(a.out).write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")   # 固定 LF：Windows 上生成的与 Linux 上逐字节相同
    print(f"已写入 {a.out}")


if __name__ == "__main__":
    main()
