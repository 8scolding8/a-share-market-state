"""每日流程（ops/）：目标交易日、配置、发布前检查、提交和推送、定时器、搬迁打包。不联网，不碰真实数据和真实仓库。"""
import datetime as dt
import json
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import pytest

from ops import clock, daily, gates, pack, repo, settings, timers

CAL = ["20261217", "20261218", "20261221", "20261222", "20261231", "20270104"]


def bj(s):
    return dt.datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=clock.BJ)


# ---------------------------------------------------------------- 时间
@pytest.mark.parametrize("now, want", [
    ("2026-12-22 18:00", "20261222"),      # 收盘后：今天
    ("2026-12-22 17:59", "20261221"),      # 没到点：上一个交易日
    ("2026-12-22 09:00", "20261221"),      # 昨晚关机，今早补
    ("2026-12-21 08:00", "20261218"),      # 周一早上补周五
    ("2026-12-19 20:00", "20261218"),      # 周末
    ("2027-01-01 20:00", "20261231"),      # 元旦休市
])
def test_target_day(now, want):
    assert clock.target_day(bj(now), CAL, "18:00") == want


def test_target_day_stops_when_calendar_runs_out():
    with pytest.raises(SystemExit, match="交易日历"):
        clock.target_day(bj("2027-01-05 20:00"), CAL, "18:00")


def test_last_slot():
    s = ["18:30", "22:30"]
    assert not clock.is_last_slot(bj("2026-12-22 21:30"), s)
    assert clock.is_last_slot(bj("2026-12-22 22:30"), s) and clock.is_last_slot(bj("2026-12-22 23:10"), s)


# ---------------------------------------------------------------- 配置
def test_local_config_overrides_and_rejects_unknown(tmp_path):
    (tmp_path / "l.toml").write_text('[paths]\ndata = "../data"\n[publish]\npush = "other"\n', "utf-8")
    c = settings.load(local=tmp_path / "l.toml")
    assert c["publish"]["push"] == "other" and c["publish"]["branch"] == "main"      # 没写的用默认
    assert c.data == settings.ROOT / "../data" and c.runtime == settings.ROOT / "runtime"
    (tmp_path / "l.toml").write_text('[paths]\ndatta = "x"\n', "utf-8")
    with pytest.raises(SystemExit, match="paths.datta"):
        settings.load(local=tmp_path / "l.toml")


