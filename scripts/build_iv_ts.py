"""用 tushare 期权日线收盘价反推合约级 IV，接在用户 iFinD 文件后面（用户 2026-12-14 定）。

用户提供的 iFinD 合约级 IV（qe/data/iv-user/user_contracts.parquet）只到 2026-12-07，IV 进了温度分。用户 12-14 选：
iFinD 到哪天就用到哪天，之后的日子用 tushare 期权收盘价自己反推，标「替代口径」。

反推：Black-Scholes 欧式（上交所 ETF 期权都是欧式），不计分红（q = 0），r 取当日 Shibor 3 个月，期限按自然日 / 365，
价格取收盘价，二分法求解；收盘价不高于内在价值下限、或解出来超过 500% 的不出值。
标准合约：合约单位 10000 且简称不以 A 结尾（分红调整后的非标准合约不用）。
只读本地文件（qe/data/p2-raw/tushare 下已取好的 opt_basic、opt_daily、fund_daily、shibor），不联网。

合约条款（行权价、是否标准合约）：tushare 合约表只有一份当前值，而且有的分红调整没跟上（2026-12-02 50ETF 除息后，
12 月的 20 个合约 iFinD 已记为调整后的「…2947A」、行权价 2.947，tushare 合约表仍是「…3000」、3.00、标准合约）。
所以 iFinD 里有的合约一律用 iFinD 的条款：接缝以前用当天的，接缝以后用 iFinD 最后一天的；iFinD 里没有的
（接缝以后新挂牌的）才用 tushare 合约表。条款改用 iFinD 的合约记在 info 的 terms_from_ifind。
接缝检查（不过就停下）：接缝以后三只 ETF 不能再除息（前收盘 ≠ 上一日收盘就算除息）——除息会再调整合约，
iFinD 最后一天的条款就不再适用。
--check-from 给了时，另把这一天起到接缝的重叠期也反推一遍，按看板同一套 iv30 与 iFinD 比（写进 info）。

输出：<out>/ts_contracts.parquet（只含接缝以后的日子，列同 user_contracts：date under code name cp strike exp close iv std）
     <out>/ts_contracts_info.json（来源、做法、接缝、检查结果）
用法：python -I -X utf8 scripts/build_iv_ts.py --qe <qe 目录> [--end YYYY-MM-DD] [--check-from 2024-01-01]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.special import ndtr

pd.set_option("compute.use_numexpr", False)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mstate.lib.iv import UNDERS, iv30, load_user_contracts  # noqa: E402

METHOD = "Black-Scholes 欧式，q = 0，r = 当日 Shibor 3 个月，期限 = 自然日 / 365，价格 = 收盘价，二分法"


def bs(cp, S, K, T, r, sig):
    sq = sig * np.sqrt(T)
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = (np.log(S / K) + (r + 0.5 * sig * sig) * T) / sq
    d2 = d1 - sq
    df = np.exp(-r * T)
    return np.where(cp == "C", S * ndtr(d1) - K * df * ndtr(d2), K * df * ndtr(-d2) - S * ndtr(-d1))


def implied(cp, S, K, T, r, price):
    lo, hi = np.full(len(price), 1e-4), np.full(len(price), 5.0)
    for _ in range(80):
        mid = (lo + hi) / 2
        up = bs(cp, S, K, T, r, mid) > price
        hi, lo = np.where(up, mid, hi), np.where(up, lo, mid)
    iv = (lo + hi) / 2
    df = np.exp(-r * T)
    lb = np.where(cp == "C", np.maximum(S - K * df, 0), np.maximum(K * df - S, 0))
    with np.errstate(invalid="ignore"):
        bad = ~(price > lb + 1e-9) | (iv > 4.99) | ~np.isfinite(S) | ~(T > 0) | ~np.isfinite(r)
    return np.where(bad, np.nan, iv)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def contracts(src: Path, since: pd.Timestamp, end: pd.Timestamp, terms: pd.DataFrame,
              seam: pd.Timestamp) -> tuple[pd.DataFrame, list[Path], dict]:
    """tushare 上交所三个标的的期权日线 + 合约表 + 标的收盘价 + Shibor 3M，反推 IV。
    terms：iFinD 的逐日条款（code, date, strike, std, name）；接缝以前按 (code, date) 取，接缝以后按 code 取最后一天的。"""
    want = {f"OP{u}.SH": u for u in UNDERS}
    used = [src / "opt_basic" / "opt_basic_SSE.parquet"]
    b = pd.read_parquet(used[0])
    b = b[b["opt_code"].isin(want)].copy()
    b["under"] = b["opt_code"].map(want)
    ps = [p for p in sorted((src / "opt_daily").glob("opt_daily_SSE_[0-9][0-9][0-9][0-9].parquet"))
          if since.year <= int(p.stem[-4:]) <= end.year]
    used += ps
    d = pd.concat([pd.read_parquet(p, columns=["ts_code", "trade_date", "close"]) for p in ps], ignore_index=True)
    d["date"] = pd.to_datetime(d["trade_date"].astype(str))
    d = d[(d["date"] >= since) & (d["date"] <= end)]
    d = d.merge(b[["ts_code", "under", "name", "call_put", "exercise_price", "maturity_date", "per_unit"]], on="ts_code")
    d["exp"] = pd.to_datetime(d["maturity_date"].astype(str))
    d["std"] = d["per_unit"].eq(10000) & ~d["name"].astype(str).str.endswith("A")
    # 合约条款：iFinD 有的用 iFinD（接缝前同日、接缝后取最后一天），没有的用 tushare 合约表
    t = terms.rename(columns={"code": "ts_code", "strike": "k_if", "std": "std_if", "name": "name_if"})
    pre = d[d["date"] <= seam].merge(t, on=["ts_code", "date"], how="left")
    t_last = t[t["date"] == seam].drop(columns="date")
    post = d[d["date"] > seam].merge(t_last, on="ts_code", how="left")
    d = pd.concat([pre, post], ignore_index=True)
    has = d["k_if"].notna()
    diff = has & (((d["exercise_price"] - d["k_if"]).abs() > 1e-9) | (d["std"] != d["std_if"].fillna(False).astype(bool)))
    tinfo = {"post_seam_rows_with_ifind_terms": int((has & (d["date"] > seam)).sum()),
             "post_seam_rows_tushare_terms": int((~has & (d["date"] > seam)).sum()),
             "terms_from_ifind_differ": sorted(d.loc[diff & (d["date"] > seam), "ts_code"].unique().tolist())}
    d["exercise_price"] = d["k_if"].where(has, d["exercise_price"])
    d["std"] = d["std_if"].where(has, d["std"]).astype(bool)
    d["name"] = d["name_if"].where(has, d["name"])
    spot = {}
    for u in UNDERS:
        p = src / "fund_daily" / f"{u}_SH.parquet"
        used.append(p)
        x = pd.read_parquet(p, columns=["trade_date", "close", "pre_close"])
        x = x.set_index(pd.to_datetime(x["trade_date"].astype(str))).sort_index()
        spot[u] = x["close"].astype("float64")
        # 接缝以后有没有除息：前收盘 ≠ 上一日收盘
        y = x[x.index <= end]
        gap = (y["pre_close"] - y["close"].shift(1)).abs()
        tinfo.setdefault("exdiv_after_seam", {})[u] = [str(k.date()) for k in gap[(gap > 1e-6) & (gap.index > seam)].index]
    d["S"] = [spot[u].get(t, np.nan) for u, t in zip(d["under"], d["date"])]
    p = src / "shibor" / "shibor.parquet"
    used.append(p)
    sh = pd.read_parquet(p, columns=["date", "3m"])
    sh = sh.set_index(pd.to_datetime(sh["date"].astype(str)))["3m"].astype("float64").sort_index()
    r = sh.reindex(sh.index.union(d["date"].unique())).ffill().reindex(d["date"]).to_numpy() / 100
    T = (d["exp"] - d["date"]).dt.days.to_numpy(dtype=float) / 365.0
    d["iv"] = implied(d["call_put"].to_numpy(), d["S"].to_numpy(), d["exercise_price"].to_numpy(), T, r,
                      d["close"].to_numpy(dtype=float))
    o = d.rename(columns={"ts_code": "code", "call_put": "cp", "exercise_price": "strike"})
    o = o[["date", "under", "code", "name", "cp", "strike", "exp", "close", "iv", "std"]]
    return o.sort_values(["date", "code"]).reset_index(drop=True), used, tinfo


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--qe", required=True)
    ap.add_argument("--src", default="", help="默认 <qe>/data/p2-raw/tushare")
    ap.add_argument("--out", default="", help="默认 <qe>/data/iv-ts")
    ap.add_argument("--end", default="")
    ap.add_argument("--check-from", default="")
    a = ap.parse_args(argv)
    qe = Path(a.qe)
    src = Path(a.src) if a.src else qe / "data" / "p2-raw" / "tushare"
    out = Path(a.out) if a.out else qe / "data" / "iv-ts"
    user, uinfo = load_user_contracts(qe / "data")
    if not len(user):
        raise SystemExit("没有用户的 iFinD 合约级 IV 文件，接缝无从谈起")
    seam = pd.Timestamp(uinfo["last"])
    end = pd.Timestamp(a.end) if a.end else pd.Timestamp.max.normalize()
    since = min(pd.Timestamp(a.check_from) if a.check_from else seam, seam)
    u0 = pd.read_parquet(qe / "data" / "iv-user" / "user_contracts.parquet", columns=["date", "under", "code", "name", "strike", "std", "close"])
    u0 = u0[u0["under"].isin(UNDERS) & (u0["date"] >= since) & (u0["date"] <= seam)]
    x, used, tinfo = contracts(src, since, end, u0[["code", "date", "strike", "std", "name"]], seam)
    info = {"source": "tushare 期权日线收盘价反推的合约级 IV（替代口径，用户 2026-12-14 定）", "method": METHOD,
            "terms": "合约条款 iFinD 有的用 iFinD（接缝以后取 iFinD 最后一天的），没有的用 tushare 合约表（合约单位 10000 且简称不以 A 结尾算标准）",
            "seam_last_user_day": str(seam.date()), "inputs": {p.relative_to(src).as_posix(): _sha(p)[:16] for p in used}}
    # 接缝检查：接缝以后三只 ETF 没有再除息；顺带记 iFinD 最后一天两边收盘价对得上的比例
    j = x[x["date"] == seam].merge(u0[u0["date"] == seam][["code", "close"]], on="code", suffixes=("", "_if"))
    tinfo["seam_day_contracts_both"] = int(len(j))
    tinfo["seam_day_close_equal_share"] = round(float(((j["close"] - j["close_if"]).abs() < 1e-6).mean()), 4) if len(j) else None
    info["seam_check"] = tinfo
    if any(tinfo["exdiv_after_seam"].values()) or not len(j):
        print(json.dumps(info, ensure_ascii=False, indent=1))
        raise SystemExit("接缝检查没过：接缝以后有 ETF 除息（合约会再调整），或 iFinD 最后一天两边没有共同合约，先核对再接")

    if a.check_from:   # 重叠期按看板 iv30 比：各标的 30 日平值 IV（百分点）
        ov = x[(x["date"] <= seam) & x["std"] & (x["iv"] > 0)].copy()
        ov["ym"] = ov["exp"].dt.year * 100 + ov["exp"].dt.month
        uu = user[(user["date"] >= since) & (user["date"] <= seam)]
        cmp = {}
        for und in UNDERS:
            f = pd.read_parquet(src / "fund_daily" / f"{und}_SH.parquet", columns=["trade_date", "close"])
            s = f.set_index(pd.to_datetime(f["trade_date"].astype(str)))["close"].astype("float64").sort_index()
            cal = s.index[(s.index >= since) & (s.index <= seam)]
            a1 = iv30(uu, und, s, cal)["iv30"]
            a2 = iv30(ov, und, s, cal)["iv30"]
            jj = pd.concat([a1.rename("ifind"), a2.rename("ts")], axis=1).dropna()
            dd = (jj["ts"] - jj["ifind"]) * 100
            last = jj.tail(20)
            cmp[und] = {"days": int(len(jj)), "corr": round(float(jj.corr().iloc[0, 1]), 4),
                        "median_diff_pt": round(float(dd.median()), 3), "median_abs_pt": round(float(dd.abs().median()), 3),
                        "p95_abs_pt": round(float(dd.abs().quantile(0.95)), 3), "max_abs_pt": round(float(dd.abs().max()), 3),
                        "last20_median_diff_pt": round(float(((last["ts"] - last["ifind"]) * 100).median()), 3)}
        info["overlap_iv30"] = {"from": str(since.date()), "to": str(seam.date()), "by_under": cmp}

    w = x[x["date"] > seam].reset_index(drop=True)
    info.update({"rows": int(len(w)), "iv_missing_rows": int((~(w["iv"] > 0)).sum()),
                 "first": str(w["date"].min().date()) if len(w) else None, "last": str(w["date"].max().date()) if len(w) else None})
    out.mkdir(parents=True, exist_ok=True)
    w.to_parquet(out / "ts_contracts.parquet", index=False)
    (out / "ts_contracts_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(info, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
