"""每日流程（ops/）：目标交易日、配置、发布前检查、提交和推送、定时器、搬迁打包。不联网，不碰真实数据和真实仓库。"""
import datetime as dt
import json
import os
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import pytest

from ops import clock, daily, gates, pack, page, repo, settings, timers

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
    (cfg.runtime / "today.txt").write_text("x\ny\nFLOW OK z\n", "utf-8")
    monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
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
    assert cli.status(cfg) == 1                                                             # 推送失败在 status 里看得到
    capsys.readouterr()
    n.clear()
    monkeypatch.setattr(repo, "git", flaky(99, "SSL certificate problem: certificate has expired"))      # 证书问题不会自己好
    assert cli.push(cfg) == 1 and len(n) == 1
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
def low(name, level, day="20261222"):
    return {"dataset": name, "level": level, "what": "行数比前 20 天中位数少 10% 以上", "detail": {"days": {day: 1}, "median": 2.0}}


def test_not_ready_splits_core_and_rest():
    miss = lambda ds, lv: {"dataset": ds, "level": lv, "what": "有交易日没有数据", "detail": {"days": ["20261222"]}}
    behind = lambda ds, n, total, lv="WARN": {"dataset": ds, "level": lv, "what": "最后一天早于 20261222", "detail": {"n": n, "total": total}}
    rep = {"checks": [
        miss("daily", "FAIL"), miss("opt_daily_SSE", "WARN"), low("adj_factor", "WARN"), low("opt_daily_SZSE", "WARN"),      # 核心数据只出了一部分才算；期权合约到期后自然减少
        behind("sw_daily", 31, 31), behind("fund_daily", 1, 162), behind("index_daily", 1, 16),                              # 个别 ETF 停牌不算；指数缺一个也算
        {"dataset": "margin_SSE", "level": "OK", "what": "都到 20261221 或以后", "detail": {}}]}
    assert gates.not_ready(rep, "20261222") == (["adj_factor", "daily", "index_daily"], ["opt_daily_SSE", "sw_daily"])
    assert gates.not_ready({"checks": rep["checks"][:4]}, "20261221") == ([], [])        # 缺的不是目标日


CHK = {"max_changed_states": 3, "max_lost_codes": 0, "min_size_ratio": 0.8, "min_history": 3}
NEW = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21"]


def frames(d, days, cell=5, ind=1.0, lib=1.0):
    d.mkdir(exist_ok=True)
    ix = pd.DatetimeIndex(days)
    pd.DataFrame({"cell": cell, "trend": 0.1}, index=ix).to_parquet(d / "daily.parquet")
    pd.DataFrame({"WA": 1.0, "MS-15-01": ind}, index=ix).to_parquet(d / "indicators.parquet")
    pd.DataFrame({"MS-01-01": 1.0, "MS-02-05": lib}, index=ix).to_parquet(d / "lib_values.parquet")


def failed(b, k, days=("20261221",), chk=CHK, ref=None):
    r, more = gates.results(ref or gates.baseline(b), b, k, list(days), "20261221", chk)
    return [c["name"] for c in r if not c["ok"]], more


def test_results_gate(tmp_path):
    nan, inf, b = float("nan"), float("inf"), tmp_path / "b"
    wave = [1.0, 2.0, 1.0, 2.0, 1.0]
    frames(b, NEW[:-1], ind=wave, lib=wave)
    cases = {
        "ok": ({}, []),
        "iv": ({"ind": [*wave, nan]}, ["方案用到的指标"]),                     # 方案用到的 IV 当天没有
        "inf": ({"ind": [*wave, inf]}, ["方案用到的指标"]),
        "nocell": ({"cell": [5] * 5 + [nan]}, ["方案用到的指标"]),              # 当天没有市场状态
        "x1000": ({"ind": [*wave, 1500.0]}, ["数值合理"]),                     # 单位错、放大千倍
        "lost": ({"lib": [*wave, nan]}, ["三级指标"]),                         # 三级指标当天少了一个
        "flip": ({"cell": [1, 1, 1, 1, 5, 5]}, ["旧日子的市场状态"])}           # 旧日子的状态改了 4 天
    for k, (kw, want) in cases.items():
        frames(tmp_path / k, NEW, **{"ind": [*wave, 1.5], "lib": [*wave, 1.5], **kw})
        got, more = failed(b, tmp_path / k)
        assert got == want, k
    assert more["note"].startswith("旧日子的市场状态改了 4 天")
    assert failed(b, tmp_path / "lost", chk={**CHK, "optional_codes": ["MS-02-05"]})[0] == []      # 本来就时有时无的不算少
    frames(tmp_path / "short", NEW[:-1])                                       # 没算到目标日
    assert "截止日" in failed(b, tmp_path / "short")[0]
    frames(tmp_path / "b0", NEW[:-1], cell=[nan] * 4 + [5])                    # 早年没有状态：两边都是空值，不算改
    frames(tmp_path / "ok0", NEW, cell=[nan] * 4 + [5, 5])
    assert failed(tmp_path / "b0", tmp_path / "ok0", chk={**CHK, "max_changed_states": 0})[0] == []


