"""没设数据目录（MSTATE_DATA）就停下来提示。
不设时各测试默认读 ~/data/a-share-market-state。那里要是留着旧数据，测试不会跳过，只会报一串看不懂的错（2026-12-29）。"""
import os

import pytest


def pytest_collection_modifyitems(items):
    if os.environ.get("MSTATE_DATA"):
        return
    need = [p.name for p in sorted({i.path for i in items}) if "MSTATE_DATA" in p.read_text("utf-8")]
    if need:
        pytest.exit("没设数据目录，测试没有跑。先设这两个环境变量：\n"
                    "  MSTATE_DATA=<数据根目录>/a-share-market-state-ts\n"
                    "  MSTATE_EXTRA=<数据根目录>\n"
                    "没有数据的机器，把 MSTATE_DATA 指到一个空文件夹，要数据的测试会自己跳过。\n"
                    f"要数据目录的：{'、'.join(need)}", returncode=2)