# ---------------------------------------------------------------- 仓库
def g(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def lib_index(day):
    return f'window.MSLibIdx={{"asof":"{day}","x":1}};\n'


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    """一个小仓库 + 一个当 GitHub 用的裸仓库。只建一次，每个测试拷一份（Windows 上起 git 进程慢）。"""
    d = tmp_path_factory.mktemp("repo")
    r, up = d / "work", d / "up.git"
    (r / "docs").mkdir(parents=True)
    (r / "config").mkdir()
    (r / "config" / "ops.toml").write_text((settings.ROOT / "config" / "ops.toml").read_text("utf-8"), "utf-8")
    (r / "docs" / "lib-index.js").write_text(lib_index("2026-12-18"), "utf-8", newline="\n")
    (r / "docs" / "说明.md").write_text("旧\n", "utf-8", newline="\n")
    (r / "code.py").write_text("x = 1\n", "utf-8", newline="\n")
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(up)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.invalid"), ("core.autocrlf", "false")):
        g(r, "config", k, v)
    g(r, "add", "-A")
    g(r, "commit", "-qm", "base")
    g(r, "remote", "add", "origin", str(up))
    g(r, "push", "-q", "origin", "main")
    return d


@pytest.fixture
def cfg(template, tmp_path):
    for n in ("work", "up.git"):
        shutil.copytree(template / n, tmp_path / n)
    g(tmp_path / "work", "remote", "set-url", "origin", str(tmp_path / "up.git"))
    c = settings.load(tmp_path / "work", local=tmp_path / "none.toml")
    c.runtime.mkdir()
    return c


def stage_of(cfg, name="s"):
    s = cfg.runtime / name
    repo.export(cfg.root, "main", s)
    return s


def test_commit_only_docs_in_utc(cfg):
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    assert repo.site_asof(cfg.root, base) == "20261218"
    (s / "docs" / "lib-index.js").write_text(lib_index("2026-12-21"), "utf-8", newline="\n")
    (s / "docs" / "说明.md").write_text("新\n", "utf-8", newline="\n")
    sha, files = repo.commit_docs(cfg, base, s, "数据更新到 2026-12-21（自动）\n", when=1_790_000_000)
    assert files == ["docs/lib-index.js", "docs/说明.md"]
    assert repo.rev(cfg.root, "main") == sha and repo.site_asof(cfg.root, sha) == "20261221"
    assert (cfg.root / "docs" / "说明.md").read_text("utf-8") == "新\n"                 # 工作区跟着更新
    raw = g(cfg.root, "cat-file", "commit", sha)
    assert raw.count("1790000000 +0000") == 2                                          # 作者和提交时间都记 UTC
    assert g(cfg.root, "status", "--porcelain", "--untracked-files=no") == ""


@pytest.mark.parametrize("what", ["code", "missing", "new", "same", "moved"])
def test_commit_refuses_anything_unexpected(cfg, what):
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    if what != "same":
        (s / "docs" / "lib-index.js").write_text(lib_index("2026-12-21"), "utf-8")
    if what == "code":
        (s / "code.py").write_text("x = 2\n", "utf-8")
    if what == "missing":
        (s / "docs" / "说明.md").unlink()
    if what == "new":
        (s / "docs" / "多出来.js").write_text("1", "utf-8")
    if what == "moved":                                                                # 运行期间别人提交了
        (cfg.root / "code.py").write_text("x = 3\n", "utf-8")
        g(cfg.root, "commit", "-qam", "别的改动")
    now = repo.rev(cfg.root, "main")
    with pytest.raises(repo.RepoError):
        repo.commit_docs(cfg, base, s, "m")
    assert repo.rev(cfg.root, "main") == now


def test_commit_keeps_uncommitted_edits(cfg):
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "说明.md").write_text("新\n", "utf-8")
    (cfg.root / "docs" / "说明.md").write_text("我正在改\n", "utf-8")
    with pytest.raises(repo.RepoError):
        repo.commit_docs(cfg, base, s, "m")
    assert (cfg.root / "docs" / "说明.md").read_text("utf-8") == "我正在改\n" and repo.rev(cfg.root, "main") == base


def test_push_only_checked_commits(cfg):
    assert repo.push(cfg)["pushed"] is False                                           # 没有新提交
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "说明.md").write_text("新\n", "utf-8")
    sha, _ = repo.commit_docs(cfg, base, s, "m")
    with pytest.raises(repo.RepoError, match="检查通过"):
        repo.push(cfg)                                                                 # 没记成通过：不推
    repo.mark_ready(cfg, sha, "20261221")
    assert repo.push(cfg) == {"pushed": True, "commit": sha, "count": 1}
    assert g(cfg.root, "ls-remote", "origin", "refs/heads/main").split()[0] == sha
    (cfg.root / "code.py").write_text("x = 9\n", "utf-8")                              # 夹着没检查过的代码提交：不推
    g(cfg.root, "commit", "-qam", "代码")
    with pytest.raises(repo.RepoError, match="检查通过"):
        repo.push(cfg)


def test_tidy_packs_loose_objects(cfg):
    assert repo.tidy(cfg.root) is False                                                    # 零散对象少：不动
    before = repo.rev(cfg.root, "main")
    assert repo.tidy(cfg.root, limit=1) is True
    assert repo.git(cfg.root, "count-objects").split()[0] == b"0" and repo.rev(cfg.root, "main") == before
    assert repo.show(cfg.root, "main", "code.py") == b"x = 1\n"


def test_timeout_kills_the_whole_process_tree(cfg, tmp_path):
    """git 起的子进程（这里用别名起一个会一直写文件的 shell）在超时后也要一起结束。"""
    f = tmp_path / "beat"
    with pytest.raises(subprocess.TimeoutExpired):
        repo.git(cfg.root, "-c", f"alias.slow=!while true; do date > '{f.as_posix()}'; sleep 0.2; done", "slow", timeout=3)
    f.unlink(missing_ok=True)
    time.sleep(1.5)
    assert not f.exists()


