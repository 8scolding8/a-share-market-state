"""跑一次每日流程：抓数据 → 算 → 更新网站 → 检查 → 提交 → 推送。

  1. 定目标交易日：北京时间过了 18:00 取今天，否则取上一个交易日。网站已经到这一天就什么都不做。
     关机或休市漏掉的交易日不用单独处理：采集和计算都是「从已有的最后一天补到目标日」，一次补齐。
  2. 从当前提交取一份临时副本，网站先生成在副本里；检查不过，线上和仓库都不动。
  3. 采集（mstate collect）。当天的数据没出齐就停下，返回 WAIT，下一档再试。
  4. 计算（scripts/update.py）。平时只算新增的几天，满 7 天整段重算一次。
  5. 检查（ops/gates.py）。增量算完没过，就自动整段重算再查一遍：tushare 改了较早的历史时会这样（12-21 遇到过）。
  6. 全过才提交；push = here 时接着推送并核对线上，push = other 时留给另一台机器推送。

退出码：0 做完或没有新数据，3 等数据，1 要人处理。
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import clock, gates, repo
from .settings import Settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PUBLISHED = ("daily.parquet", "lib_values.parquet")     # 每次发布后留一份，下次拿来比旧日子变没变
SMALL = ("a-share-market-state/series", "a-share-market-state/bars", "lib-extra", "iv-ts")     # 跑之前整份备份的小目录


class Wait(Exception):
    """数据还没出齐，下一档再试。"""


class Human(Exception):
    """要人处理。"""


def alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return code.value == 259                       # STILL_ACTIVE


@contextlib.contextmanager
def lock(cfg: Settings):
    """同一时间只跑一个。锁里记进程号；进程已经不在了，或锁超过 8 小时，就当作上次中断留下的。"""
    cfg.runtime.mkdir(parents=True, exist_ok=True)
    p = cfg.runtime / "daily.lock"
    for _ in range(2):
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                pid, age = int(p.read_text("utf-8") or 0), time.time() - p.stat().st_mtime
            except (OSError, ValueError):
                pid, age = 0, 0.0
            if (pid and not alive(pid)) or age > 8 * 3600:
                p.unlink(missing_ok=True)
                continue
            raise Wait("上一次还在跑") from None
    else:
        raise Wait("上一次还在跑")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(str(os.getpid()))
    try:
        yield
    finally:
        p.unlink(missing_ok=True)


def _write(p: Path, txt: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(txt, "utf-8")
    os.replace(tmp, p)


class Run:
    """一次运行：日志目录、逐步记录、最后的报告。"""

    def __init__(self, cfg: Settings, now: dt.datetime):
        self.cfg, self.id, self.t0 = cfg, now.strftime("%Y%m%d-%H%M%S"), time.time()
        self.dir = cfg.runtime / "runs" / self.id
        self.stage = self.dir / "repo"
        self.rep: dict = {"run": self.id, "started_bj": now.strftime("%Y-%m-%d %H:%M"), "steps": [], "checks": []}

    def step(self, name: str, cmd: list[str], cwd: Path, log: str) -> int:
        t = time.time()
        self.dir.mkdir(parents=True, exist_ok=True)
        with (self.dir / log).open("w", encoding="utf-8") as fh:
            p = subprocess.run(cmd, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                               stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        self.rep["steps"].append({"step": name, "exit": p.returncode, "secs": round(time.time() - t, 1)})
        self.save()
        print(f"{clock.now():%H:%M:%S} {name}：退出码 {p.returncode}，{time.time() - t:.0f} 秒", flush=True)
        return p.returncode

    def check(self, items: list[dict]) -> bool:
        self.rep["checks"] = [c for c in self.rep["checks"] if c["name"] not in {i["name"] for i in items}] + items
        self.save()
        for c in items:
            print(f"  [{'通过' if c['ok'] else '不过'}] {c['name']}：{c['text']}", flush=True)
        return all(c["ok"] for c in items)

    def save(self) -> None:
        if self.dir.is_dir():
            _write(self.dir / "report.json", json.dumps(self.rep, ensure_ascii=False, indent=1))


def python() -> str:
    """子进程用带控制台的 python（计划任务用 pythonw 启动，它没有标准输出）。"""
    p = Path(sys.executable)
    q = p.with_name("python.exe")
    return str(q if p.name.lower() == "pythonw.exe" and q.is_file() else p)


def last_full(work: Path) -> str | None:
    """最近一次整段重算成功的日期（YYYY-MM-DD）。"""
    p, last = work / "derived" / "update_log.jsonl", None
    for ln in p.read_text("utf-8").splitlines() if p.is_file() else []:
        with contextlib.suppress(ValueError):
            r = json.loads(ln)
            if r.get("full") and r.get("ok"):
                last = r.get("date")
    return last


def _json(p: Path) -> dict:
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _failures(cfg: Settings, target: str, base: str) -> int:
    """同一个目标日、同一版代码已经「要人处理」过几次（跑过计算才算）。"""
    p, n = cfg.runtime / "history.jsonl", 0
    for ln in p.read_text("utf-8").splitlines()[-60:] if p.is_file() else []:
        with contextlib.suppress(ValueError):
            r = json.loads(ln)
            n += r.get("result") == "HUMAN" and r.get("target") == target and r.get("base") == base and bool(r.get("ran"))
    return n


def _prune(cfg: Settings, keep: int, now_dir: Path) -> None:
    """只清理自己建的运行目录：副本用完就删；日志和备份留最近几次。"""
    runs = sorted(p for p in (cfg.runtime / "runs").iterdir() if p.is_dir() and len(p.name) == 15 and p.name[8] == "-")
    for p in runs:
        if p != now_dir and (p / "repo").is_dir():
            shutil.rmtree(p / "repo", ignore_errors=True)
    for p in runs[:-keep] if keep > 0 else []:
        if p != now_dir:
            shutil.rmtree(p, ignore_errors=True)


def execute(run: Run, now: dt.datetime, end: str | None = None, full: bool = False, force: bool = False) -> str:
    """跑一次；正常结束返回一句话。等数据抛 Wait，要人处理抛 Human 或 RepoError。"""
    cfg = run.cfg
    root, branch = cfg.root, cfg["publish"]["branch"]
    here = cfg["publish"]["push"] == "here"
    if here:
        try:
            run.rep["sync"] = repo.sync(cfg)
        except repo.NetError as e:                     # GitHub 暂时连不上不耽误计算，推送时再试
            run.rep["sync"] = str(e)
    base = repo.rev(root, f"refs/heads/{branch}")
    have = repo.site_asof(root, base)
    target = end or clock.target_day(now, clock.trade_days(cfg.data), cfg["schedule"]["ready"])
    run.rep.update({"base": base, "site_before": have, "target": target})
    if target <= have and not force:
        run.rep["idle"] = True
        if here and repo.rev(root, f"refs/remotes/{cfg['publish']['remote']}/{branch}") != base:      # 上次提交了但没推成
            run.rep["idle"] = False
            return publish(cfg, run.rep)
        return f"没有新的交易日，网站已经到 {clock.dash(have)}"
    if not force and _failures(cfg, target, base) >= 2:
        raise Human(f"{clock.dash(target)} 用同一版代码已经失败过两次，先不再自动重试；处理好以后运行 python -m ops daily --force")
    free = shutil.disk_usage(cfg.data).free / 1e9
    if free < cfg["disk"]["stop_gb"]:
        raise Human(f"磁盘只剩 {free:.0f} GB，低于 {cfg['disk']['stop_gb']} GB，没有跑")

    today = target == now.strftime("%Y%m%d")
    lf = last_full(cfg.work)
    due = not lf or (now.date() - dt.date.fromisoformat(lf)).days >= cfg["schedule"]["full_days"]
    full = full or due
    print(f"{clock.now():%H:%M:%S} 目标 {clock.dash(target)}（网站现在到 {clock.dash(have)}），{'整段重算' if full else '增量'}", flush=True)
    run.dir.mkdir(parents=True)
    run.save()
    py = [python(), "-X", "utf8"]
    repo.export(root, base, run.stage)

    # 采集
    tok = ["--token-file", str(cfg.token.resolve())] if cfg.token.is_file() else []
    rc = run.step("采集", py + ["-m", "mstate", "collect", "--raw", str((cfg.data / "p2-raw").resolve()), "--log", str((run.dir / "collect").resolve()),
                              "--end", target, *tok], run.stage, "采集.log")
    cr = _json(run.dir / "collect" / "report.json")
    if not cr:
        raise Human("采集没跑完，看 采集.log")
    core, rest = gates.not_ready(cr, target)
    run.rep["collect"] = {"calls": cr.get("calls"), "revisions": cr.get("revisions"), "fails": len(cr.get("fails", [])), "late": core + rest}
    if cr.get("fails"):
        apis = sorted({f["dataset"] for f in cr["fails"]})
        raise (Wait if today and not clock.is_last_slot(now, cfg["schedule"]["slots"]) else Human)(f"有接口没取到：{'、'.join(apis[:6])}")
    if today and core:
        raise Wait(f"当天的核心数据还没出齐：{'、'.join(core[:6])}")
    if today and rest and not clock.is_last_slot(now, cfg["schedule"]["slots"]):
        raise Wait(f"当天的数据还没出齐：{'、'.join(rest[:6])}")
    if rc:
        bad = [f"{c['dataset']} {c['what']}" for c in cr.get("checks", []) if c["level"] == "FAIL"]
        raise Human("采集的完整性校验没过：" + "；".join(bad[:4]))

    # 备份：计算结果和小的补充数据整份备份（原始层改动的文件由采集自己备份在 collect/backup）
    old = run.dir / "before"
    shutil.copytree(cfg.work / "derived", old / "derived")
    for d in SMALL:
        if (cfg.data / d).is_dir():
            shutil.copytree(cfg.data / d, old / d)
    # 旧日子和「上次发布时」的结果比，不和「上次跑完时」比：上次没过检查的结果留在数据目录里，不能拿它当基准
    pub = cfg.runtime / "published"
    ref = pub if all((pub / f).is_file() for f in PUBLISHED) else old / "derived"
    sizes = {f: (run.stage / f).stat().st_size for f in repo.tree(root, base) if f.startswith("docs/") and f.endswith((".html", ".js"))}

    def compute(whole: bool, again: bool) -> bool:
        cmd = py + ["scripts/update.py", "--log", str((run.dir / ("整段重算" if again else "计算")).resolve()), "--end", target, "--skip-collect"]
        cmd += (["--full"] if whole else []) + (["--skip-supp", "--skip-libextra"] if again else [])
        d = cfg.data.resolve()
        cmd += ["--raw", str(d / "p2-raw"), "--data", str(cfg.work.resolve()), "--supp", str(d / "a-share-market-state"), "--extra", str(d)]
        name = "整段重算" if whole else "增量计算"
        if run.step(name, cmd, run.stage, f"{name}.log") != 0:
            return False
        u = _json(run.dir / ("整段重算" if again else "计算") / "update.json")
        run.rep.setdefault("update", []).append(u)
        ok, note = gates.results(ref, cfg.work / "derived", target, cfg["checks"])
        run.rep["note"] = note
        run.rep["late_sources"] = sorted({x for s in u.get("steps", []) for x in (*s.get("failed_jobs", []), *s.get("failed_stages", []))})
        if not run.check(ok):
            return False
        t = time.time()
        good = run.check(gates.tests(run.stage, cfg, run.dir / ("测试-整段" if again else "测试")))
        run.rep["steps"].append({"step": "测试和文档", "exit": 0 if good else 1, "secs": round(time.time() - t, 1)})
        return run.check(gates.site(run.stage, sizes, target, cfg["checks"])) and good

    if not compute(full, False):
        lack = [c["text"] for c in run.rep["checks"] if c["name"] in ("截止日", "方案用到的指标") and not c["ok"]]
        if lack:                       # 当天的输入不齐，整段重算也补不出来
            raise (Wait if today else Human)("算出来的结果缺当天的数：" + "；".join(lack))
        if full:
            raise Human("整段重算后检查没过：" + _failed(run))
        print(f"{clock.now():%H:%M:%S} 增量结果没过检查（{_failed(run)}），整段重算再查一遍", flush=True)
        run.rep["first_try"] = [c for c in run.rep["checks"] if not c["ok"]]
        full = True
        if not compute(True, True):
            raise Human("整段重算后检查仍没过：" + _failed(run))
    ch = repo.changes(root, base, run.stage)["changed"]
    if not ch:
        return "重算的结果和仓库里的网站完全一样，没有新提交"
    if not run.check([gates.privacy(run.stage, ch, cfg)]):
        raise Human("要公开的文件里有本机信息：" + _failed(run))

    # 提交
    days = [d for d in clock.trade_days(cfg.data) if have < d <= target]
    passed = [c["text"] for c in run.rep["checks"] if c["name"].startswith("测试")]
    msg = (f"数据更新到 {clock.dash(target)}（自动）\n\n"
           f"新增交易日：{'、'.join(map(clock.dash, days)) or '无，重算'}。{'整段重算' if full else '增量计算'}。\n{run.rep['note']}。\n"
           f"测试：{'；'.join(passed)}\n")
    sha, files = repo.commit_docs(cfg, base, run.stage, msg)
    repo.mark_ready(cfg, sha, target)
    pub.mkdir(exist_ok=True)
    for f in PUBLISHED:
        shutil.copy2(cfg.work / "derived" / f, pub / (f + ".tmp"))
        os.replace(pub / (f + ".tmp"), pub / f)
    run.rep.update({"commit": sha, "files": len(files), "full": full})
    shutil.rmtree(run.stage, ignore_errors=True)
    repo.tidy(root)
    late = f"；这次没取到的补充来源：{'、'.join(run.rep['late_sources'])}" if run.rep.get("late_sources") else ""
    if not here:
        return f"数据到 {clock.dash(target)}，检查全过，已提交 {sha[:7]}，等另一台机器推送{late}"
    return publish(cfg, run.rep) + late


def publish(cfg: Settings, rep: dict | None = None) -> str:
    """推送并核对线上。rep 给了就把结果记进去。"""
    r = repo.push(cfg)
    asof = clock.dash(repo.site_asof(cfg.root, r["commit"]))
    live = repo.live_ok(cfg, r["commit"]) if r["pushed"] else None
    out = {**r, "asof": asof, "live": live, "at_bj": clock.now().strftime("%Y-%m-%d %H:%M")}
    if rep is not None:
        rep["push"] = out
    if r["pushed"] or not (cfg.runtime / "push.json").is_file():
        _write(cfg.runtime / "push.json", json.dumps(out, ensure_ascii=False, indent=1))
    if not r["pushed"]:
        return f"没有要推送的，GitHub 上已经到 {asof}"
    if not live:
        raise Human(f"已推送 {r['commit'][:7]}，但 15 分钟内线上网站没有变成新版，去 GitHub 的 Actions 看 Pages 发布")
    return f"数据到 {asof}，已推送 {r['commit'][:7]}，线上网站已更新"


def _failed(run: Run) -> str:
    bad = [f"{c['name']}（{c['text']}）" for c in run.rep["checks"] if not c["ok"]]
    return "；".join(bad[:4]) or "看计算日志"


def main(cfg: Settings, end: str | None = None, full: bool = False, force: bool = False) -> int:
    now = clock.now()
    run = Run(cfg, now)
    kind, code = "OK", 0
    try:
        with lock(cfg):
            try:
                text = execute(run, now, end, full, force)
            finally:
                if run.dir.is_dir():
                    _prune(cfg, cfg["disk"]["keep_runs"], run.dir)
    except Wait as e:
        kind, code, text = "WAIT", 3, str(e)
    except repo.NetError as e:
        done = f"数据到 {clock.dash(run.rep['target'])}，已提交 {run.rep['commit'][:7]}；" if run.rep.get("commit") else ""
        kind, code, text = "WAIT", 3, f"{done}{e}，下一次自动再推"
    except (Human, repo.RepoError) as e:
        kind, code, text = "HUMAN", 1, str(e)
    except SystemExit as e:
        kind, code, text = "HUMAN", 1, str(e).removeprefix("FLOW HUMAN ")
    except Exception as e:  # noqa: BLE001
        kind, code, text = "HUMAN", 1, f"程序出错 {type(e).__name__}: {e}"[:300]
        if run.dir.is_dir():
            (run.dir / "出错.txt").write_text(traceback.format_exc(), "utf-8")
        else:
            traceback.print_exc()
    rep = run.rep
    rep.update({"result": kind, "text": text, "secs": round(time.time() - run.t0, 1)})
    run.save()
    if not (kind == "OK" and rep.get("idle")):         # 没有新交易日的空跑不覆盖上一次的结果
        _write(cfg.runtime / "last.json", json.dumps(rep, ensure_ascii=False, indent=1))
        _write(cfg.runtime / "today.txt", summary(rep))
    with (cfg.runtime / "history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**{k: rep.get(k) for k in ("run", "target", "result", "text", "secs", "full", "commit", "base")}, "ran": bool(rep["steps"])},
                            ensure_ascii=False) + "\n")
    print(f"FLOW {kind} {text}", flush=True)
    return code


def summary(rep: dict) -> str:
    """三行结论，给人和 agent 看。"""
    c = rep.get("collect") or {}
    t = clock.dash(rep["target"]) if rep.get("target") else "—"
    nums = (f"目标 {t}；{'整段重算' if rep.get('full') else '增量'}；用时 {rep.get('secs', 0) / 60:.0f} 分钟；"
            f"接口调用 {c.get('calls', '—')} 次，修订 {c.get('revisions', '—')} 格；检查 {sum(x['ok'] for x in rep.get('checks', []))}/{len(rep.get('checks', []))} 项通过")
    return f"{rep.get('text', '')}\n{nums}\nFLOW {rep.get('result')} {rep.get('text', '')}\n"
