"""用户提供的文件（scripts/import_user_xlsx.py 规整后放在 <extra>/user-xlsx/）。用户 2026-12-10 给的。

- xz_erp3 兴证金工「改进股债性价比3.0分位数」（0–1）：12-23 起 MS-30-01 改为自己算（erp3.py），这份只用来对照。
- OS-06-01 负向泡沫置信指标：LPPLS 明细「万得全A」页的 neg_conf（0–1）。

文件只到提供那天；之后的日子没有值，不向后填。没有文件时返回 None。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

DIR = "user-xlsx"
LPPLS_NAME = "万得全A"


def _dir(extra: Path) -> Path:
    return Path(extra).expanduser() / DIR


def xz_erp3(extra: Path) -> pd.Series | None:
    p = _dir(extra) / "xz_erp3.parquet"
    if not p.exists():
        return None
    df = pd.read_parquet(p)
    return df.set_index(pd.to_datetime(df["date"]))["q"].astype("float64").sort_index().rename("MS-30-01")


def lppls_neg(extra: Path, name: str = LPPLS_NAME) -> pd.Series | None:
    p = _dir(extra) / "lppls.parquet"
    if not p.exists():
        return None
    df = pd.read_parquet(p)
    df = df[df["name"] == name]
    if df.empty:
        return None
    return df.set_index(pd.to_datetime(df["date"]))["neg_conf"].astype("float64").sort_index().rename("OS-06-01")


def sources(extra: Path) -> dict:
    p = _dir(extra) / "sources.json"
    if not p.exists():
        return {}
    s = json.loads(p.read_text(encoding="utf-8"))
    if "lppls" in s:                                   # 只留 OS-06-01 用到的那一页，其余品种不进 lib_meta
        s["lppls"] = {k: v for k, v in s["lppls"].items() if k != "names"} | {"used": LPPLS_NAME}
    return s
