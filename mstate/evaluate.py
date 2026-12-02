"""第八章验证：增量信息（各格未来收益 vs“单用 60 日线”基准）、切换稳定性、转移矩阵漂移、前段定参后段验证。

说明：未来 5/20 日收益按日重叠计算，显著性检验的 p 值偏乐观，只作参考；主要看前后两段是否一致。
"""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
from scipy import stats

from .model import CIRCLED, SEMANTIC, label, neutral_name, run, with_params

KEY_DATES = [
    ("2016-01-28", "熔断后低点"),
    ("2018-10-19", "2018 年政策底"),
    ("2019-01-04", "2019 年初市场底"),
    ("2019-04-19", "2019 年 4 月高点"),
    ("2020-02-03", "疫情后首日暴跌"),
    ("2020-03-23", "全球疫情冲击低点"),
    ("2021-02-18", "核心资产高点"),
    ("2022-04-26", "2022 年 4 月低点"),
    ("2024-02-05", "2024 年 2 月微盘踩踏"),
    ("2024-09-24", "政策转向首日"),
    ("2024-10-08", "节后高开高点"),
    ("2025-04-07", "关税冲击"),
]


def fwd(ew: pd.Series, h: int) -> pd.Series:
    return ew.shift(-h) / ew - 1


def eta2(y: pd.Series, g: pd.Series) -> float:
    d = pd.DataFrame({"y": y, "g": g}).dropna()
    if len(d) < 10 or d["g"].nunique() < 2:
        return float("nan")
    m = d["y"].mean()
    ss_b = d.groupby("g")["y"].apply(lambda v: len(v) * (v.mean() - m) ** 2).sum()
    ss_t = ((d["y"] - m) ** 2).sum()
    return float(ss_b / ss_t)


def kruskal_p(y: pd.Series, g: pd.Series) -> float:
    d = pd.DataFrame({"y": y, "g": g}).dropna()
    groups = [v.to_numpy() for _, v in d.groupby("g")["y"] if len(v) >= 5]
    if len(groups) < 2:
        return float("nan")
    return float(stats.kruskal(*groups).pvalue)


def cell_table(out: pd.DataFrame, f: dict[int, pd.Series], seg) -> list[dict]:
    o = out.loc[seg[0]:seg[1]].dropna(subset=["cell"])
    n = len(o)
    rows = []
    for c in range(1, 10):
        sel = o.index[o["cell"] == c]
        r = {"cell": c, "name": label(c), "semantic": SEMANTIC[c], "days": int(len(sel)), "share": len(sel) / n if n else np.nan}
        for h, s in f.items():
            v = s.reindex(sel).dropna()
            r[f"mean{h}"] = float(v.mean()) if len(v) else np.nan
            r[f"median{h}"] = float(v.median()) if len(v) else np.nan
            r[f"win{h}"] = float((v > 0).mean()) if len(v) else np.nan
            r[f"n{h}"] = int(len(v))
        rows.append(r)
    return rows


def baseline(ind: pd.DataFrame) -> pd.Series:
    """“单用 60 日线”基准：等权全A 在 60 日线上 / 下。"""
    b = pd.Series(np.where(ind["EW"] > ind["EW_MA60"], "60日线上", "60日线下"), index=ind.index)
    return b.where(ind["EW_MA60"].notna())


def base_table(b: pd.Series, f: dict[int, pd.Series], seg, cells: pd.Series) -> list[dict]:
    rows = []
    bb = b.loc[seg[0]:seg[1]].reindex(cells.loc[seg[0]:seg[1]].dropna().index)
    for k in ["60日线上", "60日线下"]:
        sel = bb.index[bb == k]
        r = {"state": k, "days": int(len(sel)), "share": len(sel) / len(bb) if len(bb) else np.nan}
        for h, s in f.items():
            v = s.reindex(sel).dropna()
            r[f"mean{h}"] = float(v.mean()) if len(v) else np.nan
            r[f"median{h}"] = float(v.median()) if len(v) else np.nan
            r[f"win{h}"] = float((v > 0).mean()) if len(v) else np.nan
        rows.append(r)
    return rows


def info_tests(out, b, f, seg) -> dict:
    o = out.loc[seg[0]:seg[1]].dropna(subset=["cell"])
    cells, bb = o["cell"], b.reindex(o.index)
    res = {}
    for h, s in f.items():
        y = s.reindex(o.index)
        within = {}
        for k in ["60日线上", "60日线下"]:
            m = bb == k
            within[k] = {"eta2": eta2(y[m], cells[m]), "p": kruskal_p(y[m], cells[m]), "cells": int(cells[m].nunique())}
        res[h] = {"eta2_model": eta2(y, cells), "eta2_base": eta2(y, bb), "p_model": kruskal_p(y, cells),
                  "p_base": kruskal_p(y, bb), "within_base": within}
    return res


