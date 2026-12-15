"""一条命令把看板数据更新到最新（用户 12-14：采集换 tushare、只算新增的几天）。

顺序（任一步失败就停，后面不跑）：
  1. collect  tushare 原始层增量采集 + 完整性校验（ashare-timing-collect）；校验不通过退出码 2，停下
  2. supp     可选：tushare 没有的补充来源（中证全指 PE、中证全指股息率、10 年国债），调旧采集任务（--supp-tasks）
  3. iv       期权 IV：iFinD 文件以后的日子用 tushare 期权收盘价反推（scripts/build_iv_ts.py，只读原始层）
  4. build    原始层 → 工作数据（默认只重建最后 40 个交易日）
  5. libextra 指标库要的、tushare 没有的公开数据（scripts/fetch_lib.py：12-16 起只剩中证风格指数；--skip-libextra 跳过）
  6. lib      三级指标库（默认 --incremental；bootstrap 距上次超过 7 天才做）
  7. run      方案 v3.1 状态、评估、网站（默认 --incremental）
--full：build、lib、run 都整段重算（每周一次兜底；改了公式、参数、数据源时必须用）。

目录默认由环境变量 ASHARE_DATA_DIR（qe/data）推出，也可逐个指定：
  --raw   <D>/p2-raw                    原始层
  --data  <D>/a-share-market-state-ts   工作数据（lib、run 的 --data）
  --supp  <D>/a-share-market-state      补充来源（build 原样复制 tushare 没有的序列、日线）
  --extra <D>                           指标库补抓数据（lib 的 --extra）
token：环境变量 TUSHARE_TOKEN（或 --token-file，交给 collect）。

用法（在仓库根目录）：
  python -X utf8 scripts/update.py --log <本次日志目录> [--end YYYYMMDD] [--full] [--skip-collect] [--docs <网站目录>]
每步的输出写到 <日志目录>/<步骤>.log，耗时和退出码（Windows 上另有每步进程的内存峰值、CPU 时间）写到 <日志目录>/update.json，
并追加一行到 <工作数据>/derived/update_log.jsonl。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# 旧采集任务里 tushare 没有、仍要从原来源取的（P1 第二版结论 + 12-14 换源对账）。
# 12-15 提速只留看板读得到的（mstate 里 series_pit / series_raw / bars 的全部调用逐个对过）：
#   csi_pe        中证全指滚动市盈率（MS-29-01 股债利差、PE_CSI）；同时更新旧任务交易日历用的 bars/000985，必须排第一
#   csindex_value 中证全指股息率（MS-32-01 的退路；接口只给最近 20 天，断几天就补不回来，所以每天取）
#   bond_yields   10 年国债（MS-29-01、MS-32-01；tushare yc_cb 要单独开通，P1 定用东方财富）
# 12-16 起不再跑（用户 12-16 定「全部用 tushare」，看板删掉 P0-1 最新版没有的指标）：
#   hsgt_south（南向 MS-21-02，P0-1 12-16 版删除）；insider（增减持 MS-23-01 改由 build 读 tushare stk_holdertrade）
# 不再每天跑：csindex_indices 的其余 17 个指数、tx_indices（腾讯日线）、futures（新浪期指）、sse_options（交易所期权统计）
# ——看板这几样都改读 tushare 原始层或 scripts/fetch_lib.py，补充来源里的旧文件没人读；
# hsgt 的北向（2024-08-16 停更）；legulegu（12-08 起报错，它的序列只是退路，看板读数不用）；
# new_funds（新发基金 MS-20-01，P0-1 12-15 版删除，用户 12-15 定）。
SUPP_TASKS = ["csi_pe", "csindex_value", "bond_yields"]
# scripts/fetch_lib.py 里 tushare 没有的（hs300、cffex 12-14 起由原始层的 index_weight、fut_daily 提供，不再跑；
# sw_style 申万大类风格 12-15 起不再跑：MS-35-02/11 改由申万一级行业拼板块，用户 12-15 定；
# opt_sse、opt_szse 交易所期权统计和 sw_clf 申万官网行业归属 12-16 起不再跑：持仓量 PCR 改用 tushare opt_daily、
# 行业归属改用 tushare index_member_all，用户 12-16 定「全部用 tushare」）
LIBEXTRA_STAGES = ["csi_style"]
# 申万一级日报（申万官网，约 230 秒）只用来补 tushare sw_daily 的缺口，12-14 换源后一格都没补（lib_meta.json 的 sw_l1_fill）；
# 12-15 起只在 --full 时跑，12-16 起不再跑（用户 12-16 定「全部用 tushare」；补充数据目录里的旧文件留着，仍是 0 格）
LIBEXTRA_FULL_ONLY: list[str] = []


def _usage(p: subprocess.Popen) -> dict:
    """Windows：这一步进程（不含它再起的子进程）的内存峰值和 CPU 时间，进程结束后从进程句柄读；其他系统返回空。"""
    if os.name != "nt":
        return {}
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + \
                   [(f, ctypes.c_size_t) for f in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                   "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                   "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    k32 = ctypes.WinDLL("kernel32")
    k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    h = wintypes.HANDLE(int(p._handle))
    out = {}
    try:
        m = PMC()
        m.cb = ctypes.sizeof(PMC)
        if k32.K32GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
            out["peak_mb"] = round(m.PeakWorkingSetSize / 2 ** 20)
        ft = [wintypes.FILETIME() for _ in range(4)]
        if k32.GetProcessTimes(h, *[ctypes.byref(f) for f in ft]):
            out["cpu_s"] = round(sum((f.dwHighDateTime << 32 | f.dwLowDateTime) for f in ft[2:]) / 1e7, 1)
    except (OSError, AttributeError, ValueError):
        pass
    return out


def _step(name: str, cmd: list[str], logdir: Path, env: dict, rec: list) -> int:
    t0 = time.time()
    with (logdir / f"{name}.log").open("w", encoding="utf-8") as fh:
        p = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=fh, stderr=subprocess.STDOUT)
        p.wait()
    secs = round(time.time() - t0, 1)
    u = _usage(p)
    rec.append({"step": name, "exit": p.returncode, "secs": secs, **u})
    res = f"，内存峰值 {u['peak_mb']:,} MB、CPU {u['cpu_s']} 秒" if "peak_mb" in u and "cpu_s" in u else ""
    print(f"{time.strftime('%H:%M:%S')} {name}: 退出码 {p.returncode}，{secs} 秒{res}（日志 {logdir / (name + '.log')}）", flush=True)
    return p.returncode


def _last_full(data: Path) -> str | None:
    p = data / "derived" / "update_log.jsonl"
    if not p.is_file():
        return None
    last = None
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("full") and r.get("ok"):
            last = r.get("date")
    return last


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", required=True, help="本次日志目录（每次新建）")
    ap.add_argument("--end", help="截止日 YYYYMMDD（默认：collect 自动定；--skip-collect 时取原始层日线最后一天）")
    ap.add_argument("--full", action="store_true", help="build、lib、run 都整段重算")
    ap.add_argument("--skip-collect", action="store_true", help="不采集，直接用原始层现有的数")
    ap.add_argument("--skip-libextra", action="store_true", help="不跑 fetch_lib（中证风格指数）")
    ap.add_argument("--supp-tasks", nargs="?", const="default", help="先跑旧采集任务更新补充来源；给旧系统 v0.3 目录（环境变量 ASHARE_V03_DIR 也行）")
    ap.add_argument("--raw")
    ap.add_argument("--data")
    ap.add_argument("--supp")
    ap.add_argument("--extra")
    ap.add_argument("--docs", help="网站输出目录（默认仓库的 docs/）")
    ap.add_argument("--token-file", help="tushare token 文件（没有环境变量 TUSHARE_TOKEN 时）")
    a = ap.parse_args()

    root = os.environ.get("ASHARE_DATA_DIR")
    need = [k for k in ("raw", "data", "supp", "extra") if getattr(a, k) is None]
    if need and not root:
        raise SystemExit(f"没有设 ASHARE_DATA_DIR，也没有给 {', '.join('--' + k for k in need)}")
    D = Path(root) if root else None
    raw = Path(a.raw) if a.raw else D / "p2-raw"
    data = Path(a.data) if a.data else D / "a-share-market-state-ts"
    supp = Path(a.supp) if a.supp else D / "a-share-market-state"
    extra = Path(a.extra) if a.extra else D
    logdir = Path(a.log)
    logdir.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ, PYTHONUTF8="1")
    py = [sys.executable, "-X", "utf8"]
    rec: list[dict] = []
    t0 = time.time()
    lf = _last_full(data)
    if not a.full and lf and (dt.date.today() - dt.date.fromisoformat(lf)).days > 7:
        print(f"提醒：上次整段重算是 {lf}，超过 7 天了，这周找时间跑一次 --full。", flush=True)

    end = a.end
    if not a.skip_collect:
        cmd = py + ["-m", "mstate", "collect", "--raw", str(raw), "--log", str(logdir / "collect")]
        if end:
            cmd += ["--end", end]
        if a.token_file:
            cmd += ["--token-file", a.token_file]
        if _step("collect", cmd, logdir, env, rec) != 0:
            return _finish(logdir, data, rec, t0, a.full, False, "采集失败或完整性校验不通过，看 collect/report.json")
        end = end or json.loads((logdir / "collect" / "report.json").read_text(encoding="utf-8"))["end"]
    if a.supp_tasks:
        v03 = a.supp_tasks if a.supp_tasks != "default" else os.environ.get("ASHARE_V03_DIR")
        if not v03:
            return _finish(logdir, data, rec, t0, a.full, False, "--supp-tasks 要给旧系统 v0.3 目录（或设 ASHARE_V03_DIR）")
        if not end:
            return _finish(logdir, data, rec, t0, a.full, False, "--supp-tasks 需要截止日：给 --end，或先采集")
        cut = f"{end[:4]}-{end[4:6]}-{end[6:]}"
        if _step("supp", py + ["-I", str(REPO / "scripts" / "update_collect.py"), str(supp), v03, cut] + SUPP_TASKS, logdir, env, rec) != 0:
            return _finish(logdir, data, rec, t0, a.full, False, "补充来源采集失败（看 supp.log）")
        bad = []
        for ln in (logdir / "supp.log").read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("JOB "):
                _, name, js = ln.split(" ", 2)
                try:
                    if not json.loads(js).get("ok"):
                        bad.append(name)
                except ValueError:
                    bad.append(name)
        if bad:   # 单个任务失败 update_collect.py 不改退出码；这里不停，只记下来，对应序列停在旧日子
            print("提醒：补充来源有任务失败：" + "、".join(bad) + "（看 supp.log）", flush=True)
            rec[-1]["failed_jobs"] = bad

    # 期权 IV：用户的 iFinD 文件到哪天用到哪天，之后用 tushare 期权收盘价反推（用户 12-14 定；只读原始层，不联网）
    if (extra / "iv-user" / "user_contracts.parquet").is_file():
        cmd = py + ["-I", str(REPO / "scripts" / "build_iv_ts.py"), "--qe", str(extra.parent), "--src", str(raw / "tushare"),
                    "--out", str(extra / "iv-ts")]
        if end:
            cmd += ["--end", f"{end[:4]}-{end[4:6]}-{end[6:]}"]
        if _step("iv", cmd, logdir, env, rec) != 0:
            return _finish(logdir, data, rec, t0, a.full, False, "IV 反推停下（接缝以后 ETF 又除息了？看 iv.log），先请用户更新 iFinD 文件")

    cmd = py + ["-m", "mstate", "build", "--raw", str(raw / "tushare"), "--out", str(data), "--supp", str(supp)]
    if end:
        cmd += ["--end", end]
    if a.full:
        cmd += ["--full"]
    if _step("build", cmd, logdir, env, rec) != 0:
        return _finish(logdir, data, rec, t0, a.full, False, "build 失败")

    # 指标库要的、tushare 没有的公开数据（交易所期权统计、中证风格指数、申万行业归属）；只补新日子，不覆盖旧的
    if not a.skip_libextra:
        if not end:
            return _finish(logdir, data, rec, t0, a.full, False, "libextra 需要截止日：给 --end，或先采集")
        cmd = py + ["-I", str(REPO / "scripts" / "fetch_lib.py"), "--data", str(data), "--out", str(extra / "lib-extra"),
                    "--end", f"{end[:4]}-{end[4:6]}-{end[6:]}", "--stage"] + LIBEXTRA_STAGES + (LIBEXTRA_FULL_ONLY if a.full else [])
        if _step("libextra", cmd, logdir, env, rec) != 0:
            return _finish(logdir, data, rec, t0, a.full, False, "补充数据采集失败（看 libextra.log）")
        bad = [ln for ln in (logdir / "libextra.log").read_text(encoding="utf-8", errors="replace").splitlines()
               if ln.startswith("STAGE") and "FAIL" in ln]
        if bad:   # fetch_lib 单个阶段失败不改退出码；这里不停，只记下来，看板对应指标会停在旧日子
            print("提醒：补充数据有阶段失败：" + "；".join(bad), flush=True)
            rec[-1]["failed_stages"] = bad

    lib_end = f"{end[:4]}-{end[4:6]}-{end[6:]}" if end else None
    cmd = py + ["-m", "mstate", "lib", "--data", str(data), "--extra", str(extra)] + ([] if a.full else ["--incremental"])
    if lib_end:
        cmd += ["--end", lib_end]
    if _step("lib", cmd, logdir, env, rec) != 0:
        return _finish(logdir, data, rec, t0, a.full, False, "指标库失败（增量报列不同时用 --full）")

    cmd = py + ["-m", "mstate", "run", "--data", str(data)] + ([] if a.full else ["--incremental"])
    if lib_end:
        cmd += ["--end", lib_end]
    if a.docs:
        cmd += ["--docs", a.docs]
    if _step("run", cmd, logdir, env, rec) != 0:
        return _finish(logdir, data, rec, t0, a.full, False, "run 失败（增量报列不同时用 --full）")
    return _finish(logdir, data, rec, t0, a.full, True, "完成", end)


def _finish(logdir: Path, data: Path, rec: list, t0: float, full: bool, ok: bool, msg: str, end: str | None = None) -> int:
    out = {"date": dt.date.today().isoformat(), "end": end, "full": full, "ok": ok, "msg": msg,
           "secs": round(time.time() - t0, 1), "steps": rec}
    (logdir / "update.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    if (data / "derived").is_dir():
        with (data / "derived" / "update_log.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    print(f"{msg}；共 {out['secs']} 秒", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
