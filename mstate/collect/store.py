"""原始层文件的读写：按主键并入新取的行（upsert），与已存的逐值比，修订记日志；从不整份覆盖历史。

- 已存有、这次也取到：值相同 → 保留原行（_fetched_utc 不变，可追溯到第一次采集）；值不同 → 用新行，写一条修订记录。
- 这次新取到的主键 → 追加。
- 已存有、这次回取范围内却没取到 → 保留原行，只记数（removed_in_window），不删。
- 写之前把原文件复制到本次运行的备份目录；写临时文件再原子替换。
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

META = ("_src", "_fetched_utc")


def _same(a: pd.Series, b: pd.Series) -> np.ndarray:
    """逐行比两列是否相同（NaN/None 视为相同）。数值按数值比，其余按文字比。"""
    an, bn = a.isna().to_numpy(), b.isna().to_numpy()
    if pd.api.types.is_numeric_dtype(a) and pd.api.types.is_numeric_dtype(b):
        eq = a.to_numpy(dtype="float64") == b.to_numpy(dtype="float64")
    else:
        an2 = pd.to_numeric(a, errors="coerce")
        bn2 = pd.to_numeric(b, errors="coerce")
        if an2.notna().sum() == a.notna().sum() and bn2.notna().sum() == b.notna().sum():   # 一边存成文字的数
            eq = an2.to_numpy(dtype="float64") == bn2.to_numpy(dtype="float64")
        else:
            eq = (a.astype(str) == b.astype(str)).to_numpy()
    return (an & bn) | (~an & ~bn & eq)


class RawStore:
    def __init__(self, root: Path, logdir: Path):
        self.root = Path(root)
        self.logdir = Path(logdir)
        self.backup = self.logdir / "backup"
        self.revisions: list[dict] = []

    def path(self, rel: str) -> Path:
        return self.root / rel

    def read(self, rel: str, columns=None) -> pd.DataFrame | None:
        p = self.path(rel)
        return pd.read_parquet(p, columns=columns) if p.is_file() else None

    def _write(self, rel: str, df: pd.DataFrame):
        p = self.path(rel)
        if p.is_file():
            b = self.backup / rel
            if not b.exists():   # 同一次运行里只备份第一次的原文件
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, b)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        df.to_parquet(tmp, index=False, compression="zstd")
        tmp.replace(p)
        e = p.with_suffix(".empty")
        if e.exists() and len(df):
            e.unlink()

    def upsert(self, rel: str, new: pd.DataFrame, key: list[str], dataset: str, window: pd.Series | None = None) -> dict:
        """把 new 并入 rel。window：已存行里属于这次回取范围的布尔掩码（用来数「范围内没再取到」的行），可省。"""
        st = {"file": rel, "fetched": len(new), "added": 0, "revised_rows": 0, "revised_cells": 0, "same": 0, "removed_in_window": 0}
        if new is None or len(new) == 0:
            return st
        new = new.drop_duplicates(key, keep="last").reset_index(drop=True)
        old = self.read(rel)
        if old is None or len(old) == 0:
            st["added"] = len(new)
            self._write(rel, new.sort_values(key).reset_index(drop=True))
            return st
        for c in key:
            old[c] = old[c].astype(str)
            new[c] = new[c].astype(str)
        cols = [c for c in new.columns if c not in old.columns]
        for c in cols:
            old[c] = pd.NA
        m = old.reset_index().merge(new.reset_index(), on=key, how="outer", suffixes=("_o", "_n"), indicator=True)
        both = m[m["_merge"] == "both"]
        vals = [c for c in new.columns if c not in key and c not in META]
        diff = np.zeros(len(both), dtype=bool)
        for c in vals:
            if f"{c}_o" not in both.columns:
                continue
            ne = ~_same(both[f"{c}_o"].reset_index(drop=True), both[f"{c}_n"].reset_index(drop=True))
            if ne.any():
                diff |= ne
                st["revised_cells"] += int(ne.sum())
                for i in np.flatnonzero(ne)[:2000]:
                    r = both.iloc[i]
                    self.revisions.append({"dataset": dataset, "file": rel, "key": json.dumps({k: str(r[k]) for k in key}, ensure_ascii=False),
                                           "col": c, "old": str(r[f"{c}_o"]), "new": str(r[f"{c}_n"]), "fetched_utc": str(r.get("_fetched_utc_n", ""))})
        st["revised_rows"] = int(diff.sum())
        st["same"] = int(len(both) - diff.sum())
        add = m[m["_merge"] == "right_only"]
        st["added"] = len(add)
        if window is not None:
            gone = m[(m["_merge"] == "left_only")]
            st["removed_in_window"] = int(window.reindex(gone["index_o"].astype(int)).fillna(False).sum()) if len(gone) else 0
        if not st["added"] and not st["revised_rows"]:
            return st
        rev_idx = both.loc[diff, "index_o"].astype(int).to_numpy()
        keep_old = old.drop(index=rev_idx)
        repl = new.loc[both.loc[diff, "index_n"].astype(int).to_numpy()]
        addn = new.loc[add["index_n"].astype(int).to_numpy()]
        out = pd.concat([x for x in (keep_old, repl, addn) if len(x)], ignore_index=True)
        out = out.sort_values(key).reset_index(drop=True)
        self._write(rel, out)
        return st

    def flush_revisions(self):
        """修订记录写到本次日志目录，并追加到原始层的 _log/revisions.parquet（长期审计）。"""
        if not self.revisions:
            return 0
        df = pd.DataFrame(self.revisions)
        self.logdir.mkdir(parents=True, exist_ok=True)
        df.to_csv(self.logdir / "revisions.csv", index=False, encoding="utf-8-sig")
        p = self.root / "_log" / "revisions.parquet"
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.is_file():
            df = pd.concat([pd.read_parquet(p), df], ignore_index=True)
        tmp = p.with_name(p.name + ".tmp")
        df.to_parquet(tmp, index=False)
        tmp.replace(p)
        n = len(self.revisions)
        self.revisions = []
        return n
