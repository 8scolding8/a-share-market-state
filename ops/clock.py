"""北京时间和目标交易日。程序自己按北京时间算，不看机器的时区设置。"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

BJ = dt.timezone(dt.timedelta(hours=8))


def now() -> dt.datetime:
    return dt.datetime.now(BJ)


def hhmm(s: str) -> dt.time:
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def trade_days(data: Path) -> list[str]:
    """上交所交易日（YYYYMMDD，升序），取原始层的交易日历。"""
    import pandas as pd
    c = pd.read_parquet(data / "p2-raw" / "tushare" / "trade_cal" / "trade_cal_SSE.parquet", columns=["cal_date", "is_open"])
    return sorted(c.loc[c["is_open"].astype(int) == 1, "cal_date"].astype(str).unique())


def target_day(t: dt.datetime, cal: list[str], ready: str) -> str:
    """现在应该更新到哪个交易日：过了 ready 时刻，今天是交易日就取今天；否则取今天以前最近的交易日。"""
    today = t.strftime("%Y%m%d")
    if not cal or cal[-1] < today:
        raise SystemExit("FLOW HUMAN 交易日历没有覆盖到今天，要更新 mstate/collect/specs.py 里 trade_cal 的截止日")
    limit = today if t.time() >= hhmm(ready) else (t.date() - dt.timedelta(days=1)).strftime("%Y%m%d")
    return [d for d in cal if d <= limit][-1]


def is_last_slot(t: dt.datetime, slots: list[str]) -> bool:
    """今天的最后一档（提前 10 分钟也算）：这一档还没出齐，就不再等当天了。"""
    last = dt.datetime.combine(t.date(), hhmm(max(slots)), BJ) - dt.timedelta(minutes=10)
    return t >= last


def dash(d: str) -> str:
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"