def oos_ic(out, b, f, train, test) -> dict:
    """前段各格（基准各态）的平均未来收益当作预测值，看后段的秩相关（Spearman）。"""
    res = {}
    for h, s in f.items():
        tr = out.loc[train[0]:train[1]].dropna(subset=["cell"])
        te = out.loc[test[0]:test[1]].dropna(subset=["cell"])
        m_cell = s.reindex(tr.index).groupby(tr["cell"]).mean()
        m_base = s.reindex(tr.index).groupby(b.reindex(tr.index)).mean()
        y = s.reindex(te.index)
        pc = te["cell"].map(m_cell)
        pb = b.reindex(te.index).map(m_base)
        d = pd.DataFrame({"y": y, "pc": pc, "pb": pb}).dropna()
        res[h] = {"ic_model": float(stats.spearmanr(d["pc"], d["y"]).statistic) if len(d) > 20 else np.nan,
                  "ic_base": float(stats.spearmanr(d["pb"], d["y"]).statistic) if len(d) > 20 else np.nan,
                  "n": int(len(d))}
    return res


def runs(cells: pd.Series) -> pd.DataFrame:
    c = cells.dropna()
    if c.empty:
        return pd.DataFrame(columns=["cell", "start", "end", "days"])
    grp = (c != c.shift()).cumsum()
    r = c.groupby(grp).agg(["first", "size"])
    starts = c.groupby(grp).apply(lambda v: v.index[0])
    ends = c.groupby(grp).apply(lambda v: v.index[-1])
    return pd.DataFrame({"cell": r["first"].astype(int).to_numpy(), "start": starts.to_numpy(), "end": ends.to_numpy(),
                         "days": r["size"].to_numpy()})


def switch_stats(cells: pd.Series, seg) -> dict:
    c = cells.loc[seg[0]:seg[1]].dropna()
    if len(c) < 2:
        return {"switches": 0, "per_year": np.nan, "mean_days": np.nan, "median_days": np.nan, "flip_back_5d": np.nan}
    years = len(c) / 244
    rr = runs(c)
    sw = len(rr) - 1
    # 反复切换：切出去 5 个交易日内又切回原格
    flip = 0
    for i in range(1, len(rr) - 1):
        if rr["cell"].iloc[i + 1] == rr["cell"].iloc[i - 1] and rr["days"].iloc[i] <= 5:
            flip += 1
    return {"switches": int(sw), "per_year": sw / years, "mean_days": float(rr["days"].mean()),
            "median_days": float(rr["days"].median()), "flip_back_5d": int(flip)}


def transition_matrix(cells: pd.Series, seg) -> pd.DataFrame:
    """切换事件的转移矩阵（行 = 切出格，列 = 切入格，按行归一化）。"""
    rr = runs(cells.loc[seg[0]:seg[1]])
    m = pd.DataFrame(0.0, index=range(1, 10), columns=range(1, 10))
    for a, b_ in zip(rr["cell"].iloc[:-1], rr["cell"].iloc[1:]):
        m.loc[a, b_] += 1
    return m


def drift(m1: pd.DataFrame, m2: pd.DataFrame, min_rows: int = 5) -> dict:
    rows = {}
    for r in m1.index:
        a, b_ = m1.loc[r], m2.loc[r]
        if a.sum() >= min_rows and b_.sum() >= min_rows:
            rows[int(r)] = float(0.5 * (a / a.sum() - b_ / b_.sum()).abs().sum())
    return {"by_row": rows, "mean_tvd": float(np.mean(list(rows.values()))) if rows else np.nan}


def variants(ind, pct, p) -> dict[str, pd.DataFrame]:
    no_band = with_params(p, **{"trend.exit.up": p["trend"]["enter"]["up"], "trend.exit.down": p["trend"]["enter"]["down"],
                                "temperature.exit.high": p["temperature"]["enter"]["high"],
                                "temperature.exit.low": p["temperature"]["enter"]["low"]})
    return {
        "原方案（阈值带 + 连续确认）": run(ind, pct, p),
        "只有阈值带": run(ind, pct, with_params(p, **{"trend.confirm_days": 1, "temperature.confirm_days": 1})),
        "只有连续确认": run(ind, pct, no_band),
        "都不用": run(ind, pct, with_params(no_band, **{"trend.confirm_days": 1, "temperature.confirm_days": 1})),
    }


