"""增量补 baostock 个股日度 ST、市盈率（TTM）、市净率（MRQ）、交易状态（用户 12-09：「将看板给我更新到最新数据」）。

scripts/fetch_fundamentals.py 是整段重取、只能在 Linux 跑（用 SIGALRM 限时）；这里只取每只股票已有文件最后一天之后到 --end
的几天，追加进 fundamentals/{code}.parquet（按日期去重，同日留新取的），Windows 和 Linux 都能跑：
限时靠 socket 默认超时（30 秒），连接断了就重新登录。新上市、还没有文件的股票从上市日取起。

用法：python -I -X utf8 scripts/update_fundamentals.py --data <工作数据目录> --end YYYY-MM-DD [--workers 2]
     [--since YYYY-MM-DD --codes-file <json>]：只重取这些股票自 since 起的数据（合并时同日以新取的为准），
     用来把临时用 tushare 补的日子换回 baostock（codes-file 是 {"rows": {代码: [...]}} 或代码列表）。
只连 baostock（匿名登录，不需要账号）。进程不要多：12-08 并发 12 个、12-09 并发 6 个都被列入过黑名单
（返回「黑名单用户，请与管理员联系」）。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import multiprocessing as mp
import os
import socket
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_fundamentals import _patch_send_msg, bs_code, fetch_one  # noqa: E402


def _login(bs):
    import baostock.util.socketutil as su
    old = getattr(su.context, "default_socket", None)
    if old is not None:
        with contextlib.suppress(OSError):
            old.close()
    with contextlib.redirect_stdout(io.StringIO()):
        lg = bs.login()
    if getattr(lg, "error_code", "1") != "0":
        raise ConnectionError(f"登录失败：{getattr(lg, 'error_msg', '')}")


def _merge(p: Path, new: pd.DataFrame) -> int:
    old = pd.read_parquet(p) if p.exists() else None
    df = new if old is None else pd.concat([old, new], ignore_index=True)
    df = df.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    tp = p.with_name(p.name + ".tmp")
    df.to_parquet(tp, index=False)
    os.replace(tp, p)
    return len(new)


def worker(args):
    jobs, out_dir, end, wid = args
    socket.setdefaulttimeout(30)
    import baostock as bs
    _patch_send_msg()
    with contextlib.suppress(Exception):
        _login(bs)
    done, failed, t0 = {}, [], time.time()
    for i, (code, start) in enumerate(jobs):
        for attempt in range(6):
            try:
                df = fetch_one(bs, code, start, end)
                done[code] = _merge(out_dir / f"{code}.parquet", df) if len(df) else 0
                break
            except BaseException as e:  # noqa: BLE001  baostock 会吞掉 Exception，连接问题也可能是 OSError
                if isinstance(e, KeyboardInterrupt):
                    raise
                if attempt == 5:
                    failed.append((code, f"{type(e).__name__}: {str(e)[:120]}"))
                else:
                    time.sleep(min(60, 5 * 2 ** attempt))
                    with contextlib.suppress(BaseException):
                        _login(bs)
        if (i + 1) % 200 == 0:
            print(f"[w{wid}] {i + 1}/{len(jobs)} {time.time() - t0:.0f}s failed={len(failed)}", flush=True)
    with contextlib.suppress(BaseException), contextlib.redirect_stdout(io.StringIO()):
        bs.logout()
    return done, failed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--since", default="")
    ap.add_argument("--codes-file", default="")
    a = ap.parse_args(argv)
    root = Path(a.data).expanduser()
    out_dir = root / "fundamentals"
    end = pd.Timestamp(a.end)
    meta = pd.read_parquet(root / "meta" / "stocks.parquet")
    meta["code"] = meta["code"].astype(str)
    alive = meta["delist_date"].isna() | (pd.to_datetime(meta["delist_date"]) > pd.Timestamp("2026-11-01"))
    jobs, skipped = [], {"up_to_date": 0, "bse_no_file": 0, "not_listed": 0}
    if a.since and a.codes_file:
        cf = json.loads(Path(a.codes_file).read_text("utf-8"))
        redo = sorted(cf["rows"] if isinstance(cf, dict) else cf)
        jobs = [(c, pd.Timestamp(a.since).strftime("%Y-%m-%d")) for c in redo]
    for _, r in (meta[alive] if not jobs else meta.iloc[0:0]).iterrows():
        c = r["code"]
        p = out_dir / f"{c}.parquet"
        if p.exists():
            last = pd.read_parquet(p, columns=["date"])["date"].max()
            if pd.notna(last) and last >= end:
                skipped["up_to_date"] += 1
                continue
            start = (last + pd.Timedelta(days=1)) if pd.notna(last) else pd.Timestamp("2013-11-01")
        else:
            if str(r.get("board", "")) == "bse" or c.startswith(("8", "4", "92")):
                skipped["bse_no_file"] += 1     # baostock 没有北交所；原有数据也没有北交所文件
                continue
            ld = pd.to_datetime(r.get("list_date"))
            if pd.isna(ld) or ld > end:
                skipped["not_listed"] += 1
                continue
            start = max(ld, pd.Timestamp("2013-11-01"))
        jobs.append((c, start.strftime("%Y-%m-%d")))
    print(f"meta {len(meta)}，待取 {len(jobs)}，跳过 {skipped}，{a.workers} 个进程，截止 {end.date()}", flush=True)
    t0 = time.time()
    chunks = [(jobs[i::a.workers], out_dir, end.strftime("%Y-%m-%d"), i) for i in range(a.workers)]
    with mp.get_context("spawn").Pool(a.workers) as pool:
        res = pool.map(worker, chunks)
    done = {k: v for d, _ in res for k, v in d.items()}
    failed = [f for _, fl in res for f in fl]
    rep = {"end": str(end.date()), "todo": len(jobs), "done": len(done), "rows_added": int(sum(done.values())),
           "no_new_rows": sorted(k for k, v in done.items() if v == 0)[:50], "failed": failed, "skipped": skipped,
           "sec": round(time.time() - t0, 1)}
    print(json.dumps(rep, ensure_ascii=False), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
