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
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")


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
        # 静态时间线在「确认」行右侧单独标出截止日的确认状态：全历史视图下一天不到半个像素，
        # 不能让右端的竖线被读成「截止日已确认」
        for m in re.findall(r'<g class="cf-end">.*?</g>', html, flags=re.S):
            assert 'class="off"' in m and ">未确认</text>" in m and "经确认" not in m
        assert len(re.findall(r'<g class="cf-end">', html)) == 2   # 全部历史、近 250 日两张图各一个
    # 页面不含旧的文字符号状态
    body = re.sub(r"<script.*?</script>", "", html, flags=re.S)
    assert "✓" not in body and "✗" not in body
    assert not math.isnan(float(last["trend"]))


def test_docs_asset_versions_match_files():
    """页面引用的样式、脚本、图表数据和图表库的版本号要和文件内容一致：改了其中任何一个都必须重新生成页面。"""
    import hashlib
    import re
    from mstate.site import ASSETS
    docs = Path(__file__).resolve().parents[1] / "docs"
    html = (docs / "index.html").read_text(encoding="utf-8")
    for n in ASSETS:
        m = re.search(re.escape(n) + r"\?v=([0-9a-f]+)", html)
        assert m, n
        assert m.group(1) == hashlib.sha1((docs / n).read_bytes()).hexdigest()[:8], f"{n} 改过但没重新生成页面"


# Apache ECharts 6.1.0 的 common 包（dist/echarts.common.min.js）。2026-12-03 从 GitHub 的 6.1.0 标签和 npm 的 echarts@6.1.0 各取一份，两份一致。
ECHARTS_SHA256 = "61f13280aba3161f77fc801bf5f9c786f55f10432153a0683fc5cc0700b013d5"


def test_vendored_echarts_is_the_reviewed_file():
    """仓库里的图表库必须是核对过的那一个文件，协议文件也要在。"""
    import hashlib
    from mstate.site import ECHARTS
    docs = Path(__file__).resolve().parents[1] / "docs"
    assert hashlib.sha256((docs / ECHARTS).read_bytes()).hexdigest() == ECHARTS_SHA256
    assert (docs / "vendor" / "LICENSE-echarts.txt").exists() and (docs / "vendor" / "NOTICE-echarts.txt").exists()


# 三种字体都是 SIL OFL 1.1，子集由 scripts/site_fonts.py 生成（第三版 2026-12-23）；文件名带版本号，换版本就换文件名，不会被浏览器缓存住旧字体。
# Barlow Semi Condensed 是 npm 包 @fontsource/barlow-semi-condensed 5.3.1 的拉丁子集原样；另两种是按字表裁的，字表在 chars.json
FONTS = {"barlow-400-5.3.1.woff2": "d03a7a5f6b74534c80699289d4f6495fdb09a7596774a4ede79129d2f8bb67b1",
         "barlow-500-5.3.1.woff2": "0d7513795eaf8fdab7f340144841bd2d9fac7d9303c03aa6b525a2c908e9b371",
         "barlow-600-5.3.1.woff2": "f158417e9207b5362f9b71a2fe779ce5bb836ad972f38445c3163af39d2c998d"}
SUBSETS = ("glow-head-0.93.woff2", "zhuque-title-0.212.woff2")
PRELOAD = ("glow-head-0.93.woff2", "barlow-500-5.3.1.woff2")


def test_vendored_fonts_are_the_reviewed_files():
    import hashlib
    docs = Path(__file__).resolve().parents[1] / "docs"
    fonts = docs / "vendor" / "fonts"
    css = (docs / "style.css").read_text(encoding="utf-8")
    html = (docs / "index.html").read_text(encoding="utf-8")
    for n, sha in FONTS.items():
        assert hashlib.sha256((fonts / n).read_bytes()).hexdigest() == sha, n
    for n in (*FONTS, *SUBSETS):
        assert (fonts / n).read_bytes()[:4] == b"wOF2", n
        assert f"url(vendor/fonts/{n})" in css, n                            # 同源加载，不走 CDN
    assert set(re.findall(r"url\((?!vendor/fonts/)([^)]*)\)", css)) <= {"#sp-hat"}, "样式里引用了 vendor/fonts 以外的文件"
    for n in PRELOAD:
        assert f'<link rel="preload" href="vendor/fonts/{n}" as="font" type="font/woff2" crossorigin>' in html, n
    for n in ("barlow", "glow-sans", "zhuque"):
        assert "Open Font License" in (fonts / f"LICENSE-{n}.txt").read_text(encoding="utf-8") or "SIL" in (fonts / f"LICENSE-{n}.txt").read_text(encoding="utf-8"), n
    assert {p.name for p in fonts.glob("*.woff2")} == set(FONTS) | set(SUBSETS)


def _chars():
    return {k: set(v) for k, v in json.loads((Path(__file__).resolve().parents[1] / "docs" / "vendor" / "fonts" / "chars.json").read_text(encoding="utf-8")).items()}


