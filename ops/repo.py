"""仓库操作：取临时副本、写提交、推送、核对线上网站。只用标准库和 git 命令。

- 提交时间一律记 UTC（+0000）：仓库是公开的，不把机器的时区写进提交。
- 每日提交只允许改 docs/（网站）；代码有改动就停下。
- 推送只推「检查通过」的提交（runtime/ready.json 里记着的）：中间夹着别的提交就停下，等人推。
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import signal
import subprocess
import tarfile
import time
import urllib.request
from pathlib import Path

from .settings import Settings

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class RepoError(RuntimeError):
    """要人处理的仓库问题。"""


class NetError(RuntimeError):
    """连不上 GitHub：不用人处理，下一次自动再试。"""


NET_WORDS = ("could not resolve host", "failed to connect", "connection timed out", "connection reset", "connection was reset", "timed out", "rpc failed",
             "unexpected disconnect", "remote end hung up", "ssl_error_syscall", "ssl_read", "handshake", "tls connection", "recv failure",
             "network is unreachable", "operation too slow", "couldn't connect", "early eof", "http 5", "error: 5")
NET_TRIES, NET_WAIT = 4, 20
TIMED_OUT = 124         # 和 timeout 命令的退出码一样；不用 -9，那是 Linux 上被系统结束（例如内存不够）时的


def git(repo: Path, *args: str, env: dict | None = None, data: bytes | None = None, check: bool = True, timeout: int = 600) -> bytes:
    cmd = ["git", "-C", str(repo), "-c", "core.autocrlf=false", "-c", "core.quotepath=false", *args]
    e = {**os.environ, "GIT_TERMINAL_PROMPT": "0", **(env or {})}     # 没有凭据时直接失败，不停下来等输入
    p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL if data is None else subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env=e, creationflags=NO_WINDOW, start_new_session=os.name != "nt")
    try:
        out, err = p.communicate(data, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p)
        raise
    if check and p.returncode:
        what = next((a for a in args if a != "-c" and "=" not in a), "")
        raise RepoError(f"git {what} 失败：{err.decode('utf-8', 'replace').strip()[:400]}")
    return out


def kill_tree(p: subprocess.Popen) -> None:
    """连 git 自己起的子进程一起结束：只结束 git 本身，传输进程会留在后台接着占资源（12-22 遇到过）。"""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.communicate()


def wait(p: subprocess.Popen, limit: float) -> int:
    """等子进程结束，返回退出码。超过时限、或自己被中断时，连它起的子进程一起结束，免得还在后台写数据；超时返回 TIMED_OUT。"""
    try:
        return p.wait(timeout=limit)
    except BaseException as e:
        kill_tree(p)
        if not isinstance(e, subprocess.TimeoutExpired):
            raise
        return TIMED_OUT


def net(repo: Path, *args: str, timeout: int = 240) -> bytes:
    """要联网的 git 命令：一分钟传不动就断开，断了隔一会儿再试几次；一直不行抛 NetError。权限、冲突一类的错误不重试。"""
    why = ""
    for i in range(NET_TRIES):
        if i:
            time.sleep(NET_WAIT * i)
        try:
            return git(repo, "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=60", *args, timeout=timeout)
        except subprocess.TimeoutExpired:
            why = f"{timeout} 秒没有做完"
        except RepoError as e:
            if "certificate" in str(e).lower() or not any(w in str(e).lower() for w in NET_WORDS):      # 证书问题不会自己好，找人
                raise
            why = str(e).splitlines()[0][:160]
    raise NetError(f"连不上 GitHub，试了 {NET_TRIES} 次：{why}")


def rev(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()


def is_ancestor(repo: Path, a: str, b: str) -> bool:
    p = subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", a, b], capture_output=True, creationflags=NO_WINDOW)
    return p.returncode == 0


def show(repo: Path, ref: str, path: str) -> bytes:
    return git(repo, "cat-file", "blob", f"{ref}:{path}")     # 不用 git show：它会先把「提交:路径」当文件名查，Linux 挂载的 Windows 文件夹会报错


def site_asof(repo: Path, ref: str) -> str:
    """这个提交里的网站数据到哪一天（YYYYMMDD），读 docs/lib-index.js 的 asof。"""
    m = re.search(rb'"asof":"(\d{4})-(\d\d)-(\d\d)"', show(repo, ref, "docs/lib-index.js")[:4000])
    if not m:
        raise RepoError("读不到网站的数据截止日（docs/lib-index.js 的 asof）")
    return b"".join(m.groups()).decode()


def export(repo: Path, ref: str, dest: Path) -> None:
    """把一个提交的全部文件放到 dest（新目录）。"""
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(git(repo, "archive", "--format=tar", ref))) as t:
        t.extractall(dest, filter="data")


def tree(repo: Path, ref: str) -> dict[str, tuple[str, str]]:
    out = {}
    for ln in git(repo, "ls-tree", "-r", "-z", ref).split(b"\0"):
        if ln:
            meta, path = ln.split(b"\t", 1)
            mode, _, sha = meta.split()
            out[path.decode()] = (mode.decode(), sha.decode())
    return out


def _blob(p: Path) -> str:
    b = p.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


def changes(repo: Path, ref: str, stage: Path) -> dict[str, list[str]]:
    """临时副本与提交 ref 比：改了、没了、新增的文件（相对路径，/ 分隔）。"""
    t = tree(repo, ref)
    skip = {"__pycache__", ".pytest_cache", "runtime", "data", "secrets"}
    have = {p.relative_to(stage).as_posix() for p in stage.rglob("*")
            if p.is_file() and not skip & set(p.relative_to(stage).parts[:-1]) and not p.name.startswith(".fuse_hidden")}
    return {"changed": sorted(k for k in have & t.keys() if _blob(stage / k) != t[k][1]),
            "missing": sorted(t.keys() - have), "new": sorted(have - t.keys())}


def commit_docs(cfg: Settings, base: str, stage: Path, message: str, when: int | None = None, approve: str | None = None) -> tuple[str, list[str]]:
    """把临时副本里改过的 docs/ 文件写成 base 之上的一个提交，并把分支快进过去。返回（提交号, 改动的文件）。
    approve 给截止日时，先把提交登记成可推送，再动分支：反过来的话，两步之间断电会留下一个永远推不出去的提交。"""
    repo, branch = cfg.root, cfg["publish"]["branch"]
    ch = changes(repo, base, stage)
    odd = [f for f in ch["changed"] if not f.startswith("docs/")] + ch["missing"] + ch["new"]
    if odd:
        raise RepoError("每日更新只该改 docs/ 里已有的文件，这次还动了：" + "、".join(odd[:8]))
    if not ch["changed"]:
        raise RepoError("网站文件没有任何变化")
    if rev(repo, f"refs/heads/{branch}") != base:
        raise RepoError(f"{branch} 在运行期间有了新提交，这次的结果不提交")
    t = tree(repo, base)
    idx = cfg.runtime / "tmp-index"
    idx.unlink(missing_ok=True)
    ts = f"{int(when or time.time())} +0000"
    env = {"GIT_INDEX_FILE": str(idx.resolve()), "GIT_AUTHOR_DATE": ts, "GIT_COMMITTER_DATE": ts}
    try:
        git(repo, "read-tree", base, env=env)
        paths = "".join(f"{(stage / f).resolve().as_posix()}\n" for f in ch["changed"])
        shas = git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths", data=paths.encode("utf-8")).decode().split()
        rows = "".join(f"{t[f][0]} {s}\t{f}\0" for f, s in zip(ch["changed"], shas, strict=True))
        git(repo, "update-index", "-z", "--index-info", env=env, data=rows.encode("utf-8"))
        new_tree = git(repo, "write-tree", env=env).decode().strip()
        new = git(repo, "commit-tree", new_tree, "-p", base, "-F", "-", env=env, data=message.encode("utf-8")).decode().strip()
    finally:
        idx.unlink(missing_ok=True)
        idx.with_name(idx.name + ".lock").unlink(missing_ok=True)
    if approve:
        mark_ready(cfg, new, approve)
    _advance(repo, branch, base, new)
    for b in cfg["publish"]["mirror_branches"]:
        if git(repo, "rev-parse", "-q", "--verify", f"refs/heads/{b}", check=False).decode().strip() == base:
            git(repo, "update-ref", f"refs/heads/{b}", new, base)
    return new, ch["changed"]


def _advance(repo: Path, branch: str, base: str, new: str) -> None:
    """分支从 base 快进到 new；工作区正停在这个分支上时连文件一起更新（本地有没提交的同名改动时 git 会拒绝，不会丢）。"""
    stale_lock(repo)
    head = git(repo, "symbolic-ref", "-q", "--short", "HEAD", check=False).decode().strip()
    if head != branch:
        git(repo, "update-ref", f"refs/heads/{branch}", new, base)
        return
    for i in range(6):                # 别的 git 命令正在用工作区时等一会儿
        try:
            git(repo, "merge", "--ff-only", "-q", new)
            return
        except RepoError as e:
            if "index.lock" not in str(e) or i == 5:
                raise
            time.sleep(5)


def stale_lock(repo: Path, age: int = 1800) -> None:
    """git 中断会留下 index.lock，挡住以后所有改工作区的操作（12-21 遇到过）。超过半小时的挪到一边。"""
    p = repo / ".git" / "index.lock"
    if p.is_file() and time.time() - p.stat().st_mtime > age:
        os.replace(p, p.with_name("index.lock.stale"))


def dirty_docs(repo: Path) -> int:
    """docs/ 里没提交的改动有几处。有的话最后提交时一定会被 git 拒绝，不如一开始就停。"""
    b = git(repo, "--no-optional-locks", "status", "--porcelain", "--untracked-files=no", "--", "docs")
    return len([x for x in b.decode("utf-8", "replace").splitlines() if x.strip()])


def tidy(repo: Path, limit: int = 300) -> bool:
    """零散对象多了就并成一个包。推送的机器经共享文件夹读仓库时，逐个读零散文件极慢（12-22 一次推送读了 6 分钟还没读完）。"""
    n = int(git(repo, "count-objects").split()[0])
    if n <= limit:
        return False
    try:
        git(repo, "repack", "-a", "-d", "-q", timeout=1800)
    except (RepoError, subprocess.TimeoutExpired):
        return False                    # 整理不成不影响发布
    return True


# ---------------------------------------------------------------- 推送
def _json(p: Path, default):
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return default


def write_safe(p: Path, txt: str) -> None:
    """先写临时文件、落盘、再替换：断电后要么是旧的要么是新的，不会是半截或全零。"""
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        fh.write(txt)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, p)


def mark_ready(cfg: Settings, sha: str, end: str) -> None:
    """记下检查通过、可以推送的提交（只留最近 50 个）。"""
    p = cfg.runtime / "ready.json"
    r = [x for x in _json(p, []) if x["commit"] != sha][-49:] + [{"commit": sha, "end": end}]
    write_safe(p, json.dumps(r, ensure_ascii=False, indent=1))


def sync(cfg: Settings) -> str:
    """取远端，把别处推上去的提交（例如改了代码）快进到本地。返回一句话。"""
    repo, b, r = cfg.root, cfg["publish"]["branch"], cfg["publish"]["remote"]
    net(repo, "fetch", "-q", r, b)
    lo, up = rev(repo, f"refs/heads/{b}"), rev(repo, f"refs/remotes/{r}/{b}")
    if lo == up or is_ancestor(repo, up, lo):
        return "本地不落后"
    if not is_ancestor(repo, lo, up):
        raise RepoError(f"本地 {b} 和 GitHub 上的分叉了，要人合并")
    _advance(repo, b, lo, up)
    return f"已快进到 GitHub 上的 {up[:7]}"


def push(cfg: Settings) -> dict:
    """推送检查通过的提交。返回 {pushed, commit, behind}；要人处理的情况抛 RepoError。"""
    repo, b, r = cfg.root, cfg["publish"]["branch"], cfg["publish"]["remote"]
    lo = rev(repo, f"refs/heads/{b}")
    if lo == rev(repo, f"refs/remotes/{r}/{b}"):        # 没有新提交：不用联网
        return {"pushed": False, "commit": lo}
    net(repo, "fetch", "-q", r, b)
    up = rev(repo, f"refs/remotes/{r}/{b}")
    if lo == up:
        return {"pushed": False, "commit": lo}
    if not is_ancestor(repo, up, lo):
        raise RepoError(f"GitHub 上的 {b} 有本地没有的提交，先合并再推")
    todo = git(repo, "rev-list", f"{up}..{lo}", "--").decode().split()
    ok = {x["commit"] for x in _json(cfg.runtime / "ready.json", [])}
    odd = [c[:7] for c in todo if c not in ok]
    if odd:
        raise RepoError(f"有 {len(odd)} 个提交不是每日流程检查通过的（{'、'.join(odd[:5])}），不自动推送，请人推")
    net(repo, "push", "-q", r, f"{lo}:refs/heads/{b}", timeout=900)
    net(repo, "fetch", "-q", r, b)
    if rev(repo, f"refs/remotes/{r}/{b}") != lo:
        raise RepoError("推送后 GitHub 上的提交号对不上")
    return {"pushed": True, "commit": lo, "count": len(todo)}


def live_ok(cfg: Settings, ref: str, wait: int = 900, step: int = 30) -> bool:
    """等 GitHub Pages 发布完，核对线上首页与提交里的逐字节相同。"""
    want = hashlib.sha256(show(cfg.root, ref, "docs/index.html")).hexdigest()
    url, t0 = cfg["publish"]["site"], time.time()
    while True:
        try:
            q = urllib.request.Request(f"{url}?t={int(time.time())}", headers={"Cache-Control": "no-cache", "User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(q, timeout=30) as f:
                if hashlib.sha256(f.read()).hexdigest() == want:
                    return True
        except OSError:
            pass
        if time.time() - t0 + step > wait:
            return False
        time.sleep(step)