def test_results_gate_checks_every_new_day(tmp_path):
    """停了几天后一次补齐：中间的日子整天没有，或者是空的，也要拦住。"""
    nan, b = float("nan"), tmp_path / "b"
    frames(b, NEW[:3])
    frames(tmp_path / "hole", [*NEW[:3], *NEW[4:]])
    frames(tmp_path / "nan", NEW, ind=[1.0] * 3 + [nan, 1.0, 1.0])
    days = ["20261217", "20261218", "20261221"]
    assert failed(b, tmp_path / "hole", days)[0] == ["新增的交易日"] and failed(b, tmp_path / "nan", days)[0] == ["方案用到的指标"]


def test_small_changes_add_up(tmp_path):
    """每次都只改一两天，累计起来超过门槛要拦住：底子里旧日子一直是第一次发布时的状态。"""
    frames(tmp_path / "v0", NEW[:4], cell=1)
    ref = gates.baseline(tmp_path / "v0")
    frames(tmp_path / "v1", NEW[:5], cell=[9, 9, 1, 1, 1])
    ref = gates.extend(ref, gates.baseline(tmp_path / "v1"))
    assert ref["cells"]["2026-12-14"] == 1 and ref["cells"]["2026-12-18"] == 1
    frames(tmp_path / "v2", NEW, cell=[9, 9, 9, 9, 1, 1])
    assert failed(tmp_path / "v1", tmp_path / "v2", ref=ref)[0] == ["旧日子的市场状态"]


HOVER = '{"date":["2026-12-18","2026-12-21"]}'


def pages(stage, hover=HOVER, data='{"tl":{"c":[1,2]},"a":[1,null]}', asof="2026-12-21", idx="2026-12-21", ovs="2026-12-21", cal="2026-12-21",
          home="2026-12-21", rec="null"):
    d = stage / "docs"
    (d / "lib").mkdir(parents=True)
    box = f'<script id="hover-data" type="application/json">{hover}</script>' if hover else ""
    box += f'<script id="update-data" type="application/json">{rec}</script>'
    (d / "index.html").write_text(f"<p>截至 {asof}</p>{box}" + "x" * 3000, "utf-8")
    (d / "home-data.js").write_text(f'window.MSHome={{"days":[{{"d":"2026-12-18"}},{{"d":"{home}"}}]}};\n', "utf-8")
    (d / "chart-data.js").write_text(f"window.__MS={data};\n", "utf-8")
    (d / "lib-index.js").write_text(f'window.MSLibIdx={{"asof":"{idx}"}};\n', "utf-8")
    (d / "oversold-data.js").write_text(f'window.MS_OVS={{"dates":["{ovs}"]}};\n', "utf-8")
    (d / "lib" / "_base.js").write_text(f'window.MSLibBase={{"cal":["{cal}"]}};\n', "utf-8")
    (d / "lib" / "MS-01.js").write_text('window.MSLibD=window.MSLibD||{};MSLibD["MS-01"]={"v":"a;}"};\n', "utf-8")


@pytest.mark.parametrize("kw, want", [
    ({}, []), ({"data": '{"tl":{"c":[1,2]},"a":[1.0,NaN]}'}, ["网站数据格式", "网站截止日"]),                    # 旧看板云端 14 次失败就是 NaN
    ({"asof": "2026-12-18"}, ["网站截止日"]), ({"hover": '{"date":["2026-12-18"]}'}, ["网站截止日"]), ({"hover": ""}, ["网站截止日"]),
    ({"idx": "2026-12-18"}, ["网站截止日"]), ({"ovs": "2026-12-18"}, ["网站截止日"]), ({"cal": "2026-12-18"}, ["网站截止日"]),
    ({"home": "2026-12-18"}, ["网站截止日"]), ({"rec": '{"to":"2026-12-18"}'}, ["网站截止日"]), ({"rec": '{"to":"2026-12-21"}'}, []),
    ({"rec": '{"to":"2026-12-21","s":NaN}'}, ["网站数据格式"]),
    ({"data": '{"tl":{"c":[1]}}'}, ["网站截止日"])])                                                              # 每一份数据都要到截止日
def test_site_gate(tmp_path, kw, want):
    pages(tmp_path, **kw)
    assert [c["name"] for c in gates.site(tmp_path, {"docs/index.html": 3200}, "20261221", CHK) if not c["ok"]] == want
    if not kw:
        assert [c["name"] for c in gates.site(tmp_path, {"docs/index.html": 9000}, "20261221", CHK) if not c["ok"]] == ["网站文件大小"]


@pytest.mark.parametrize("body, ok", [("def test_a(): pass\n", True), ("def test_a(): assert 0\n", False),
                                      ("import pytest\n@pytest.mark.skip(reason='没有计算结果')\ndef test_a(): pass\n", False)])
