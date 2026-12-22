"""装定时器。Linux 用 systemd 用户定时器，Windows 用任务计划程序；时刻取 config/ops.toml 的 [schedule]，都是北京时间。

两种角色：
  daily  周一到周五按各档时刻跑 `python -m ops daily`。前一档做完了，后面几档发现没有新交易日就直接结束。
  push   每 10 分钟跑一次 `python -m ops push`，只在「计算和推送分在两台机器」时用（push = other）。
关机错过的，开机后补跑一次；漏掉的交易日会一次补齐。文件里的路径按仓库现在的位置生成，搬了位置要重新 install。
"""
from __future__ import annotations

import datetime as dt
import os
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from . import clock
from .settings import Settings

TASK = "A股择时看板每日更新"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- Linux
def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'


def unit_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"


def units(cfg: Settings, role: str, python: str | None = None, root: str | None = None) -> dict[str, str]:
    """→ {文件名: 内容}。"""
    root, name = root or str(cfg.root), f"ashare-{role}"
    if any(c in root for c in '\n"\\'):
        raise SystemExit("FLOW HUMAN 仓库所在路径里有引号、反斜杠或换行，systemd 写不了，换个位置")
    if role == "daily":
        what, when = "A股择时看板每日更新", [f"OnCalendar=Mon..Fri *-*-* {s}:00 Asia/Shanghai" for s in cfg["schedule"]["slots"]]
        limit = "5h"
    else:
        what, when, limit = "A股择时看板推送到 GitHub", ["OnCalendar=*:0/10"], "30min"
    svc = ["[Unit]", f"Description={what}", "", "[Service]", "Type=oneshot", f"WorkingDirectory={root.replace('%', '%%')}",
           "Environment=PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1",
           f"ExecStart={_q(python or sys.executable)} -m ops {role}",
           "SuccessExitStatus=3", f"TimeoutStartSec={limit}", ""]
    tmr = ["[Unit]", f"Description={what}（定时）", "", "[Timer]", *when, "Persistent=true", "AccuracySec=1min", "",
           "[Install]", "WantedBy=timers.target", ""]
    return {f"{name}.service": "\n".join(svc), f"{name}.timer": "\n".join(tmr)}


def _ctl(*a: str) -> tuple[int, str]:
    p = subprocess.run(["systemctl", "--user", *a], capture_output=True, text=True, timeout=60)
    return p.returncode, (p.stdout + p.stderr).strip()


def linger() -> bool:
    import getpass
    return (Path("/var/lib/systemd/linger") / getpass.getuser()).exists()


