"""跑一次每日流程：抓数据 → 算 → 更新网站 → 检查 → 提交 → 推送。

  1. 定目标交易日：北京时间过了 18:00 取今天，否则取上一个交易日。网站已经到这一天就什么都不做。
     关机或休市漏掉的交易日不用单独处理：采集和计算都是「从已有的最后一天补到目标日」，一次补齐。
  2. 从当前提交取一份临时副本，网站先生成在副本里；检查不过，线上和仓库都不动。
  3. 采集（mstate collect）。当天的数据没出齐就停下，返回 WAIT，下一档再试。
  4. 计算（scripts/update.py）。平时只算新增的几天，满 7 天整段重算一次。
  5. 检查（ops/gates.py）。增量算完没过，就自动整段重算再查一遍：tushare 改了较早的历史时会这样（12-21 遇到过）。
     最后没发布成（没过、等数据、断电），计算结果都退回这次运行之前的样子（restore）。
  6. 全过才提交；push = here 时接着推送并核对线上，push = other 时留给另一台机器推送。

退出码：0 做完或没有新数据，3 等数据，1 要人处理。
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import clock, gates, page, repo
from .settings import Settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LIMIT = 2 * 3600        # 采集、计算每一步最多跑这么久（正常分别是几分钟、十几分钟，整段重算约 40 分钟）
SMALL = ("a-share-market-state/series", "a-share-market-state/bars", "lib-extra", "iv-ts", "erp3")     # 跑之前整份备份的小目录


class Wait(Exception):
    """数据还没出齐，下一档再试。"""


class Human(Exception):
    """要人处理。"""


@contextlib.contextmanager
def lock(cfg: Settings):
    """同一时间只跑一个。用系统的文件锁：进程没了（崩溃、断电）锁自动松开，不会挡住下一次。文件里记进程号，只给人看。"""
    cfg.runtime.mkdir(parents=True, exist_ok=True)
    p = cfg.runtime / "daily.lock"
    fh = p.open("a+b")
    try:
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(1 << 20)                       # 锁住文件末尾以外的一个字节，不妨碍别人读进程号
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Wait("上一次还在跑") from None
        fh.truncate(0)
        fh.write(str(os.getpid()).encode())
        fh.flush()
        yield
    finally:
        fh.close()
        with contextlib.suppress(OSError):             # 没拿到锁的那个进程删不掉别人正用着的文件（Windows），也不该删
            if not _held(p):
                p.unlink()


def _held(p: Path) -> bool:
    """锁文件是不是还被别的进程锁着。"""
    try:
        with p.open("r+b") as fh:
            if os.name == "nt":
                import msvcrt
                fh.seek(1 << 20)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                fh.seek(1 << 20)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _write(p: Path, txt: str) -> None:
    repo.write_safe(p, txt)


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
            p = subprocess.Popen(cmd, cwd=cwd, env={**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"},
                                 stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
            code = repo.wait(p, LIMIT)
        self.rep["steps"].append({"step": name, "exit": code, "secs": round(time.time() - t, 1)})
        self.save()
        print(f"{clock.now():%H:%M:%S} {name}：{'超过时限，已结束' if code == repo.TIMED_OUT else f'退出码 {code}'}，{time.time() - t:.0f} 秒", flush=True)
        return code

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


def changed_rules(work: Path) -> bool:
    """这版代码改过历史口径、已存结果还是旧口径的：要整段重算（旧日子会变，发布时要人用 --accept-history 放行）。"""
    from mstate import incr
    return any((work / "derived" / f).is_file() and not incr.same_rules(work / "derived" / f) for f in ("info.json", "lib_meta.json"))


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


def _undo_file(cfg: Settings) -> Path:
    return cfg.runtime / "undo.txt"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _places(cfg: Settings) -> dict[str, tuple[Path, str]]:
    """每次运行前要备份的地方。计算结果只备份最上层的文件：里面的 lowfreq/ 是别的程序写的，不归这里管。"""
    return {"derived": (cfg.work / "derived", "*"), **{d: (cfg.data / d, "**/*") for d in SMALL}}


def backup(cfg: Settings, old: Path) -> None:
    """备份计算结果和小的补充数据，每个文件记 SHA-256；清单最后写，有清单才算备份齐了。"""
    book = {}
    for name, (src, pat) in _places(cfg).items():
        for p in sorted(src.glob(pat)) if src.is_dir() else []:
            if p.is_file() and not p.name.endswith(".tmp"):
                rel = f"{name}/{p.relative_to(src).as_posix()}"
                (old / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, old / rel)
                book[rel] = _sha(old / rel)
    _write(old / "清单.json", json.dumps(book, ensure_ascii=False, indent=0))


def restore(cfg: Settings) -> str | None:
    """上一次没有做完（断电、崩溃、检查没过）时，把那次备份过的文件退回原样。返回 None（没有要退的）、done、lost（备份不全）。
    undo.txt 记着那次运行的编号，备份齐了才写，提交以后才删。逐个文件先写临时文件再替换：退到一半又断电，下次从头再退；
    备份以外的文件一律不动。备份对不上清单时不退，由调用的地方改成整段重算。"""
    u = _undo_file(cfg)
    if not u.is_file():
        return None
    run_id = u.read_bytes().decode("utf-8", "replace").strip("\0 \r\n")
    old = cfg.runtime / "runs" / run_id / "before"
    book = _json(old / "清单.json") if run_id else {}
    if not book or any(not (old / rel).is_file() or _sha(old / rel) != h for rel, h in book.items()):
        u.unlink()
        return "lost"
    for name, (dst, _) in _places(cfg).items():
        for rel, h in book.items():
            if rel.startswith(name + "/"):
                p = dst / rel[len(name) + 1:]
                if not p.is_file() or _sha(p) != h:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_name(p.name + ".restore.tmp")
                    shutil.copy2(old / rel, tmp)
                    os.replace(tmp, p)
    u.unlink()
    return "done"


def tie_children() -> None:
    """Windows：主进程被直接结束（任务管理器、计划任务到时限）时，让它起的子进程一起结束，免得还在后台写数据、又和下一档撞上。
    做法是把自己放进一个「句柄关闭就全部结束」的作业对象；句柄留着不关，进程没了系统会替它关。Linux 上 systemd 会按服务整组结束。"""
    if os.name != "nt" or getattr(tie_children, "job", None):
        return
    import ctypes
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("t1", ctypes.c_int64), ("t2", ctypes.c_int64), ("LimitFlags", w.DWORD), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                    ("c", w.DWORD), ("d", ctypes.c_size_t), ("e", w.DWORD), ("f", w.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("Basic", Basic), ("Io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    k.GetCurrentProcess.restype = w.HANDLE
    k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    job, x = k.CreateJobObjectW(None, None), Extended()
    x.Basic.LimitFlags = 0x2000                # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if job and k.SetInformationJobObject(job, 9, ctypes.byref(x), ctypes.sizeof(x)) and k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
        tie_children.job = job                 # type: ignore[attr-defined]


def room_for_full(need_gb: float) -> bool:
    """Linux：可用内存够不够整段重算（峰值约 13 GB）。不够还硬跑，会把同一台机器上别的程序一起拖垮。其他系统不查。"""
    p = Path("/proc/meminfo")
    if not p.is_file():
        return True
    kb = next((int(x.split()[1]) for x in p.read_text().splitlines() if x.startswith("MemAvailable")), 0)
    return kb / 1024 ** 2 >= need_gb


def _failures(cfg: Settings, target: str, base: str) -> int:
    """同一个目标日、同一版代码已经「要人处理」过几次（跑过计算才算）。"""
    p, n = cfg.runtime / "history.jsonl", 0
    for ln in p.read_text("utf-8").splitlines()[-60:] if p.is_file() else []:
        with contextlib.suppress(ValueError):
            r = json.loads(ln)
            n += r.get("result") == "HUMAN" and r.get("target") == target and r.get("base") == base and bool(r.get("calculated"))
    return n


def _last_good(cfg: Settings) -> str | None:
    """最近一次提交成功的运行编号。"""
    p, last = cfg.runtime / "history.jsonl", None
    for ln in p.read_text("utf-8").splitlines() if p.is_file() else []:
        with contextlib.suppress(ValueError):
            r = json.loads(ln)
            last = r["run"] if r.get("commit") else last
    return last


def _prune(cfg: Settings, keep: int, now_dir: Path) -> None:
    """只清理自己建的运行目录：副本用完就删；日志和备份留最近几次，另外总留着最近一次成功的。"""
    good = _last_good(cfg)
    runs = sorted(p for p in (cfg.runtime / "runs").iterdir() if p.is_dir() and len(p.name) == 15 and p.name[8] == "-")
    for p in runs:
        if p != now_dir and (p / "repo").is_dir():
            shutil.rmtree(p / "repo", ignore_errors=True)
    for p in runs[:-keep] if keep > 0 else []:
        if p != now_dir and p.name != good:
            shutil.rmtree(p, ignore_errors=True)


def execute(run: Run, now: dt.datetime, end: str | None = None, full: bool = False, force: bool = False, accept: bool = False) -> str:
    """跑一次；正常结束返回一句话。等数据抛 Wait，要人处理抛 Human 或 RepoError。"""
    cfg = run.cfg
    root, branch = cfg.root, cfg["publish"]["branch"]
    here = cfg["publish"]["push"] == "here"
    try:
        undone = restore(cfg)
    except OSError as e:
        raise (Wait if not clock.is_last_slot(now, cfg["schedule"]["slots"]) else Human)(f"上一次没做完的计算结果退不回去，文件可能正被别的程序用着：{e}") from None
    if undone:
        run.rep["undone"] = undone
        full = full or undone == "lost"
        print(f"{clock.now():%H:%M:%S} 上一次没有做完，" + ("计算结果已退回那次运行之前" if undone == "done" else "备份又对不上，这次改成整段重算"), flush=True)
    if here:
        try:
            run.rep["sync"] = repo.sync(cfg)
        except repo.NetError as e:                     # GitHub 暂时连不上不耽误计算，推送时再试
            run.rep["sync"] = str(e)
    base = repo.rev(root, f"refs/heads/{branch}")
    have = repo.site_asof(root, base)
    cal = clock.trade_days(cfg.data)
    target = end or clock.target_day(now, cal, cfg["schedule"]["ready"])
    days = [d for d in cal if have < d <= target]
    run.rep.update({"base": base, "site_before": have, "target": target, "pending": len(days)})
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

    repo.stale_lock(root)
    if n := repo.dirty_docs(root):
        raise Human(f"docs/ 里有 {n} 处没提交的改动，会挡住自动提交：先提交或还原")
    book = cfg.runtime / "published.json"          # 发布过的底子。读不出来时不能悄悄拿现在的结果顶上，否则累计的改动就看不出来了
    kept = _json(book)
    if book.is_file() and not kept:
        raise Human("runtime/published.json 读不出来，没法和发布过的结果比。确认现在的网站没问题后把它改名，下一次会按现在的结果重新留底")

    today = target == now.strftime("%Y%m%d")
    early = today and not clock.is_last_slot(now, cfg["schedule"]["slots"])      # 今晚后面还有机会再试
    lf = last_full(cfg.work)
    due = not lf or changed_rules(cfg.work) or (now.date() - dt.date.fromisoformat(lf)).days >= cfg["schedule"]["full_days"]
    fits = room_for_full(cfg["schedule"]["full_memory_gb"])
    if due and not full and not fits:
        run.rep["full_overdue"] = lf or "从来没有"
    full = full or (due and fits)
    print(f"{clock.now():%H:%M:%S} 目标 {clock.dash(target)}（网站现在到 {clock.dash(have)}），{'整段重算' if full else '增量'}", flush=True)
    run.dir.mkdir(parents=True)
    run.save()
    page.status(cfg, run.rep, "run", 1)
    py = [python(), "-X", "utf8"]
    repo.export(root, base, run.stage)

    # 采集
    page.status(cfg, run.rep, "run", 2)
    tok = ["--token-file", str(cfg.token.resolve())] if cfg.token.is_file() else []
    rc = run.step("采集", py + ["-m", "mstate", "collect", "--raw", str((cfg.data / "p2-raw").resolve()), "--log", str((run.dir / "collect").resolve()),
                              "--end", target, *tok], run.stage, "采集.log")
    cr = _json(run.dir / "collect" / "report.json")
    if not cr:
        raise (Wait if early else Human)("采集没跑完，看 采集.log")
    core, rest = gates.not_ready(cr, target)
    run.rep["collect"] = {"calls": cr.get("calls"), "revisions": cr.get("revisions"), "fails": len(cr.get("fails", [])), "late": core + rest}
    if cr.get("fails"):
        apis = sorted({f["dataset"] for f in cr["fails"]})
        raise (Wait if early else Human)(f"有接口没取到：{'、'.join(apis[:6])}")
    if core:
        raise (Wait if today else Human)(f"{clock.dash(target)} 的核心数据还没出齐：{'、'.join(core[:6])}")
    if rest and early:
        raise Wait(f"当天的数据还没出齐：{'、'.join(rest[:6])}")
    if rc:
        bad = [f"{c['dataset']} {c['what']}" for c in cr.get("checks", []) if c["level"] == "FAIL"]
        raise Human("采集的完整性校验没过：" + "；".join(bad[:4]))

    # 备份：计算结果和小的补充数据整份备份（原始层改动的文件由采集自己备份在 collect/backup）
    old = run.dir / "before"
    backup(cfg, old)
    _write(_undo_file(cfg), run.id)
    # 旧日子和「第一次发布时」的结果比，不和「上次跑完时」比：否则每次改一点点，累计起来谁也不知道
    ref = kept or gates.baseline(old / "derived")
    sizes = {f: (run.stage / f).stat().st_size for f in repo.tree(root, base) if f.startswith("docs/") and f.endswith((".html", ".js"))}

    def compute(whole: bool, again: bool) -> bool:
        cmd = py + ["scripts/update.py", "--log", str((run.dir / ("整段重算" if again else "计算")).resolve()), "--end", target, "--skip-collect"]
        cmd += (["--full"] if whole else []) + (["--skip-supp", "--skip-libextra"] if again else [])
        d = cfg.data.resolve()
        cmd += ["--raw", str(d / "p2-raw"), "--data", str(cfg.work.resolve()), "--supp", str(d / "a-share-market-state"), "--extra", str(d)]
        name = "整段重算" if whole else "增量计算"
        page.status(cfg, run.rep, "run", 3)
        rc = run.step(name, cmd, run.stage, f"{name}.log")
        u = _json(run.dir / ("整段重算" if again else "计算") / "update.json")
        if rc != 0:
            at = next((s["step"] for s in u.get("steps", []) if s.get("exit")), "")
            if at in ("supp", "iv", "libextra"):          # 还没算到指标，整段重算帮不上忙
                raise (Wait if early else Human)(f"{ {'supp': '补充来源', 'iv': '期权 IV', 'libextra': '中证风格指数'}[at] }这一步没做完，看 {name}.log")
            log = run.dir / ("整段重算" if again else "计算") / f"{at}.log" if at else run.dir / f"{name}.log"
            what = {"build": "工作数据", "lib": "指标库", "run": "市场状态和网站"}.get(at, name)
            run.check([{"name": "计算", "ok": False, "text": f"{what}这一步出错：{'超过时限' if rc == repo.TIMED_OUT else _last_line(log)}"}])
            return False
        run.check([{"name": "计算", "ok": True, "text": "每一步都做完了"}])
        run.rep.setdefault("update", []).append(u)
        limits = {**cfg["checks"], **({"max_changed_states": 10 ** 9} if accept else {})}
        ok, more = gates.results(ref, old / "derived", cfg.work / "derived", days, target, limits)
        run.rep.update(more)
        run.rep["late_sources"] = sorted({x for s in u.get("steps", []) for x in (*s.get("failed_jobs", []), *s.get("failed_stages", []))})
        if not run.check(ok):
            return False
        page.status(cfg, run.rep, "run", 4)
        t = time.time()
        least = max(1, int(0.9 * ref.get("passed", 0)))
        good = run.check(gates.tests(run.stage, cfg, run.dir / ("测试-整段" if again else "测试"), least))
        run.rep["steps"].append({"step": "测试和文档", "exit": 0 if good else 1, "secs": round(time.time() - t, 1)})
        return run.check(gates.site(run.stage, sizes, target, cfg["checks"])) and good

    if not compute(full, False):
        lack = [c["text"] for c in run.rep["checks"] if c["name"] in ("截止日", "新增的交易日", "方案用到的指标") and not c["ok"]]
        if lack:                       # 当天的输入不齐，整段重算也补不出来
            raise (Wait if today else Human)("算出来的结果缺数：" + "；".join(lack))
        if full:
            raise Human("整段重算后检查没过：" + _failed(run))
        if not fits:
            raise Human(f"增量结果没过检查，要整段重算，但这台机器可用内存不到 {cfg['schedule']['full_memory_gb']} GB，换大内存的机器跑：{_failed(run)}")
        print(f"{clock.now():%H:%M:%S} 增量结果没过检查（{_failed(run)}），整段重算再查一遍", flush=True)
        run.rep["first_try"] = [c for c in run.rep["checks"] if not c["ok"]]
        full = True
        if not compute(True, True):
            raise Human("整段重算后检查仍没过：" + _failed(run))
    ch = repo.changes(root, base, run.stage)["changed"]
    if not ch:
        _undo_file(cfg).unlink(missing_ok=True)
        return "重算的结果和仓库里的网站完全一样，没有新提交"
    if not run.check([gates.privacy(run.stage, ch, cfg)]):
        raise Human("要公开的文件里有本机信息：" + _failed(run))
    # 更新记录盖在首页上（要写检查的结果，所以放在检查之后），盖完再查一遍首页
    page.status(cfg, run.rep, "run", 5)
    run.rep["page"] = page.put(cfg, run.stage, {**run.rep, "full": full}, len({*ch, "docs/index.html"}), cal,
                               lambda: [*gates.site(run.stage, sizes, target, cfg["checks"]), gates.privacy(run.stage, ["docs/index.html"], cfg)])

    # 提交
    passed = sum(c.get("passed", 0) for c in run.rep["checks"])
    short = "；".join(x for x in (f"没出齐的数据：{'、'.join(rest)}" if rest else "",
                                 f"没取到的补充来源：{'、'.join(run.rep['late_sources'])}" if run.rep["late_sources"] else "",
                                 f"截止日没有读数的指标：{'、'.join(run.rep['lost'][:8])}" if run.rep["lost"] else "") if x)
    msg = (f"数据更新到 {clock.dash(target)}（自动）\n\n"
           f"新增交易日：{'、'.join(map(clock.dash, days)) or '无，重算'}。{'整段重算' if full else '增量计算'}。\n{run.rep['note']}。\n"
           f"{short + '。' if short else ''}检查全部通过，测试 {passed} 项。\n")
    sha, files = repo.commit_docs(cfg, base, run.stage, msg, approve=target)
    _undo_file(cfg).unlink(missing_ok=True)
    new = gates.baseline(cfg.work / "derived")
    _write(book, json.dumps({**(new if accept else gates.extend(ref, new)), "passed": passed}, ensure_ascii=False))
    run.rep.update({"commit": sha, "files": len(files), "full": full})
    shutil.rmtree(run.stage, ignore_errors=True)
    repo.tidy(root)
    late = f"；{short}" if short else ""
    page.status(cfg, run.rep, "run", 6)
    if not here:
        return f"数据到 {clock.dash(target)}，检查全过，已提交 {sha[:7]}，等另一台机器推送{late}"
    return publish(cfg, run.rep) + late


def publish(cfg: Settings, rep: dict | None = None) -> str:
    """推送并核对线上。rep 给了就把结果记进去。"""
    p = cfg.runtime / "push.json"
    r, last = repo.push(cfg), _json(p)
    asof = clock.dash(repo.site_asof(cfg.root, r["commit"]))
    check = r["pushed"] or last.get("commit") != r["commit"] or not last.get("live")        # 上次没核对成功的，这次接着核对
    if not check:
        return f"没有要推送的，线上已经到 {asof}"
    live = repo.live_ok(cfg, r["commit"], wait=900 if r["pushed"] else 0)
    out = {**r, "asof": asof, "live": live, "at_bj": clock.now().strftime("%Y-%m-%d %H:%M")}
    if rep is not None:
        rep["push"] = out
    _write(p, json.dumps(out, ensure_ascii=False, indent=1))
    if live:
        old = {"target": asof.replace("-", ""), "run": (rep or {}).get("run"), "started_bj": (rep or {}).get("started_bj"), "site_before": (rep or {}).get("site_before")}
        page.status(cfg, old, "ok", 6, live=True)
    if not live:
        raise Human(f"{r['commit'][:7]} 已在 GitHub 上，但线上网站还不是这一版，去 GitHub 的 Actions 看 Pages 发布")
    return f"数据到 {asof}，已推送 {r['commit'][:7]}，线上网站已更新"


def _last_line(p: Path) -> str:
    """日志的最后一行（出错时就是错误那一行）。去掉里面的本机路径：这句话会显示在状态里。"""
    try:
        s = [x.strip() for x in p.read_text("utf-8", "replace").splitlines() if x.strip()][-1]
    except (OSError, IndexError):
        return "没有日志"
    return re.sub(r"""(?:[A-Za-z]:)?[\\/][^\s'"]*""", "…", s)[:160]


def _failed(run: Run) -> str:
    bad = [f"{c['name']}（{c['text']}）" for c in run.rep["checks"] if not c["ok"]]
    return "；".join(bad[:4]) or "看计算日志"


def main(cfg: Settings, end: str | None = None, full: bool = False, force: bool = False, accept: bool = False) -> int:
    now = clock.now()
    run = Run(cfg, now)
    kind, code = "OK", 0
    tie_children()
    try:
        with lock(cfg):
            try:
                text = execute(run, now, end, full, force, accept)
            finally:
                with contextlib.suppress(OSError):      # 文件正被占用时留着 undo.txt，下一次开始时再退
                    restore(cfg)          # 没提交成的（检查没过、等数据、出错）退回去，下一次从干净的状态开始
                if run.dir.is_dir():
                    _prune(cfg, cfg["disk"]["keep_runs"], run.dir)
    except Wait as e:
        kind, code, text = "WAIT", 3, str(e)
        n = run.rep.get("pending", 0)
        if n >= 2 and clock.is_last_slot(now, cfg["schedule"]["slots"]):        # 连着几天都在等，不是正常的晚出数
            kind, code, text = "HUMAN", 1, f"已经 {n} 个交易日没更新，网站停在 {clock.dash(run.rep['site_before'])}：{e}"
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
    with contextlib.suppress(Exception):               # 状态文件只给网页看，写不成不影响结果
        page.finish(cfg, rep, kind)
    run.save()
    if not (kind == "OK" and rep.get("idle")):         # 没有新交易日的空跑不覆盖上一次的结果
        _write(cfg.runtime / "last.json", json.dumps(rep, ensure_ascii=False, indent=1))
        _write(cfg.runtime / "today.txt", summary(rep))
    with (cfg.runtime / "history.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({**{k: rep.get(k) for k in ("run", "target", "result", "text", "secs", "full", "commit", "base")},
                             "calculated": any(x["step"] in ("增量计算", "整段重算") for x in rep["steps"])},
                            ensure_ascii=False) + "\n")
    print(f"FLOW {kind} {text}", flush=True)
    return code


def summary(rep: dict) -> str:
    """三行结论，给人和 agent 看。"""
    c = rep.get("collect") or {}
    t = clock.dash(rep["target"]) if rep.get("target") else "—"
    nums = (f"目标 {t}；{'整段重算' if rep.get('full') else '增量'}；用时 {rep.get('secs', 0) / 60:.0f} 分钟；"
            f"接口调用 {c.get('calls', '—')} 次，修订 {c.get('revisions', '—')} 格；检查 {sum(x['ok'] for x in rep.get('checks', []))}/{len(rep.get('checks', []))} 项通过")
    if rep.get("full_overdue"):
        nums += f"；该整段重算了（上次 {rep['full_overdue']}），这台机器可用内存不够，这次仍是增量"
    if rep.get("undone"):
        nums += "；开始前先退回了上一次没做完的计算结果" if rep["undone"] == "done" else "；上一次没做完又退不回去，这次整段重算"
    return f"{rep.get('text', '')}\n{nums}\nFLOW {rep.get('result')} {rep.get('text', '')}\n"