def test_all_skipped_is_not_a_pass(cfg, tmp_path, body, ok):
    st = tmp_path / "st"
    (st / "tests").mkdir(parents=True)
    (st / "scripts").mkdir()
    (st / "scripts" / "status_table.py").write_text("", "utf-8")
    (st / "tests" / "test_x.py").write_text(body, "utf-8")
    assert all(c["ok"] for c in gates.tests(st, cfg, tmp_path / "log")) is ok
    if ok:
        assert not all(c["ok"] for c in gates.tests(st, cfg, tmp_path / "log2", least=5))       # 比上次少跑很多也不行


def test_stuck_test_is_ended(cfg, tmp_path, monkeypatch):
    """测试卡住不结束时到时限就结束它，不挡后面几档。"""
    st = tmp_path / "st"
    (st / "tests").mkdir(parents=True)
    (st / "scripts").mkdir()
    (st / "scripts" / "status_table.py").write_text("", "utf-8")
    (st / "tests" / "test_x.py").write_text("import time\ndef test_a(): time.sleep(300)\n", "utf-8")
    monkeypatch.setattr(gates, "LIMIT", 4)
    t = time.time()
    bad = [c for c in gates.tests(st, cfg, tmp_path / "log") if not c["ok"]]
    assert time.time() - t < 60 and any("没跑完" in c["text"] for c in bad)


def test_privacy_gate(cfg, tmp_path, monkeypatch):
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)
    tok = "a1" * 20
    (cfg.root / "secrets").mkdir()
    cfg.token.write_text(f"token: {tok}\n", "utf-8")
    for name, txt, ok in (("a", "干净 https://a.b/c 12:30 MA:\\\"x", True), ("b", r"C:\Users\someone\x", False), ("c", "/home/someone/x", False), ("d", f"k={tok}", False),
                          ("e", r"c:\users\x", False), ("f", r"D:\\work\\x", False), ("g", "/root/x", False), ("h", "someone@example.com", False)):
        (tmp_path / name).write_text(txt, "utf-8")
        r = gates.privacy(tmp_path, [name], cfg)
        assert r["ok"] is ok and tok not in r["text"]
    for body, ok in ((b"\x89PNG a@b.cn D:/x", True), (b"\x89PNG " + tok.encode(), False)):          # 图片是随机字节，只查令牌和用户名原文
        (tmp_path / "图.png").write_bytes(body)
        assert gates.privacy(tmp_path, ["图.png"], cfg)["ok"] is ok


def test_every_import_is_in_requirements():
    """流程用到的第三方包都要写进 requirements.txt。Anaconda 自带很多包，漏写了在那台机器上看不出来，换台机器才会断（12-22 漏过 statsmodels）。"""
    import ast
    import sys
    root, scripts = settings.ROOT, ("update.py", "fetch_supp.py", "fetch_erp3.py", "build_iv_ts.py", "fetch_lib.py", "status_table.py", "compare_v03.py")
    files = [*(root / "mstate").rglob("*.py"), *(root / "ops").rglob("*.py"), *(root / "tests").glob("*.py"), *(root / "scripts" / s for s in scripts)]
    have = {ln.split("==")[0].lower() for ln in (root / "requirements.txt").read_text("utf-8").splitlines() if "==" in ln}
    own = {p.stem for d in ("mstate", "ops", "scripts", "tests") for p in (root / d).rglob("*.py")} | {"mstate", "ops", "scripts"}
    lack = {}
    for f in files:
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            names = [x.name for x in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and not n.level else []
            for x in (y.split(".")[0] for y in names):
                if x not in sys.stdlib_module_names and x not in own and {"yaml": "pyyaml"}.get(x, x).lower() not in have:
                    lack.setdefault(x, set()).add(f.name)
    lack.pop("baostock", None)             # fetch_lib.py 里已经停用的阶段才用，流程只跑 csi_style
    assert not lack


def test_every_test_file_runs_in_exactly_one_group():
    names = sorted(p.name for p in Path(__file__).parent.glob("test_*.py"))
    fixed = [f for g_ in gates.GROUPS for f in g_]
    assert len(fixed) == len(set(fixed)) and set(fixed) <= set(names) and gates.SKIP <= set(names) - set(fixed)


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
        assert (cfg.runtime / "daily.lock").is_file() and daily.main(cfg) == 3      # 没拿到锁的那次不能把锁文件删掉
    assert not (cfg.runtime / "daily.lock").exists()
    (cfg.runtime / "daily.lock").write_text(str(os.getpid()), "utf-8")               # 断电留下的锁文件，进程号还碰巧被别的程序用着
    assert daily.main(cfg) == 0


def test_power_cut_between_commit_and_branch_does_not_block_push(cfg, monkeypatch):
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "说明.md").write_text("新\n", "utf-8")
    real = repo._advance

    def cut(*a):
        real(*a)
        raise KeyboardInterrupt                                                       # 分支刚动完就断电
    monkeypatch.setattr(repo, "_advance", cut)
    with pytest.raises(KeyboardInterrupt):
        repo.commit_docs(cfg, base, s, "m", approve="20261221")
    assert repo.rev(cfg.root, "main") != base and repo.push(cfg)["pushed"] is True


