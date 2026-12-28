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

from . import repo
from .clock import dash
from .settings import Settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# 慢的几组测试各跑一份，其余（包括以后新加的）都在最后一份
GROUPS = [["test_lib_recompute.py"], ["test_mainchart.py", "test_oversold.py", "test_site.py"]]
SKIP = {"test_ops.py"}          # 流程自己的测试只查代码，和当天的数据无关，改代码时跑
LIMIT = 3600                    # 每一份测试、每张表最多跑这么久（正常几分钟）：卡住不结束的话，后面几档都跑不了


def _r(name: str, ok: bool, text: str) -> dict:
    return {"name": name, "ok": bool(ok), "text": text}


# ---------------------------------------------------------------- 数据
def not_ready(report: dict, target: str) -> tuple[list[str], list[str]]:
    """采集报告里目标日还没出齐的数据集：（核心的, 其余的）。整天没有、核心数据只出了一部分都算没出齐。
    平常就会发生的不算：期权合约到期后行数自然减少；个别 ETF 停牌、退市没有当天的数（两成以上的代码都没有才算）。"""
    from mstate.collect.specs import SPECS
    vital = {s.name for s in SPECS if s.core}
    core, rest = [], []
    for c in report.get("checks", []):
        if c["level"] == "OK":
            continue
        days = c["detail"].get("days") or []
        late = c["what"] in ("有交易日没有数据", "没有数据") and (target in days or not days)
        late = late or (c["what"].startswith("行数比前") and target in days and c["dataset"] in vital)
        if c["what"].startswith("最后一天早于"):
            n, total = c["detail"].get("n", 1), c["detail"].get("total", 1)
            late = c["level"] == "FAIL" or c["dataset"] in vital or n >= 0.2 * total
        if late:
            (core if c["dataset"] in vital else rest).append(c["dataset"])
    return sorted(set(core)), sorted(set(rest))


def baseline(derived: Path) -> dict:
    """发布过的结果留个底：每天的市场状态、截止日有读数的三级指标。"""
    import pandas as pd
    cell = pd.read_parquet(derived / "daily.parquet", columns=["cell"])["cell"].dropna()
    lib = pd.read_parquet(derived / "lib_values.parquet")
    return {"cells": {str(d.date()): int(v) for d, v in cell.items()}, "codes": [c for c in lib.columns if pd.notna(lib[c].iloc[-1])]}


def extend(ref: dict, new: dict) -> dict:
    """发布后更新底子：只加新日子、新指标，旧日子保持第一次发布时的状态。每次少量改动因此会累计起来，不会一点点漂走。"""
    return {**ref, "cells": {**new["cells"], **ref["cells"]}, "codes": sorted(set(ref["codes"]) | set(new["codes"]))}