def test_network_trouble_retries_then_waits(cfg, monkeypatch, capsys):
    from ops import __main__ as cli
    monkeypatch.setattr(repo, "NET_WAIT", 0)
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "说明.md").write_text("新\n", "utf-8")
    sha, _ = repo.commit_docs(cfg, base, s, "m")
    repo.mark_ready(cfg, sha, "20261221")
    real, n = repo.git, []

    def flaky(fails, why):
        def f(r, *a, **k):
            if "fetch" in a or "push" in a:
                n.append(1)
                if len(n) <= fails:
                    raise repo.RepoError(why)
            return real(r, *a, **k)
        return f
    monkeypatch.setattr(repo, "git", flaky(99, "fatal: unable to access: Could not resolve host: github.com"))
    assert cli.push(cfg) == 3 and len(n) == repo.NET_TRIES and "FLOW WAIT" in capsys.readouterr().out
    n.clear()
    monkeypatch.setattr(repo, "git", flaky(99, "remote: Permission denied"))                # 权限问题不重试，直接找人
    assert cli.push(cfg) == 1 and len(n) == 1 and "FLOW HUMAN" in capsys.readouterr().out
    n.clear()
    monkeypatch.setattr(repo, "git", flaky(2, "error: RPC failed; curl 6"))                 # 断两次后恢复
    assert repo.push(cfg)["pushed"] is True


def test_sync_takes_code_from_remote_and_reports_fork(cfg, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "up.git"), str(other)], check=True)
    for k, v in (("user.name", "t"), ("user.email", "t@example.invalid")):
        g(other, "config", k, v)
    (other / "code.py").write_text("x = 5\n", "utf-8", newline="\n")
    g(other, "commit", "-qam", "远端改代码")
    g(other, "push", "-q", "origin", "main")
    assert "快进" in repo.sync(cfg) and (cfg.root / "code.py").read_text("utf-8") == "x = 5\n"
    (other / "code.py").write_text("x = 6\n", "utf-8")
    g(other, "commit", "-qam", "a")
    g(other, "push", "-q", "origin", "main")
    (cfg.root / "code.py").write_text("x = 7\n", "utf-8")
    g(cfg.root, "commit", "-qam", "b")
    with pytest.raises(repo.RepoError, match="分叉"):
        repo.sync(cfg)


# ---------------------------------------------------------------- 检查
def test_not_ready_splits_core_and_rest():
    rep = {"checks": [
        {"dataset": "daily", "level": "FAIL", "what": "有交易日没有数据", "detail": {"days": ["20261222"]}},
        {"dataset": "opt_daily_SSE", "level": "WARN", "what": "有交易日没有数据", "detail": {"days": ["20261222"]}},
        {"dataset": "sw_daily", "level": "WARN", "what": "最后一天早于 20261222", "detail": {}},
        {"dataset": "stk_limit", "level": "WARN", "what": "行数比前 20 天中位数少 10% 以上", "detail": {"days": {"20261222": 1}}},
        {"dataset": "margin_SSE", "level": "OK", "what": "都到 20261221 或以后", "detail": {}}]}
    assert gates.not_ready(rep, "20261222") == (["daily"], ["opt_daily_SSE", "sw_daily"])
    assert gates.not_ready({"checks": rep["checks"][1:2]}, "20261221") == ([], [])      # 缺的不是目标日


CHK = {"max_changed_states": 3, "max_lost_codes": 0, "min_size_ratio": 0.8}


def frames(d, days, cell=5, ind=1.0, lib=1.0):
    d.mkdir(exist_ok=True)
    ix = pd.DatetimeIndex(days)
    pd.DataFrame({"cell": cell, "trend": 0.1}, index=ix).to_parquet(d / "daily.parquet")
    pd.DataFrame({"WA": 1.0, "MS-15-01": ind}, index=ix).to_parquet(d / "indicators.parquet")
    pd.DataFrame({"MS-01-01": 1.0, "MS-02-05": lib}, index=ix).to_parquet(d / "lib_values.parquet")


