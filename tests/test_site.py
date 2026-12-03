"""网站生成：三值逻辑、数字格式，以及（本机有 derived/ 结果时）建站冒烟检查。"""
import json
import math
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from mstate.site.fmt import num, pct, pp, table
from mstate.site.logic import Leaf, Node, gt, kleene, lt, strict


def L(ok, skip=False):
    return Leaf("x", "", "", ok, skip=skip)


def test_kleene_and_or():
    assert kleene(Node("AND", [L(True), L(True)])) is True
    assert kleene(Node("AND", [L(True), L(None)])) is None      # 缺数据：判不出
    assert kleene(Node("AND", [L(False), L(None)])) is False    # 有一条不满足就是不满足
    assert kleene(Node("OR", [L(False), L(None)])) is None
    assert kleene(Node("OR", [L(True), L(None)])) is True
    assert kleene(Node("OR", [L(False), L(False)])) is False


def test_strict_treats_missing_as_false_and_ignores_skipped():
    # 模型口径：缺数据按不满足；按方案缺项规则跳过的条目（如 IV 未接入）不参与
    assert strict(Node("AND", [L(True), L(None)])) is False
    assert strict(Node("OR", [L(None), L(True)])) is True
    assert strict(Node("AND", [L(True), L(None, skip=True)])) is True
    assert kleene(Node("AND", [L(True), L(None, skip=True)])) is True
    nested = Node("AND", [L(True), Node("OR", [L(False), L(True)])])
    assert strict(nested) is True and kleene(nested) is True


def test_comparisons_return_none_for_missing():
    assert gt(float("nan"), 0.9) is None and lt(None, 0.1) is None
    assert gt(0.95, 0.9) is True and lt(0.95, 0.9) is False


def test_number_formats():
    assert num(-0.004, 2) == "0.00"          # 四舍五入为 0 时不带正负号
    assert num(0.004, 2, sign=True) == "0.00"
    assert num(-1.0, 2) == "−1.00"           # 负号用 U+2212
    assert num(0.5, 2, sign=True) == "+0.50"
    assert pct(0.1234, 1) == "12.3%"
    assert pct(float("nan")) == "—"
    assert pp(-0.0099) == "−0.99 个百分点"


def test_table_two_line_header_and_fit():
    h = table(["", "前段\n2017-07 ~ 2019-12"], [["天数", "56"]], num_cols=(1,), cls="narrow")
    assert '<span class="th-s">2017-07 ~ 2019-12</span>' in h
    assert 'class="tw fit"' in h and 'aria-label="表格"' in h


DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"


@pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")
def test_build_site_smoke(tmp_path):
    from mstate.config import load_params
    from mstate.model import CIRCLED, neutral_name
    from mstate.site import build_site

    ind = pd.read_parquet(DER / "indicators.parquet")
    pct_df = pd.read_parquet(DER / "percentiles.parquet")
    out = pd.read_parquet(DER / "daily.parquet")
    ev = json.loads((DER / "eval.json").read_text(encoding="utf-8"))
    info = json.loads((DER / "info.json").read_text(encoding="utf-8"))
    build_site(tmp_path, ind, pct_df, out, ev, info, load_params())   # 展示与模型结论不一致时会抛 ValueError
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    for vid in ("today", "grid", "timeline", "subitems", "eval", "method"):
        assert f'<section id="{vid}" class="view' in html
    assert '<section id="today" class="view is-active"' in html   # 脚本接管前先显示总览
    last = out.iloc[-1]
    c = int(last["cell"])
    assert f"{CIRCLED[c - 1]} {neutral_name(c)}" in html
    assert str(out.index[-1].date()) in html
    # 语义名只在模型确认时作为状态显示
    if c in (3, 9) and not bool(last["confirmed"]) and not last["override"]:
        assert "未确认" in html
    # 页面不含旧的文字符号状态
    body = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    assert "✓" not in body and "✗" not in body
    assert not math.isnan(float(last["trend"]))


def test_docs_asset_versions_match_files():
    """页面引用的 style.css / app.js 版本号要和文件内容一致：改了样式或脚本后必须重新生成页面。"""
    import hashlib
    import re
    docs = Path(__file__).resolve().parents[1] / "docs"
    html = (docs / "index.html").read_text(encoding="utf-8")
    for n in ("style.css", "app.js"):
        m = re.search(re.escape(n) + r"\?v=([0-9a-f]+)", html)
        assert m, n
        assert m.group(1) == hashlib.sha1((docs / n).read_bytes()).hexdigest()[:8], f"{n} 改过但没重新生成页面"
