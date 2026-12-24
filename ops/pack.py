"""搬迁：把代码和流程要用的数据打成一个文件夹，搬到新机器后按清单核对。

pack --to <目录>：<目录> 是一份完整的仓库（git clone，含历史），<目录>/data 是流程要用的数据，data/MANIFEST.json 记每个文件的大小和 SHA-256。
令牌不打包，搬过去以后在新机器上单独放。
"""
from __future__ import annotations

import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import repo
from .settings import Settings

# 流程要用的数据（相对数据根目录）。左边是目录，右边是里面不用带的子目录
NEED: dict[str, tuple[str, ...]] = {
    "p2-raw/tushare": (),                       # 原始层
    "p2-raw/_log": (),
    "a-share-market-state-ts": ("cache",),      # 工作数据和全部计算结果
    "a-share-market-state/series": (),          # 补充来源：中证全指 PE、股息率、10 年国债等
    "a-share-market-state/bars": (),
    "lib-extra": (),                            # 中证风格指数
    "iv-user": (),                              # 用户给的 iFinD 期权文件（只借历史合约条款）
    "iv-ts": (),                                # 由 tushare 反推的期权 IV
    "user-xlsx": (),                            # 用户给的 LPPLS、兴证股债性价比原值（对照用）
    "erp3": (),                                 # 股债性价比 3.0：贷款余额、汇率、H 股和 B 股股本、算好的分项
    "etf-ts": (),                               # ETF 名单
    "reference": (),                            # 旧系统 v0.3 的历史结果（口径对照用）
}


def files(data: Path) -> list[str]:
    out = []
    for d, skip in NEED.items():
        base = data / d
        for p in base.rglob("*") if base.is_dir() else ():
            rel = p.relative_to(base)
            if p.is_file() and rel.parts[0] not in skip and not p.name.endswith(".tmp") and not p.name.startswith(".fuse_hidden"):
                out.append(p.relative_to(data).as_posix())
    return sorted(out)


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _copy(src: Path, dst: Path) -> tuple[int, str]:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    s = sha(dst)
    if s != sha(src):
        raise OSError(f"复制后内容不一致：{src.name}")
    return dst.stat().st_size, s


def pack(cfg: Settings, to: Path) -> int:
    if to.exists():
        print("FLOW HUMAN 目标目录已经存在，换一个新目录")
        return 1
    missing = [d for d in NEED if not (cfg.data / d).is_dir()]
    if missing:
        print("FLOW HUMAN 数据不全，缺：" + "、".join(missing))
        return 1
    branch, remote = cfg["publish"]["branch"], cfg["publish"]["remote"]
    url = repo.git(cfg.root, "remote", "get-url", remote, check=False).decode().strip()
    repo.git(cfg.root, "clone", "-q", "--no-hardlinks", "--branch", branch, str(cfg.root), str(to.resolve()))
    repo.git(to, "config", "core.autocrlf", "false")
    for k in ("user.name", "user.email"):
        v = repo.git(cfg.root, "config", "--get", k, check=False).decode().strip()
        if v:
            repo.git(to, "config", k, v)
    if url:
        repo.git(to, "remote", "set-url", "origin", url)
    fs = files(cfg.data)
    with ThreadPoolExecutor(8) as ex:
        got = list(ex.map(lambda f: _copy(cfg.data / f, to / "data" / f), fs))
    man = {"commit": repo.rev(to, "HEAD"), "asof": repo.site_asof(to, "HEAD"), "files": {f: list(g) for f, g in zip(fs, got)}}
    (to / "data" / "MANIFEST.json").write_text(json.dumps(man, ensure_ascii=False, indent=0), "utf-8")
    (to / "secrets").mkdir(exist_ok=True)
    print(f"FLOW OK 已打包：代码 {man['commit'][:7]}，数据 {len(fs)} 个文件 {sum(g[0] for g in got) / 1e9:.2f} GB（到 {man['asof']}）；令牌没有打包")
    return 0


def verify(cfg: Settings) -> int:
    m = cfg.data / "MANIFEST.json"
    if not m.is_file():
        print("FLOW HUMAN 没有文件清单 data/MANIFEST.json，这份数据不是 pack 打出来的")
        return 1
    man = json.loads(m.read_text("utf-8"))["files"]

    def one(kv):
        f, (size, digest) = kv
        p = cfg.data / f
        return None if p.is_file() and p.stat().st_size == size and sha(p) == digest else f

    with ThreadPoolExecutor(8) as ex:
        bad = [f for f in ex.map(one, man.items()) if f]
    if bad:
        print(f"FLOW HUMAN {len(bad)} 个文件和清单不一致（跑过每日更新以后会这样；刚搬完就不一致要重新拷）：{'、'.join(bad[:5])}")
        return 1
    print(f"FLOW OK {len(man)} 个数据文件都和清单一致")
    return 0