def test_results_gate(tmp_path):
    old, new = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"], None
    new = [*old, "2026-12-21"]
    frames(tmp_path / "b", old)
    frames(tmp_path / "ok", new)
    r, note = gates.results(tmp_path / "b", tmp_path / "ok", "20261221", CHK)
    assert all(c["ok"] for c in r) and "改了 0 天" in note
    nan = float("nan")
    frames(tmp_path / "b0", old, cell=[nan] * 4 + [5])               # 早年没有状态：两边都是空值，不算改
    frames(tmp_path / "ok0", new, cell=[nan] * 4 + [5, 5])
    assert all(c["ok"] for c in gates.results(tmp_path / "b0", tmp_path / "ok0", "20261221", {**CHK, "max_changed_states": 0})[0])
    frames(tmp_path / "iv", new, ind=[1.0] * 5 + [nan])              # 方案用到的 IV 当天没有
    frames(tmp_path / "lost", new, lib=[1.0] * 5 + [nan])            # 三级指标当天少了一个
    frames(tmp_path / "flip", new, cell=[1, 1, 1, 1, 5, 5])          # 旧日子的状态改了 4 天
    frames(tmp_path / "short", old)                                  # 没算到目标日
    for k, name in (("iv", "方案用到的指标"), ("lost", "三级指标"), ("flip", "旧日子的市场状态"), ("short", "截止日")):
        r, _ = gates.results(tmp_path / "b", tmp_path / k, "20261221", CHK)
        assert [c["name"] for c in r if not c["ok"]] == [name], k


def pages(stage, hover='{"date":["2026-12-18","2026-12-21"]}', data='{"a":[1,null]}', asof="2026-12-21"):
    d = stage / "docs"
    (d / "lib").mkdir(parents=True)
    (d / "index.html").write_text(f'<p>截至 {asof}</p><script id="hover-data" type="application/json">{hover}</script>' + "x" * 3000, "utf-8")
    (d / "chart-data.js").write_text(f"window.__MS={data};\n", "utf-8")
    (d / "lib-index.js").write_text('window.MSLibIdx={"asof":"2026-12-21"};\n', "utf-8")
    (d / "oversold-data.js").write_text('window.MS_OVS={"x":1};\n', "utf-8")
    (d / "lib" / "MS-01.js").write_text('window.MSLibD=window.MSLibD||{};MSLibD["MS-01"]={"v":"a;}"};\n', "utf-8")


def test_site_gate_rejects_nan_wrong_day_and_shrunk(tmp_path):
    size = {"docs/index.html": 3100}
    pages(tmp_path / "ok")
    assert all(c["ok"] for c in gates.site(tmp_path / "ok", size, "20261221", CHK))
    pages(tmp_path / "nan", data='{"a":[1.0,NaN]}')                  # 旧看板云端 14 次失败就是这个
    pages(tmp_path / "day", hover='{"date":["2026-12-18"]}', asof="2026-12-18")
    for k, name in (("nan", ["网站数据格式"]), ("day", ["网站数据格式", "网站截止日"])):
        assert [c["name"] for c in gates.site(tmp_path / k, size, "20261221", CHK) if not c["ok"]] == name
    assert [c["name"] for c in gates.site(tmp_path / "ok", {"docs/index.html": 9000}, "20261221", CHK) if not c["ok"]] == ["网站文件大小"]


def test_privacy_gate(cfg, tmp_path, monkeypatch):
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    tok = "a1" * 20
    (cfg.root / "secrets").mkdir()
    cfg.token.write_text(f"token: {tok}\n", "utf-8")
    for name, txt, ok in (("a", "干净", True), ("b", r"C:\Users\someone\x", False), ("c", "/home/someone/x", False), ("d", f"k={tok}", False)):
        (tmp_path / name).write_text(txt, "utf-8")
        r = gates.privacy(tmp_path, [name], cfg)
        assert r["ok"] is ok and tok not in r["text"]


def test_every_test_file_runs_in_exactly_one_group():
    names = sorted(p.name for p in Path(__file__).parent.glob("test_*.py"))
    fixed = [f for g_ in gates.GROUPS for f in g_]
    assert len(fixed) == len(set(fixed)) and set(fixed) <= set(names)


# ---------------------------------------------------------------- 主流程
def test_daily_idle_wait_and_lock(cfg, monkeypatch, capsys):
    monkeypatch.setitem(cfg.raw["publish"], "push", "other")
    monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-19 20:00"))
    assert daily.main(cfg) == 0
    assert "FLOW OK 没有新的交易日，网站已经到 2026-12-18" in capsys.readouterr().out
    assert not (cfg.runtime / "today.txt").exists()                  # 空跑不覆盖上一次的结论
    with daily.lock(cfg):
        assert daily.main(cfg) == 3
        assert "上一次还在跑" in capsys.readouterr().out
    (cfg.runtime / "daily.lock").write_text("999999999", "utf-8")    # 上次中断留下的锁
    assert daily.main(cfg) == 0


