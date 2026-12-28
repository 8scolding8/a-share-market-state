"""网页右上角「数据到哪天」要用的两样东西，都由每日流程写：

- 更新记录（record、stamp）：这一版是哪次更新做出来的，几点开始、每一步多久、过了几项检查。检查全过以后、提交以前写进 docs/index.html，跟着网站一起发布。
- 状态文件（status）：正在更新、没抓完、没过检查，页面自己看不出来，要靠它。默认不写（config/ops.toml 的 [page]）；
  网站是静态的，写出来的文件怎么放到网上由主人定，这里只管写在 status_file 指的地方，不发布。

两样都会公开：只写步骤、时间、项数和检查的名字，不写日志原文、数据源的报错、路径。
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from . import clock, repo
from .settings import Settings

STEPS = ("定日期", "抓数据", "计算", "检查", "提交", "上线")      # 和 docs/shell.js 的 NAMES 一致
PLAIN = {"supp": "国债收益率、股息率", "erp3_fetch": "股债性价比原料", "erp3": "股债性价比", "iv": "期权隐含波动率", "build": "整理行情",
         "libextra": "中证风格指数", "lib": "三级指标", "run": "市场状态和网页"}
STATES = ("run", "fail", "back", "stop", "ok")   # 正在更新、没抓完（会自动再试）、没过检查、别的原因停了（后两种要人处理）、已上线


def _lines(p: Path) -> list[dict]:
    out = []
    for ln in p.read_text("utf-8").splitlines()[-60:] if p.is_file() else []:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def late_after(slots: list[str]) -> str:
    """过了几点还没有当天的数据才算晚了：最后一档开始后再给一小时（正常 22 分钟做完，加上推送和上线）。"""
    t = dt.datetime.combine(dt.date(2000, 1, 1), clock.hhmm(max(slots))) + dt.timedelta(hours=1)
    return t.strftime("%H:%M") if t.date() == dt.date(2000, 1, 1) else "23:59"


def record(cfg: Settings, rep: dict, files: int, now: dt.datetime, cal: list[str]) -> dict:
    """rep：daily.Run.rep，这时检查都已经过了。cal：交易日历（YYYYMMDD），后面 30 个交易日写进页面，页面靠它算晚了几天。"""
    secs = lambda *names: round(sum(s["secs"] for s in rep["steps"] if s["step"] in names), 1)  # noqa: E731
    c, target = rep.get("collect") or {}, rep["target"]
    sub = [[PLAIN.get(s["step"], s["step"]), s["secs"]] for u in rep.get("update", []) for s in u.get("steps", []) if s.get("secs")]
    calc = secs("增量计算", "整段重算")
    tries = [[f"{r['run'][9:11]}:{r['run'][11:13]}", False] for r in _lines(cfg.runtime / "history.jsonl")
             if r.get("target") == target and r.get("result") != "OK" and r.get("run", "")[:8] == now.strftime("%Y%m%d")]
    return {"frm": clock.dash(rep["site_before"]), "to": clock.dash(target), "start": rep["started_bj"], "end": now.strftime("%H:%M"),
            "full": bool(rep.get("full")), "collect": {"s": secs("采集"), "calls": int(c.get("calls") or 0), "rev": int(c.get("revisions") or 0)},
            "calc": {"s": calc, "sub": sub or [["计算", calc]]},
            "test": {"s": secs("测试和文档"), "ok": sum(bool(x["ok"]) for x in rep["checks"]), "n": len(rep["checks"]),
                     "cases": sum(int(x.get("passed", 0)) for x in rep["checks"]), "items": [[x["name"], bool(x["ok"])] for x in rep["checks"]]},
            "files": files, "tries": [*tries, [rep["started_bj"][11:], True]], "next": [clock.dash(d) for d in cal if d > target][:30],
            "late_after": late_after(cfg["schedule"]["slots"]), "status_url": cfg["page"]["status_url"] or None}


def stamp(stage: Path, rec: dict) -> None:
    """写进临时副本的首页。页面别处一个字不动。"""
    from mstate.site.shell import stamp as into
    p = stage / "docs" / "index.html"
    p.write_text(into(p.read_text("utf-8"), rec), encoding="utf-8", newline="\n")


def put(cfg: Settings, stage: Path, rep: dict, files: int, cal: list[str], check) -> str:
    """盖上更新记录，再用 check() 查一遍。盖不上、查不过就退回没盖的那一版：页面少一块说明，不耽误当天的数据。返回空串，或没盖上的原因（记进 last.json）。"""
    p = stage / "docs" / "index.html"
    if not p.is_file():
        return "没有首页"
    old = p.read_bytes()
    try:
        stamp(stage, record(cfg, rep, files, clock.now(), cal))
        why = "、".join(c["name"] for c in check() if not c["ok"])
    except Exception as e:  # noqa: BLE001 只是一块说明，什么错都不该拦住发布
        why = type(e).__name__
    if why:
        p.write_bytes(old)
        print(f"更新记录没写上（{why}），首页照旧发布", flush=True)
    return why


# ---------------------------------------------------------------- 状态文件
def status_path(cfg: Settings) -> Path | None:
    f = cfg["page"]["status_file"]
    return (cfg.runtime / f) if f else None        # 写绝对路径时，拼出来就是那个绝对路径


def next_slot(now: dt.datetime, slots: list[str]) -> str:
    """今天还有没有下一次；没有就是空。"""
    return next((s for s in sorted(slots) if clock.hhmm(s) > now.time()), "")


def status(cfg: Settings, rep: dict, state: str, step: int | None = None, live: bool = False) -> dict | None:
    """写一次状态。没开（status_file 是空的）就什么都不做；写不成也不影响更新本身。rep 里没有目标日（还没开始就停了，例如上一次还在跑）时不写。"""
    p = status_path(cfg)
    if p is None or not rep.get("target"):
        return None
    now = clock.now()
    at = now.strftime("%Y-%m-%d %H:%M")
    try:
        old = json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        old = {}
    if old.get("run") != rep.get("run"):
        old = {}
    step = step or old.get("step") or 1
    out = {"v": 1, "run": rep.get("run"), "state": state, "at": at, "to": clock.dash(rep["target"]), "site": clock.dash(rep["site_before"]) if rep.get("site_before") else None,
           "step": step, "step_at": old["step_at"] if old.get("step") == step and old.get("step_at") else at, "start": (rep.get("started_bj") or at)[11:]}
    if state == "fail":
        out["next"] = next_slot(now, cfg["schedule"]["slots"])
    if state == "back":
        bad = [c["name"] for c in rep.get("checks", []) if not c["ok"]]
        out.update({"ok": sum(bool(c["ok"]) for c in rep["checks"]), "n": len(rep["checks"]), "what": f"没过：{bad[0]}" if bad else ""})
    if live:
        out["live"] = at
    try:
        repo.write_safe(p, json.dumps(out, ensure_ascii=False))
    except OSError:
        return None
    return out


def finish(cfg: Settings, rep: dict, kind: str) -> dict | None:
    """一次运行结束时的状态。做完了的（OK）不在这里写：提交后等上线，推送并核对成功时才写 ok。"""
    if kind == "OK" or rep.get("commit") or rep.get("idle"):
        return None                                   # 已经提交、只差推送：下一次自动再推，仍算第 6 步
    if kind == "WAIT":
        return status(cfg, rep, "fail")
    p = status_path(cfg)
    if not rep.get("steps") and p is not None and p.is_file():      # 失败过两次以后不再自动重试的那几次：什么都没跑，留着上一次写的
        return None
    return status(cfg, rep, "back" if any(not c["ok"] for c in rep.get("checks", [])) else "stop")