# ---------------------------------------------------------------- Windows
def task_xml(cfg: Settings, python: str | None = None, today: dt.date | None = None) -> str:
    """任务计划程序的任务定义。时刻写成 UTC（结尾 Z），不依赖机器的时区设置。"""
    slots = sorted(cfg["schedule"]["slots"])
    day = today or clock.now().date()
    trig = []
    for s in slots:
        t = dt.datetime.combine(day, clock.hhmm(s), clock.BJ).astimezone(dt.timezone.utc)
        if t.date() != day:
            raise SystemExit("FLOW HUMAN 定时要在北京时间 08:00 以后（换成 UTC 后还在同一天）")
        days = "".join(f"<{d} />" for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"))
        trig.append(f"<CalendarTrigger><StartBoundary>{t:%Y-%m-%dT%H:%M:%SZ}</StartBoundary><Enabled>true</Enabled>"
                    f"<ScheduleByWeek><DaysOfWeek>{days}</DaysOfWeek><WeeksInterval>1</WeeksInterval></ScheduleByWeek></CalendarTrigger>")
    exe = Path(python or sys.executable)
    if exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").is_file():
        exe = exe.with_name("pythonw.exe")          # 后台跑，不弹黑窗口
    return ('<?xml version="1.0" encoding="UTF-16"?>\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">'
            f"<RegistrationInfo><Description>{escape(TASK)}：抓数据、计算、检查、提交。停用或删除不影响已有数据。</Description></RegistrationInfo>"
            f"<Triggers>{''.join(trig)}</Triggers>"
            '<Principals><Principal id="Author"><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>'
            "<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>"
            "<StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable>"
            "<ExecutionTimeLimit>PT5H</ExecutionTimeLimit><Enabled>true</Enabled>"
            "<Priority>5</Priority></Settings>"            # 默认是 7（低优先级），12-22 实测采集慢一倍；5 是正常优先级
            f'<Actions Context="Author"><Exec><Command>{escape(str(exe))}</Command><Arguments>-X utf8 -B -m ops daily</Arguments>'
            f"<WorkingDirectory>{escape(str(cfg.root))}</WorkingDirectory></Exec></Actions></Task>\n")


def _sch(*a: str) -> tuple[int, str]:
    p = subprocess.run(["schtasks", *a], capture_output=True, creationflags=NO_WINDOW, timeout=60)
    return p.returncode, (p.stdout + p.stderr).decode("mbcs" if os.name == "nt" else "utf-8", "replace").strip()


# ---------------------------------------------------------------- 命令
def run(cfg: Settings, action: str, role: str) -> int:
    if os.name == "nt":
        if role != "daily":
            print("FLOW HUMAN Windows 上只装 daily；推送由有 GitHub 凭据的那台 Linux 机器做")
            return 1
        return _windows(cfg, action)
    return _linux(cfg, action, role)


def _windows(cfg: Settings, action: str) -> int:
    if action == "print":
        print(task_xml(cfg))
        return 0
    if action == "install":
        cfg.runtime.mkdir(parents=True, exist_ok=True)
        x = cfg.runtime / "task.xml"
        x.write_text(task_xml(cfg), "utf-16")
        code, out = _sch("/Create", "/TN", TASK, "/XML", str(x), "/F")
        x.unlink(missing_ok=True)
        print(f"FLOW {'OK' if code == 0 else 'HUMAN'} " + (f"计划任务「{TASK}」已建好：周一到周五北京时间 {'、'.join(cfg['schedule']['slots'])}" if code == 0
                                                           else f"建计划任务失败：{out[:200]}"))
    elif action == "remove":
        code, out = _sch("/Delete", "/TN", TASK, "/F")
        print(f"FLOW {'OK 计划任务已删除' if code == 0 else 'HUMAN 删除失败：' + out[:200]}")
    else:
        code, _ = _sch("/Query", "/TN", TASK)
        print("FLOW OK 计划任务在" if code == 0 else "FLOW HUMAN 没有装计划任务，运行 python -m ops timers install")
    return 0 if code == 0 else 1


def _linux(cfg: Settings, action: str, role: str) -> int:
    files, d, tmr = units(cfg, role), unit_dir(), f"ashare-{role}.timer"
    if action == "print":
        for n, txt in files.items():
            print(f"# {n}\n{txt}")
        return 0
    if not shutil.which("systemctl"):
        print("FLOW HUMAN 这台机器没有 systemctl，装不了定时器")
        return 1
    if action == "install":
        d.mkdir(parents=True, exist_ok=True)
        for n, txt in files.items():
            (d / n).write_text(txt, "utf-8", newline="\n")
        _ctl("daemon-reload")
        code, out = _ctl("enable", "--now", tmr)
        if code:
            print(f"FLOW HUMAN 启用定时器失败：{out[:200]}")
            return 1
        if not linger():
            print("FLOW HUMAN 定时器装好了，但这个用户没登录时不会触发：请管理员执行 loginctl enable-linger 加用户名")
            return 1
        print(f"FLOW OK {tmr} 已启用" + (f"：周一到周五北京时间 {'、'.join(cfg['schedule']['slots'])}" if role == "daily" else "：每 10 分钟一次"))
        return 0
    if action == "remove":
        _ctl("disable", "--now", tmr)
        for n in files:
            (d / n).unlink(missing_ok=True)
        _ctl("daemon-reload")
        print(f"FLOW OK {tmr} 已删除")
        return 0
    same = all((d / n).is_file() and (d / n).read_text("utf-8") == txt for n, txt in files.items())
    on = _ctl("is-active", tmr)[1] == "active"
    if same and on:
        print(f"FLOW OK {tmr} 在运行")
        return 0
    print(f"FLOW HUMAN {tmr} " + ("没有运行" if same else "没装，或装的是别的位置") + f"，运行 python -m ops timers install --role {role}")
    return 1
