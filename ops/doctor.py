"""体检：能不能跑每日流程。只看，不改任何东西；不显示令牌内容。"""
from __future__ import annotations

import importlib.metadata as md
import re
import shutil
import sys
from pathlib import Path

from . import clock, repo
from .pack import NEED
from .settings import Settings


def packages(root: Path) -> list[str]:
    """和 requirements.txt 写的版本不同的包。"""
    bad = []
    for ln in (root / "requirements.txt").read_text("utf-8").splitlines():
        m = re.match(r"([A-Za-z0-9_.-]+)==(\S+)", ln.strip())
        if m:
            try:
                v = md.version(m[1])
            except md.PackageNotFoundError:
                v = "没装"
            if v != m[2]:
                bad.append(f"{m[1]} 要 {m[2]}，现在{' ' if v[0].isdigit() else ''}{v}")
    return bad


def doctor(cfg: Settings, online: bool = False) -> int:
    fail, warn = [], []

    def say(ok: bool, good: str, bad: str, only_warn: bool = False):
        print(f"  [{'通过' if ok else '提醒' if only_warn else '不过'}] {good if ok else bad}")
        if not ok:
            (warn if only_warn else fail).append(bad)

    say(sys.version_info >= (3, 11), f"Python {sys.version.split()[0]}", "Python 要 3.11 以上")
    p = packages(cfg.root)
    say(not p, "依赖版本和 requirements.txt 一致", "依赖不对：" + "；".join(p[:6]) + "。运行 pip install -r requirements.lock")
    miss = [d for d in NEED if not (cfg.data / d).is_dir()]
    say(not miss, "数据目录齐全", "数据目录缺：" + "、".join(miss))
    try:
        from mstate.collect.client import read_token
        read_token(cfg.token)
        say(True, "tushare 令牌在", "")
        tok = True
    except (SystemExit, OSError):
        say(False, "", "没有可用的 tushare 令牌：放进 secrets/tushare_token.txt，或设环境变量 TUSHARE_TOKEN")
        tok = False
    if cfg.data.is_dir():
        free = shutil.disk_usage(cfg.data).free / 1e9
        say(free >= cfg["disk"]["stop_gb"], f"磁盘可用 {free:.0f} GB", f"磁盘只剩 {free:.0f} GB，低于 {cfg['disk']['stop_gb']} GB")
    b = cfg["publish"]["branch"]
    try:
        have = repo.site_asof(cfg.root, f"refs/heads/{b}")
        say(True, f"仓库 {b} 在 {repo.rev(cfg.root, f'refs/heads/{b}')[:7]}，网站数据到 {clock.dash(have)}", "")
        dirty = [x for x in repo.git(cfg.root, "status", "--porcelain", "--untracked-files=no").decode().splitlines() if x[3:].strip('"').startswith("docs/")]
        say(not dirty, "docs/ 没有未提交的改动", f"docs/ 有 {len(dirty)} 处未提交的改动，会挡住自动提交")
        who = all(repo.git(cfg.root, "config", "--get", k, check=False).strip() for k in ("user.name", "user.email"))
        say(who, "提交署名已设", "没设提交署名：git config user.name / user.email")
    except repo.RepoError as e:
        say(False, "", str(e))
    if not miss:
        cal = clock.trade_days(cfg.data)
        left = sum(d >= clock.now().strftime("%Y%m%d") for d in cal)
        say(left > 20, f"交易日历到 {clock.dash(cal[-1])}", f"交易日历只剩 {left} 天，要更新 mstate/collect/specs.py 里 trade_cal 的截止日", only_warn=left > 0)
    if online:
        if tok:
            import tempfile
            from mstate.collect.client import TS
            cfg.runtime.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=cfg.runtime) as t:
                code, msg, df, *_ = TS(read_token(cfg.token), Path(t) / "calls.jsonl").call("trade_cal", {"exchange": "SSE", "start_date": "20260105", "end_date": "20260105"})
            say(code == 0 and len(df) == 1, "tushare 接口能用", f"tushare 接口不能用：{msg[:100]}")
        if cfg["publish"]["push"] == "here":
            try:
                repo.git(cfg.root, "ls-remote", "--heads", cfg["publish"]["remote"], b, timeout=60)
                repo.git(cfg.root, "push", "--dry-run", "-q", cfg["publish"]["remote"], f"{b}:{b}", timeout=120)
                say(True, "GitHub 能连，也有推送权限", "")
            except Exception as e:  # noqa: BLE001
                say(False, "", f"GitHub 推送不了：{str(e)[:150]}")
    if fail:
        print(f"FLOW HUMAN 有 {len(fail)} 项不过：" + "；".join(fail)[:400])
        return 1
    print("FLOW OK 体检通过" + (f"，提醒 {len(warn)} 条" if warn else ""))
    return 0
