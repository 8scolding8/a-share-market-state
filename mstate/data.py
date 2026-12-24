"""读工作数据目录（parquet）。目录结构沿用旧项目的数据仓库：

  bars/{code}.parquet          指数/ETF 日线：date, open, high, low, close, volume, amount
  stocks/{code}.parquet        个股不复权日线：date, open, high, low, close, volume, amount, turnover(%), cash, ratio
                               cash/ratio 为除权除息日的每股派现与送转比例
  series/{field}.parquet       序列：period_end, release_date, value（按公布日取数，避免前视）
  meta/stocks.parquet          股票列表：code, name, list_date, delist_date, board, is_st_now
  fundamentals/{code}.parquet  baostock 个股日度：date, is_st, pe_ttm, pb_mrq, trading（scripts/fetch_fundamentals.py）
  hist/                        更早的历史（scripts/build_hist.py 由 tushare 生成，用户 12-09 要求补历史）：
                               panel_*.parquet 接缝（source.json 的 seam）以前的个股宽表，含交易所前收盘 preclose；
                               fund_*.parquet 现有 fundamentals 以前的 ST、市净率；bars/{code}.parquet 现有日线以前的指数日线；
                               meta_extra.parquet 现有名单里没有的代码

宽表缓存写在 cache/ms_*.parquet（只追加新日期），不改动原有文件。hist/ 只在读的时候接到前面，接缝以后的数一格不换。

12-14 起（用户定：个股和指数历史整段换 tushare）的新目录由 `python -m mstate build` 从原始层生成（见 build.py）：
  panel/{close,preclose,amount,turnover,high}.parquet、fund/{is_st,pb_mrq,pe_ttm}.parquet 直接是宽表，
  整段都有交易所前收盘价，不再需要 stocks/、fundamentals/、hist/ 和派现送转；source.json 记各项来源。
有 panel/close.parquet 时按新目录读，否则按上面的旧目录读。
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

PANEL_FIELDS = ("close", "cash", "ratio", "amount", "turnover")
FUND_FIELDS = ("is_st", "pb_mrq", "pe_ttm")


class Data:
    def __init__(self, root: str | Path, use_hist: bool = True, start=None):
        """start：只读个股宽表这一天起的行（增量计算用，见 incr.py）；指数日线、序列照整段读。只支持新目录。"""
        self.root = Path(root).expanduser()
        self.ts = (self.root / "panel" / "close.parquet").exists()     # build.py 生成的新目录
        self.start = pd.Timestamp(start) if start is not None else None
        if self.start is not None and not self.ts:
            raise ValueError("增量计算只支持 build.py 生成的新目录（panel/）")
        if not self.ts and not (self.root / "stocks").is_dir():
            raise FileNotFoundError(f"数据目录不对：{self.root}（缺 panel/ 或 stocks/）")
        (self.root / "cache").mkdir(exist_ok=True)
        src = self.root / "hist" / "source.json"
        self.hist = json.loads(src.read_text("utf-8")) if use_hist and not self.ts and src.exists() else None
        s2 = self.root / "source.json"
        self.source = json.loads(s2.read_text("utf-8")) if self.ts and s2.exists() else {}

    def _ts_wide(self, sub: str, fields) -> dict[str, pd.DataFrame]:
        out = {}
        for f in fields:
            w = pd.read_parquet(self.root / sub / f"{f}.parquet")
            out[f] = w.loc[w.index >= self.start] if self.start is not None else w
        return out

    def fmv_seed(self, before: pd.Timestamp, codes) -> np.ndarray | None:
        """增量计算用（self.start 不为空时）：每只股票在 before 以前最后一次有成交那天的流通市值（成交额 ÷ 换手率），
        给「停牌股沿用最近一次有成交的流通市值」做初值（行业权重要用；停牌可能比增量窗口长）。整段计算时返回 None。"""
        if self.start is None:
            return None
        a = pd.read_parquet(self.root / "panel" / "amount.parquet")
        t = pd.read_parquet(self.root / "panel" / "turnover.parquet")
        a = a.loc[a.index < before].reindex(columns=codes)
        t = t.loc[t.index < before].reindex(index=a.index, columns=codes)
        av = a.to_numpy(dtype="float64")
        tv = t.to_numpy(dtype="float64") / 100
        f = np.where((tv > 0) & (av > 0), av / np.where(tv > 0, tv, 1), np.nan)
        return pd.DataFrame(f).ffill().to_numpy()[-1] if len(f) else None

    def st_desc(self) -> str:
        if self.ts:
            return self.source.get("st", "tushare stock_st")
        return "baostock 日度 isST" + (f"；{self.hist['fund_before']} 以前由 tushare 历次更名还原" if self.hist is not None else "")

    def pb_desc(self) -> str:
        if self.ts:
            return self.source.get("pb", "tushare daily_basic pb")
        return "baostock 个股市净率（MRQ）" + (f"；{self.hist['fund_before']} 以前 tushare 每日指标市净率" if self.hist is not None else "")

    # ------------------------------------------------------------ 历史接缝
    def _hist_join(self, cur: pd.DataFrame, name: str, before: pd.Timestamp, hdates: pd.DatetimeIndex) -> pd.DataFrame:
        """hist/{name}.parquet 里 before 以前的行 + cur 里 before 当天起的行；hist 没有这张表时前段为空。"""
        p = self.root / "hist" / f"{name}.parquet"
        h = pd.read_parquet(p) if p.exists() else pd.DataFrame(index=hdates)
        h = h[h.index < before]
        c = cur[cur.index >= before]
        cols = c.columns.union(h.columns)
        v = np.vstack([h.reindex(columns=cols).to_numpy(dtype="float32"), c.reindex(columns=cols).to_numpy(dtype="float32")])
        out = pd.DataFrame(v, index=pd.DatetimeIndex(h.index.append(c.index), name="date"), columns=pd.Index(cols, name=None))
        return out

    def _hist_dates(self, name: str) -> pd.DatetimeIndex:
        return pd.read_parquet(self.root / "hist" / f"{name}.parquet", columns=[]).index

    # ------------------------------------------------------------ 元数据 / 日线 / 序列
    def meta(self) -> pd.DataFrame:
        m = self.root / "meta" / "stocks.parquet"
        df = pd.read_parquet(m)
        if self.hist is not None and (p := self.root / "hist" / "meta_extra.parquet").exists():
            ex = pd.read_parquet(p)
            ex = ex[~ex["code"].astype(str).isin(set(df["code"].astype(str)))].reindex(columns=df.columns)
            with warnings.catch_warnings():     # 两边的日期列下面统一 to_datetime，拼接时的列类型推断不影响结果
                warnings.simplefilter("ignore", FutureWarning)
                df = pd.concat([df, ex], ignore_index=True)
        df["code"] = df["code"].astype(str)
        df["list_date"] = pd.to_datetime(df["list_date"])
        df["delist_date"] = pd.to_datetime(df["delist_date"])
        return df.set_index("code")

    def bars(self, code: str) -> pd.DataFrame:
        df = pd.read_parquet(self.root / "bars" / f"{code}.parquet")
        df = df.drop_duplicates("date", keep="last").set_index("date").sort_index()
        if self.hist is not None and (p := self.root / "hist" / "bars" / f"{code}.parquet").exists():
            h = pd.read_parquet(p).drop_duplicates("date", keep="last").set_index("date").sort_index()
            with warnings.catch_warnings():     # 现有日线比 hist 多的列在 hist 段为空，列类型取现有那份
                warnings.simplefilter("ignore", FutureWarning)
                df = pd.concat([h[h.index < df.index.min()].reindex(columns=df.columns), df])
        if "volume" in df:
            df = df[~(df["volume"] == 0)]  # 成交量为 0 的占位行不是交易日
        return drop_copied_rows(df)

    def series_raw(self, field: str) -> pd.DataFrame:
        df = pd.read_parquet(self.root / "series" / f"{field}.parquet")
        return df[["period_end", "release_date", "value"]]

    def series_pit(self, field: str, dates: pd.DatetimeIndex, max_stale_days: int = 7) -> pd.Series:
        """按公布日取数（point-in-time）：t 日能看到的最新一期的首次公布值。超过 max_stale_days 个自然日没有新数据记为空。"""
        df = self.series_raw(field).dropna()
        df = df.sort_values(["period_end", "release_date"]).drop_duplicates("period_end", keep="first")
        df = df.sort_values(["release_date", "period_end"]).drop_duplicates("release_date", keep="last")
        # 日期统一成纳秒：不同版本 pandas 写出的文件精度不同（微秒 / 纳秒），不统一会对不上
        left = pd.DataFrame({"t": pd.DatetimeIndex(dates).as_unit("ns")})
        df["release_date"] = pd.to_datetime(df["release_date"]).dt.as_unit("ns")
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
        """个股宽表（不复权价、派现、送转、成交额、换手率%）。首次使用时优先接上旧项目的 cache/panel_*.parquet。
        新目录（tushare）：收盘、前收盘、成交额、换手率，没有派现送转（整段用交易所前收盘价）。"""
        if self.ts:
            return self._ts_wide("panel", ("close", "preclose", "amount", "turnover"))
        mine ={f: self.root / "cache" / f"ms_panel_{f}.parquet" for f in PANEL_FIELDS}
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
        P = self._wide_cached("stocks", PANEL_FIELDS, "ms_panel", "float32")
        # preclose：交易所前收盘价，只有 hist 段有；现有段为空，除权参考价照旧由前收、派现、送转算
        P["preclose"] = pd.DataFrame(np.nan, index=P["close"].index, columns=P["close"].columns, dtype="float32")
        if self.hist is None:
            return P
        seam, hd = pd.Timestamp(self.hist["seam"]), self._hist_dates("panel_close")
        return {f: self._hist_join(w, f"panel_{f}", seam, hd) for f, w in P.items()}

    def stock_wide(self, fields: tuple[str, ...]) -> dict[str, pd.DataFrame]:
        """个股日线里的其他字段（如最高价）的宽表，接上 hist 段。"""
        if self.ts:
            return self._ts_wide("panel", fields)
        W =self._wide_cached("stocks", fields, "ms_lib", "float32")
        if self.hist is None:
            return W
        seam, hd = pd.Timestamp(self.hist["seam"]), self._hist_dates("panel_close")
        return {f: self._hist_join(w, f"panel_{f}", seam, hd) for f, w in W.items()}

    def fundamentals(self) -> dict[str, pd.DataFrame] | None:
        """baostock 个股日度 ST / 市净率 / 市盈率宽表（hist 段为 tushare 还原的 ST 和市净率）；没有下载时返回 None。
        新目录：tushare stock_st 与 daily_basic（fund/）。"""
        if self.ts:
            return self._ts_wide("fund", FUND_FIELDS)
        if not (self.root / "fundamentals").is_dir() or not self._stock_files("fundamentals"):
            return None
        F = self._wide_cached("fundamentals", FUND_FIELDS, "ms_fund", "float32")
        if self.hist is None:
            return F
        before, hd = pd.Timestamp(self.hist["fund_before"]), self._hist_dates("fund_is_st")
        return {f: self._hist_join(w, f"fund_{f}", before, hd) for f, w in F.items()}


BAR_FIELDS = ("open", "high", "low", "close", "volume", "amount")


def drop_copied_rows(df: pd.DataFrame) -> pd.DataFrame:
    """去掉与下一行开高低收量额六项全同的行。中证指数公司那份下载在起始日 2015-01-01（元旦，不是交易日）
    多写了一行，内容抄自 2015-01-05，18 个指数文件都有；真实的相邻两个交易日不会六项全同。
    留着它，2015-01-05 的涨跌会落在元旦那天，按交易日历取数时 2015-01-05 变成 0，均线窗口也多算一天。"""
    if len(df) < 2 or not all(c in df for c in BAR_FIELDS):
        return df
    v = df[list(BAR_FIELDS)].to_numpy(dtype="float64")
    same = np.zeros(len(df), dtype=bool)
    same[:-1] = (v[:-1] == v[1:]).all(axis=1)
    return df[~same]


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
