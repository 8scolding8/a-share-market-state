from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path

from . import __doc__ as DOC
from .settings import load


def behind(cfg) -> str | None:
    """该更新却没更新、该推送却没推送：流程自己停了的时候，today.txt 不会变，要主动比一比。没有 pandas 的机器跳过日期检查。"""
    from . import clock, repo
    try:
        b, r = cfg["publish"]["branch"], cfg["publish"]["remote"]
        lo = repo.rev(cfg.root, f"refs/heads/{b}")
        have = repo.site_asof(cfg.root, lo)
        cal, now = clock.trade_days(cfg.data), clock.now()
        want = clock.target_day(now, cal, "23:59")           # 当天的给到半夜，只看上一个交易日
        if have < want:
            return f"网站只到 {clock.dash(have)}，应该到 {clock.dash(want)}：看定时器还在不在（python -m ops timers status）、机器是不是一直没开"
        up = repo.rev(cfg.root, f"refs/remotes/{r}/{b}")
        if repo.site_asof(cfg.root, up) < want:
            return f"数据到 {clock.dash(have)} 的结果已经提交，但还没推送到 GitHub：看推送的定时器（python -m ops timers status --role push）"
    except ImportError:
        pass
    except repo.RepoError as e:
        return str(e)
    return None


def status(cfg) -> int:
    t = cfg.runtime / "today.txt"
    if not t.is_file():
        print("FLOW HUMAN 还没有跑过每日流程")
        return 1
    lines = t.read_text("utf-8").rstrip().splitlines()
    push = cfg.runtime / "push.json"
    print("\n".join(lines[:-1]))
    if push.is_file():
        p = json.loads(push.read_text("utf-8"))
        print(f"推送：{p.get('at_bj', '')} {p['commit'][:7]}，线上{'已更新到 ' + p['asof'] if p.get('live') else '没有核对成功' if p.get('live') is False else '没有变化'}")
    err = cfg.runtime / "push_error.txt"
    late = None if lines[-1].startswith("FLOW HUMAN") else f"推送没成功：{err.read_text('utf-8').strip()}" if err.is_file() else behind(cfg)
    if late:
        lines[-1] = f"FLOW HUMAN {late}"
    elif lines[-1].endswith("等另一台机器推送") or "等另一台机器推送；" in lines[-1]:        # 那台机器已经推完了，就照实说
        p = json.loads(push.read_text("utf-8")) if push.is_file() else {}
        if p.get("live") and p.get("asof", "") >= lines[-1][len("FLOW OK 数据到 "):][:10]:
            lines[-1] = f"FLOW OK 数据到 {p['asof']}，已推送，线上网站已更新"
    print(lines[-1])
    return 0 if lines[-1].startswith("FLOW OK") else 3 if lines[-1].startswith("FLOW WAIT") else 1


def push(cfg) -> int:
    from . import daily, repo
    err = cfg.runtime / "push_error.txt"                      # 推送在另一台机器上失败时，status 靠它知道
    try:
        print("FLOW OK " + daily.publish(cfg))
        err.unlink(missing_ok=True)
        return 0
    except repo.NetError as e:
        print(f"FLOW WAIT {e}，下一次自动再推")
        return 3
    except (daily.Human, repo.RepoError) as e:
        cfg.runtime.mkdir(parents=True, exist_ok=True)
        err.write_text(str(e), "utf-8")
        print(f"FLOW HUMAN {e}")
        return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ops", description=DOC, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("daily", help="跑一次每日流程")
    d.add_argument("--end", help="更新到这个交易日 YYYYMMDD（默认按北京时间自动定）")
    d.add_argument("--full", action="store_true", help="整段重算")
    d.add_argument("--force", action="store_true", help="没有新交易日、或同一天失败过也照跑")
    d.add_argument("--accept-history", action="store_true", help="改了公式、参数等，历史上的市场状态本来就该变：这一次放行")
    sub.add_parser("push", help="推送检查通过的提交并核对线上")
    sub.add_parser("status", help="最近一次的结果")
    o = sub.add_parser("doctor", help="体检")
    o.add_argument("--online", action="store_true", help="另外试一次 tushare 接口和 GitHub 权限")
    t = sub.add_parser("timers", help="装或卸定时器")
    t.add_argument("action", choices=["install", "status", "remove", "print"])
    t.add_argument("--role", choices=["daily", "push"], default="daily")
    k = sub.add_parser("pack", help="打成能搬走的文件夹")
    k.add_argument("--to", required=True)
    sub.add_parser("verify", help="按清单核对搬过来的数据")
    a = ap.parse_args(argv)
    cfg = load()
    if a.cmd == "daily":
        from .daily import main as f
        return f(cfg, a.end, a.full, a.force, a.accept_history)
    if a.cmd == "push":
        return push(cfg)
    if a.cmd == "status":
        return status(cfg)
    if a.cmd == "doctor":
        from .doctor import doctor
        return doctor(cfg, a.online)
    if a.cmd == "timers":
        from .timers import run
        return run(cfg, a.action, a.role)
    from . import pack
    return pack.pack(cfg, Path(a.to)) if a.cmd == "pack" else pack.verify(cfg)


if __name__ == "__main__":
    if sys.stdout is None or sys.stderr is None:          # 计划任务用 pythonw 启动，没有标准输出：写到 runtime/schedule.log（只留最近一次的）
        log = load().runtime / "schedule.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = io.TextIOWrapper(open(log, "wb", buffering=0), encoding="utf-8", write_through=True)
    elif os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
