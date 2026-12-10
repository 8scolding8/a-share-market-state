"""用户提供的两份 xlsx（用户 12-10）：scripts/import_user_xlsx.py 的规整与检查，mstate.lib.user_files 的读取。
用构造的小文件，不依赖本机数据。"""
import hashlib
import importlib.util
import json
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from mstate.lib import user_files as U

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("import_user_xlsx", ROOT / "scripts" / "import_user_xlsx.py")
IM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(IM)

DATES = pd.bdate_range("2025-01-06", periods=6)


def _erp_xlsx(p: Path, head="改进股债性价比3.0分位数", qs=(0.1, 0.2, 0.95, 1.0, 0.0, 0.5)):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "画图"
    ws.append([None, head, "万得全A（右轴）"])
    for d, q in zip(DATES, qs):
        ws.append([d.to_pydatetime(), q, 5000.0])
    for _ in range(3):
        ws.append([None, None, None])                     # 原文件末尾有空行
    wb.save(p)


def _lppls_xlsx(p: Path, names=("万得全A", "中证500"), neg=0.25):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "图表汇总"
    ws.append(["LPPLS图表汇总"])
    for n in names:
        ws = wb.create_sheet(n)
        ws.append(["time", "price", "pos_conf", "neg_conf"])
        for i, d in enumerate(DATES):
            ws.append([d.to_pydatetime(), 8.0 + 0.01 * i, 0.0, neg if i == 3 else 0.0])
    wb.save(p)


def test_import_and_read_back(tmp_path):
    e, l = tmp_path / "erp.xlsx", tmp_path / "lppls.xlsx"
    _erp_xlsx(e)
    _lppls_xlsx(l)
    out = tmp_path / "user-xlsx"
    IM.main(["--out", str(out), "--erp", str(e), "--lppls", str(l)])
    q = U.xz_erp3(tmp_path)
    assert q.index.tolist() == list(DATES) and q.tolist() == [0.1, 0.2, 0.95, 1.0, 0.0, 0.5] and q.name == "MS-30-01"
    n = U.lppls_neg(tmp_path)
    assert n.index.tolist() == list(DATES) and n.iloc[3] == 0.25 and (n.drop(DATES[3]) == 0).all()
    assert U.lppls_neg(tmp_path, "中证500") is not None and U.lppls_neg(tmp_path, "没有这页") is None
    src = json.loads((out / "sources.json").read_text("utf-8"))
    assert src["xz_erp3"] == {"file": "erp.xlsx", "sha256": hashlib.sha256(e.read_bytes()).hexdigest(), "rows": 6,
                              "first": "2025-01-06", "last": "2025-01-13"}
    assert set(src["lppls"]["names"]) == {"万得全A", "中证500"}          # 「图表汇总」页没有表头，跳过
    assert str(tmp_path) not in (out / "sources.json").read_text("utf-8")   # 不记本机路径
    s = U.sources(tmp_path)
    assert "names" not in s["lppls"] and s["lppls"]["used"] == "万得全A"   # 进 lib_meta 的只留用到的那页


def test_reimport_one_file_keeps_the_other(tmp_path):
    e, l = tmp_path / "erp.xlsx", tmp_path / "lppls.xlsx"
    _erp_xlsx(e)
    _lppls_xlsx(l)
    out = tmp_path / "user-xlsx"
    IM.main(["--out", str(out), "--erp", str(e), "--lppls", str(l)])
    _lppls_xlsx(l, neg=0.5)
    IM.main(["--out", str(out), "--lppls", str(l)])
    assert U.lppls_neg(tmp_path).iloc[3] == 0.5
    assert U.xz_erp3(tmp_path) is not None and "xz_erp3" in json.loads((out / "sources.json").read_text("utf-8"))


@pytest.mark.parametrize("kw, msg", [({"head": "股债性价比"}, "B1"), ({"qs": (0.1, 0.2, 1.2, 1.0, 0.0, 0.5)}, "0–1")])
def test_erp_checks(tmp_path, kw, msg):
    e = tmp_path / "erp.xlsx"
    _erp_xlsx(e, **kw)
    with pytest.raises(ValueError, match=msg):
        IM.main(["--out", str(tmp_path / "user-xlsx"), "--erp", str(e)])
    assert not (tmp_path / "user-xlsx").exists()                        # 出错不写任何文件


def test_lppls_checks(tmp_path):
    l = tmp_path / "lppls.xlsx"
    _lppls_xlsx(l, names=("中证500",))
    with pytest.raises(ValueError, match="万得全A"):
        IM.main(["--out", str(tmp_path / "user-xlsx"), "--lppls", str(l)])
    _lppls_xlsx(l, neg=1.5)
    with pytest.raises(ValueError, match="neg_conf"):
        IM.main(["--out", str(tmp_path / "user-xlsx"), "--lppls", str(l)])


def test_missing_files_read_as_none(tmp_path):
    assert U.xz_erp3(tmp_path) is None and U.lppls_neg(tmp_path) is None and U.sources(tmp_path) == {}
    # 真实数据上「文件里有的日子逐值相同、之后为空」见 tests/test_lib_recompute.py 的 test_user_file_values
