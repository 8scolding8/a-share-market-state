"""从 baostock 补个股日度 ST 标记、市盈率（TTM）、市净率（MRQ）、交易状态。

用法：python -I scripts/fetch_fundamentals.py --data ~/data/a-share-market-state [--workers 2] [--pause 0.5] [--start 2013-11-01] [--end YYYY-MM-DD]

- 股票列表取数据目录里的 meta/stocks.parquet（含已退市）。
- 每只股票写一个 fundamentals/{code}.parquet：date, is_st, pe_ttm, pb_mrq, trading。
- 可续跑：已有文件且最后日期不早于 end 前 7 天的跳过。
- 每个进程各自登录 baostock（匿名登录，不需要账号）。服务器会断开过多或空闲的连接，
  客户端此时会空转，所以每个请求限时 60 秒，超时重新登录。
"""
from __future__ import annotations

import argparse
import contextlib
import io
import multiprocessing as mp
import signal
import sys
import time
from pathlib import Path

import pandas as pd

FIELDS = "date,isST,peTTM,pbMRQ,tradestatus"


def bs_code(code: str) -> str:
    return ("sh." if code.startswith("6") else "sz.") + code


def _num(s):
    return pd.to_numeric(s, errors="coerce")


def fetch_one(bs, code: str, start: str, end: str) -> pd.DataFrame:
    rs = bs.query_history_k_data_plus(bs_code(code), FIELDS, start_date=start, end_date=end, frequency="d", adjustflag="3")
    if rs.error_code != "0":
        raise RuntimeError(f"{code}: {rs.error_code} {rs.error_msg}")
    rows = []
    while rs.next():
        rows.append(rs.get_row_data())
    df = pd.DataFrame(rows, columns=FIELDS.split(","))
    out = pd.DataFrame({
        "date": pd.to_datetime(df["date"]),
        "is_st": _num(df["isST"]).astype("float32"),
        "pe_ttm": _num(df["peTTM"]).astype("float64"),
        "pb_mrq": _num(df["pbMRQ"]).astype("float64"),
        "trading": _num(df["tradestatus"]).astype("float32"),
    })
    return out


class Timeout(BaseException):  # baostock 内部会吞掉 Exception，必须用 BaseException 才能跳出
    pass


def _alarm(signum, frame):
    raise Timeout("请求超时")


def _patch_send_msg():
    """baostock 的 send_msg 在服务器关闭连接后会一直 recv 到空字节、死循环。
    换成连接关闭就报错、单次读最多等 30 秒的版本（逻辑与原函数相同）。"""
    import zlib
    import baostock.common.contants as cons
    import baostock.util.socketutil as su

    def send_msg(msg):
        s = getattr(su.context, "default_socket", None)
        if s is None:
            raise ConnectionError("未登录")
        s.settimeout(30)
        s.send(bytes(msg + "\n", encoding="utf-8"))
        receive = b""
        while True:
            chunk = s.recv(8192)
            if not chunk:
                raise ConnectionError("服务器已断开连接")
            receive += chunk
            if receive[-13:] == b"<![CDATA[]]>\n":
                break
        head_str = bytes.decode(receive[0:cons.MESSAGE_HEADER_LENGTH])
        head_arr = head_str.split(cons.MESSAGE_SPLIT)
        if head_arr[1] in cons.COMPRESSED_MESSAGE_TYPE_TUPLE:
            n = int(head_arr[2])
            return head_str + bytes.decode(zlib.decompress(receive[cons.MESSAGE_HEADER_LENGTH:cons.MESSAGE_HEADER_LENGTH + n]))
        return bytes.decode(receive)

    su.send_msg = send_msg


def _relogin(bs):
    """关掉旧连接（不发 logout，旧连接可能已断）后限时重新登录。登录时打印的提示丢掉。"""
    import baostock.util.socketutil as su
    old = getattr(su.context, "default_socket", None)
    if old is not None:
        try:
            old.close()
        except OSError:
            pass
    with contextlib.redirect_stdout(io.StringIO()):
        signal.alarm(30)
        try:
            lg = bs.login()
        finally:
            signal.alarm(0)
    if getattr(lg, "error_code", "1") != "0":
        raise ConnectionError(f"登录失败：{getattr(lg, 'error_msg', '')}")


def worker(args):
    codes, out_dir, start, end, wid, pause = args
    import baostock as bs
    _patch_send_msg()
    signal.signal(signal.SIGALRM, _alarm)
    try:
        _relogin(bs)
    except BaseException:  # noqa: BLE001
        pass
    failed = []
    t0 = time.time()
    for i, code in enumerate(codes):
        for attempt in range(8):
            try:
                signal.alarm(90)  # 每只股票限时 90 秒
                try:
                    df = fetch_one(bs, code, start, end)
                finally:
                    signal.alarm(0)
                df.to_parquet(out_dir / f"{code}.parquet", index=False)
                time.sleep(pause)  # 放慢节奏，避免被服务器限流
                break
            except (Exception, Timeout) as e:  # noqa: BLE001  （Timeout 不是 Exception 的子类）
                if attempt == 7:
                    failed.append((code, str(e)[:200]))
                else:
                    wait = min(300, 10 * 2 ** attempt)  # 被限流时退避：10、20、40 … 最长 5 分钟
                    print(f"[w{wid}] {code} 第 {attempt + 1} 次失败（{str(e)[:60]}），{wait}s 后重连", flush=True)
                    time.sleep(wait)
                    try:
                        _relogin(bs)
                    except BaseException:  # noqa: BLE001
                        pass
        if (i + 1) % 100 == 0:
            print(f"[w{wid}] {i + 1}/{len(codes)} {time.time() - t0:.0f}s failed={len(failed)}", flush=True)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            bs.logout()
    except BaseException:  # noqa: BLE001
        pass
    return failed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--pause", type=float, default=0.5, help="每只股票之间停顿秒数")
    ap.add_argument("--start", default="2013-11-01")
    ap.add_argument("--end", default=pd.Timestamp.today().strftime("%Y-%m-%d"))
    a = ap.parse_args(argv)
    root = Path(a.data).expanduser()
    out_dir = root / "fundamentals"
    out_dir.mkdir(exist_ok=True)
    meta = pd.read_parquet(root / "meta" / "stocks.parquet")
    codes = sorted(meta["code"].astype(str))
    cutoff = pd.Timestamp(a.end) - pd.Timedelta(days=7)
    todo = []
    for c in codes:
        p = out_dir / f"{c}.parquet"
        if p.exists():
            try:
                last = pd.read_parquet(p, columns=["date"])["date"].max()
            except Exception:  # noqa: BLE001
                last = None
            delisted = pd.notna(meta.loc[meta["code"] == c, "delist_date"]).any()
            if last is not None and (last >= cutoff or delisted):
                continue
        todo.append(c)
    print(f"共 {len(codes)} 只，待取 {len(todo)} 只，{a.workers} 个进程", flush=True)
    chunks = [(todo[i::a.workers], out_dir, a.start, a.end, i, a.pause) for i in range(a.workers)]
    with mp.get_context("spawn").Pool(a.workers) as pool:
        res = pool.map(worker, chunks)
    failed = [f for r in res for f in r]
    pd.DataFrame(failed, columns=["code", "error"]).to_csv(out_dir.parent / "meta" / "fundamentals_failed.csv", index=False)
    print(f"完成，失败 {len(failed)} 只", flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
