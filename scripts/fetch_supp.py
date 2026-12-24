"""补充来源：tushare 没有、看板还要用的两样，增量更新到指定截止日（update.py 的 supp 步）。

  csi_pe         中证全指 000985 日线和滚动市盈率（中证指数公司）    bars/000985、series/pe_ttm_csi_all；12-24 起看板改用 tushare，默认不取，对账时用 --tasks 点名
  csindex_value  中证全指股息率（中证指数公司，接口只给最近 20 天）  series/dividend_yield_csi_all
  bond_yields    中美国债 2 年、10 年收益率（东方财富）              series/cn_bond_10y 等 4 个

12-22 从旧系统 v0.3 搬进仓库：以前这一步要调用仓库外的 timing/collect，搬到新机器时会缺文件。写入规则与旧系统相同：
- 序列（period_end, release_date, value, fetched_at, source）：新的一期直接追加；已有的一期值变了，不覆盖旧值，
  追加一行 release_date = 抓取日的修订，回测时修订之前的日子只看得到旧值；
- 日线同一天以新取的为准；成交量为 0 的占位行（节假日）去掉；
- 截止日以后的行不写；北京时间 16 点以前不写当天的行（盘中数据不完整）。
旧文件原样接着用。日期、时间一律按北京时间，不看机器的时区设置。

用法：python -I -X utf8 scripts/fetch_supp.py --supp <补充来源目录> --end YYYY-MM-DD [--tasks csindex_value bond_yields]
每个任务打印一行「JOB <名字> <json>」。单个任务失败不影响其余任务，退出码仍是 0（update.py 读这几行）。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

TZ = "Asia/Shanghai"
SETTLE_HOUR = 16
SERIES_COLS = ["period_end", "release_date", "value", "fetched_at", "source"]
BAR_COLS = ["date", "open", "high", "low", "close", "volume", "amount"]


def now_bj() -> pd.Timestamp:
    return pd.Timestamp.now(tz=TZ).tz_localize(None).floor("s")


def retry(fn, *a, tries: int = 3, wait: float = 2.0, **k):
    for i in range(tries):
        try:
            return fn(*a, **k)
        except Exception:  # noqa: BLE001
            if i == tries - 1:
                raise
            time.sleep(wait * 2 ** i)


def default_timeout(sec: float = 60.0) -> None:
    """akshare 多数接口不给 requests 设超时，连接卡住会一直等；统一补上，超时按失败重试（同 fetch_lib.py）。"""
    import requests
    orig = requests.Session.request

    def req(self, *a, **k):
        if k.get("timeout") is None:
            k["timeout"] = sec
        return orig(self, *a, **k)
    requests.Session.request = req


def _num(s) -> pd.Series:
    t = pd.Series(s).astype(str).str.replace(",", "", regex=False)
    return pd.to_numeric(t.where(~t.isin(["-", "", "None"])), errors="coerce")


class Supp:
    """补充来源目录里的 series/、bars/（格式与旧系统 v0.3 的 timing/store.py 相同）。"""

    def __init__(self, root: Path, cut: pd.Timestamp, now: pd.Timestamp | None = None):
        self.root, self.cut = Path(root), pd.Timestamp(cut)
        self.now = now if now is not None else now_bj()
        for d in ("series", "bars"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def _keep(self, days: pd.Series) -> pd.Series:
        ok = days <= self.cut
        return ok & (days < self.now.normalize()) if self.now.hour < SETTLE_HOUR else ok

    @staticmethod
    def _save(df: pd.DataFrame, p: Path) -> None:
        tmp = p.with_name(p.name + ".tmp")
        df.to_parquet(tmp, index=False)
        os.replace(tmp, p)

    def last(self, kind: str, name: str) -> pd.Timestamp | None:
        p = self.root / kind / f"{name}.parquet"
        col = "period_end" if kind == "series" else "date"
        return pd.read_parquet(p, columns=[col])[col].max() if p.is_file() else None

    def series(self, name: str, period_end, value, release, source: str) -> int:
        """写一个序列，返回新增和修订的行数。"""
        new = pd.DataFrame({"period_end": pd.to_datetime(pd.Series(period_end)).to_numpy(dtype="datetime64[ns]"),
                            "release_date": pd.to_datetime(pd.Series(release)).to_numpy(dtype="datetime64[ns]"),
                            "value": pd.to_numeric(pd.Series(value), errors="coerce").to_numpy(dtype="float64")})
        new = new.dropna(subset=["period_end", "value"])
        new = new[self._keep(new["period_end"])].assign(fetched_at=self.now, source=source)
        p = self.root / "series" / f"{name}.parquet"
        old = pd.read_parquet(p) if p.is_file() else None
        if old is None or old.empty:
            add = new
        else:
            latest = old.sort_values("release_date", kind="stable").groupby("period_end")["value"].last()     # 同一天修订两次时取后写的那次
            was = new["period_end"].map(latest)
            fresh = was.isna().to_numpy()
            revised = ~fresh & ~np.isclose(new["value"], was, rtol=1e-9, atol=1e-12)
            new.loc[revised, "release_date"] = self.now.normalize()
            add = new[fresh | revised]
        out = add if old is None or old.empty else pd.concat([old, add]) if len(add) else old
        self._save(out.sort_values(["period_end", "release_date"]).reset_index(drop=True), p)
        return len(add)

    def bars(self, code: str, df: pd.DataFrame, source: str) -> int:
        """写一只指数的日线，返回写完以后的总行数。"""
        new = pd.DataFrame({"date": pd.to_datetime(df["date"]).to_numpy(dtype="datetime64[ns]"),
                            **{c: pd.to_numeric(df[c], errors="coerce").to_numpy(dtype="float64") for c in BAR_COLS[1:]}})
        new = new.dropna(subset=["close"])
        new = new[self._keep(new["date"])].assign(source=source, fetched_at=self.now)
        p = self.root / "bars" / f"{code}.parquet"
        if p.is_file():
            new = pd.concat([pd.read_parquet(p), new]).drop_duplicates("date", keep="last")
        new = new[~(new["volume"] == 0)].sort_values("date").reset_index(drop=True)
        self._save(new, p)
        return len(new)


def csi_pe(s: Supp, ak) -> int:
    last = s.last("bars", "000985")
    since = pd.Timestamp("2015-01-01") if last is None else last - pd.Timedelta(days=20)
    df = retry(ak.index_hist_csindex, symbol="000985", start_date=since.strftime("%Y%m%d"), end_date=s.cut.strftime("%Y%m%d"))
    if df.empty:
        return 0
    n = s.bars("000985", pd.DataFrame({"date": df["日期"], "open": df["开盘"], "high": df["最高"], "low": df["最低"], "close": df["收盘"],
                                       "volume": df["成交量"], "amount": _num(df["成交金额"]) * 1e8}), "csindex")
    s.series("pe_ttm_csi_all", df["日期"], df["滚动市盈率"], df["日期"], "csindex")
    return n


def csindex_value(s: Supp, ak) -> int:
    df = retry(ak.index_value_csindex, symbol="000985")
    return s.series("dividend_yield_csi_all", df["日期"], df["股息率1"], df["日期"], "csindex")


def bond_yields(s: Supp, ak) -> int:
    last = s.last("series", "cn_bond_10y")
    since = pd.Timestamp("2015-01-01") if last is None else last - pd.Timedelta(days=30)
    df = retry(ak.bond_zh_us_yield_em, start_date=since.strftime("%Y%m%d"))
    d = pd.to_datetime(df["日期"])
    us = d + pd.Timedelta(days=1)          # 美国数据按美国日期加 1 天算公布日
    s.series("cn_bond_2y", d, df["中国国债收益率2年"], d, "eastmoney")
    s.series("us_bond_2y_em", d, df["美国国债收益率2年"], us, "eastmoney")
    s.series("us_bond_10y_em", d, df["美国国债收益率10年"], us, "eastmoney")
    return s.series("cn_bond_10y", d, df["中国国债收益率10年"], d, "eastmoney")


TASKS = {"csi_pe": csi_pe, "csindex_value": csindex_value, "bond_yields": bond_yields}
DEFAULT = ["csindex_value", "bond_yields"]
MAIN = {"csi_pe": "pe_ttm_csi_all", "csindex_value": "dividend_yield_csi_all", "bond_yields": "cn_bond_10y"}
STALE_DAYS = 7          # 看板取序列时，超过 7 个自然日没有新数就不用了（mstate/data.py 的 series_pit）


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--supp", required=True, help="补充来源目录（下面有 series/、bars/）")
    ap.add_argument("--end", required=True, help="截止日 YYYY-MM-DD")
    ap.add_argument("--tasks", nargs="+", choices=sorted(TASKS), default=DEFAULT)
    a = ap.parse_args(argv)
    default_timeout()
    import akshare as ak
    s = Supp(Path(a.supp), pd.Timestamp(a.end))
    for name in a.tasks:
        t0 = time.time()
        try:
            r = {"ok": True, "result": TASKS[name](s, ak)}
            last = s.last("series", MAIN[name])
            if last is None or (s.cut - last).days > STALE_DAYS:        # 接口没报错，但给的是空表或很久以前的数
                r.update({"ok": False, "error": f"只到 {last.date() if last is not None else '（没有数据）'}"})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            r = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400]}
        print("JOB", name, json.dumps({**r, "sec": round(time.time() - t0, 1)}, ensure_ascii=False, default=str), flush=True)
    return 0


def quit_now(rc: int) -> None:
    """数据都已写好，直接结束进程：akshare 带的脚本引擎在 Linux 上收尾时偶尔会让进程崩溃（terminate called without an active exception，
    12-22 遇到），明明做完了却报失败。"""
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)


if __name__ == "__main__":
    quit_now(main())