def grid_params(p, g, m, kt, km):
    tp, mp = p["trend"], p["temperature"]
    gap_t = (tp["enter"]["up"] - tp["exit"]["up"]) * g
    gap_hi = (mp["enter"]["high"] - mp["exit"]["high"]) * g
    gap_lo = (mp["exit"]["low"] - mp["enter"]["low"]) * g
    mp_ = tp["map"]
    return with_params(p, **{
        "trend.exit.up": tp["enter"]["up"] - gap_t, "trend.exit.down": tp["enter"]["down"] + gap_t,
        "temperature.exit.high": mp["enter"]["high"] - gap_hi, "temperature.exit.low": mp["enter"]["low"] + gap_lo,
        "trend.confirm_days": kt, "temperature.confirm_days": km,
        "trend.map.ma_dev": mp_["ma_dev"] * m, "trend.map.slope": mp_["slope"] * m,
        "trend.map.breadth_scale": mp_["breadth_scale"] * m, "trend.map.mom_scale": mp_["mom_scale"] * m,
    })


def sensitivity(ind, pct, p, f20, train, test, log=print) -> dict:
    """前段小网格：阈值带宽度倍数 g、映射常数倍数 m、确认天数 K。目标：前段 20 日 η² 最大，且每年切换次数不多于原参数。"""
    base_out = run(ind, pct, p)
    base_sw = switch_stats(base_out["cell"], train)["per_year"]
    rows = []
    for g, m, kt, km in itertools.product([0.5, 1.0, 1.5], [0.75, 1.0, 1.25], [3, 5, 8], [2, 3, 5]):
        q = grid_params(p, g, m, kt, km)
        o = run(ind, pct, q)
        tr = o.loc[train[0]:train[1]].dropna(subset=["cell"])
        rows.append({"g": g, "m": m, "kt": kt, "km": km,
                     "eta2_train": eta2(f20.reindex(tr.index), tr["cell"]),
                     "sw_train": switch_stats(o["cell"], train)["per_year"]})
    df = pd.DataFrame(rows)
    ok = df[df["sw_train"] <= base_sw + 1e-9]
    best = ok.sort_values("eta2_train", ascending=False).iloc[0] if len(ok) else df.sort_values("eta2_train").iloc[-1]
    is_orig = (best["g"] == 1.0) and (best["m"] == 1.0) and (best["kt"] == p["trend"]["confirm_days"]) and (best["km"] == p["temperature"]["confirm_days"])
    q = grid_params(p, best["g"], best["m"], int(best["kt"]), int(best["km"]))
    ob = run(ind, pct, q)
    te_b = ob.loc[test[0]:test[1]].dropna(subset=["cell"])
    te_o = base_out.loc[test[0]:test[1]].dropna(subset=["cell"])
    log(f"敏感性：{len(df)} 组，前段最优 g={best['g']} m={best['m']} K={int(best['kt'])}/{int(best['km'])}")
    return {
        "grid": df.sort_values("eta2_train", ascending=False).head(12).to_dict("records"),
        "n_grid": int(len(df)),
        "orig_train": {"eta2": eta2(f20.reindex(base_out.loc[train[0]:train[1]].dropna(subset=['cell']).index),
                                    base_out.loc[train[0]:train[1]].dropna(subset=['cell'])["cell"]), "sw": base_sw},
        "best": {k: float(best[k]) for k in ["g", "m", "kt", "km", "eta2_train", "sw_train"]},
        "best_is_original": bool(is_orig),
        "test": {"orig": {"eta2": eta2(f20.reindex(te_o.index), te_o["cell"]), "sw": switch_stats(base_out["cell"], test)["per_year"]},
                 "best": {"eta2": eta2(f20.reindex(te_b.index), te_b["cell"]), "sw": switch_stats(ob["cell"], test)["per_year"]}},
    }


def key_dates(out: pd.DataFrame) -> list[dict]:
    res = []
    for d, note in KEY_DATES + [(str(out.dropna(subset=["cell"]).index[-1].date()), "最新")]:
        t = pd.Timestamp(d)
        i = out.index.searchsorted(t)
        if i >= len(out):
            continue
        r = out.iloc[i]
        row = {"date": str(out.index[i].date()), "note": note}
        if pd.isna(r.get("cell")):
            row.update({"cell": None, "semantic": "无判断（分位样本不足）"})
        else:
            row.update({"cell": int(r["cell"]), "name": label(int(r["cell"])), "semantic": r["semantic"],
                        "trend": float(r["trend"]), "temp": float(r["temp"]), "confidence": float(r["confidence"]),
                        "direction": r["direction"], "warnings": r["warnings"],
                        "pending": _pending(r)})
        res.append(row)
    return res


def _pending(r) -> str:
    out = []
    if r["trend_cnt"] > 0:
        out.append(f"趋势候选 {['下行', '走平', '上行'][int(r['trend_cand'])]} {int(r['trend_cnt'])}/5")
    if r["temp_cnt"] > 0:
        out.append(f"温度候选 {['低温', '常温', '高温'][int(r['temp_cand'])]} {int(r['temp_cnt'])}/3")
    return "；".join(out)


