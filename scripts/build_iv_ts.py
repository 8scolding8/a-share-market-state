"""用 tushare 期权日线收盘价反推合约级 IV，2015-02-09 起整段（用户 2026-12-24 定；12-14 到 12-23 只接在 iFinD 文件后面）。

以前 2026-12-07 及以前用用户给的 iFinD 合约级 IV、之后用这里的反推，前后差约 0.3 个百分点，成了接缝。现在早段也反推：
早段（到 iFinD 文件最后一天，下面叫「接缝」）算一次存成 ts_hist.parquet；接缝以后每次重算，写 ts_contracts.parquet。
iFinD 文件（iv-user/user_contracts.parquet）只借它逐日的合约条款，不用它的 IV。

反推：Black-Scholes 欧式（上交所 ETF 期权都是欧式），不计分红（q = 0），r 取当日 Shibor 3 个月，期限按自然日 / 365，
价格取收盘价，二分法求解；收盘价不高于内在价值下限、或解出来超过 500% 的不出值。
标准合约：合约单位 10000 且简称不以 A 结尾（分红调整后的非标准合约不用）。
只读本地文件（qe/data/p2-raw/tushare 下已取好的 opt_basic、opt_daily、fund_daily、shibor），不联网。

合约条款（行权价、是否标准合约）：tushare 合约表只有一份当前值，而且有的分红调整没跟上（2026-12-02 50ETF 除息后，
12 月的 20 个合约 iFinD 已记为调整后的「…2947A」、行权价 2.947，tushare 合约表仍是「…3000」、3.00、标准合约）。
所以 iFinD 里有的合约一律用 iFinD 的条款：接缝以前用当天的，接缝以后用 iFinD 最后一天的；iFinD 里没有的
（接缝以后新挂牌的）才用 tushare 合约表。条款改用 iFinD 的合约记在 info 的 terms_from_ifind。
接缝以后 ETF 又除息（前收盘 ≠ 上一日收盘就算除息）时自动处理，不再停下等新的 iFinD 文件（12-22 起，每日自动更新要用）：
除息日（含）以后才挂牌的合约是标准合约，用 tushare 合约表的条款；除息前挂牌、除息后还在交易的合约已被调整，不用。
这条规则与 iFinD 的「标准合约」标记比过：2022 年起三只 ETF 共 15 次除息、427,572 行，0 处不一致（12-22）。
除息会改合约表里的行权价，所以已经算过的日子沿用上次结果里存下的条款（<out>/ts_contracts.parquet），不用除息后的合约表回头重算。
接缝检查（不过就停下）：iFinD 最后一天两边要有共同的合约。
--check-from 给了时，另把这一天起到接缝的重叠期也反推一遍，按看板同一套 iv30 与 iFinD 比（写进 info）。

输出：<out>/ts_hist.parquet、ts_hist_info.json（早段；规则版本 mstate/lib/iv.py 的 HIST_RULES 或接缝变了才重算）
     <out>/ts_contracts.parquet（只含接缝以后的日子，列同 user_contracts：date under code name cp strike exp close iv std）
     <out>/ts_contracts_info.json（来源、做法、接缝、检查结果）
用法：python -I -X utf8 scripts/build_iv_ts.py --extra <数据根目录> [--end YYYY-MM-DD] [--check-from 2024-01-01]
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
from mstate.lib.iv import HIST_RULES, UNDERS, iv30, load_user_contracts  # noqa: E402

HIST_START = pd.Timestamp("2015-02-09")      # 50ETF 期权上市日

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


def exdiv_days(fund: pd.DataFrame, cal: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """除息日：前收盘 ≠ 上一交易日收盘的日子。fund 以日期为索引（升序），含 close、pre_close；cal 是交易日（三只 ETF 日期的并集）。
    日线中间缺了一天时，缺口后第一天的前收盘本来就对不上手里最后一个收盘价，不能当成除息（否则老合约会被全部停用）。"""
    prev = fund["close"].reindex(cal).shift(1).reindex(fund.index)
    gap = (fund["pre_close"] - prev).abs()
    return pd.DatetimeIndex(gap.index[gap > 1e-6])


def post_terms(d: pd.DataFrame, t_last: pd.DataFrame, ex: dict[str, pd.DatetimeIndex],
               prev: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """接缝以后各行用哪份合约条款（行权价、是否标准、简称）。
    d：ts_code, date, under, list_date, exercise_price, std, name（后三列是 tushare 合约表现在的值）；
    t_last：iFinD 最后一天的条款（ts_code, k_if, std_if, name_if）；ex：各标的接缝以后的除息日；
    prev：上次结果里的条款（date, code, strike, std, name），没有就是第一次算。
    优先顺序：① 接缝后已除息、合约在除息日以前挂牌 → 非标准，不用；② 上次结果里同一天同一合约的条款；
    ③ 该标的接缝后还没除息、iFinD 里有 → iFinD 的；④ tushare 合约表（合约单位 10000 且简称不以 A 结尾算标准）。"""
    d = d.merge(t_last, on="ts_code", how="left").reset_index(drop=True)
    e = pd.Series(pd.NaT, index=d.index, dtype="datetime64[ns]")          # 这一天（含）以前最近一次除息
    for u, days in ex.items():
        m = (d["under"] == u).to_numpy()
        if len(days) and m.any():
            i = days.searchsorted(d.loc[m, "date"].to_numpy(), side="right") - 1
            e.loc[m] = np.where(i >= 0, days.to_numpy()[np.maximum(i, 0)], np.datetime64("NaT"))
    adj = e.notna() & ~(d["list_date"] >= e)                              # 没有挂牌日的也按已调整处理
    if prev is not None and len(prev):
        q = prev[["date", "code", "strike", "std", "name"]].rename(
            columns={"code": "ts_code", "strike": "k_pv", "std": "std_pv", "name": "name_pv"})
        d = d.merge(q.drop_duplicates(["date", "ts_code"], keep="last"), on=["date", "ts_code"], how="left")
    else:
        d = d.assign(k_pv=np.nan, std_pv=pd.NA, name_pv=pd.NA)
    use_pv = ~adj & d["k_pv"].notna()
    use_if = ~adj & ~use_pv & e.isna() & d["k_if"].notna()
    diff = use_if & (((d["exercise_price"] - d["k_if"]).abs() > 1e-9) | (d["std"].astype(bool) != d["std_if"].eq(True)))
    for col, pv, ifd in (("exercise_price", "k_pv", "k_if"), ("std", "std_pv", "std_if"), ("name", "name_pv", "name_if")):
        d[col] = d[col].astype(object).where(~use_pv, d[pv]).where(~use_if, d[ifd])
    d["exercise_price"] = d["exercise_price"].astype(float)
    d["std"] = d["std"].eq(True) & ~adj
    st = {"post_seam_rows_with_ifind_terms": int(use_if.sum()), "post_seam_rows_with_stored_terms": int(use_pv.sum()),
          "post_seam_rows_tushare_terms": int((~adj & ~use_pv & ~use_if).sum()), "post_seam_rows_adjusted_dropped": int(adj.sum()),
          "terms_from_ifind_differ": sorted(d.loc[diff, "ts_code"].unique().tolist())}
    return d.drop(columns=["k_pv", "std_pv", "name_pv"]), st


def contracts(src: Path, since: pd.Timestamp, end: pd.Timestamp, terms: pd.DataFrame, seam: pd.Timestamp,
              prev: pd.DataFrame | None = None) -> tuple[pd.DataFrame, list[Path], dict]:
    """tushare 上交所三个标的的期权日线 + 合约表 + 标的收盘价 + Shibor 3M，反推 IV。
    terms：iFinD 的逐日条款（code, date, strike, std, name）；接缝以前按 (code, date) 取，接缝以后见 post_terms。
    prev：上次的结果（只用其中的条款）。"""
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
    d = d.merge(b[["ts_code", "under", "name", "call_put", "exercise_price", "maturity_date", "per_unit", "list_date"]], on="ts_code")
    d["exp"] = pd.to_datetime(d["maturity_date"].astype(str))
    d["list_date"] = pd.to_datetime(d["list_date"].astype(str), errors="coerce")
    d["std"] = d["per_unit"].eq(10000) & ~d["name"].astype(str).str.endswith("A")
    # 标的收盘价和接缝以后的除息日
    spot, ex, tinfo, funds = {}, {}, {}, {}
    for u in UNDERS:
        p = src / "fund_daily" / f"{u}_SH.parquet"
        used.append(p)
        x = pd.read_parquet(p, columns=["trade_date", "close", "pre_close"])
        x = x.set_index(pd.to_datetime(x["trade_date"].astype(str))).sort_index()
        funds[u] = x[x.index <= end]
        spot[u] = x["close"].astype("float64")
    cal = pd.DatetimeIndex(sorted(set().union(*(f.index for f in funds.values()))))
    for u, x in funds.items():
        days = exdiv_days(x, cal)
        ex[u] = days[days > seam]
        tinfo.setdefault("exdiv_after_seam", {})[u] = [str(k.date()) for k in ex[u]]
        gap = cal[(cal > seam) & (cal > x.index[0]) & ~cal.isin(x.index)]
        if len(gap):
            tinfo.setdefault("fund_daily_missing", {})[u] = [str(k.date()) for k in gap]
    # 合约条款：接缝以前用 iFinD 同一天的；接缝以后见 post_terms
    t = terms.rename(columns={"code": "ts_code", "strike": "k_if", "std": "std_if", "name": "name_if"})
    pre = d[d["date"] <= seam].merge(t, on=["ts_code", "date"], how="left")
    has = pre["k_if"].notna()
    pre["exercise_price"] = pre["k_if"].where(has, pre["exercise_price"])
    pre["std"] = pre["std_if"].where(has, pre["std"]).astype(bool)
    pre["name"] = pre["name_if"].where(has, pre["name"])
    post, st = post_terms(d[d["date"] > seam], t[t["date"] == seam].drop(columns="date"), ex, prev)
    tinfo.update(st)
    d = pd.concat([x for x in (pre, post) if len(x)], ignore_index=True)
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


def history(src: Path, out: Path, root: Path, seam: pd.Timestamp, log=print) -> dict:
    """早段（期权上市日到接缝，含接缝那天）：一年一年反推，写 ts_hist.parquet。已有同一规则、同一接缝的就不重算；算一遍约几分钟。"""
    p, ip = out / "ts_hist.parquet", out / "ts_hist_info.json"
    try:
        old = json.loads(ip.read_text("utf-8"))
        if p.is_file() and old["rules"] == HIST_RULES and old["last"] == str(seam.date()) and old["bytes"] == p.stat().st_size:
            return old
    except (OSError, ValueError, KeyError):
        pass
    t = pd.read_parquet(root / "iv-user" / "user_contracts.parquet", columns=["date", "under", "code", "name", "strike", "std"])
    t = t[t["under"].isin(UNDERS)]
    parts, files = [], {}
    for y in range(HIST_START.year, seam.year + 1):
        a, b = max(HIST_START, pd.Timestamp(y, 1, 1)), min(seam, pd.Timestamp(y, 12, 31))
        x, used, _ = contracts(src, a, b, t[(t["date"] >= a) & (t["date"] <= b)][["code", "date", "strike", "std", "name"]], seam)
        parts.append(x)
        files |= {q.relative_to(src).as_posix(): _sha(q)[:16] for q in used if q.relative_to(src).as_posix() not in files}
        log(f"早段 {y}：{len(x)} 行，没有 IV 的 {int((~(x['iv'] > 0)).sum())} 行", flush=True)
    h = pd.concat(parts, ignore_index=True)
    if h["date"].max() != seam:
        raise SystemExit(f"早段只到 {h['date'].max().date()}，没到 {seam.date()}：原始层的期权日线不全")
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "ts_hist.parquet.tmp"
    h.to_parquet(tmp, index=False)
    tmp.replace(p)
    info = {"rules": HIST_RULES, "method": METHOD, "rows": int(len(h)), "iv_missing_rows": int((~(h["iv"] > 0)).sum()),
            "first": str(h["date"].min().date()), "last": str(seam.date()), "bytes": p.stat().st_size, "inputs": files}
    ip.write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return info


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--extra", default="", help="数据根目录（下面有 iv-user/、p2-raw/）")
    ap.add_argument("--qe", default="", help="旧写法：数据根目录的上一级（数据根 = <qe>/data）")
    ap.add_argument("--src", default="", help="默认 <数据根>/p2-raw/tushare")
    ap.add_argument("--out", default="", help="默认 <数据根>/iv-ts")
    ap.add_argument("--end", default="")
    ap.add_argument("--check-from", default="")
    a = ap.parse_args(argv)
    if not a.extra and not a.qe:
        ap.error("要给 --extra（数据根目录）")
    root = Path(a.extra) if a.extra else Path(a.qe) / "data"
    src = Path(a.src) if a.src else root / "p2-raw" / "tushare"
    out = Path(a.out) if a.out else root / "iv-ts"
    user, uinfo = load_user_contracts(root)
    if not len(user):
        raise SystemExit("没有用户的 iFinD 合约级 IV 文件，接缝无从谈起")
    seam = pd.Timestamp(uinfo["last"])
    end = pd.Timestamp(a.end) if a.end else pd.Timestamp.max.normalize()
    since = min(pd.Timestamp(a.check_from) if a.check_from else seam, seam)
    u0 = pd.read_parquet(root / "iv-user" / "user_contracts.parquet", columns=["date", "under", "code", "name", "strike", "std", "close"])
    u0 = u0[u0["under"].isin(UNDERS) & (u0["date"] >= since) & (u0["date"] <= seam)]
    old = out / "ts_contracts.parquet"      # 上次的结果：已经算过的日子沿用当时的合约条款（除息后合约表会变）
    prev = pd.read_parquet(old, columns=["date", "code", "strike", "std", "name"]) if old.is_file() else None
    x, used, tinfo = contracts(src, since, end, u0[["code", "date", "strike", "std", "name"]], seam, prev)
    info = {"source": "tushare 期权日线收盘价反推的合约级 IV", "method": METHOD,
            "terms": "合约条款 iFinD 有的用 iFinD（接缝以后取 iFinD 最后一天的），没有的用 tushare 合约表（合约单位 10000 且简称不以 A 结尾算标准）；"
                     "接缝以后 ETF 又除息的，除息前挂牌的合约不再用，只用除息日（含）以后挂牌的",
            "seam_last_user_day": str(seam.date()), "inputs": {p.relative_to(src).as_posix(): _sha(p)[:16] for p in used}}
    # 接缝检查：iFinD 最后一天两边要有共同合约；顺带记收盘价对得上的比例
    j = x[x["date"] == seam].merge(u0[u0["date"] == seam][["code", "close"]], on="code", suffixes=("", "_if"))
    tinfo["seam_day_contracts_both"] = int(len(j))
    tinfo["seam_day_close_equal_share"] = round(float(((j["close"] - j["close_if"]).abs() < 1e-6).mean()), 4) if len(j) else None
    info["seam_check"] = tinfo
    if not len(j):
        print(json.dumps(info, ensure_ascii=False, indent=1))
        raise SystemExit("接缝检查没过：iFinD 最后一天两边没有共同合约，先核对再接")

    h = history(src, out, root, seam)
    info["history"] = {k: h[k] for k in ("rules", "rows", "iv_missing_rows", "first", "last")}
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
    tmp = out / "ts_contracts.parquet.tmp"          # 先写临时文件再替换：里面存着除息前的合约条款，写坏了补不回来
    w.to_parquet(tmp, index=False)
    tmp.replace(out / "ts_contracts.parquet")
    (out / "ts_contracts_info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps(info, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
