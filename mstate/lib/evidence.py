"""三级指标的历史证据：历史上指标处在某一档时，此后 5 / 20 / 60 日指数怎么走、概率多大、证据靠不靠谱。

方法照搬旧看板（timing_system_v0.3 的 research/signal_eval.py），只改了指标清单和统计标的：
- 分档：有分位窗口的指标用 P0-1「分位窗口」列的滚动分位（只用当时以前的数据），分 7 档：≤5、5–20、20–40、40–60、60–80、80–95、≥95；
  离散取值（均线排列、背离、右侧确认、上涨风格占比、ETF 净申赎方向）按取值分档；
  本身是 0–1 区间的（A/D 线位置、负向泡沫置信度、股债性价比分位数）按取值落在同样 7 档。
- 收益：信号在 T 日收盘后才知道，按 T+1 收盘买入，持有 h 日，收益 = C[T+1+h]/C[T+1] − 1；最大浮亏 = 持有期内最低收盘相对买入价。
- 胜率区间：Wilson 区间，样本量用有效样本 max(事件数, 天数/h)。同一档内相隔不超过 10 个交易日的日子算同一次事件；少于 3 次不下结论。
- 排序相关（IC）：读数与后续收益的秩相关，Newey–West（滞后 2h）修正重叠样本。
- 极端档检验：最低档、最高档的上涨概率与全部日子之差，分块自助法（块长 h，1000 次，种子 7）得到 p 值。
- 多重检验：每张「标的 × 持有期」表为一族，IC 与极端档检验分别做 Benjamini–Hochberg 校正，校正后 p < 0.10 记为「校正后显著」。
- 稳定性：三个时期（2016–2019、2020–2022、2023 至今）IC 是否同号；样本内（≤ 2021）与样本外（≥ 2022）是否同号。
- 星级：①单项检验有证据 ②三期同号 ③样本外同号 ④极端档胜率差 ≥ 8 个百分点且事件 ≥ 3 次。满足 4 条 3 星，3 条 2 星，2 条 1 星。
- 统计标的：中证全指（与旧看板一致，默认）和等权全A（与方案 v3.1 一致）。
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

EDGES = [0.0, 0.05, 0.20, 0.40, 0.60, 0.80, 0.95]
BUCKET_CN = ["最低5%", "5–20%", "20–40%", "40–60%", "60–80%", "80–95%", "最高5%"]
VALUE_CN = ["≤0.05", "0.05–0.2", "0.2–0.4", "0.4–0.6", "0.6–0.8", "0.8–0.95", "≥0.95"]
Z_EDGES = [-1.645, -0.842, -0.253, 0.253, 0.842, 1.645]
Z_CN = ["≤−1.64", "−1.64~−0.84", "−0.84~−0.25", "−0.25~0.25", "0.25~0.84", "0.84~1.64", "≥1.64"]
TARGETS = {"WA": "中证全指", "EW": "等权全A"}
HORIZONS = [5, 20, 60]
SUBPERIODS = [("2016-01-01", "2019-12-31", "2016–2019"), ("2020-01-01", "2022-12-31", "2020–2022"), ("2023-01-01", "2099-12-31", "2023–")]
OOS_SPLIT = pd.Timestamp("2021-12-31")
EP_GAP = 10
MIN_EP = 3
EXTREME_DIFF = 0.08
FDR_ALPHA = 0.10
BOOT_REPS = 1000
CLUSTER_R = 0.7

# 按取值分档的离散指标：{编号: {取值: 名称}}
LABELS = {
    "MS-02-01": {-1: "空头排列", 0: "其他", 1: "多头排列"},
    "MS-02-03": {-1: "空头排列", 0: "其他", 1: "多头排列"},
    "MS-08-03": {-1: "顶背离", 0: "无背离", 1: "底背离"},
    "OS-07-01": {-1: "净卖出", 0: "持平", 1: "净买入"},
    "MS-35-02": {i: f"{i}/6" for i in range(7)},
    "MS-35-10": {i: f"{i}/8" for i in range(9)},
    **{k: {0: "未确认", 1: "确认"} for k in ("OS-09-01", "OS-10-02", "OS-11-01", "OS-12-02", "OS-13-03", "OS-14-01")},
}
VALUE_KIND = {"OS-02-04", "OS-06-01", "MS-30-01"}   # MS-30-01：兴证 3.0 的分位数（12-23 起自己算）
Z_KIND: set[str] = set()                            # 12-10 以前 MS-30-01 是中证全指ERP 的标准分
NO_EVAL = {"MS-08-01", "OS-04-01", "OS-13-01"}   # 累计线、家数（旧看板同样不评估这类水平值）


# ---------------------------------------------------------------- 基础（与旧看板相同）
def target_paths(close: pd.Series, horizons=HORIZONS) -> dict[int, pd.DataFrame]:
    c = close.dropna()
    entry = c.shift(-1)
    out = {}
    for h in horizons:
        fwd = c.shift(-1 - h) / entry - 1
        low = c[::-1].rolling(h, min_periods=h).min()[::-1].shift(-2)
        out[h] = pd.DataFrame({"fwd": fwd, "mae": np.minimum(low / entry - 1, 0)})
    return out


def wilson(k: float, n: float, z: float = 1.96):
    if n <= 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(max(p * (1 - p) / n + z * z / (4 * n * n), 0)) / d
    return c - h, c + h


def episode_count(mask: np.ndarray, gap: int = EP_GAP) -> int:
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return 0
    return int(1 + (np.diff(idx) > gap).sum())


def bucketize(p: pd.Series, edges=EDGES) -> pd.Series:
    b = np.digitize(p.to_numpy(), edges[1:], right=False).astype(float)
    b[np.isnan(p.to_numpy())] = np.nan
    return pd.Series(b, index=p.index)


def _r(x, nd=4):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, nd)


def _spearman(a: pd.Series, b: pd.Series, min_n: int = 60) -> float:
    j = pd.concat([a, b], axis=1).dropna()
    if len(j) < min_n or j.iloc[:, 0].nunique() < 2:
        return np.nan
    return float(j.iloc[:, 0].rank().corr(j.iloc[:, 1].rank()))


def tail_boot(b: np.ndarray, fwd: np.ndarray, h: int, n_bucket: int, seed: int = 7) -> dict:
    n = len(fwd)
    out = {}
    if n < 250:
        return out
    rng = np.random.default_rng(seed)
    nb = int(np.ceil(n / h))
    starts = rng.integers(0, n, size=(BOOT_REPS, nb))
    idx = ((starts[:, :, None] + np.arange(h)[None, None, :]) % n).reshape(BOOT_REPS, -1)[:, :n]
    fs = fwd[idx]
    ws = fs > 0
    w = fwd > 0
    mu_s, wr_s = fs.mean(axis=1), ws.mean(axis=1)
    for k in (0, n_bucket - 1):
        m = b == k
        if m.sum() < 5:
            continue
        d_mean = fwd[m].mean() - fwd.mean()
        d_win = w[m].mean() - w.mean()
        null_m = fs[:, m].mean(axis=1) - mu_s
        null_w = ws[:, m].mean(axis=1) - wr_s
        out[k] = {"diff": float(d_win), "p": float(min(1.0, (np.abs(null_w) >= abs(d_win) - 1e-12).mean() + 1 / BOOT_REPS)),
                  "diff_mean": float(d_mean), "p_mean": float(min(1.0, (np.abs(null_m) >= abs(d_mean)).mean() + 1 / BOOT_REPS))}
    return out


def _nw_p(x: pd.Series, y: pd.Series, lags: int) -> tuple[float, float]:
    import statsmodels.api as sm
    j = pd.concat([x, y], axis=1).dropna()
    if len(j) < 120 or j.iloc[:, 0].nunique() < 2:
        return np.nan, np.nan
    rx = j.iloc[:, 0].rank()
    ry = j.iloc[:, 1].rank()
    zx, zy = (rx - rx.mean()) / rx.std(), (ry - ry.mean()) / ry.std()
    fit = sm.OLS(zy.to_numpy(), sm.add_constant(zx.to_numpy())).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(fit.params[1]), float(fit.pvalues[1])


def bucket_table(b: pd.Series, path: pd.DataFrame, h: int, labels: list[str]) -> tuple[list[dict], dict]:
    j = pd.concat([b.rename("b"), path], axis=1).dropna(subset=["b", "fwd"])
    base = {"n": int(len(j)), "win": _r((j["fwd"] > 0).mean()), "median": _r(j["fwd"].median()), "mean": _r(j["fwd"].mean()),
            "mae": _r(j["mae"].median())}
    rows = []
    for k, lab in enumerate(labels):
        m = (j["b"] == k).to_numpy()
        sub = j[m]
        n = int(m.sum())
        ep = episode_count(m)
        if n == 0:
            rows.append({"k": k, "label": lab, "n": 0, "ep": 0})
            continue
        win = float((sub["fwd"] > 0).mean())
        n_eff = max(ep, n / h)
        lo, hi = wilson(win * n_eff, n_eff)
        rows.append({"k": k, "label": lab, "n": n, "ep": ep, "win": _r(win), "lo": _r(lo), "hi": _r(hi),
                     "median": _r(sub["fwd"].median()), "mean": _r(sub["fwd"].mean()), "p25": _r(sub["fwd"].quantile(0.25)),
                     "p75": _r(sub["fwd"].quantile(0.75)), "mae": _r(sub["mae"].median()),
                     "dwin": _r(win - base["win"]) if base["win"] is not None else None, "enough": ep >= MIN_EP})
    return rows, base


def eval_combo(x: pd.Series, b: pd.Series, path: pd.DataFrame, h: int, labels: list[str], boot: bool = True) -> dict:
    rows, base = bucket_table(b, path, h, labels)
    fwd = path["fwd"]
    ic, p = _nw_p(x, fwd, lags=2 * h)
    sub = {name: _r(_spearman(x.loc[a:z_], fwd.loc[a:z_])) for a, z_, name in SUBPERIODS}
    ins = _r(_spearman(x.loc[:OOS_SPLIT], fwd.loc[:OOS_SPLIT]))
    nxt = OOS_SPLIT + pd.Timedelta(days=1)
    oos = _r(_spearman(x.loc[nxt:], fwd.loc[nxt:]))
    j = pd.concat([b.rename("b"), fwd.rename("f")], axis=1).dropna()
    # 两端分档的 bootstrap 检验最费时（用户 12-14 定：每周算一次）；不算时由 evaluate() 沿用上次的结果
    tails = tail_boot(j["b"].to_numpy(), j["f"].to_numpy(), h, len(labels)) if boot else {}
    for k, tv in tails.items():
        rows[k]["tail_diff"], rows[k]["tail_p"] = _r(tv["diff"]), _r(tv["p"])
        rows[k]["tail_dmean"], rows[k]["tail_p_mean"] = _r(tv["diff_mean"]), _r(tv["p_mean"])
    return {"buckets": rows, "base": base, "ic": _r(ic), "p": _r(p, 6), "sub": sub, "is": ins, "oos": oos}


def _extreme_diff(res: dict) -> float | None:
    if res["ic"] is None:
        return None
    sgn = 1 if res["ic"] > 0 else -1
    lo, hi = res["buckets"][0], res["buckets"][-1]
    cands = ([sgn * hi["dwin"]] if hi.get("enough") else []) + ([-sgn * lo["dwin"]] if lo.get("enough") else [])
    return max(cands) if cands else None


def rate(res: dict, low_freq: bool = False) -> dict:
    ic = res["ic"]
    if ic is None:
        return {"stars": 0, "checks": {}, "corrected": False, "extreme_diff": None}
    sgn = np.sign(ic)
    subs = [v for v in res["sub"].values() if v is not None]
    tail_ps = [r.get("tail_p") for r in (res["buckets"][0], res["buckets"][-1]) if r.get("enough") and r.get("tail_p") is not None]
    checks = {
        "evidence": bool((res["p"] is not None and res["p"] < 0.10) or any(p < 0.10 for p in tail_ps)),
        "stable": bool(len(subs) >= 2 and all(np.sign(v) == sgn for v in subs)),
        "oos": bool(res["is"] is not None and res["oos"] is not None and np.sign(res["is"]) == np.sign(res["oos"]) == sgn),
        "extreme": bool((_extreme_diff(res) or 0) >= EXTREME_DIFF),
    }
    pts = sum(checks.values())
    stars = {4: 3, 3: 2, 2: 1}.get(pts, 0)
    if low_freq:
        stars = min(stars, 2)
    tail_adj = [r.get("tail_p_adj") for r in (res["buckets"][0], res["buckets"][-1]) if r.get("enough") and r.get("tail_p_adj") is not None]
    corrected = (res.get("p_adj") is not None and res["p_adj"] < FDR_ALPHA) or any(p < FDR_ALPHA for p in tail_adj)
    return {"stars": stars, "checks": checks, "corrected": bool(corrected), "extreme_diff": _r(_extreme_diff(res))}


# ---------------------------------------------------------------- 指标清单
def spec_for(code: str, raw: pd.Series, pct: pd.Series | None) -> dict | None:
    """一个独立指标的评估设定；不评估的返回 None。"""
    if code in NO_EVAL or raw.notna().sum() < 250:
        return None
    if code in LABELS:
        lab = LABELS[code]
        keys = sorted(lab)
        x = raw
        if code == "OS-07-01":
            x = np.sign(raw)
        elif code in ("MS-35-02", "MS-35-10"):
            n = 6 if code == "MS-35-02" else 8
            x = (raw * n).round()
        b = x.map({v: i for i, v in enumerate(keys)})
        return {"x": x, "b": b, "labels": [lab[k] for k in keys], "kind": "label"}
    if code in VALUE_KIND:
        return {"x": raw, "b": bucketize(raw), "labels": VALUE_CN, "kind": "value"}
    if code in Z_KIND:
        b = pd.Series(np.digitize(raw.to_numpy(), Z_EDGES).astype(float), index=raw.index).where(raw.notna())
        return {"x": raw, "b": b, "labels": Z_CN, "kind": "z"}
    if pct is not None and pct.notna().sum() >= 250:
        return {"x": pct, "b": bucketize(pct), "labels": BUCKET_CN, "kind": "pct"}
    return None


TAIL_FIELDS = ("tail_diff", "tail_p", "tail_dmean", "tail_p_mean")


def _carry_tails(res: dict, prev: dict | None, labels: list[str]) -> int:
    """不重做 bootstrap 时，两端分档的检验结果沿用上次（同一指标、目标、期限、分档标签都相同才沿用）。返回沿用的格数。"""
    n = 0
    if not prev or prev.get("labels") != labels:
        return 0
    for tk, by_h in res.items():
        for h, r in by_h.items():
            pr = prev.get("res", {}).get(tk, {}).get(str(h))
            if not pr:
                continue
            for k in (0, len(r["buckets"]) - 1):
                pb = pr["buckets"][k] if k < len(pr["buckets"]) else {}
                if pb.get("tail_p") is not None:
                    for f in TAIL_FIELDS:
                        r["buckets"][k][f] = pb.get(f)
                    n += 1
    return n


def evaluate(values: pd.DataFrame, pct: pd.DataFrame, codes: list[str], closes: dict[str, pd.Series], log=print,
             boot: bool = True, prev: dict | None = None) -> dict:
    """boot=False 时不做两端分档的 bootstrap（最费时），沿用 prev（上次 to_json 的结果）里的检验值；其余统计照常重算。"""
    from statsmodels.stats.multitest import multipletests

    cal = values.index
    paths = {k: target_paths(c.reindex(cal)) for k, c in closes.items()}
    out = {}
    carried = 0
    for code in codes:
        if code not in values:
            continue
        sp = spec_for(code, values[code], pct[code] if code in pct else None)
        if sp is None:
            continue
        res = {tk: {h: eval_combo(sp["x"], sp["b"], P[h], h, sp["labels"], boot) for h in HORIZONS} for tk, P in paths.items()}
        if not boot:
            carried += _carry_tails(res, (prev or {}).get("indicators", {}).get(code), sp["labels"])
        out[code] = {"spec": sp, "res": res}
    log(f"历史证据：{len(out)} 个指标" + ("" if boot else f"（bootstrap 沿用上次，{carried} 格）"))
    for tk in paths:
        for h in HORIZONS:
            keys, ps, tkeys, tps = [], [], [], []
            for code, o in out.items():
                r = o["res"][tk][h]
                if r["p"] is not None:
                    keys.append(code)
                    ps.append(r["p"])
                for k in (0, len(r["buckets"]) - 1):
                    if r["buckets"][k].get("tail_p") is not None:
                        tkeys.append((code, k))
                        tps.append(r["buckets"][k]["tail_p"])
            if ps:
                for code, pa in zip(keys, multipletests(ps, alpha=FDR_ALPHA, method="fdr_bh")[1]):
                    out[code]["res"][tk][h]["p_adj"] = _r(pa, 6)
            if tps:
                for (code, k), pa in zip(tkeys, multipletests(tps, alpha=FDR_ALPHA, method="fdr_bh")[1]):
                    out[code]["res"][tk][h]["buckets"][k]["tail_p_adj"] = _r(pa, 6)
    for o in out.values():
        for by_h in o["res"].values():
            for r in by_h.values():
                r.setdefault("p_adj", None)
                r.update(rate(r))
    return out


def dir_check(r: dict, d: int | None) -> str:
    """表里写的方向（+1 越高后市越好 / −1 越差）与历史 IC 的方向是否一致。"""
    if not d:
        return "无预设方向"
    if r.get("ic") is None or r.get("p_adj") is None:
        return "—"
    if np.sign(r["ic"]) == np.sign(d):
        return "一致"
    return "相反·存疑" if r["p_adj"] < FDR_ALPHA else "相反·不显著"


def clusters(out: dict, thr: float = CLUSTER_R, min_n: int = 250) -> dict[str, list[list]]:
    """同簇指标：分档所用序列（分位或取值）两两相关系数绝对值 ≥ 0.7 的，按相关系数从高到低。"""
    xs = pd.DataFrame({k: o["spec"]["x"] for k, o in out.items() if o["spec"]["kind"] in ("pct", "value", "z")})
    if xs.empty:
        return {}
    cm = xs.corr(min_periods=min_n)
    res = {}
    for k in cm.columns:
        s = cm[k].drop(k).dropna()
        s = s[s.abs() >= thr].sort_values(key=lambda v: -v.abs())
        res[k] = [[j, round(float(c), 3)] for j, c in s.items()]
    return res


def now_state(o: dict, t: pd.Timestamp, target: str = "WA", h: int = 20) -> dict:
    """当前读数落在哪一档，以及这一档的历史统计（文字由页面生成器拼）。"""
    sp = o["spec"]
    b_now = sp["b"].loc[:t].dropna()
    if b_now.empty or b_now.index[-1] < t - pd.Timedelta(days=120):
        return {"bucket": None}
    k = int(b_now.iloc[-1])
    r = o["res"][target][h]
    row = r["buckets"][k]
    return {"bucket": k, "asof": str(b_now.index[-1].date()), "label": row["label"], "n": row.get("n"), "ep": row.get("ep"),
            "win": row.get("win"), "lo": row.get("lo"), "hi": row.get("hi"), "median": row.get("median"), "mae": row.get("mae"),
            "dwin": row.get("dwin"), "enough": bool(row.get("enough")), "base_win": r["base"]["win"],
            "base_median": r["base"]["median"], "stars": r["stars"], "corrected": r.get("corrected")}


def to_json(out: dict, t: pd.Timestamp, boot_asof: str | None = None) -> dict:
    """boot_asof：两端分档 bootstrap 检验（及据此的 FDR、星级）的统计截至日；省略时与 asof 相同。"""
    js = _to_json(out, t)
    js["meta"]["boot_asof"] = boot_asof or js["meta"]["asof"]
    return js


def _to_json(out: dict, t: pd.Timestamp) -> dict:
    inds = {}
    for code, o in out.items():
        inds[code] = {
            "kind": o["spec"]["kind"], "labels": o["spec"]["labels"],
            "now": {f"{tk}_{h}": now_state(o, t, tk, h) for tk in TARGETS for h in HORIZONS if tk in o["res"]},
            "res": {tk: {str(h): r for h, r in by_h.items()} for tk, by_h in o["res"].items()},
        }
    return {"meta": {"asof": str(t.date()), "targets": TARGETS, "horizons": HORIZONS, "buckets": BUCKET_CN, "edges": EDGES,
                     "subperiods": [s[2] for s in SUBPERIODS], "oos_split": str(OOS_SPLIT.date()), "fdr_alpha": FDR_ALPHA,
                     "extreme_diff": EXTREME_DIFF, "min_ep": MIN_EP, "ep_gap": EP_GAP, "entry": "T+1 收盘",
                     "cluster_r": CLUSTER_R},
            "indicators": inds, "clusters": clusters(out)}


METHOD = __doc__