def semantic_table(out: pd.DataFrame, f: dict[int, pd.Series]) -> list[dict]:
    """③/⑨ 按是否经 3.3 确认（含 override）分开看，全样本。"""
    o = out.dropna(subset=["cell"])
    rows = []
    groups = [
        ("③ 经确认（含过热 override）", (o["cell"] == 3) & (o["confirmed"] == True)),  # noqa: E712
        ("③ 未确认", (o["cell"] == 3) & (o["confirmed"] == False)),  # noqa: E712
        ("⑨ 经确认（含恐慌 override）", (o["cell"] == 9) & (o["confirmed"] == True)),  # noqa: E712
        ("⑨ 未确认", (o["cell"] == 9) & (o["confirmed"] == False)),  # noqa: E712
        ("底部修复期间", o["repair"] == True),  # noqa: E712
    ]
    for name, m in groups:
        mm = m.fillna(False).astype(bool)
        sel = o.index[mm]
        episodes = int((mm & ~mm.shift(1, fill_value=False)).sum())  # 连续的日子算一段
        r = {"group": name, "days": int(len(sel)), "episodes": episodes}
        for h, s in f.items():
            v = s.reindex(sel).dropna()
            r[f"mean{h}"] = float(v.mean()) if len(v) else np.nan
            r[f"win{h}"] = float((v > 0).mean()) if len(v) else np.nan
        rows.append(r)
    return rows


def repair_episodes(out: pd.DataFrame) -> list[dict]:
    eps, cur = [], None
    for t, r in out.iterrows():
        ev = r.get("events") or ""
        if isinstance(ev, str) and "底部修复开始" in ev:
            cur = {"start": str(t.date()), "cell": int(r["cell"])}
        elif cur and isinstance(ev, str) and "底部修复" in ev:
            cur.update({"end": str(t.date()), "outcome": ev})
            eps.append(cur)
            cur = None
    if cur:
        cur.update({"end": None, "outcome": "进行中"})
        eps.append(cur)
    return eps


def evaluate(ind: pd.DataFrame, pct: pd.DataFrame, out: pd.DataFrame, p: dict, log=print, grid: bool = True) -> dict:
    v = p["validation"]
    first = out["cell"].first_valid_index()
    last = out["cell"].last_valid_index()
    train = (str(max(pd.Timestamp(v["train"][0]), first).date()), v["train"][1])
    test = (v["test"][0], str(last.date()))
    f = {h: fwd(ind["EW"], h) for h in v["horizons"]}
    b = baseline(ind)
    res = {"train": train, "test": test, "first": str(first.date()), "last": str(last.date())}
    res["cells"] = {name: cell_table(out, f, seg) for name, seg in (("前段", train), ("后段", test))}
    res["base"] = {name: base_table(b, f, seg, out["cell"]) for name, seg in (("前段", train), ("后段", test))}
    res["info"] = {name: info_tests(out, b, f, seg) for name, seg in (("前段", train), ("后段", test))}
    res["oos_ic"] = oos_ic(out, b, f, train, test)
    log("切换稳定性…")
    vs = variants(ind, pct, p)
    res["stability"] = {k: {"前段": switch_stats(o["cell"], train), "后段": switch_stats(o["cell"], test),
                            "全段": switch_stats(o["cell"], (res["first"], res["last"]))} for k, o in vs.items()}
    m1, m2 = transition_matrix(out["cell"], train), transition_matrix(out["cell"], test)
    res["transition"] = {"前段": m1.astype(int).to_numpy().tolist(), "后段": m2.astype(int).to_numpy().tolist(), "drift": drift(m1, m2)}
    o = out.dropna(subset=["cell"])
    res["coverage"] = {
        "days": int(len(o)),
        "override_hot": int((o["override"] == "过热").sum()), "override_panic": int((o["override"] == "恐慌").sum()),
        "cell3_confirmed": int(((o["cell"] == 3) & (o["confirmed"] == True)).sum()),  # noqa: E712
        "cell3_unconfirmed": int(((o["cell"] == 3) & (o["confirmed"] == False)).sum()),  # noqa: E712
        "cell9_confirmed": int(((o["cell"] == 9) & (o["confirmed"] == True)).sum()),  # noqa: E712
        "cell9_unconfirmed": int(((o["cell"] == 9) & (o["confirmed"] == False)).sum()),  # noqa: E712
        "transition_share": float(o["transition"].mean()), "low_conf_days": int(o["low_conf"].sum()),
        "repair_days": int(o["repair"].sum()),
        "pe_pct_start": str(pct["MS-27-01"].first_valid_index().date()) if pct["MS-27-01"].notna().any() else None,
    }
    res["semantic"] = semantic_table(out, f)
    res["repairs"] = repair_episodes(out)
    res["key_dates"] = key_dates(out)
    if grid:
        log("前段参数敏感性…")
        res["sensitivity"] = sensitivity(ind, pct, p, f[20], train, test, log)
    return res
