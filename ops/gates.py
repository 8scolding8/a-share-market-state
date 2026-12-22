"""发布前的检查。每项返回 {name, ok, text}；ok 为 False 就不发布。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .clock import dash
from .settings import Settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 慢的几组测试各跑一份，其余（包括以后新加的）都在最后一份
GROUPS = [["test_lib_recompute.py"], ["test_ops.py"], ["test_mainchart.py", "test_oversold.py", "test_site.py"]]


def _r(name: str, ok: bool, text: str) -> dict:
    return {"name": name, "ok": bool(ok), "text": text}


# ---------------------------------------------------------------- 数据
def not_ready(report: dict, target: str) -> tuple[list[str], list[str]]:
    """采集报告里截止日还没出齐的数据集：（核心的, 其余的）。"""
    core, rest = [], []
    for c in report.get("checks", []):
        if c["level"] == "OK":
            continue
        late = c["what"] == "有交易日没有数据" and target in (c["detail"].get("days") or [])
        late = late or c["what"].startswith("最后一天早于") or c["what"] == "没有数据"
        if late:
            (core if c["level"] == "FAIL" else rest).append(c["dataset"])
    return core, rest


def results(before: Path, after: Path, target: str, chk: dict) -> tuple[list[dict], str]:
    """算出来的结果：截止日对不对、方案用到的指标齐不齐、旧日子改了多少。返回（检查, 旧日子变化的一句话）。"""
    import numpy as np
    import pandas as pd

    out, day = [], pd.Timestamp(dash(target))
    ind, new = pd.read_parquet(after / "indicators.parquet"), pd.read_parquet(after / "daily.parquet")
    lib = pd.read_parquet(after / "lib_values.parquet")
    ends = {"方案指标": ind.index[-1], "市场状态": new.index[-1], "三级指标": lib.index[-1]}
    bad = [f"{k}到 {v.date()}" for k, v in ends.items() if v != day]
    out.append(_r("截止日", not bad, "、".join(bad) or f"都到 {day.date()}"))
    gone = [c for c in ind.columns if pd.isna(ind[c].iloc[-1])]
    out.append(_r("方案用到的指标", not gone, f"截止日缺读数：{'、'.join(gone[:8])}" if gone else f"{len(ind.columns)} 列截止日都有读数"))
    old, olib = pd.read_parquet(before / "daily.parquet"), pd.read_parquet(before / "lib_values.parquet")
    lost = [c for c in olib.columns if c in lib and pd.notna(olib[c].iloc[-1]) and pd.isna(lib[c].iloc[-1])]
    drop = [c for c in olib.columns if c not in lib]
    out.append(_r("三级指标", len(lost) <= chk["max_lost_codes"] and not drop,
                  f"{int(lib.iloc[-1].notna().sum())} 列截止日有读数" + (f"；上次有、这次没有：{'、'.join((lost + drop)[:8])}" if lost or drop else "")))
    idx = old.index.intersection(new.index)
    n = int((old.loc[idx, "cell"].fillna(0) != new.loc[idx, "cell"].fillna(0)).sum())     # 早年没有状态的日子是空值，两边都空算没变
    out.append(_r("旧日子的市场状态", n <= chk["max_changed_states"] and len(idx) == len(old),
                  f"{len(idx)} 天里改了 {n} 天" + ("" if len(idx) == len(old) else f"，还少了 {len(old) - len(idx)} 天")))
    i2, cols = olib.index.intersection(lib.index), [c for c in olib.columns if c in lib]
    a, b = olib.loc[i2, cols].to_numpy("float64"), lib.loc[i2, cols].to_numpy("float64")
    ne = ~np.isclose(a, b, rtol=1e-6, atol=1e-9, equal_nan=True)
    moved = [c for c, k in zip(cols, ne.any(axis=0)) if k]
    note = f"旧日子的市场状态改了 {n} 天；三级指标里 {len(moved)} 列旧值有变化" + (f"（{'、'.join(moved[:6])}{' 等' if len(moved) > 6 else ''}）" if moved else "")
    return out, note


# ---------------------------------------------------------------- 网站
def _no_const(x):
    raise ValueError(f"出现了 {x}，不是合法的 JSON")


def strict(txt: str):
    return json.loads(txt, parse_constant=_no_const)


def js_payload(txt: str):
    """数据脚本（window.X={…}; 或 MSLibD["…"]={…};）里的内容，按严格 JSON 解析（NaN、Infinity 都算错）。"""
    t = txt.strip().removeprefix("window.MSLibD=window.MSLibD||{};")
    m = re.match(r'(?:window\.\w+|MSLibD\["[^"]+"\])=', t)
    if not m:
        raise ValueError("认不出的数据脚本")
    return strict(t[m.end():].removesuffix(";"))


def site(stage: Path, old_sizes: dict[str, int], target: str, chk: dict) -> list[dict]:
    """网站文件：数据都是合法 JSON、截止日对、没有突然变小。old_sizes：线上那份各文件的大小。"""
    docs, out, bad = stage / "docs", [], []
    html = (docs / "index.html").read_text("utf-8")
    for m in re.finditer(r'<script id="([\w-]+)" type="application/json">(.*?)</script>', html, re.S):
        try:
            j = strict(m.group(2))
            if m.group(1) == "hover-data" and j["date"][-1] != dash(target):
                bad.append(f"index.html 的逐日数据只到 {j['date'][-1]}")
        except ValueError as e:
            bad.append(f"index.html 的 {m.group(1)}：{e}")
    for p in [docs / "chart-data.js", docs / "lib-index.js", docs / "oversold-data.js", *sorted((docs / "lib").glob("*.js"))]:
        try:
            js_payload(p.read_text("utf-8"))
        except (OSError, ValueError) as e:
            bad.append(f"{p.name}：{e}")
    out.append(_r("网站数据格式", not bad, "；".join(bad[:5]) or "全部是合法 JSON"))
    out.append(_r("网站截止日", f"截至 {dash(target)}" in html, f"页面写着截至 {dash(target)}" if f"截至 {dash(target)}" in html else "页面上的截止日不对"))
    small = [f for f, n in old_sizes.items() if n > 2000 and (not (stage / f).is_file() or (stage / f).stat().st_size < chk["min_size_ratio"] * n)]
    out.append(_r("网站文件大小", not small, "、".join(small[:5]) + " 比线上小太多" if small else "没有异常变小"))
    return out


def privacy(stage: Path, files: list[str], cfg: Settings) -> dict:
    """要公开的文件里不能有本机路径、用户名和令牌。命中只报文件名，不显示内容。"""
    pats = [rb"[A-Za-z]:\\\\?Users", rb"/home/\w", rb"/c/Users", rb"/Users/\w"]
    me = Path.home().name
    if len(me) >= 4:
        pats.append(re.escape(me.encode()))
    try:
        tok = re.findall(rb"[0-9A-Za-z]{32,}", cfg.token.read_bytes())
    except OSError:
        tok = []
    env = os.environ.get("TUSHARE_TOKEN", "").strip().encode()
    pats += [re.escape(t) for t in [*tok, env] if t]
    rx = re.compile(b"|".join(pats))
    hit = [f for f in files if rx.search((stage / f).read_bytes())]
    return _r("隐私", not hit, "这些文件里有本机信息：" + "、".join(hit[:5]) if hit else f"{len(files)} 个改动文件都干净")


# ---------------------------------------------------------------- 测试
def _run(cmd: list[str], cwd: Path, env: dict, log: Path) -> int:
    with log.open("w", encoding="utf-8") as fh:
        return subprocess.run(cmd, cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).returncode


def tests(stage: Path, cfg: Settings, logdir: Path) -> list[dict]:
    """全部测试分几份同时跑；三级指标状态表先生成，口径对照表和测试一起跑（互不依赖）。"""
    logdir.mkdir(parents=True, exist_ok=True)
    tmp = (logdir / "tmp").resolve()               # 测试的临时文件放在流程自己的目录里，不用系统临时目录
    tmp.mkdir(exist_ok=True)
    env = {**os.environ, **{k: str(tmp) for k in ("TMP", "TEMP", "TMPDIR")}, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(stage),
           "MSTATE_DATA": str(cfg.work.resolve()), "MSTATE_EXTRA": str(cfg.data.resolve())}
    py = [sys.executable.replace("pythonw.exe", "python.exe"), "-X", "utf8"]
    files = sorted(p.name for p in (stage / "tests").glob("test_*.py"))
    groups = [[f for f in g if f in files] for g in GROUPS]
    groups.append([f for f in files if not any(f in g for g in GROUPS)])
    jobs = {}
    old = cfg.data / "reference" / "v03_history.parquet"
    if old.is_file():                              # 最慢的先开始
        jobs["口径对照"] = py + ["-I", "scripts/compare_v03.py", "--data", str(cfg.work.resolve()), "--old", str(old.resolve()), "--out", "docs/口径核对.md"]
    jobs |= {f"测试 {i + 1}": py + ["-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider", f"--basetemp={tmp / str(i + 1)}", *(f"tests/{f}" for f in g)]
             for i, g in enumerate(groups) if g}
    rc = _run(py + ["-I", "scripts/status_table.py", "--data", str(cfg.work.resolve()), "--extra", str(cfg.data.resolve()),
                    "--out", "docs/三级指标数据状态.md"], stage, env, logdir / "状态表.log")
    out = [_r("三级指标状态表", rc == 0, "已更新" if rc == 0 else f"退出码 {rc}")]
    t0 = time.time()

    def one(kv):
        name, cmd = kv
        log = logdir / f"{name}.log"
        rc = _run(cmd, stage, env, log)
        tail = [x for x in log.read_text("utf-8", "replace").splitlines() if x.strip()][-1:]
        return _r(name, rc == 0, (tail[0][:160] if tail else "没有输出") if name.startswith("测试") else ("已更新" if rc == 0 else f"退出码 {rc}"))

    with ThreadPoolExecutor(max(1, int(cfg["checks"]["test_jobs"]))) as ex:
        out += list(ex.map(one, jobs.items()))
    out[-1]["secs"] = round(time.time() - t0, 1)
    shutil.rmtree(tmp, ignore_errors=True)
    return out