def test_daily_stops_retrying_after_two_failures(cfg, monkeypatch, capsys):
    monkeypatch.setitem(cfg.raw["publish"], "push", "other")
    monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 20:30"))
    base = repo.rev(cfg.root, "main")
    row = json.dumps({"result": "HUMAN", "target": "20261221", "base": base, "calculated": True})
    (cfg.runtime / "history.jsonl").write_text(f"{row}\n{row}\n", "utf-8")
    assert daily.main(cfg) == 1 and "已经失败过两次" in capsys.readouterr().out


HOME = ('<button id="hx-upd" disabled><span id="hx-upd-t">数据到 <b>12-18</b><span class="w"><!--upd--></span></span></button>'
        '<script id="update-data" type="application/json">null</script>\n')


class Fake:
    """假的采集和计算：按给定的几次结果写数据和网站，看主流程怎么走。"""

    def __init__(self, cfg, monkeypatch, tries, checks=()):
        self.cfg, self.tries, self.steps, self.checks, self.report = cfg, list(tries), [], checks, True
        monkeypatch.setitem(cfg.raw["publish"], "push", "other")
        monkeypatch.setitem(cfg.raw["disk"], "stop_gb", 0)
        monkeypatch.setattr(daily, "room_for_full", lambda gb: True)
        monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
        cfg.work.mkdir(parents=True)
        frames(cfg.work / "derived", DAYS)
        (cfg.work / "derived" / "update_log.jsonl").write_text('{"date":"2026-12-20","full":true,"ok":true}\n', "utf-8")
        monkeypatch.setattr(gates, "site", lambda *a: [])
        monkeypatch.setattr(gates, "tests", self.tests)
        fake = self

        def step(run, name, cmd, cwd, log):
            fake.steps.append(name)
            run.rep["steps"].append({"step": name, "secs": 1.5})
            if name == "采集":
                (run.dir / "collect").mkdir()
                if fake.report:
                    (run.dir / "collect" / "report.json").write_text(json.dumps({"checks": list(fake.checks), "calls": 1, "revisions": 0}), "utf-8")
                return 0
            kw = dict(fake.tries.pop(0))
            if "stuck" in kw:                                          # update.py 停在某一步
                d = Path(cmd[cmd.index("--log") + 1])
                d.mkdir(parents=True)
                (d / "update.json").write_text(json.dumps({"steps": [{"step": kw["stuck"], "exit": -6}]}), "utf-8")
                (d / f"{kw['stuck']}.log").write_text("开始\nModuleNotFoundError: No module named 'x' (/home/someone/y.py)\n\n", "utf-8")
                return 1
            for f in (cfg.work / "derived").glob("*.parquet"):
                f.unlink()
            fake.ok = kw.pop("tests", True)
            frames(cfg.work / "derived", [*DAYS, "2026-12-21"], **kw)
            (run.stage / "docs" / "lib-index.js").write_text(lib_index("2026-12-21"), "utf-8", newline="\n")
            return 0
        monkeypatch.setattr(daily.Run, "step", step)

    def tests(self, stage, cfg, logdir, least=1):
        return [{"name": "测试 1", "ok": self.ok, "text": "1 passed" if self.ok else "1 failed", "passed": 1}]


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


@pytest.mark.parametrize("bad, first", [([low("daily", "WARN", "20261221")], 3), ([low("daily", "FAIL", "20261221")], 3), (None, 3)])
def test_half_published_day_waits_and_does_not_use_up_retries(cfg, monkeypatch, capsys, bad, first):
    """当天只出了一部分、采集程序崩了：都等下一档，数据齐了照常发布。"""
    f = Fake(cfg, monkeypatch, [{}], bad or [])
    f.report = bad is not None
    for h in (18, 19, 20):
        monkeypatch.setattr(clock, "now", lambda h=h: bj(f"2026-12-21 {h}:30"))
        assert daily.main(cfg) == first and f.steps[-1] == "采集"
    f.checks, f.report = [], True
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 21:30"))
    assert daily.main(cfg) == 0


def test_old_day_with_partial_core_data_needs_a_person(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{}], [low("daily", "WARN", "20261221")])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-22 09:00"))             # 第二天补昨天，日线还是只有 85%
    assert daily.main(cfg) == 1 and f.steps == ["采集"] and "核心数据还没出齐：daily" in capsys.readouterr().out


def test_published_result_says_what_was_missing(cfg, monkeypatch, capsys):
    late = [{"dataset": "sw_daily", "level": "WARN", "what": "最后一天早于 20261221", "detail": {}}]
    Fake(cfg, monkeypatch, [{"lib": [1.0] * 5 + [float("nan")]}], late)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 22:30"))
    assert daily.main(cfg) == 0
    msg, txt = g(cfg.root, "log", "-1", "--format=%B"), (cfg.runtime / "today.txt").read_text("utf-8")
    assert all("sw_daily" in x and "MS-02-05" in x for x in (msg, txt))


