"""把用户提供的两份 xlsx 规整成 parquet，放进 <qe>/data/user-xlsx/（用户 2026-12-10 要求三级指标库改用这两份文件的数据）。

- 兴证金工《改进股债性价比3.0指标数据更新》：「画图」页 A 列日期、B 列「改进股债性价比3.0分位数」→ xz_erp3.parquet（date, q）。
  MS-30-01「兴业股债性价比」用它。
- 《本周泡沫品种_LPPLS明细》：每个品种一页，列 time、price（对数价格）、pos_conf、neg_conf → lppls.parquet
  （name, date, ln_price, pos_conf, neg_conf，全部品种都存）。OS-06-01「负向泡沫置信指标」用「万得全A」页的 neg_conf。
- sources.json 记每份文件的文件名（不记本机路径）、SHA-256、行数、起止日。

新的一期文件来了：重跑本脚本（只传换了的那份也行，另一份保留），再 `python -m mstate lib`、`python -m mstate site`。
表头或取值范围不对就报错停下，不写任何文件。

用法：python -I -X utf8 scripts/import_user_xlsx.py --out <qe>/data/user-xlsx [--erp <xlsx>] [--lppls <xlsx>]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

ERP_SHEET, ERP_COL = "画图", "改进股债性价比3.0分位数"
LPPLS_COLS = ["time", "price", "pos_conf", "neg_conf"]
LPPLS_NEEDED = "万得全A"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _dates(s: pd.Series, what: str) -> pd.Series:
    d = pd.to_datetime(s, errors="coerce")
    if d.isna().any():
        raise ValueError(f"{what}：有 {int(d.isna().sum())} 个日期读不出来")
    if d.duplicated().any():
        raise ValueError(f"{what}：日期有重复（{list(d[d.duplicated()].dt.date[:3])}）")
    return d


def read_erp(p: Path) -> pd.DataFrame:
    raw = pd.read_excel(p, sheet_name=ERP_SHEET, header=0)
    if raw.shape[1] < 2 or str(raw.columns[1]).strip() != ERP_COL:
        raise ValueError(f"{p.name}：「{ERP_SHEET}」页 B1 应为「{ERP_COL}」，实际是「{raw.columns[1] if raw.shape[1] > 1 else ''}」")
    df = raw.iloc[:, :2].copy()
    df.columns = ["date", "q"]
    df = df.dropna(how="all")
    df["date"] = _dates(df["date"], p.name)
    df["q"] = pd.to_numeric(df["q"], errors="coerce")
    if df["q"].isna().any() or not df["q"].between(0, 1).all():
        raise ValueError(f"{p.name}：分位数应在 0–1 之间且不缺")
    return df.sort_values("date").reset_index(drop=True)


def read_lppls(p: Path) -> pd.DataFrame:
    sheets = pd.read_excel(p, sheet_name=None, header=0)
    out = []
    for name, raw in sheets.items():
        if list(raw.columns[:4]) != LPPLS_COLS:
            continue                                   # 「图表汇总」页只有图
        df = raw.iloc[:, :4].dropna(how="all").copy()
        df.columns = ["date", "ln_price", "pos_conf", "neg_conf"]
        df["date"] = _dates(df["date"], f"{p.name}「{name}」")
        for c in ("ln_price", "pos_conf", "neg_conf"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        for c in ("pos_conf", "neg_conf"):
            if df[c].isna().any() or not df[c].between(0, 1).all():
                raise ValueError(f"{p.name}「{name}」：{c} 应在 0–1 之间且不缺")
        df.insert(0, "name", str(name))
        out.append(df.sort_values("date"))
    if not out:
        raise ValueError(f"{p.name}：没有一页的表头是 {LPPLS_COLS}")
    df = pd.concat(out, ignore_index=True)
    if LPPLS_NEEDED not in set(df["name"]):
        raise ValueError(f"{p.name}：没有「{LPPLS_NEEDED}」页（OS-06-01 要用）")
    return df


def _info(p: Path, df: pd.DataFrame) -> dict:
    return {"file": p.name, "sha256": _sha(p), "rows": int(len(df)),
            "first": str(df["date"].min().date()), "last": str(df["date"].max().date())}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--erp")
    ap.add_argument("--lppls")
    a = ap.parse_args(argv)
    if not (a.erp or a.lppls):
        ap.error("至少给 --erp 或 --lppls 其中一个")
    out = Path(a.out).expanduser()
    jobs = []
    if a.erp:
        p = Path(a.erp)
        df = read_erp(p)
        jobs.append(("xz_erp3", df, _info(p, df)))
    if a.lppls:
        p = Path(a.lppls)
        df = read_lppls(p)
        info = _info(p, df)
        info["names"] = {n: {"rows": int(len(g)), "first": str(g["date"].min().date()), "last": str(g["date"].max().date())}
                         for n, g in df.groupby("name", sort=False)}
        jobs.append(("lppls", df, info))
    out.mkdir(parents=True, exist_ok=True)
    src_p = out / "sources.json"
    src = json.loads(src_p.read_text(encoding="utf-8")) if src_p.exists() else {}
    for key, df, info in jobs:
        df.to_parquet(out / f"{key}.parquet", index=False)
        src[key] = info
        print(f"{key}：{info['file']}，{info['rows']} 行，{info['first']} ~ {info['last']}")
    src_p.write_text(json.dumps(src, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"已写入 {out}")


if __name__ == "__main__":
    main()