def test_answer_font_covers_every_possible_answer():
    """大字答案会随市场换：九个格名、九个语义名、确认状态、超跌四级的名字都要在字体子集里，换格那天不会有几个字落到别的字体。"""
    import yaml
    from mstate.model import SEMANTIC, neutral_name
    need = "".join(neutral_name(c) for c in range(1, 10)) + "".join(SEMANTIC.values()) + "未确认已确认恐慌过热未到一级"
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "oversold.yaml").read_text(encoding="utf-8"))
    need += "".join(str(lv["name"]) for lv in cfg["frame"]["levels"])
    han = {ch for ch in need if "\u4e00" <= ch <= "\u9fff"}
    assert han <= _chars()["head"], f"缺字 {''.join(sorted(han - _chars()['head']))}：重跑 scripts/site_fonts.py"


def test_title_font_covers_page_titles():
    """页名和段名（朱雀仿宋）不缺字：同一行标题里混进系统字体很扎眼。只看标题里的汉字，标题都是写死的，不随数据变。"""
    html = (Path(__file__).resolve().parents[1] / "docs" / "index.html").read_text(encoding="utf-8")
    body = re.sub(r"<script\b.*?</script>", "", html, flags=re.S)
    miss = {}
    for m in re.finditer(r'<h2\b[^>]*>(.*?)</h2>|<h3\b[^>]*class="(?:[^"]* )?st(?: [^"]*)?"[^>]*>(.*?)</h3>', body, re.S):
        t = re.sub(r"<[^>]+>", "", m.group(1) or m.group(2) or "")
        lack = {ch for ch in t if "\u4e00" <= ch <= "\u9fff"} - _chars()["title"]
        if lack:
            miss[t] = "".join(sorted(lack))
    assert not miss, f"标题字体缺字，重跑 scripts/site_fonts.py：{miss}"