def test_daily_stops_retrying_after_two_failures(cfg, monkeypatch, capsys):
    monkeypatch.setitem(cfg.raw["publish"], "push", "other")
    monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 20:30"))
    base = repo.rev(cfg.root, "main")
    row = json.dumps({"result": "HUMAN", "target": "20261221", "base": base, "ran": True})
    (cfg.runtime / "history.jsonl").write_text(f"{row}\n{row}\n", "utf-8")
    assert daily.main(cfg) == 1 and "已经失败过两次" in capsys.readouterr().out


class Fake:
    """假的采集和计算：按给定的几次结果写数据和网站，看主流程怎么走。"""

    def __init__(self, cfg, monkeypatch, tries, checks=()):
        self.cfg, self.tries, self.steps = cfg, list(tries), []
        monkeypatch.setitem(cfg.raw["publish"], "push", "other")
        monkeypatch.setitem(cfg.raw["disk"], "stop_gb", 0)
        monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
        cfg.work.mkdir(parents=True)
        frames(cfg.work / "derived", DAYS)
        (cfg.work / "derived" / "update_log.jsonl").write_text('{"date":"2026-12-20","full":true,"ok":true}\n', "utf-8")
        monkeypatch.setattr(gates, "site", lambda *a: [])
        monkeypatch.setattr(gates, "tests", self.tests)
        fake = self

        def step(run, name, cmd, cwd, log):
            fake.steps.append(name)
            run.rep["steps"].append({"step": name})
            if name == "采集":
                (run.dir / "collect").mkdir()
                (run.dir / "collect" / "report.json").write_text(json.dumps({"checks": list(checks), "calls": 1, "revisions": 0}), "utf-8")
                return 0
            for f in (cfg.work / "derived").glob("*.parquet"):
                f.unlink()
            kw = dict(fake.tries.pop(0))
            fake.ok = kw.pop("tests", True)
            frames(cfg.work / "derived", [*DAYS, "2026-12-21"], **kw)
            (run.stage / "docs" / "lib-index.js").write_text(lib_index("2026-12-21"), "utf-8", newline="\n")
            return 0
        monkeypatch.setattr(daily.Run, "step", step)

    def tests(self, stage, cfg, logdir):
        return [{"name": "测试 1", "ok": self.ok, "text": "1 passed" if self.ok else "1 failed"}]


DAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18"]


def test_daily_commits_when_checks_pass(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0
    assert "检查全过，已提交" in capsys.readouterr().out and f.steps == ["采集", "增量计算"]
    sha = repo.rev(cfg.root, "main")
    assert repo.site_asof(cfg.root, sha) == "20261221" and json.loads((cfg.runtime / "ready.json").read_text("utf-8"))[-1]["commit"] == sha
    msg = g(cfg.root, "log", "-1", "--format=%B")
    assert msg.startswith("数据更新到 2026-12-21（自动）") and "新增交易日：2026-12-21。增量计算。" in msg
    assert (cfg.runtime / "today.txt").read_text("utf-8").splitlines()[-1].startswith("FLOW OK 数据到 2026-12-21")
    assert daily.main(cfg) == 0 and "没有新的交易日" in capsys.readouterr().out


def test_daily_falls_back_to_full_when_tests_fail(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{"tests": False}, {}])                # 12-21 那次：增量后测试不过，整段重算后过
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and f.steps == ["采集", "增量计算", "整段重算"]
    assert "整段重算。" in g(cfg.root, "log", "-1", "--format=%B")


def test_rejected_result_never_becomes_the_baseline(cfg, monkeypatch, capsys):
    flip = {"cell": [1, 1, 1, 1, 1, 5]}                               # 旧日子的状态改了 5 天
    f = Fake(cfg, monkeypatch, [{}, flip, flip, flip, flip])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0
    f.steps.clear()
    base = repo.rev(cfg.root, "main")
    for i in (1, 2):                                                  # 第二次跑时，数据目录里已经是没过检查的结果
        monkeypatch.setattr(clock, "now", lambda i=i: bj(f"2026-12-21 19:0{i}"))
        assert daily.main(cfg, force=True) == 1
        assert "旧日子的市场状态" in capsys.readouterr().out
    assert repo.rev(cfg.root, "main") == base and f.steps == ["采集", "增量计算", "整段重算"] * 2