def results(ref: dict, before: Path, after: Path, days: list[str], target: str, chk: dict) -> tuple[list[dict], dict]:
    """算出来的结果能不能发布。ref：发布过的底子；before：这次运行之前的结果；days：这次新增的交易日（YYYYMMDD）。
    返回（检查, {note: 旧日子变化的一句话, lost: 截止日少了哪些三级指标}）。"""
    import numpy as np
    import pandas as pd

    out, day = [], pd.Timestamp(dash(target))
    ind = pd.read_parquet(after / "indicators.parquet").select_dtypes("number").astype("float64")
    new, lib = pd.read_parquet(after / "daily.parquet"), pd.read_parquet(after / "lib_values.parquet")
    ends = {"方案指标": ind.index[-1], "市场状态": new.index[-1], "三级指标": lib.index[-1]}
    bad = [f"{k}到 {v.date()}" for k, v in ends.items() if v != day]
    out.append(_r("截止日", not bad, "、".join(bad) or f"都到 {day.date()}"))

    # 新增的每一天都要有，方案用到的指标和当天的市场状态都不能空（漏了几天一次补齐时，中间的日子也查）
    want = pd.DatetimeIndex([pd.Timestamp(dash(d)) for d in days] or [day])
    hole = [str(d.date()) for d in want if d not in ind.index or d not in new.index or d not in lib.index]
    out.append(_r("新增的交易日", not hole, "缺 " + "、".join(hole[:5]) if hole else f"{len(want)} 天都有"))
    fresh = ind.reindex(want.intersection(ind.index))
    gone = [f"{c}（{d.date()}）" for d, row in fresh.iterrows() for c in ind.columns if not np.isfinite(row[c])]
    gone += [f"市场状态（{d.date()}）" for d in want.intersection(new.index) if pd.isna(new.at[d, "cell"])]
    out.append(_r("方案用到的指标", not gone, f"缺读数：{'、'.join(gone[:6])}{' 等' if len(gone) > 6 else ''}" if gone else f"{len(ind.columns)} 列都有读数"))

    # 离谱的数：超出全部历史范围 3 倍以上（单位错、放大千倍一类；真实的极端行情到不了，近 1000 天实测 0 次）
    def wild(x: pd.DataFrame) -> list[str]:
        x = x.select_dtypes("number").astype("float64").replace([np.inf, -np.inf], np.nan)
        h, f = x.loc[x.index < want[0]], x.reindex(want.intersection(x.index))
        lo, hi = h.min(), h.max()
        sp = hi - lo
        hit = ((f > hi + 3 * sp) | (f < lo - 3 * sp)) & (sp > 0) & (h.notna().sum() >= chk.get("min_history", 250))
        return [c for c in x.columns if hit[c].any()]
    odd, odd_lib = wild(ind), wild(lib)
    r = ind["WA"].pct_change(fill_method=None).reindex(want).abs().max() if "WA" in ind else 0.0
    if r > 0.12:
        odd.append(f"加权全A 单日涨跌 {r:.0%}")
    out.append(_r("数值合理", not odd and len(odd_lib) <= chk["max_lost_codes"], "没有离谱的数" if not odd + odd_lib else "远超历史范围：" + "、".join((odd + odd_lib)[:6])))

    lost = [c for c in ref["codes"] if c not in chk.get("optional_codes", []) and (c not in lib or pd.isna(lib[c].iloc[-1]))]
    out.append(_r("三级指标", len(lost) <= chk["max_lost_codes"],
                  f"{int(lib.iloc[-1].notna().sum())} 列截止日有读数" + (f"；以前有、现在没有：{'、'.join(lost[:8])}" if lost else "")))
    cell = {str(d.date()): (None if pd.isna(v) else int(v)) for d, v in new["cell"].items()}
    n = sum(cell.get(d) != v for d, v in ref["cells"].items())
    out.append(_r("旧日子的市场状态", n <= chk["max_changed_states"], f"发布过的 {len(ref['cells'])} 天里改了 {n} 天"))

    old = pd.read_parquet(before / "lib_values.parquet")
    ix, cols = old.index.intersection(lib.index), [c for c in old.columns if c in lib]
    ne = ~np.isclose(old.loc[ix, cols].to_numpy("float64"), lib.loc[ix, cols].to_numpy("float64"), rtol=1e-6, atol=1e-9, equal_nan=True)
    moved = [c for c, k in zip(cols, ne.any(axis=0)) if k]
    note = f"旧日子的市场状态改了 {n} 天；三级指标里 {len(moved)} 列旧值有变化" + (f"（{'、'.join(moved[:6])}{' 等' if len(moved) > 6 else ''}）" if moved else "")
    return out, {"note": note, "lost": lost}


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
    """网站文件：数据都是合法 JSON，每一份都到截止日，没有突然变小。old_sizes：线上那份各文件的大小。"""
    docs, out, bad, late, day = stage / "docs", [], [], [], dash(target)
    html = (docs / "index.html").read_text("utf-8")
    box, js = {}, {}
    for m in re.finditer(r'<script id="([\w-]+)" type="application/json">(.*?)</script>', html, re.S):
        try:
            box[m.group(1)] = strict(m.group(2))
        except ValueError as e:
            bad.append(f"index.html 的 {m.group(1)}：{e}")
    for p in [docs / "chart-data.js", docs / "home-data.js", docs / "lib-index.js", docs / "oversold-data.js", *sorted((docs / "lib").glob("*.js"))]:
        try:
            js[p.name] = js_payload(p.read_text("utf-8"))
        except (OSError, ValueError) as e:
            bad.append(f"{p.name}：{e}")
    out.append(_r("网站数据格式", not bad, "；".join(bad[:5]) or "全部是合法 JSON"))
    if f"截至 {day}" not in html:
        late.append("页面上写的截止日")
    dates = box.get("hover-data", {}).get("date") or [""]
    if dates[-1] != day:
        late.append("逐日数据")
    if js.get("lib-index.js", {}).get("asof") != day or (js.get("_base.js", {}).get("cal") or [""])[-1] != day:
        late.append("三级指标数据")
    if (js.get("oversold-data.js", {}).get("dates") or [""])[-1] != day:
        late.append("超跌分级数据")
    if (js.get("home-data.js", {}).get("days") or [{}])[-1].get("d") != day:
        late.append("首页日带")
    if (box.get("update-data") or {}).get("to", day) != day:
        late.append("更新记录")
    if len(js.get("chart-data.js", {}).get("tl", {}).get("c", [])) != len(dates):
        late.append("交互图数据（天数和逐日数据对不上）")
    out.append(_r("网站截止日", not late, f"没到 {day}：" + "、".join(late) if late else f"每一份都到 {day}"))
    small = [f for f, n in old_sizes.items() if n > 2000 and (not (stage / f).is_file() or (stage / f).stat().st_size < chk["min_size_ratio"] * n)]
    out.append(_r("网站文件大小", not small, "、".join(small[:5]) + " 比线上小太多" if small else "没有异常变小"))
    return out