def test_waiting_for_days_becomes_a_person_problem(cfg, monkeypatch, capsys):
    late = [{"dataset": "daily", "level": "FAIL", "what": "有交易日没有数据", "detail": {"days": ["20261222"]}}]
    Fake(cfg, monkeypatch, [], late)
    got = []
    for h in (18, 22):
        monkeypatch.setattr(clock, "now", lambda h=h: bj(f"2026-12-22 {h}:30"))
        got.append(daily.main(cfg))
    assert got == [3, 1] and "已经 2 个交易日没更新，网站停在 2026-12-18" in capsys.readouterr().out


def test_uncommitted_docs_stop_before_the_long_calculation(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{}])
    (cfg.root / "docs" / "说明.md").write_text("我在改\n", "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 1 and f.steps == [] and "没提交的改动" in capsys.readouterr().out


def test_stale_index_lock_is_moved_aside(cfg, monkeypatch):
    Fake(cfg, monkeypatch, [{}])
    p = cfg.root / ".git" / "index.lock"
    p.write_bytes(b"half")
    os.utime(p, (time.time() - 9000,) * 2)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and not p.exists() and p.with_name("index.lock.stale").exists()


def test_daily_falls_back_to_full_when_tests_fail(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{"tests": False}, {}])                # 12-21 那次：增量后测试不过，整段重算后过
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and f.steps == ["采集", "增量计算", "整段重算"]
    assert "整段重算。" in g(cfg.root, "log", "-1", "--format=%B")