def test_daily_waits_when_today_is_incomplete(cfg, monkeypatch, capsys):
    late = [{"dataset": "opt_daily_SSE", "level": "WARN", "what": "有交易日没有数据", "detail": {"days": ["20261221"]}}]
    nan = float("nan")
    f = Fake(cfg, monkeypatch, [{"ind": [1.0] * 5 + [nan]}], late)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 3 and f.steps == ["采集"]               # 前几档：等下一档
    assert "opt_daily_SSE" in capsys.readouterr().out
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 22:30"))
    assert daily.main(cfg) == 3 and f.steps == ["采集", "采集", "增量计算"]      # 最后一档：算了发现 IV 缺，不发布也不白跑整段重算
    assert repo.site_asof(cfg.root, "main") == "20261218"


def test_prune_only_touches_run_folders(cfg):
    runs = cfg.runtime / "runs"
    for n in ("20261201-183000", "20261202-183000", "20261203-183000", "20261204-183000", "我的笔记"):
        (runs / n / "repo").mkdir(parents=True)
    daily._prune(cfg, 2, runs / "20261204-183000")
    assert sorted(p.name for p in runs.iterdir()) == ["20261203-183000", "20261204-183000", "我的笔记"]
    assert not (runs / "20261203-183000" / "repo").exists() and (runs / "我的笔记" / "repo").exists()


# ---------------------------------------------------------------- 定时器、搬迁
def test_systemd_units(cfg):
    u = timers.units(cfg, "daily", "/opt/venv/bin/python", "/srv/择时 看板")
    assert "OnCalendar=Mon..Fri *-*-* 18:30:00 Asia/Shanghai" in u["ashare-daily.timer"] and "Persistent=true" in u["ashare-daily.timer"]
    assert 'ExecStart="/opt/venv/bin/python" -m ops daily' in u["ashare-daily.service"] and "SuccessExitStatus=3" in u["ashare-daily.service"]
    assert "WorkingDirectory=/srv/择时 看板" in u["ashare-daily.service"]
    assert "OnCalendar=*:0/10" in timers.units(cfg, "push", "p", "/srv/x")["ashare-push.timer"]


def test_windows_task_uses_utc(cfg):
    x = timers.task_xml(cfg, r"C:\py\python.exe", dt.date(2026, 12, 22))
    r = ET.fromstring(x.split("\n", 1)[1])
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    st = [e.text for e in r.findall(".//t:StartBoundary", ns)]
    assert st[0] == "2026-12-22T10:30:00Z" and st[-1] == "2026-12-22T14:30:00Z" and len(st) == 5     # 北京 18:30～22:30
    assert r.find(".//t:StartWhenAvailable", ns).text == "true" and r.find(".//t:MultipleInstancesPolicy", ns).text == "IgnoreNew"
    assert r.find(".//t:WorkingDirectory", ns).text == str(cfg.root) and r.find(".//t:Priority", ns).text == "5"


def test_pack_and_verify(cfg, tmp_path, capsys):
    for d in pack.NEED:
        (cfg.data / d).mkdir(parents=True)
        (cfg.data / d / "x.parquet").write_bytes(d.encode())
    (cfg.data / "a-share-market-state-ts" / "cache").mkdir()
    (cfg.data / "a-share-market-state-ts" / "cache" / "big").write_text("不用带", "utf-8")
    (cfg.data / "别的目录").mkdir()
    (cfg.data / "别的目录" / "y").write_text("不用带", "utf-8")
    (cfg.root / "secrets").mkdir()
    cfg.token.write_text("a1" * 20, "utf-8")
    to = tmp_path / "新机器"
    assert pack.pack(cfg, to) == 0
    n = settings.load(to, local=tmp_path / "none.toml")
    man = json.loads((n.data / "MANIFEST.json").read_text("utf-8"))
    assert len(man["files"]) == len(pack.NEED) and man["asof"] == "20261218"
    assert not any("a1a1a1" in p.read_text("utf-8", "ignore") for p in to.rglob("*") if p.is_file() and ".git" not in p.parts)     # 令牌没带走
    assert repo.git(to, "remote", "get-url", "origin").decode().strip() == str(tmp_path / "up.git")
    assert pack.verify(n) == 0
    (n.data / "iv-ts" / "x.parquet").write_bytes(b"broken")
    assert pack.verify(n) == 1 and "iv-ts/x.parquet" in capsys.readouterr().out
    assert pack.pack(cfg, to) == 1                                                       # 不覆盖已有目录
