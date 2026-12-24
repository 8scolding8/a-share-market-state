"""增量计算（用户 12-14：每次更新只算新增的几天，不再整段重算）。

做法（指标库 `lib --incremental` 和方案 v3.1 `run --incremental` 共用）：
1. 个股面板只读已存结果倒数第 K 行（WINDOW）起的一段，按原公式算这一段的全部指标；指数、序列类本来就快，照整段读。
2. 这一段里前 WINDOW − REPLACE 行只当回看期（最长回看 400 个交易日：微盘 400 的选股和 250 日高低点等），
   从倒数第 REPLACE 行起用新算的值替换已存的值，再接上新增的日子。替换段里新旧不同的格子数写进报告（原始层修订、
   退市整理期回溯标记等会体现在这里）。
3. 累计类序列（等权全A EW 及其均线、微盘指数 MICRO 按比例；涨跌家数线 AD 按差值）在替换段第一天对齐已存的值，
   使整条线连续；这些序列只以比值或差值进入指标，对齐不改变任何指标的值。
4. 分位、状态机按整段（已存 + 新增）重算（都很快）；评估的网格寻优只依赖前段，结果缓存（evaluate.py）。
5. 每周（或公式、数据源变了时）整段重算一次兜底（`--full`），也顺带吸收更早日期的原始层修订。

正确性：同一份数据下，替换段的值与整段重算逐值相同（回看期足够长；见 tests/test_incr.py 与 12-07→12-11 的实测对账）。
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

RULES = "2026-12-24"  # 历史口径的版本：改了会动到旧日子的算法、数据来源就改它；已存结果的版本对不上时自动整段重算，不会新旧拼在一起
WINDOW = 750          # 个股面板重算的行数
REPLACE = 250         # 用新值替换的已存行数（其余 500 行是回看期，≥ 最长回看 400 行）
MULT = ("EW", "EW_MIN5", "EW_MA60", "MICRO")     # 按比例对齐（EW 一族用 EW 的比例）
ADD = ("AD", "MS-08-01")                         # 按差值对齐（AD 一族用 AD 的差值）


def same_rules(info_file: Path) -> bool:
    """已存结果是不是用现在这版口径算的（derived/info.json、lib_meta.json 里的 rules）。"""
    try:
        m = json.loads(Path(info_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return m.get("rules", m.get("info", {}).get("rules") if isinstance(m.get("info"), dict) else None) == RULES


def window(index: pd.DatetimeIndex) -> tuple[pd.Timestamp, pd.Timestamp]:
    """（个股面板读起的日子, 开始替换的日子）。已存结果太短时整段（返回第一天）。"""
    t0 = index[max(0, len(index) - WINDOW)]
    r0 = index[max(0, len(index) - REPLACE)]
    return t0, r0


def splice(stored: pd.DataFrame, new: pd.DataFrame, r0: pd.Timestamp) -> tuple[pd.DataFrame, dict]:
    """已存结果 r0 以前的行 + 新算结果 r0 起的行（累计类对齐后）。列以已存为准；新算缺列或多列都算结构变了，报错。"""
    miss = [c for c in stored.columns if c not in new.columns]
    extra = [c for c in new.columns if c not in stored.columns]
    if miss or extra:
        raise ValueError(f"增量结果的列与已存结果不同（缺 {miss[:10]}，多 {extra[:10]}），请整段重算（--full）")
    if r0 not in new.index:
        raise ValueError(f"新算结果里没有对齐日 {r0.date()}（个股面板窗口不够长？）")
    new = new.loc[new.index >= r0, stored.columns].copy()
    rep: dict = {"replace_from": str(r0.date()), "stored_last": str(stored.index[-1].date()),
                 "new_last": str(new.index[-1].date()), "new_days": int((new.index > stored.index[-1]).sum()), "rebase": {}}

    def ratio(c):
        a, b = stored.at[r0, c], new.at[r0, c]
        return float(a / b) if pd.notna(a) and pd.notna(b) and b != 0 else None

    f_ew = ratio("EW") if "EW" in new else None
    for c in MULT:
        if c not in new:
            continue
        f = f_ew if c.startswith("EW") else ratio(c)
        if f is not None:
            new[c] = new[c] * f
            rep["rebase"][c] = f
    d_ad = None
    if "AD" in new and pd.notna(stored.at[r0, "AD"]) and pd.notna(new.at[r0, "AD"]):
        d_ad = float(stored.at[r0, "AD"] - new.at[r0, "AD"])
    for c in ADD:
        if c in new and d_ad is not None:
            new[c] = new[c] + d_ad
            rep["rebase"][c] = d_ad
    # 替换段里新旧对照（只比已存的日子）
    ov = stored.index[stored.index >= r0]
    changed = {}
    for c in stored.columns:
        a, b = stored.loc[ov, c], new[c].reindex(ov)
        if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b):
            av, bv = a.to_numpy(dtype="float64"), b.to_numpy(dtype="float64")
            bad = ~np.isclose(av, bv, rtol=1e-9, atol=1e-12, equal_nan=True)
        else:
            bad = (a.astype(str) != b.astype(str)).to_numpy()
        if bad.any():
            idx = ov[bad]
            changed[c] = {"n": int(bad.sum()), "first": str(idx[0].date()), "last": str(idx[-1].date())}
    rep["changed_cols"] = len(changed)
    rep["changed"] = dict(sorted(changed.items(), key=lambda kv: -kv[1]["n"])[:40])
    out = pd.concat([stored.loc[stored.index < r0], new])
    return out, rep
