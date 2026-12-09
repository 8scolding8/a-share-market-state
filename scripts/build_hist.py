"""把 fetch_hist.py 抓的 tushare 数据整理成 01–06 页能直接接上的历史宽表，并和现有数据对账（用户 12-09 要求补历史）。

接缝：现有个股面板（腾讯，stocks/ 与 cache/ms_panel_*）覆盖率首次达到 85% 的那天（mstate.data.coverage_start，
现为 2014-04-16）。接缝以前用这里的历史表，接缝当天起仍用现有数据，一格都不替换。

输出 <data>/hist/（--data 指方案 v3.1 的工作数据目录；--dry-run 时只对账、写 check.json，不写宽表）：
  panel_close / panel_preclose / panel_amount / panel_turnover / panel_high.parquet
      日期 × 6 位代码，float32，接缝前的交易日。不复权价（元）、交易所前收盘价（元，已按除权除息、股权分置对价调整）、
      成交额（元）、换手率（%，按流通股本）、最高价（元）
  fund_is_st / fund_pb_mrq.parquet
      日期 × 代码，现有 baostock 那份（fundamentals/，2013-11-01 起）以前的交易日。
      ST 由 tushare 历次更名还原（名称以 ST、*ST、SST、S*ST、PT 开头的区间记 1）；市净率取 tushare 每日指标的 pb
  bars/000985.parquet     中证全指日线，现有 bars/000985（2015 年起）以前的部分
  meta_extra.parquet      现有股票名单里没有的代码（2013 年以前退市的等），来自 tushare 股票名单
  source.json             接缝日期、各表的来源和区间
  check.json              与现有数据在重叠区间的逐项对账
用法：python -I -X utf8 build_hist.py --data <方案数据目录> --qe <qe 目录> [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mstate.data import Data, coverage_start  # noqa: E402

ST_RE = re.compile(r"^(S\*?|\*)?ST|^PT")


def ymd(s):
    return pd.to_datetime(s.astype(str), format="%Y%m%d", errors="coerce")


def code6(s):
    return s.astype(str).str.split(".").str[0]


def read_years(d: Path, cols=None) -> pd.DataFrame:
    ps = sorted(d.glob("[0-9][0-9][0-9][0-9].parquet"))
    return pd.concat([pd.read_parquet(p, columns=cols) for p in ps], ignore_index=True) if ps else pd.DataFrame()


def wide(x: pd.DataFrame, col: str, dates: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    w = x.pivot(index="date", columns="code", values=col).sort_index()
    if dates is not None:
        w = w.reindex(dates)
    w.columns.name = None
    w.index.name = "date"
    return w.astype("float32")


def st_wide(nc: pd.DataFrame, dates: pd.DatetimeIndex, codes) -> pd.DataFrame:
    """历次更名 → 日度 ST（1/0）。更名记录按生效日排序，每条记录有效到下一条生效的前一天。"""
    nc = nc.assign(code=code6(nc["ts_code"]), s=ymd(nc["start_date"])).dropna(subset=["s"])
    nc = nc.sort_values(["code", "s", "ann_date"]).drop_duplicates(["code", "s"], keep="last")
    out = pd.DataFrame(np.nan, index=dates, columns=pd.Index(sorted(codes)), dtype="float32")
    for c, g in nc.groupby("code"):
        if c not in out.columns:
            continue
        pos = dates.searchsorted(pd.DatetimeIndex(g["s"]))
        v = np.full(len(dates), np.nan, dtype="float32")
        for i, name in zip(pos, g["name"].astype(str)):
            if i < len(dates):
                v[i:] = 1.0 if ST_RE.match(name.strip()) else 0.0
        out[c] = v
    return out


def compare(a: pd.DataFrame, b: pd.DataFrame, rel_tol: float, name: str) -> dict:
    a, b = a.align(b, join="inner")
    both = a.notna() & b.notna()
    n = int(both.to_numpy().sum())
    if not n:
        return {"name": name, "cells": 0}
    rel = ((a - b).abs() / b.abs().where(b.abs() > 0)).where(both)
    bad = rel > rel_tol
    worst = rel.stack().sort_values(ascending=False).head(5)
    return {"name": name, "cells": n, "tol": rel_tol, "n_bad": int(bad.to_numpy().sum()),
            "share_bad": float(bad.to_numpy().sum() / n), "median_rel": float(np.nanmedian(rel.to_numpy())),
            "worst": [[str(i[0].date()), i[1], float(v)] for i, v in worst.items()],
            "only_a": int((a.notna() & b.isna()).to_numpy().sum()), "only_b": int((a.isna() & b.notna()).to_numpy().sum())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--qe", required=True)
    ap.add_argument("--src", default="", help="fetch_hist.py 的输出目录（默认 <qe>/data/hist-ts）")
    ap.add_argument("--out", default="", help="默认 <data>/hist")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    qe = Path(a.qe)
    src = Path(a.src) if a.src else qe / "data" / "hist-ts"
    raw = src / "raw"
    data = Data(a.data, use_hist=False)        # 接缝和对账都只用现有数据，不读已经生成过的 hist/
    out = Path(a.out) if a.out else data.root / "hist"
    chk: dict = {}

    # ---------------------------------------------------------------- 接缝
    P = data.panel()
    meta = data.meta()
    seam = coverage_start(P["close"], meta.reindex(P["close"].columns).dropna(subset=["list_date"]))
    chk["seam"] = str(seam.date())
    print("接缝", seam.date(), flush=True)

    # ---------------------------------------------------------------- 个股日线
    d = read_years(raw / "daily")
    d = d.assign(date=ymd(d["trade_date"]), code=code6(d["ts_code"]))
    d = d[~d["code"].str.startswith(("4", "8", "9"))]        # 只要沪深 A 股（不含北交所、B 股）
    d = d[d["code"].str.match(r"^(0|3|6)")]
    d = d.drop_duplicates(["date", "code"], keep="last")
    d["amount"] = d["amount"].astype("float64") * 1000        # 千元 → 元
    bt = read_years(raw / "basic")
    bt = bt.assign(date=ymd(bt["trade_date"]), code=code6(bt["ts_code"])).drop_duplicates(["date", "code"], keep="last")
    d = d.merge(bt[["date", "code", "turnover_rate"]], on=["date", "code"], how="left")
    chk["daily_rows"] = int(len(d))
    chk["daily_range"] = [str(d["date"].min().date()), str(d["date"].max().date())]
    chk["turnover_missing_share"] = float(d["turnover_rate"].isna().mean())

    W = {k: wide(d, c) for k, c in (("close", "close"), ("preclose", "pre_close"), ("amount", "amount"),
                                    ("turnover", "turnover_rate"), ("high", "high"))}
    dates = W["close"].index
    # 对账：接缝起到 2014-12-31，与现有面板逐格比（收盘、成交额、换手率、最高价）
    ov = dates[dates >= seam]
    cur_close = P["close"].reindex(index=ov)
    chk["vs_current"] = [compare(W["close"].loc[ov], cur_close, 1e-6, "close"),
                         compare(W["amount"].loc[ov], P["amount"].reindex(index=ov), 1e-3, "amount"),
                         compare(W["turnover"].loc[ov], P["turnover"].reindex(index=ov), 2e-2, "turnover")]
    # 换手率逐格会因流通股本口径、变更日不同而有差，指标用的是全市场合计（Σ成交额 ÷ Σ流通市值，流通市值 = 成交额 ÷ 换手率）
    def agg_turn(amt, turn):
        ok = (amt > 0) & (turn > 0)
        return amt.where(ok).sum(axis=1) / (amt / turn).where(ok).sum(axis=1)
    ca, ct = P["amount"].reindex(index=ov).astype("float64"), P["turnover"].reindex(index=ov).astype("float64")
    ha, ht = W["amount"].loc[ov].astype("float64"), W["turnover"].loc[ov].astype("float64")
    both_t = ca.notna() & ct.notna() & ha.notna() & ht.notna()
    r_h, r_c = agg_turn(ha.where(both_t), ht.where(both_t)), agg_turn(ca.where(both_t), ct.where(both_t))
    chk["turnover_market_vs_current"] = {"days": int(r_c.notna().sum()), "max_rel": float(((r_h - r_c).abs() / r_c).max()),
                                         "median_rel": float(((r_h - r_c).abs() / r_c).median())}
    cell_rel = ((ht - ct).abs() / ct.where(ct > 0)).where(both_t).stack()
    chk["turnover_cell_rel_quantiles"] = {q: float(cell_rel.quantile(q)) for q in (0.5, 0.9, 0.95, 0.99)}
    del ca, ct, ha, ht, both_t, cell_rel
    hi = data._wide_cached("stocks", ("high",), "ms_lib", "float32")["high"]
    chk["vs_current"].append(compare(W["high"].loc[ov], hi.reindex(index=ov), 1e-6, "high"))
    # 交易所前收盘 vs 现有算法的除权参考价（前收 − 派现）÷（1 + 送转），四舍五入到分
    c = P["close"].astype("float64")
    i0 = c.index.searchsorted(ov[0]) - 1
    cc = c.iloc[i0:]
    prev = np.floor(cc.ffill().shift(1) * 100 + 0.5 + 1e-6) / 100
    ex = np.floor((prev - P["cash"].iloc[i0:].fillna(0)) / (1 + P["ratio"].iloc[i0:].fillna(0)) * 100 + 0.5 + 1e-6) / 100
    ex = ex.where(cc.notna()).reindex(ov)
    chk["vs_current"].append(compare(W["preclose"].loc[ov].astype("float64"), ex, 1e-6, "preclose_vs_exref"))
    del P, cur_close, c, cc, prev, ex, hi

    # ---------------------------------------------------------------- 名单
    sb = pd.read_parquet(raw / "stock_basic.parquet")
    sb = sb.assign(code=code6(sb["ts_code"]))
    codes = set(W["close"].columns)
    miss = sorted(codes - set(meta.index))
    ex_meta = sb[sb["code"].isin(miss)]
    ex_meta = pd.DataFrame({"code": ex_meta["code"], "name": ex_meta["name"], "list_date": ymd(ex_meta["list_date"]),
                            "delist_date": ymd(ex_meta["delist_date"]),
                            "board": np.where(ex_meta["code"].str.startswith("300"), "gem",
                                              np.where(ex_meta["code"].str.startswith("688"), "star", "main")),
                            "is_st_now": False})
    chk["meta_missing_codes"] = len(miss)
    no_row = sorted(set(miss) - set(ex_meta["code"]))
    chk["meta_missing_without_tushare_row"] = no_row[:50]
    if no_row:   # 现有名单和 tushare 名单都没有（换了代码的老股票）：上市日取更名记录的最早生效日，没有就取第一天行情
        nc0 = pd.read_parquet(raw / "namechange.parquet")
        nc0 = nc0.assign(code=code6(nc0["ts_code"]), s=ymd(nc0["start_date"])).sort_values(["code", "s"])
        first_px = W["close"][no_row].apply(lambda s: s.first_valid_index())
        rows = []
        for c_ in no_row:
            g = nc0[nc0["code"] == c_]
            ld = min([t for t in (g["s"].min() if len(g) else pd.NaT, first_px[c_]) if pd.notna(t)])
            rows.append({"code": c_, "name": g["name"].iloc[-1] if len(g) else "", "list_date": ld, "delist_date": pd.NaT,
                         "board": "gem" if c_.startswith("300") else "main", "is_st_now": False})
        ex_meta = pd.concat([ex_meta, pd.DataFrame(rows)], ignore_index=True)
        chk["meta_filled_from_namechange"] = [{k: str(v) for k, v in r_.items()} for r_ in rows]
    j = meta.join(sb.set_index("code")[["list_date", "delist_date"]].rename(columns=lambda x: "ts_" + x), how="inner")
    chk["meta_list_date_diff"] = int((j["list_date"] != ymd(j["ts_list_date"])).sum())

    # ---------------------------------------------------------------- ST、市净率
    fund = data.fundamentals()
    f0 = fund["is_st"].index.min()
    nc = pd.read_parquet(raw / "namechange.parquet")
    st = st_wide(nc, dates, codes)
    ovf = dates[(dates >= f0)]
    stb = fund["is_st"].reindex(index=ovf, columns=st.columns)
    both = st.loc[ovf].notna() & stb.notna()
    agree = ((st.loc[ovf] == stb) & both).to_numpy().sum()
    chk["st_vs_baostock"] = {"from": str(f0.date()), "cells": int(both.to_numpy().sum()), "agree": int(agree),
                             "st_days_tushare": int(((st.loc[ovf] == 1) & both).to_numpy().sum()),
                             "st_days_baostock": int(((stb == 1) & both).to_numpy().sum())}
    # 有行情却没有更名记录可判 ST 的格子（inputs 会退回用当前名称），按年
    trd = W["close"].notna() & (W["amount"] > 0)
    nost = trd & st.reindex(index=dates, columns=W["close"].columns).isna()
    chk["st_missing_share_by_year"] = {int(y): round(float(nost.loc[g].to_numpy().sum() / max(trd.loc[g].to_numpy().sum(), 1)), 5)
                                       for y, g in pd.Series(dates, index=dates).groupby(dates.year).groups.items()}
    del trd, nost
    db = pd.concat([read_years(qe / "data" / "tushare" / "raw" / "daily_basic", ["ts_code", "trade_date", "pb"]),
                    read_years(raw / "daily_basic", ["ts_code", "trade_date", "pb"])], ignore_index=True)
    db = db.assign(date=ymd(db["trade_date"]), code=code6(db["ts_code"]))
    db = db[db["date"] <= dates[-1]].drop_duplicates(["date", "code"], keep="last")
    pb = wide(db, "pb", dates).reindex(columns=st.columns)
    pbb = fund["pb_mrq"].reindex(index=ovf, columns=pb.columns)
    chk["pb_vs_baostock"] = compare(pb.loc[ovf], pbb, 5e-2, "pb")

    def below_one(x):
        pos = x > 0
        return ((x < 1) & pos).sum(axis=1) / pos.sum(axis=1).replace(0, np.nan)
    r_ts, r_bs = below_one(pb.loc[ovf]), below_one(pbb)
    chk["below_one_ratio_vs_baostock"] = {"max_abs_diff": float((r_ts - r_bs).abs().max()),
                                          "mean_ts": float(r_ts.mean()), "mean_bs": float(r_bs.mean())}

    # ---------------------------------------------------------------- 中证全指
    ti = pd.read_parquet(raw / "index_000985.parquet")
    ti = ti.assign(date=ymd(ti["trade_date"])).set_index("date").sort_index()
    cs = pd.read_parquet(qe / "data" / "low-freq-signals-r2" / "raw" / "csindex_000985.parquet")
    cs = cs.assign(date=pd.to_datetime(cs["日期"])).set_index("date").sort_index()
    cur = data.bars("000985")
    jt = pd.concat([ti["close"].rename("ts"), cs["收盘"].astype(float).rename("cs")], axis=1, join="inner")
    jc = pd.concat([cs["收盘"].astype(float).rename("cs"), cur["close"].rename("cur")], axis=1, join="inner")
    chk["index_000985"] = {"tushare_range": [str(ti.index.min().date()), str(ti.index.max().date())],
                           "tushare_vs_csindex": {"days": len(jt), "max_abs": float((jt["ts"] - jt["cs"]).abs().max())},
                           "csindex_vs_current": {"days": len(jc), "max_abs": float((jc["cs"] - jc["cur"]).abs().max())},
                           "current_first": str(cur.index.min().date())}
    first_cur = cur.index.min()
    # tushare 指数日线：vol 手、amount 千元 → 股、元（与现有 bars 同单位，下面用接缝两侧各 20 天的中位数核对量级）
    bars = pd.DataFrame({"date": ti.index, "open": ti["open"], "high": ti["high"], "low": ti["low"], "close": ti["close"],
                         "volume": ti["vol"] * 100, "amount": ti["amount"] * 1000}).reset_index(drop=True)
    bars = bars[bars["date"] < first_cur]
    tail, head = bars.tail(20), cur.head(20)
    chk["index_000985"]["seam_units"] = {k: {"hist_last20_median": float(tail[k].median()),
                                             "current_first20_median": float(head[k].median()) if k in head else None}
                                         for k in ("close", "volume", "amount")}

    # ---------------------------------------------------------------- 写出
    pre = dates[dates < seam]
    chk["hist_days"] = int(len(pre))
    chk["hist_range"] = [str(pre[0].date()), str(pre[-1].date())]
    chk["names_per_year"] = {int(y): int(g.notna().sum(axis=1).median()) for y, g in W["close"].loc[pre].groupby(pre.year)}
    (src / "check.json").write_text(json.dumps(chk, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(json.dumps(chk, ensure_ascii=False, default=str)[:6000], flush=True)
    if a.dry_run:
        return
    out.mkdir(parents=True, exist_ok=True)
    (out / "bars").mkdir(exist_ok=True)
    for k, w in W.items():
        w.loc[pre].to_parquet(out / f"panel_{k}.parquet")
    fpre = dates[dates < f0]
    st.loc[fpre].to_parquet(out / "fund_is_st.parquet")
    pb.loc[fpre].astype("float32").to_parquet(out / "fund_pb_mrq.parquet")
    bars.to_parquet(out / "bars" / "000985.parquet", index=False)
    ex_meta.to_parquet(out / "meta_extra.parquet", index=False)
    src_info = {"seam": str(seam.date()), "panel": [str(pre[0].date()), str(pre[-1].date())],
                "fund_before": str(f0.date()), "bars_000985_before": str(first_cur.date()),
                "panel_source": "tushare daily（不复权 OHLC、交易所前收盘、成交额）+ daily_basic（换手率）",
                "st_source": "tushare namechange（名称以 ST、*ST、SST、S*ST、PT 开头的区间）",
                "pb_source": "tushare daily_basic pb", "wa_source": "tushare index_daily 000985.CSI（与中证指数公司官网逐日对账）",
                "meta_extra_source": "tushare stock_basic"}
    (out / "source.json").write_text(json.dumps(src_info, ensure_ascii=False, indent=1), "utf-8")
    print("写入", out, flush=True)


if __name__ == "__main__":
    sys.exit(main())