@pytest.mark.parametrize("step, code, steps", [("supp", 3, ["采集", "增量计算"]), ("lib", 0, ["采集", "增量计算", "整段重算"])])
def test_only_calculation_failures_trigger_full(cfg, monkeypatch, step, code, steps):
    """抓补充数据那几步崩了，等下一档；算指标的步骤失败才整段重算。"""
    f = Fake(cfg, monkeypatch, [{"stuck": step}, {}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == code and f.steps == steps


def test_crash_is_reported_with_its_last_line(cfg, monkeypatch, capsys):
    """算的程序自己出错时，结论里直接写哪一步、什么错，不带本机路径。"""
    f = Fake(cfg, monkeypatch, [{"stuck": "lib"}, {"stuck": "lib"}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 1 and f.steps == ["采集", "增量计算", "整段重算"]
    out = capsys.readouterr().out.splitlines()[-1]
    assert out.startswith("FLOW HUMAN 整段重算后检查仍没过：计算（指标库这一步出错：ModuleNotFoundError: No module named 'x'") and "someone" not in out


@pytest.mark.parametrize("body", ["", "\0\0\0", '{"cells": '])
def test_broken_baseline_stops_before_the_long_calculation(cfg, monkeypatch, capsys, body):
    """发布过的底子读不出来时停下找人，不悄悄拿现在的结果顶上。"""
    f = Fake(cfg, monkeypatch, [{}])
    (cfg.runtime / "published.json").write_text(body, "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 1 and f.steps == [] and "published.json 读不出来" in capsys.readouterr().out


def test_small_machine_skips_full(cfg, monkeypatch, capsys):
    """内存不够整段重算：该每周重算的那次仍跑增量并说明；增量没过时直接找人，不硬跑。"""
    f = Fake(cfg, monkeypatch, [{}, {"tests": False}])
    monkeypatch.setattr(daily, "room_for_full", lambda gb: False)
    (cfg.work / "derived" / "update_log.jsonl").write_text('{"date":"2026-12-01","full":true,"ok":true}\n', "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and f.steps == ["采集", "增量计算"]
    assert "该整段重算了（上次 2026-12-01）" in (cfg.runtime / "today.txt").read_text("utf-8")
    f.steps.clear()
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 19:30"))
    assert daily.main(cfg, force=True) == 1 and f.steps == ["采集", "增量计算"] and "换大内存的机器" in capsys.readouterr().out


def test_changed_rules_mean_full(cfg, monkeypatch, capsys):
    """代码改过历史口径（incr.RULES），已存结果还是旧口径的：这一次整段重算，不新旧拼在一起。"""
    from mstate import incr
    f = Fake(cfg, monkeypatch, [{}, {}])
    (cfg.work / "derived" / "update_log.jsonl").write_text('{"date":"2026-12-20","full":true,"ok":true}\n', "utf-8")
    (cfg.work / "derived" / "info.json").write_text(json.dumps({"rules": incr.RULES}), "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and f.steps == ["采集", "增量计算"]
    f.steps.clear()
    (cfg.work / "derived" / "info.json").write_text(json.dumps({"rules": "2026-01-01"}), "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 19:30"))
    assert daily.main(cfg, force=True) == 0 and f.steps == ["采集", "整段重算"]


def test_rejected_result_never_becomes_the_baseline(cfg, monkeypatch, capsys):
    flip = {"cell": [1, 1, 1, 1, 1, 5]}                               # 旧日子的状态改了 5 天
    f = Fake(cfg, monkeypatch, [{}, flip, flip, flip, flip])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0
    f.steps.clear()
    base = repo.rev(cfg.root, "main")
    good = (cfg.work / "derived" / "daily.parquet").read_bytes()
    for i in (1, 2):
        monkeypatch.setattr(clock, "now", lambda i=i: bj(f"2026-12-21 19:0{i}"))
        assert daily.main(cfg, force=True) == 1
        assert "旧日子的市场状态" in capsys.readouterr().out
        assert (cfg.work / "derived" / "daily.parquet").read_bytes() == good      # 没过检查的结果不留在数据目录里
    assert repo.rev(cfg.root, "main") == base and f.steps == ["采集", "增量计算", "整段重算"] * 2


def test_accept_history_lets_a_deliberate_change_through(cfg, monkeypatch, capsys):
    Fake(cfg, monkeypatch, [{"cell": [1, 1, 1, 1, 1, 5]}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg, accept=True) == 0 and "旧日子的市场状态改了 5 天" in g(cfg.root, "log", "-1", "--format=%B")


def test_power_cut_during_calculation_is_undone_next_time(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{}])
    good = {p.name: p.read_bytes() for p in (cfg.work / "derived").iterdir()}
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    real, undo = daily.Run.step, daily.restore

    def cut(run, name, *a):
        real(run, name, *a) if name == "采集" else None
        if name != "采集":
            (cfg.work / "derived" / "lib_values.parquet").write_bytes(b"half")        # 写到一半断电
            raise KeyboardInterrupt
        return 0
    monkeypatch.setattr(daily.Run, "step", cut)
    monkeypatch.setattr(daily, "restore", lambda c: None)                             # 断电：来不及收尾
    with pytest.raises(KeyboardInterrupt):
        daily.main(cfg)
    assert (cfg.work / "derived" / "lib_values.parquet").read_bytes() == b"half"
    monkeypatch.setattr(daily, "restore", undo)
    assert undo(cfg) == "done" and {p.name: p.read_bytes() for p in (cfg.work / "derived").iterdir()} == good
    assert undo(cfg) is None
    monkeypatch.setattr(daily.Run, "step", real)
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 19:30"))
    assert daily.main(cfg) == 0 and "已提交" in capsys.readouterr().out


def broken_state(cfg):
    """一次没做完的运行：备份齐了，数据目录里的文件已经写坏。返回（两个数据目录, 原来的内容）。"""
    der, iv = cfg.work / "derived", cfg.data / "iv-ts"
    for d in (der, iv, der / "lowfreq"):
        d.mkdir(parents=True)
    want = {f: f"good {f}" for f in "abc"}
    for d in (der, iv):
        for f, t in want.items():
            (d / f).write_text(t, "utf-8")
    old = cfg.runtime / "runs" / "r" / "before"
    daily.backup(cfg, old)
    (cfg.runtime / "undo.txt").write_text("r", "utf-8")
    for d in (der, iv):
        (d / "a").write_text("half", "utf-8")
        (d / "b").unlink()
    (der / "lowfreq" / "别的程序刚写的").write_text("x", "utf-8")
    return (der, iv), want, old


@pytest.mark.parametrize("at", range(1, 10))
def test_restore_can_be_cut_anywhere(cfg, monkeypatch, at):
    """退回的过程自己也可能断电：在每一次复制、改名之前各断一次，再退一次都要完整。"""
    dirs, want, _ = broken_state(cfg)
    n = {"i": 0}

    def cutting(real):
        def f(*a, **k):
            n["i"] += 1
            if n["i"] == at:
                raise KeyboardInterrupt
            return real(*a, **k)
        return f
    with monkeypatch.context() as m:
        m.setattr(daily.shutil, "copy2", cutting(shutil.copy2))
        m.setattr(daily.os, "replace", cutting(os.replace))
        try:
            daily.restore(cfg)
        except KeyboardInterrupt:
            assert (cfg.runtime / "undo.txt").exists()
    daily.restore(cfg)
    for d in dirs:
        assert {p.name: p.read_text("utf-8") for p in d.iterdir() if p.is_file() and not p.name.endswith(".tmp")} == want
    assert (dirs[0] / "lowfreq" / "别的程序刚写的").exists() and not (cfg.runtime / "undo.txt").exists()      # 别的程序写的不动


@pytest.mark.parametrize("what", ["备份没了", "undo 是空的", "undo 全是零", "备份坏了", "没有清单"])
def test_restore_without_a_good_backup_says_so(cfg, what):
    dirs, _, old = broken_state(cfg)
    if what == "备份没了":
        shutil.rmtree(old)
    elif what == "备份坏了":
        (old / "derived" / "c").write_bytes(b"\0" * 6)
    elif what == "没有清单":
        (old / "清单.json").unlink()
    else:
        (cfg.runtime / "undo.txt").write_bytes(b"" if "空" in what else b"\0" * 15)
    assert daily.restore(cfg) == "lost" and (dirs[0] / "a").read_text("utf-8") == "half"      # 不假装退好了，也不拿坏备份去盖
    assert daily.restore(cfg) is None


def test_lost_backup_means_full_recalculation(cfg, monkeypatch, capsys):
    f = Fake(cfg, monkeypatch, [{}])
    (cfg.runtime / "undo.txt").write_text("20261218-183000", "utf-8")
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0 and f.steps == ["采集", "整段重算"]
    assert "退不回去，这次整段重算" in (cfg.runtime / "today.txt").read_text("utf-8")


@pytest.mark.skipif(os.name != "nt", reason="Linux 上由 systemd 按服务整组结束")
def test_children_die_with_the_main_process(cfg, tmp_path):
    """Windows：主进程被直接结束时，计算子进程不能还在后台写。"""
    beat = tmp_path / "beat"
    inner = f"import time,pathlib\nwhile True:\n    pathlib.Path({str(beat)!r}).write_text('x'); time.sleep(0.2)"
    code = f"import subprocess,sys; sys.path.insert(0, {str(settings.ROOT)!r}); from ops import daily; daily.tie_children(); subprocess.run([sys.executable, '-c', {inner!r}])"
    p = subprocess.Popen([daily.python(), "-c", code])
    for _ in range(100):
        if beat.exists():
            break
        time.sleep(0.2)
    assert beat.exists()
    p.kill()
    p.wait()
    time.sleep(1)
    beat.unlink(missing_ok=True)
    time.sleep(1.5)
    assert not beat.exists()


def test_step_has_a_time_limit(cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(daily, "LIMIT", 2)
    run = daily.Run(cfg, bj("2026-12-21 18:30"))
    beat = tmp_path / "beat"
    inner = f"import time,pathlib\nwhile True:\n    pathlib.Path({str(beat)!r}).write_text('x'); time.sleep(0.2)"
    outer = f"import subprocess,sys; subprocess.run([sys.executable, '-c', {inner!r}])"
    assert run.step("采集", [daily.python(), "-c", outer], tmp_path, "采集.log") == repo.TIMED_OUT
    beat.unlink(missing_ok=True)
    time.sleep(1.5)
    assert not beat.exists()                                                             # 子进程也结束了，没有还在后台写


def test_status_notices_a_flow_that_stopped(cfg, monkeypatch, capsys):
    from ops import __main__ as cli
    monkeypatch.setattr(clock, "trade_days", lambda d: CAL)
    (cfg.runtime / "today.txt").write_text("数据到 2026-12-18\n数字\nFLOW OK 数据到 2026-12-18\n", "utf-8")
    for now, code in (("2026-12-21 23:00", 0), ("2026-12-22 09:00", 1)):              # 当天还没到半夜不算晚；第二天还停在 12-18 就报
        monkeypatch.setattr(clock, "now", lambda now=now: bj(now))
        assert cli.status(cfg) == code
    assert "应该到 2026-12-21" in capsys.readouterr().out.splitlines()[-1]
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "lib-index.js").write_text(lib_index("2026-12-21"), "utf-8", newline="\n")
    repo.commit_docs(cfg, base, s, "m", approve="20261221")
    assert cli.status(cfg) == 1 and "还没推送" in capsys.readouterr().out.splitlines()[-1]
    (cfg.runtime / "today.txt").write_text("x\ny\nFLOW OK 数据到 2026-12-21，检查全过，已提交 abc，等另一台机器推送\n", "utf-8")
    monkeypatch.setattr(repo, "live_ok", lambda *a, **k: True)
    assert cli.push(cfg) == 0
    capsys.readouterr()
    assert cli.status(cfg) == 0 and capsys.readouterr().out.splitlines()[-1] == "FLOW OK 数据到 2026-12-21，已推送，线上网站已更新"


def test_live_check_is_retried_until_it_matches(cfg, monkeypatch, capsys):
    base, s = repo.rev(cfg.root, "main"), stage_of(cfg)
    (s / "docs" / "说明.md").write_text("新\n", "utf-8")
    repo.commit_docs(cfg, base, s, "m", approve="20261221")
    seen = iter([False, False, True])
    monkeypatch.setattr(repo, "live_ok", lambda *a, **k: next(seen))
    for _ in range(2):
        with pytest.raises(daily.Human, match="线上网站还不是这一版"):
            daily.publish(cfg)
    assert "线上网站已更新" in daily.publish(cfg)
    assert "没有要推送的" in daily.publish(cfg)                                          # 核对过了，不再联网


def test_daily_waits_when_today_is_incomplete(cfg, monkeypatch, capsys):
    late = [{"dataset": "opt_daily_SSE", "level": "WARN", "what": "有交易日没有数据", "detail": {"days": ["20261221"]}}]
    monkeypatch.setitem(cfg.raw["schedule"], "slots", ["18:30", "22:30"])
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
    (runs / "20261205-183000").mkdir()
    (cfg.runtime / "history.jsonl").write_text('{"run":"20261203-183000","commit":"abc"}\n{"run":"20261205-183000"}\n', "utf-8")
    daily._prune(cfg, 1, runs / "20261205-183000")                   # 最近一次成功的那份备份总留着
    assert sorted(p.name for p in runs.iterdir()) == ["20261203-183000", "20261205-183000", "我的笔记"]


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


# ---------------------------------------------------------------- 网页右上角：更新记录和状态文件
def with_home(cfg):
    (cfg.root / "docs" / "index.html").write_text(HOME, "utf-8", newline="\n")
    g(cfg.root, "add", "-A")
    g(cfg.root, "commit", "-qm", "首页")


def committed_record(cfg):
    h = g(cfg.root, "show", "main:docs/index.html", "--")
    return h, json.loads(h.split('type="application/json">')[1].split("</script>")[0])


def test_update_record_is_published_with_the_site(cfg, monkeypatch):
    with_home(cfg)
    Fake(cfg, monkeypatch, [{}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0
    h, r = committed_record(cfg)
    assert (r["frm"], r["to"], r["start"], r["full"]) == ("2026-12-18", "2026-12-21", "2026-12-21 18:30", False)
    assert r["test"]["ok"] == r["test"]["n"] == len(r["test"]["items"]) > 0 and f'· {r["test"]["ok"]} / {r["test"]["n"]} 项通过' in h
    assert r["collect"]["s"] == 1.5 and r["calc"]["s"] == 1.5 and r["next"] == [clock.dash(d) for d in CAL if d > "20261221"][:30]
    assert str(cfg.root) not in h and "/home/" not in h                              # 不带路径
    assert not list(cfg.runtime.glob("status*"))                                     # 状态文件默认不写
    assert json.loads((cfg.runtime / "last.json").read_text("utf-8"))["page"] == ""


@pytest.mark.parametrize("how", ["做不出来", "查不过"])
def test_a_bad_record_never_blocks_the_day(cfg, monkeypatch, how):
    """记录只是一块说明：做不出来、写上以后查不过，都退回没盖的首页，当天数据照常提交。"""
    with_home(cfg)
    Fake(cfg, monkeypatch, [{}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    if how == "做不出来":
        monkeypatch.setattr(page, "record", lambda *a: {}["没有"])
    else:
        n = []
        monkeypatch.setattr(gates, "site", lambda *a: [{"name": "网站数据格式", "ok": not n.append(1) and len(n) < 2, "text": ""}])
    assert daily.main(cfg) == 0
    h, r = committed_record(cfg)
    assert r is None and h.strip() == HOME.strip() and repo.site_asof(cfg.root, "main") == "20261221"
    assert json.loads((cfg.runtime / "last.json").read_text("utf-8"))["page"] == ("KeyError" if how == "做不出来" else "网站数据格式")


def test_status_file_says_running_missing_and_rejected(cfg, monkeypatch):
    """正在更新、没抓完、没过检查：打开状态文件以后，每种都写得出来，不带日志原文。"""
    monkeypatch.setitem(cfg.raw["page"], "status_file", "status.json")
    f, seen = Fake(cfg, monkeypatch, [{"tests": False}, {"tests": False}, {}], [low("daily", "WARN", "20261221")]), []
    real = page.status
    monkeypatch.setattr(page, "status", lambda *a, **k: seen.append(real(*a, **k)) or seen[-1])
    read = lambda: json.loads((cfg.runtime / "status.json").read_text("utf-8"))  # noqa: E731
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 3
    s, slots = read(), sorted(cfg["schedule"]["slots"])
    assert (s["state"], s["step"], s["to"], s["site"]) == ("fail", 2, "2026-12-21", "2026-12-18") and s["next"] == next(x for x in slots if x > "18:30")
    assert [x["step"] for x in seen if x["state"] == "run"] == [1, 2]
    f.checks, seen[:] = [], []
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 19:30"))
    assert daily.main(cfg) == 1
    s = read()
    assert (s["state"], s["step"]) == ("back", 4) and s["ok"] < s["n"] and s["what"] == "没过：测试 1"
    assert [x["step"] for x in seen if x["state"] == "run"][:4] == [1, 2, 3, 4]
    assert set(s) <= {"v", "run", "state", "at", "to", "site", "step", "step_at", "start", "next", "ok", "n", "what", "live"}


def test_status_after_success_waits_for_the_push(cfg, monkeypatch):
    monkeypatch.setitem(cfg.raw["page"], "status_file", "status.json")
    Fake(cfg, monkeypatch, [{}])
    monkeypatch.setattr(clock, "now", lambda: bj("2026-12-21 18:30"))
    assert daily.main(cfg) == 0
    s = json.loads((cfg.runtime / "status.json").read_text("utf-8"))
    assert (s["state"], s["step"]) == ("run", 6) and "live" not in s                    # 提交了还没上线，不能说「已更新」
    page.status(cfg, {"target": "20261221"}, "ok", 6, live=True)
    s = json.loads((cfg.runtime / "status.json").read_text("utf-8"))
    assert s["state"] == "ok" and s["live"] == "2026-12-21 18:30"


def test_late_time_comes_from_the_schedule():
    assert page.late_after(["18:30", "22:30"]) == "23:30" and page.late_after(["18:30", "23:30"]) == "23:59"