def privacy(stage: Path, files: list[str], cfg: Settings) -> dict:
    """要公开的文件里不能有本机路径、用户名和令牌。命中只报文件名，不显示内容。"""
    pats = [rb"\b[A-Za-z]:(?:\\{1,2}|/)[A-Za-z0-9_\xe4-\xe9]", rb"/(?:home|root|Users|mnt/[a-z]|c/Users)/", rb"[\w.+-]+@(?!users\.noreply)[\w-]+\.[A-Za-z]{2,}"]
    me = Path.home().name
    if len(me) >= 4:
        pats.append(re.escape(me.encode()))
    try:
        tok = re.findall(rb"[0-9A-Za-z]{32,}", cfg.token.read_bytes())
    except OSError:
        tok = []
    env = os.environ.get("TUSHARE_TOKEN", "").strip().encode()
    pats += [re.escape(t) for t in [*tok, env] if t]
    rx, plain = re.compile(b"|".join(pats)), re.compile(b"|".join(pats[3:]) or b"(?!)")      # 图片、字体是随机字节，只查用户名和令牌原文
    binary = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2")
    hit = [f for f in files if (plain if f.lower().endswith(binary) else rx).search((stage / f).read_bytes())]
    return _r("隐私", not hit, "这些文件里有本机信息：" + "、".join(hit[:5]) if hit else f"{len(files)} 个改动文件都干净")


# ---------------------------------------------------------------- 测试
def _run(cmd: list[str], cwd: Path, env: dict, log: Path) -> int:
    with log.open("w", encoding="utf-8") as fh:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
        return repo.wait(p, LIMIT)


def tests(stage: Path, cfg: Settings, logdir: Path, least: int = 1) -> list[dict]:
    """全部测试分几份同时跑；三级指标状态表先生成，口径对照表和测试一起跑（互不依赖）。
    least：至少要有这么多项真的跑过。数据目录没认对时测试会整批跳过，退出码照样是 0。"""
    logdir.mkdir(parents=True, exist_ok=True)
    tmp = (logdir / "tmp").resolve()               # 测试的临时文件放在流程自己的目录里，不用系统临时目录
    tmp.mkdir(exist_ok=True)
    env = {**os.environ, **{k: str(tmp) for k in ("TMP", "TEMP", "TMPDIR")}, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(stage),
           "MSTATE_DATA": str(cfg.work.resolve()), "MSTATE_EXTRA": str(cfg.data.resolve())}
    py = [sys.executable.replace("pythonw.exe", "python.exe"), "-X", "utf8"]
    files = sorted(p.name for p in (stage / "tests").glob("test_*.py"))
    groups = [[f for f in g if f in files] for g in GROUPS]
    groups.append([f for f in files if f not in SKIP and not any(f in g for g in GROUPS)])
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
        if rc == repo.TIMED_OUT:
            return _r(name, False, f"超过 {LIMIT / 60:.0f} 分钟没跑完，已结束")
        tail = [x for x in log.read_text("utf-8", "replace").splitlines() if x.strip()][-1:]
        return _r(name, rc == 0, (tail[0][:160] if tail else "没有输出") if name.startswith("测试") else ("已更新" if rc == 0 else f"退出码 {rc}"))

    with ThreadPoolExecutor(max(1, int(cfg["checks"]["test_jobs"]))) as ex:
        out += list(ex.map(one, jobs.items()))
    out[-1]["secs"] = round(time.time() - t0, 1)
    if "口径对照" not in jobs:
        out.append(_r("口径对照", True, "没有旧系统的历史结果（data/reference/），这张表没更新"))
    n = sum(int(m[1]) for c in out if c["name"].startswith("测试") and (m := re.search(r"(\d+) passed", c["text"])))
    out.append({**_r("跑过的测试", n >= least, f"{n} 项" + ("" if n >= least else f"，少于应有的 {least} 项")), "passed": n})
    shutil.rmtree(tmp, ignore_errors=True)
    return out
