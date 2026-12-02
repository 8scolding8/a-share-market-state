"""读工作数据目录（parquet）。目录结构沿用旧项目的数据仓库：

  bars/{code}.parquet          指数/ETF 日线：date, open, high, low, close, volume, amount
  stocks/{code}.parquet        个股不复权日线：date, open, high, low, close, volume, amount, turnover(%), cash, ratio
                               cash/ratio 为除权除息日的每股派现与送转比例
  series/{field}.parquet       序列：period_end, release_date, value（按公布日取数，避免前视）
  meta/stocks.parquet          股票列表：code, name, list_date, delist_date, board, is_st_now
  fundamentals/{code}.parquet  baostock 个股日度：date, is_st, pe_ttm, pb_mrq, trading（scripts/fetch_fundamentals.py）

宽表缓存写在 cache/ms_*.parquet（只追加新日期），不改动原有文件。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

PANEL_FIELDS = ("close", "cash", "ratio", "amount", "turnover")
FUND_FIELDS = ("is_st", "pb_mrq", "pe_ttm")


class Data:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser()
        if not (self.root / "stocks").is_dir():
            raise FileNotFoundError(f"数据目录不对：{self.root}（缺 stocks/）")
        (self.root / "cache").mkdir(exist_ok=True)

    # ------------------------------------------------------------ 元数据 / 日线 / 序列
    def meta(self) -> pd.DataFrame:
        m = self.root / "meta" / "stocks.parquet"
        df = pd.read_parquet(m)
        df["code"] = df["code"].astype(str)
        df["list_date"] = pd.to_datetime(df["list_date"])
        df["delist_date"] = pd.to_datetime(df["delist_date"])
        return df.set_index("code")

    def bars(self, code: str) -> pd.DataFrame:
        df = pd.read_parquet(self.root / "bars" / f"{code}.parquet")
        df = df.drop_duplicates("date", keep="last").set_index("date").sort_index()
        if "volume" in df:
            df = df[~(df["volume"] == 0)]  # 成交量为 0 的占位行不是交易日
        return df

    def series_raw(self, field: str) -> pd.DataFrame:
        df = pd.read_parquet(self.root / "series" / f"{field}.parquet")
        return df[["period_end", "release_date", "value"]]

    def series_pit(self, field: str, dates: pd.DatetimeIndex, max_stale_days: int = 7) -> pd.Series:
        """按公布日取数（point-in-time）：t 日能看到的最新一期的首次公布值。超过 max_stale_days 个自然日没有新数据记为空。"""
        df = self.series_raw(field).dropna()
        df = df.sort_values(["period_end", "release_date"]).drop_duplicates("period_end", keep="first")
        df = df.sort_values(["release_date", "period_end"]).drop_duplicates("release_date", keep="last")
        left = pd.DataFrame({"t": dates})
        m = pd.merge_asof(left, df.rename(columns={"release_date": "t"}), on="t", direction="backward")
        stale = (m["t"] - m["period_end"]).dt.days > max_stale_days
        return pd.Series(m["value"].where(~stale).to_numpy(), index=dates, name=field)

    # ------------------------------------------------------------ 个股宽表
    def _stock_files(self, sub: str) -> list[Path]:
        return sorted((self.root / sub).glob("*.parquet"))

    def _wide_cached(self, sub: str, fields: tuple[str, ...], prefix: str, dtype: str) -> dict[str, pd.DataFrame]:
        """把 {sub}/{code}.parquet 合成宽表并缓存；缓存过期时只重读最近一段并追加。"""
        files = self._stock_files(sub)
        if not files:
            raise FileNotFoundError(f"{self.root / sub} 为空")
        newest = max(f.stat().st_mtime for f in files)
        cache = {f: self.root / "cache" / f"{prefix}_{f}.parquet" for f in fields}
        have = all(p.exists() for p in cache.values())
        if have and all(p.stat().st_mtime >= newest for p in cache.values()):
            return {f: pd.read_parquet(p) for f, p in cache.items()}
        old = {f: pd.read_parquet(p) for f, p in cache.items()} if have else None
        since = None
        if old is not None:
            since = old[fields[0]].index.max() - pd.Timedelta(days=20)
        cols = ["date", *fields]
        parts = {f: {} for f in fields}
        known = set(old[fields[0]].columns) if old is not None else set()
        for fp in files:
            d = pd.read_parquet(fp, columns=cols)
            if since is not None and fp.stem in known:  # 缓存里没有的个股（新文件）读全部历史
                d = d[d["date"] >= since]
            if d.empty:
                continue
            d = d.drop_duplicates("date", keep="last").set_index("date")
            for f in fields:
                parts[f][fp.stem] = d[f].astype(dtype)
        out = {}
        for f in fields:
            new = pd.DataFrame(parts[f]).sort_index()
            if old is not None:
                o = old[f]
                fresh = [c for c in new.columns if c not in known]
                recent = new.drop(columns=fresh)
                o = pd.concat([o[o.index < since], recent.reindex(columns=o.columns)]).sort_index()
                new = o.join(new[fresh], how="outer") if fresh else o
            new = new.reindex(columns=sorted(new.columns)).astype(dtype)
            new.columns.name = None
            new.index.name = "date"
            new.to_parquet(cache[f])
            out[f] = new
        return out

    def panel(self) -> dict[str, pd.DataFrame]:
        """个股宽表（不复权价、派现、送转、成交额、换手率%）。首次使用时优先接上旧项目的 cache/panel_*.parquet。"""
        mine = {f: self.root / "cache" / f"ms_panel_{f}.parquet" for f in PANEL_FIELDS}
        legacy = {f: self.root / "cache" / f"panel_{f}.parquet" for f in PANEL_FIELDS}
        if not all(p.exists() for p in mine.values()) and all(p.exists() for p in legacy.values()):
            for f in PANEL_FIELDS:  # 旧缓存是同一批个股文件的宽表，复制成本项目的缓存后增量追加
                df = pd.read_parquet(legacy[f])
                df.to_parquet(mine[f])
                del df
            # 让增量逻辑认为缓存“过期”，只重读最近 20 天
            import os
            for p in mine.values():
                os.utime(p, (0, 0))
        return self._wide_cached("stocks", PANEL_FIELDS, "ms_panel", "float32")

    def fundamentals(self) -> dict[str, pd.DataFrame] | None:
        """baostock 个股日度 ST / 市净率 / 市盈率宽表；没有下载时返回 None。"""
        if not (self.root / "fundamentals").is_dir() or not self._stock_files("fundamentals"):
            return None
        return self._wide_cached("fundamentals", FUND_FIELDS, "ms_fund", "float32")


def trading_calendar(panel_close: pd.DataFrame, min_names: int = 500) -> pd.DatetimeIndex:
    n = panel_close.notna().sum(axis=1)
    return pd.DatetimeIndex(n.index[n >= min_names])


def coverage_start(panel_close: pd.DataFrame, meta: pd.DataFrame, ratio: float = 0.85) -> pd.Timestamp:
    """个股面板覆盖率（有行情的只数 ÷ 已上市未退市只数）首次达到 ratio 的日期。早期个股文件不全，之前的日子不用。"""
    dates = panel_close.index
    n = panel_close.notna().sum(axis=1).to_numpy()
    ld = meta["list_date"].to_numpy()
    dd = meta["delist_date"].fillna(pd.Timestamp("2262-01-01")).to_numpy()
    listed = np.array([((ld <= t) & (dd > t)).sum() for t in dates.to_numpy()])
    ok = n >= ratio * np.maximum(listed, 1)
    return dates[int(np.argmax(ok))]