def test_style_colours_are_tokens():
    """颜色只在 :root 的令牌里写一次（用户 12-08 换肤：全站换色只改令牌）。组件规则里不出现裸色值；
    唯一的例外是低频信号页图片外框的白底：图本身是白底的 matplotlib 输出。"""
    css = (Path(__file__).resolve().parents[1] / "docs" / "style.css").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    root = re.search(r":root\s*\{([^{}]*)\}", css).group(1)
    for n in range(1, 10):
        assert re.search(rf"--l1-{n}:\s*#[0-9a-f]{{6}};", root), f"--l1-{n}"
    for t in ("--bg", "--main", "--hot", "--hot-ink", "--glow-1", "--glow-hot"):
        assert re.search(rf"{t}:", root), t
    bare = re.compile(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?|oklch|lab|lch)\(|(?<![\w-])(?:white|black)(?![\w-])")   # white-space 不算
    found = []
    for sel, body in re.findall(r"([^{}]*)\{([^{}]*)\}", css):
        sel = sel.strip()
        if sel in (":root", ':root[data-theme="dark"]') or sel.endswith("@font-face"):
            continue
        for m in bare.finditer(body):
            found.append((sel, m.group(0)))
    assert found == [(".lq-fig a", "#fff")], found


def _ctx():
    from mstate.config import load_params
    from mstate.site.views import make_ctx
    ind = pd.read_parquet(DER / "indicators.parquet")
    pct_df = pd.read_parquet(DER / "percentiles.parquet")
    out = pd.read_parquet(DER / "daily.parquet")
    ev = json.loads((DER / "eval.json").read_text(encoding="utf-8"))
    info = json.loads((DER / "info.json").read_text(encoding="utf-8"))
    return make_ctx(out, ind, pct_df, ev, info, load_params())


@needs_data
def test_chart_data_matches_model_output():
    """交互图另外用到的逐日列，与模型输出逐日一致；页面内嵌的每日读数字段没有变。"""
    from mstate.site.payload import chart_payload
    ctx = _ctx()
    o, tl = ctx.o, chart_payload(ctx)["tl"]
    n = len(o)
    assert all(len(tl[k]) == n for k in ("c", "tl", "ml", "cf", "ov", "rp", "heat", "panic", "rv", "corr"))
    assert tl["c"] == [int(v) for v in o["cell"]]
    assert tl["tl"] == [int(v) for v in o["trend_lvl"]] and tl["ml"] == [int(v) for v in o["temp_lvl"]]
    ov = o["override"].fillna("")
    assert sum(1 for v in tl["ov"] if v == 1) == int((ov == "恐慌").sum()) == ctx.ev["coverage"]["override_panic"]
    assert sum(1 for v in tl["ov"] if v == 2) == int((ov == "过热").sum()) == ctx.ev["coverage"]["override_hot"]
    assert sum(tl["rp"]) == ctx.ev["coverage"]["repair_days"]
    cf9 = sum(1 for c, f in zip(tl["c"], tl["cf"]) if c == 9 and f == 1)
    assert cf9 == ctx.ev["coverage"]["cell9_confirmed"]
    for k in ("heat", "panic", "rv", "corr"):
        assert max(abs(a - float(b)) for a, b in zip(tl[k], o[k])) <= 5.1e-4
    docs = Path(__file__).resolve().parents[1] / "docs"
    m = re.search(r'<script id="hover-data" type="application/json">(.*?)</script>', (docs / "index.html").read_text(encoding="utf-8"), re.S)
    hv = json.loads(m.group(1).replace("<\\/", "</"))
    assert sorted(hv) == ["cell", "conf", "date", "dir", "ew", "sem", "temp", "trend", "wa"]   # 时间线逐日核对用的 9 个字段不动


@needs_data
def test_distributions_use_the_evaluation_numbers():
    """分布图画的逐日未来收益，取数与评估相同：每格每段的天数、均值、中位数都等于 eval.json 里的数；直方图加总等于天数。"""
    from mstate.site.payload import dist_values, distributions, group_values
    ctx = _ctx()
    vals, d = dist_values(ctx), distributions(ctx)
    for seg in ("前段", "后段"):
        for r in ctx.ev["cells"][seg]:
            v = vals[(r["cell"], seg)]
            assert len(v) == r["n20"] == sum(d["cells"][str(r["cell"])][seg])
            if len(v):
                assert abs(float(v.mean()) - r["mean20"]) < 1e-12 and abs(float(v.median()) - r["median20"]) < 1e-12
    gv = group_values(ctx)
    sem = {g["group"]: g for g in ctx.ev["semantic"]}
    for c, mark in ((3, "③"), (9, "⑨")):
        for name in ("经确认", "未确认"):
            g = next(x for k, x in sem.items() if k.startswith(f"{mark} {name}"))
            v = gv[(c, name)]
            assert sum(d["groups"][str(c)][name]) == len(v) == d["group_n"][str(c)][name]
            assert abs(float(v.mean()) - g["mean20"]) < 1e-12 and abs(float((v > 0).mean()) - g["win20"]) < 1e-12


@needs_data
def test_override_transitions_can_be_recounted():
    """转移矩阵里标出的「与 override 有关的切换」：按同样的切分从逐日结果重数，次数相同；且不超过该格的切换总次数。"""
    from mstate.site.payload import override_transitions
    ctx = _ctx()
    ovt = override_transitions(ctx)
    for seg, key in (("前段", "train"), ("后段", "test")):
        a, b = ctx.ev[key]
        o = ctx.out.loc[a:b].dropna(subset=["cell"])
        cells, ov = o["cell"].astype(int).tolist(), o["override"].fillna("").tolist()
        tm = [[0] * 9 for _ in range(9)]
        want = [[0] * 9 for _ in range(9)]
        for i in range(1, len(cells)):
            if cells[i] != cells[i - 1]:
                tm[cells[i - 1] - 1][cells[i] - 1] += 1
                if ov[i] or ov[i - 1]:
                    want[cells[i - 1] - 1][cells[i] - 1] += 1
        assert tm == ctx.ev["transition"][seg]      # 切换事件的数法与评估一致
        assert ovt[seg] == want
        assert all(ovt[seg][i][j] <= tm[i][j] for i in range(9) for j in range(9))


def test_theme_switch_is_wired():
    """亮色 / 黑夜：首帧由页头脚本定（在样式表之后、正文之前），按钮有名字，画布图都接了换版事件。"""
    docs = Path(__file__).resolve().parents[1] / "docs"
    page = (docs / "index.html").read_text(encoding="utf-8")
    head = page[:page.index("</head>")]
    assert 'setAttribute("data-theme"' in head and 'localStorage.getItem("ms-theme")' in head
    assert '<meta name="color-scheme" content="light dark">' in head
    btn = re.search(r'<button[^>]*id="theme"[^>]*>', page).group(0)
    assert 'type="button"' in btn and 'aria-label="换成黑夜版"' in btn
    for f in ("charts.js", "lib.js"):
        assert '"ms:theme"' in (docs / f).read_text(encoding="utf-8"), f
    css = (docs / "style.css").read_text(encoding="utf-8")
    assert re.search(r'@media screen \{\s*:root\[data-theme="dark"\] \{', css)                # 只管屏幕，打印回到亮色


def test_page_words_fit_both_themes():
    """页面上的文字不写只对亮色版或只对黑夜版成立的颜色名（12-23 验收：黑夜版图例写着「黑线」，画出来是白的）。"""
    docs = Path(__file__).resolve().parents[1] / "docs"
    page = re.sub(r"<style\b.*?</style>|<!--.*?-->", "", (docs / "index.html").read_text(encoding="utf-8"), flags=re.S)
    for w in ("黑线", "白线", "墨线", "焦橙", "湖蓝", "橄榄", "底色越深", "颜色越深", "越深越"):
        assert w not in page, w
