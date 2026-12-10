"""超跌分级（《框架》判定标准第 10–13 行），看板 07 页用。口径与出处见 config/oversold.yaml。

- 指标：超跌确认四类（OS-01 价格、OS-02 广度、OS-03 波动、OS-04 情绪/结构）里有分位的，去掉 exclude 里的；复用行取被复用指标的分位。
- 分位直接取三级指标库的结果（derived/lib_pct.parquet：P0-1 规则，近 1260 个交易日、只用当日以前、有效数不足 40% 不出值）。
- 方向统一（用户 12-08 要求）：「越低越超跌」取分位 p，「越高越超跌」取 1 − p；统一后越小越超跌，「进入 5% 分位」= ≤ 0.05。
- 一级：任一类 ≥ 2 个进入 5%；二级：价格、广度、波动三类各 ≥ 1 个进入 5%；三级：≥ x 个进入 1%（后两条是经理 12-08 通知的写法，不用综合分位）。
- 级别取当天满足的最高一级；三级不要求先满足二级（原文各级各写各的条件）。右侧确认暂不参与（用户 12-08 定）。
- 历史统计：间隔 ≤ episode_gap 个交易日的触发并成一段，每段第一天次日收盘进场（evidence.target_paths）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from ..config import ROOT
from . import catalog as C
from .evidence import target_paths

CFG = ROOT / "config" / "oversold.yaml"
TAILS = (0.01, 0.02, 0.05, 0.10)   # 各类「进入分位」的个数按这几档先算好，试算器在其中选


def load_cfg(path: Path = CFG) -> dict:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def side(direction) -> str | None:
    """方向文字 → low（越低越超跌）/ high（越高越超跌）；写「不分涨跌」或其他写法的返回 None。按开头判断，不用 catalog.direction_sign。"""
    t = str(direction or "").replace(" ", "")
    if "不分涨跌" in t or "超跌" not in t:
        return None
    if t.startswith("越低"):
        return "low"
    if t.startswith("越高"):
        return "high"
    return None


def members(cfg: dict, pct_cols, items=None) -> tuple[list[dict], list[dict]]:
    """(参与的指标, 没参与的指标及原因)。顺序同 P0-1 目录。"""
    items = C.items() if items is None else items
    cats, ex = cfg["categories"], cfg.get("exclude") or {}
    cols = set(pct_cols)
    use, skip = [], []
    for it in items:
        cat = it["l2_code"]
        if cat not in cats:
            continue
        base = {"code": it["code"], "src": it["src_code"], "cat": cat, "name": it["name"], "direction": str(it.get("direction") or "")}
        s = side(it.get("direction"))
        why = (ex.get(it["code"]) if it["code"] in ex else
               "方向分不出超跌" if s is None else
               "没有分位" if it["src_code"] not in cols else None)
        if why:
            skip.append({**base, "why": why})
        else:
            use.append({**base, "side": s})
    return use, skip


def oriented(pc: pd.DataFrame, mem: list[dict]) -> pd.DataFrame:
    """方向统一后的分位：越小越超跌。"""
    return pd.DataFrame({m["code"]: (pc[m["src"]] if m["side"] == "low" else 1 - pc[m["src"]]) for m in mem}, index=pc.index)


def counts(U: pd.DataFrame, mem: list[dict], cats, tail: float) -> pd.DataFrame:
    """每天每类有几个指标进入 tail 分位（≤ tail；没有读数的不算）。"""
    hit = U.le(tail + 1e-12)
    return pd.DataFrame({c: hit[[m["code"] for m in mem if m["cat"] == c]].sum(axis=1) for c in cats}, index=U.index).astype(int)


def levels(k_tail: pd.DataFrame, n_ext: pd.Series, cfg: dict) -> pd.DataFrame:
    """k_tail：各类进入 tail 的个数；n_ext：进入 extreme_tail 的指标总数。"""
    l1 = (k_tail >= cfg["level1_min"]).any(axis=1)
    l2 = (k_tail[list(cfg["level2_cats"])] >= 1).all(axis=1)
    l3 = n_ext >= cfg["level3_min"]
    lv = np.where(l3, 3, np.where(l2, 2, np.where(l1, 1, 0)))
    return pd.DataFrame({"l1": l1, "l2": l2, "l3": l3, "level": lv}, index=k_tail.index)


def episodes(mask, gap: int) -> list[tuple[int, int, int]]:
    """把触发日并成段：与上一段最后一个触发日相隔 ≤ gap 个交易日的并进上一段。返回 (首日下标, 末日下标, 触发天数)。"""
    out: list[tuple[int, int, int]] = []
    for i in np.flatnonzero(np.asarray(mask, bool)):
        if out and i - out[-1][1] <= gap:
            s, _, n = out[-1]
            out[-1] = (s, int(i), n + 1)
        else:
            out.append((int(i), int(i), 1))
    return out


def _agg(f: np.ndarray, m: np.ndarray) -> dict:
    ok = ~np.isnan(f)
    n = int(ok.sum())
    if not n:
        return {"n": 0, "mean": None, "win": None, "mae": None}
    return {"n": n, "mean": float(f[ok].mean()), "win": float((f[ok] > 0).mean()), "mae": float(np.nanmean(m[ok])) if np.isfinite(m[ok]).any() else None}


def stats(mask, paths: dict, dates: pd.DatetimeIndex, gap: int, split, start: int = 0) -> dict:
    """一个条件的历史统计。paths[(标的, 持有期)] = DataFrame[fwd, mae]，已对齐到 dates。
    start：区间第一天的下标（07 页的区间选择，用户 12-09 要求；默认 0 = 全部历史）。段仍按全部历史并，只留区间内开始的段
    （区间起点以前开始、延续进来的段不算）；天数只数区间内的交易日；每年段数按区间长度算。docs/oversold.js 的 stats() 相同。"""
    mask = np.asarray(mask, bool)
    eps = [e for e in episodes(mask, gap) if e[0] >= start]
    st = np.array([e[0] for e in eps], int)
    years = (dates[-1] - dates[start]).days / 365.25
    early = dates[st] <= pd.Timestamp(split) if len(st) else np.array([], bool)
    out = {"days": int(mask[start:].sum()), "episodes": len(eps), "per_year": len(eps) / years if years > 0 else None,
           "eps": [{"start": str(dates[s].date()), "end": str(dates[e].date()), "days": n} for s, e, n in eps], "by": {}}
    for (k, h), p in paths.items():
        f, m = p["fwd"].to_numpy(float), p["mae"].to_numpy(float)
        fs, ms = f[st] if len(st) else np.array([]), m[st] if len(st) else np.array([])
        out["by"][f"{k}{h}"] = {**_agg(fs, ms), "early": _agg(fs[early], ms[early]), "late": _agg(fs[~early], ms[~early]),
                                "each": [None if np.isnan(x) else float(x) for x in fs], "each_mae": [None if np.isnan(x) else float(x) for x in ms]}
    return out


def baseline(paths: dict, dates: pd.DatetimeIndex, split, start: int = 0) -> dict:
    """平时：所有交易日（已满期的），前后两段同样分开。start：只取区间内（下标 ≥ start）的交易日。"""
    early = dates[start:] <= pd.Timestamp(split)
    out = {}
    for (k, h), p in paths.items():
        f, m = p["fwd"].to_numpy(float)[start:], p["mae"].to_numpy(float)[start:]
        out[f"{k}{h}"] = {**_agg(f, m), "early": _agg(f[early], m[early]), "late": _agg(f[~early], m[~early])}
    return out


@dataclass
class Oversold:
    cfg: dict
    mem: list            # 参与的指标
    skip: list           # 没参与的指标及原因
    U: pd.DataFrame      # 方向统一后的分位（列 = 编号）
    k: dict              # 门槛 → 各类进入该分位的个数（DataFrame，列 = 类）
    lv: pd.DataFrame     # 现行口径下的 l1 / l2 / l3 / level
    close: pd.DataFrame  # 标的收盘价（WA、EW）
    paths: dict          # (标的, 持有期) → DataFrame[fwd, mae]
    st: dict             # 级别 → 历史统计；"base" → 平时
    ov: pd.Series | None = None   # 主图叠加的曲线（cfg.overlay，12-10 会议要求叠加股债性价比）：对齐到 dates，不向后填；只画，不参与分级

    @property
    def dates(self) -> pd.DatetimeIndex:
        return self.U.index

    @property
    def asof(self) -> str:
        return str(self.dates[-1].date())

    @property
    def cats(self) -> list:
        return list(self.cfg["categories"])

    def n_ext(self, tail=None) -> pd.Series:
        return self.k[tail if tail is not None else self.cfg["extreme_tail"]].sum(axis=1)


def compute(pc: pd.DataFrame, close: pd.DataFrame, cfg: dict | None = None, items=None, ov: pd.Series | None = None) -> Oversold:
    """pc：三级指标库的分位（lib_pct）；close：至少含 cfg.targets 的收盘价（lib_values 的 WA、EW）；
    ov：主图叠加的曲线（lib_values 里 cfg.overlay.code 那一列），没有时不画。
    从四类都至少有一个指标出分位的那天开始算，到分位表最后一天。"""
    cfg = load_cfg() if cfg is None else cfg
    mem, skip = members(cfg, pc.columns, items)
    cats = list(cfg["categories"])
    U = oriented(pc, mem)
    has = pd.concat([U[[m["code"] for m in mem if m["cat"] == c]].notna().any(axis=1) for c in cats], axis=1).all(axis=1)
    U = U.loc[has.idxmax():] if has.any() else U.iloc[0:0]
    k = {t: counts(U, mem, cats, t) for t in sorted(set(TAILS) | {cfg["tail"], cfg["extreme_tail"]})}
    lv = levels(k[cfg["tail"]], k[cfg["extreme_tail"]].sum(axis=1), cfg)
    cl = close[list(cfg["targets"])]
    paths = {(t, h): target_paths(cl[t], [h])[h].reindex(U.index) for t in cfg["targets"] for h in cfg["horizons"]}
    gap, split = cfg["episode_gap"], cfg["oos_split"]
    st = {n: stats(lv[f"l{n}"].to_numpy(), paths, U.index, gap, split) for n in (1, 2, 3)}
    st["base"] = baseline(paths, U.index, split)
    ovs = None
    if ov is not None and ov.notna().any():
        ovs = ov.reindex(U.index).astype(float)   # 只对齐，不向后填：文件到哪天线就画到哪天
        ovs = ovs if ovs.notna().any() else None
    return Oversold(cfg, mem, skip, U, k, lv, cl.reindex(U.index), paths, st, ovs)


def load(der) -> Oversold | None:
    """读 derived/lib_pct.parquet 和 lib_values.parquet（python -m mstate lib 的结果）；没有时返回 None。"""
    import pyarrow.parquet as pq
    der = Path(der)
    if not (der / "lib_pct.parquet").is_file() or not (der / "lib_values.parquet").is_file():
        return None
    cfg = load_cfg()
    pc = pd.read_parquet(der / "lib_pct.parquet")
    code = (cfg.get("overlay") or {}).get("code")
    have = set(pq.read_schema(der / "lib_values.parquet").names)
    cols = list(cfg["targets"]) + ([code] if code in have else [])
    vals = pd.read_parquet(der / "lib_values.parquet", columns=cols)
    return compute(pc, vals, cfg, ov=vals[code] if code in vals.columns else None)
