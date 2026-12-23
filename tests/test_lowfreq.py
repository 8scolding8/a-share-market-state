"""「低频信号」页：没有结果目录时不加页；有结果时能读、能渲染，数字取自结果文件。"""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path

import pandas as pd
import pytest

from mstate.site import lowfreq_view as LF
from mstate.site.views import view_header

DER = Path(os.environ.get("MSTATE_DATA", str(Path.home() / "data" / "a-share-market-state"))).expanduser() / "derived"
needs_lf = pytest.mark.skipif(not (DER / "lowfreq" / "ev3_summary.json").exists(), reason="本机没有低频信号研究的结果")


def _w(p, rows):
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _fixture(root):
    d = root / "lowfreq"
    d.mkdir(parents=True)
    sig = lambda code, side, cond, lb, n, w: {"编号": code, "方向": side, "条件": cond, "每年触发": 0.3, "已满期120": n, "保守下界120": lb,
                                            "保守下界60": lb / 2, "胜率120": w, "整体校正p120": 0.5, "历次触发": ["2018-10-16"]}
    summary = {"清单哈希": "ab" * 32, "数据截止": "2026-12-03", "组合口径": "「且」＝两条在最近 10 个交易日内都出现过",
               "信号": [sig("B26", "底", "破净率 ≥ 0.11", 0.051, 6, 5 / 6), sig("B25", "底", "中证1000偏离250日线 ≤ -0.28", -0.057, 4, 0.75),
                       sig("T01", "顶", "破净率稳健标准分 ≤ -0.44", -0.1, 5, 0.4)],
               "组合": [{"编号": "B25且B26", "方向": "底", "条件": "两条都到", "成员": ["B25", "B26"], "运算": "且", "每年触发": 0.19,
                        "已满期120": 3, "保守下界120": 0.053, "保守下界60": 0.033, "胜率120": 1.0, "第四轮预先指定": True,
                        "历次触发": ["2008-10-29", "2018-10-16"]}]}
    (d / "ev3_summary.json").write_text(json.dumps(summary, ensure_ascii=False), encoding="utf-8")
    mon = lambda code, side, typ, tier, hit: {"编号": code, "方向": side, "类型": typ, "档": tier, "最新读数": "0.1135", "读数日期": "2026-12-03",
                                             "还差": "-0.0035", "当前已到": str(hit), "近20日到过阈值": str(hit), "最近一次触发段的首日": "2026-11-23", "成员状态": ""}
    _w(d / "监控表.csv", [mon("B26", "底", "单", "A 重点看", True), mon("B25", "底", "单", "C 只记录", False),
                       mon("T01", "顶", "单", "C 只记录", False), mon("B25且B26", "底", "组合", "组合·第四轮预先指定", True)])
    _w(d / "样本外跟踪.csv", [{"编号": "B26", "方向": "底", "档": "A 重点看", "条件": "破净率 ≥ 0.11", "触发日": "2026-11-23", "进场日": "2026-11-24",
                            "样本外": "True", "已过交易日": "7", "到目前为止(带方向)": "0.054", "期间最大不利": "-0.029", "60日结果": "",
                            "60日到期": "约 2027-02-16", "120日结果": "", "120日到期": "约 2027-05-11"}])
    _w(d / "相似事件.csv", [{"方向": "底", "事件": "2018-10-18", "类型": "流动性踩踏", "样本外": "False", "可比的候选": "8", "两边都到位": "5",
                           "任一边到位": "8", "相似度": "0.625", "事件到位": ""}])
    _w(d / "失效条件.csv", [{"方向": "底", "条件": "估值不便宜（破净率 < 5%）", "有数据的段": "46", "成立": "31", "成立时失败": "15",
                           "成立时失败率": "0.48", "不成立": "15.0", "不成立时失败": "4.0", "不成立时失败率": "0.27", "成立的日子": ""}])
    _w(d / "事件库.csv", [{"方向": "底", "极值日": "2018-10-18"}, {"方向": "顶", "极值日": "2015-06-12"}])
    (d / "冻结清单.json").write_text(json.dumps({"冻结日期": "2026-12-08", "哈希(sha256)": "cd" * 32, "信号": [{}, {}]}, ensure_ascii=False), encoding="utf-8")
    (d / "manifest.json").write_text(json.dumps({"文件": {"ev3_summary.json": {"字节": 1, "sha256": "ef" * 32}}}, ensure_ascii=False), encoding="utf-8")
    return d


def test_no_results_no_page(tmp_path):
    assert LF.load_lowfreq(tmp_path) is None


def test_page_renders_from_results(tmp_path):
    _fixture(tmp_path)
    lf = LF.load_lowfreq(tmp_path)
    html = LF.view_lowfreq(lf, "", view_header)
    assert html.startswith('<section id="lowfreq" class="view"')
    assert "B26" in html and "+5.1%" in html          # 排第一的底部信号和它的保守下界
    assert "−0.28" in html and "-0.28" not in html    # 条件里的负号用 U+2212
    assert "5 次上涨" in html                          # 6 次 × 5/6
    assert "已到" in html and "第四轮" in html
    assert "48%（15/31）" in html and "27%（4/15）" in html
    assert "2026-12-03" in html


def test_assets_copied(tmp_path):
    _fixture(tmp_path)
    lf = LF.load_lowfreq(tmp_path)
    docs = tmp_path / "docs"
    LF.write_lowfreq_assets(docs, lf)
    assert sorted(p.name for p in (docs / "lowfreq").iterdir()) == ["ev3_summary.json", "manifest.json"]


# ---------------------------------------------------------------------- 第三版（2026-12-23）的画法
def _mon(tmp_path, **ch):
    """在样例上改监控表里某一条的几列。"""
    d = tmp_path / "lowfreq"
    rows = LF._csv(d / "监控表.csv")
    base = {"B26": ("0.1135", "0.11", "≥", "0.1325"), "B25": ("-0.18", "-0.28", "≤", "-0.2843"), "T01": ("1.4995", "-0.44", "≤", "1.118")}
    for r in rows:
        v, t, s, e = base.get(r["编号"], ("", "", "", ""))
        r.update({"最新读数": v, "阈值": t, "方向侧": s, "近20日最极端读数": e, "比市场数据晚(交易日)": "0"} | ch.get(r["编号"], {}))
    _w(d / "监控表.csv", rows)
    return LF.load_lowfreq(tmp_path)


def _tr(html, code):
    return re.search(rf'<tr role="row" id="{LF._rid(code)}".*?</tr>', html, re.S).group(0)


def test_ruler_positions(tmp_path):
    """尺上的位置 = 离阈值 ÷ 阈值绝对值：阈值在正中，已到的在右边，超出尺子的画箭头并写几倍；最上面是已到的，两种次序都写在行上。"""
    _fixture(tmp_path)
    html = LF.view_lowfreq(_mon(tmp_path), "", view_header)
    x = lambda code: float(re.search(r'class="lq-d[^"]*" style="left:([\d.]+)%', _tr(html, code)).group(1))
    assert x("B26") == pytest.approx(50 + (0.0035 / 0.11) / LF.SPAN * 50, abs=.01) and x("B26") > 50
    assert x("B25") == pytest.approx(50 - (0.10 / 0.28) / LF.SPAN * 50, abs=.01)
    assert x("T01") == 0 and "4.4 倍" in _tr(html, "T01") and "over lo" in _tr(html, "T01")      # 1.9395 ÷ 0.44
    assert "s2" in _tr(html, "B26") and 'data-g="0" data-e="0"' in _tr(html, "B26") and "s0" in _tr(html, "B25")
    assert html.index('id="lq-r-B26"') < html.index('id="lq-r-B25"')
    assert 'class="lq-pill pA"' in _tr(html, "B26") and "重点看" in _tr(html, "B26")


def test_answer_counts_and_lag(tmp_path):
    """页首的几条到过、各档几条、比全站晚几个交易日都是数出来的；防误读的标签看得见（不在提示和折叠里）。"""
    _fixture(tmp_path)
    lf = _mon(tmp_path)
    html = LF.view_lowfreq(lf, "", view_header, pd.DatetimeIndex(["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07"]))
    assert "比全站晚 2 个交易日" in html and "全站 2026-12-07" in html
    assert re.findall(r'class="an lq-an">(\d+)<small>/ (\d+) 条', html) == [("1", "2"), ("0", "1")]
    shown = re.sub(r'<span class="tpi".*?</span>|<details.*?</details>', "", html, flags=re.S)
    for t in ("研究结果", "候选，未证实", "没有一条显著", "期望偏乐观", "不接入状态判断", "「且」组合不互相独立", "第一个样本外案例", "待确认", "失效条件里只有估值有区分度"):
        assert f'<span class="tag-q">{t}</span>' in shown, t
    text = re.sub(r"<[^>]+>", " ", shown)
    assert not re.findall("[。；]", text)
    assert "比全站晚" not in LF.view_lowfreq(lf, "", view_header)


def test_blank_values_do_not_break_or_become_zero(tmp_path):
    """读数空、阈值空、没有触发日、没有顶部信号、没有样本外记录：照样出页，空值不当 0 画。"""
    _fixture(tmp_path)
    d = tmp_path / "lowfreq"
    lf = _mon(tmp_path, B25={"最新读数": "", "还差": "", "近20日最极端读数": "", "读数日期": "", "最近一次触发段的首日": ""}, B26={"阈值": ""})
    html = LF.view_lowfreq(lf, "", view_header)
    for c, t in (("B25", "没有读数"), ("B26", "没有阈值")):
        assert "lq-d" not in _tr(html, c) and t in _tr(html, c)
    s = json.loads((d / "ev3_summary.json").read_text(encoding="utf-8"))
    s["信号"] = [dict(x, 保守下界120=None, 已满期120=0, 胜率120=None) for x in s["信号"] if x["方向"] == "底"]
    s["组合"] = []
    (d / "ev3_summary.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    lf = LF.load_lowfreq(tmp_path)
    lf.oos, lf.similar, lf.fail = [], [], []
    lf.monitor = [dict(r, 当前已到="False", 近20日到过阈值="False") for r in lf.monitor if r["方向"] == "底"]
    html = LF.view_lowfreq(lf, "", view_header)
    assert "nan" not in html.lower() and "还没有触发" in html


def test_index_name_and_window_are_kept_apart():
    """指数名以数字结尾、后面又接「N 日」：显示时补一个空格；别的数字不动，数据不改。"""
    for raw, want in (("中证100020日涨跌 ≤ -0.13", "中证1000 20日涨跌 ≤ −0.13"), ("沪深300250日线", "沪深300 250日线"), ("中证1000120日", "中证1000 120日"),
                      ("科创5060日", "科创50 60日"), ("中证1000 20日涨跌", "中证1000 20日涨跌")):
        assert LF._cond(raw) == want
    for same in ("中证1000偏离250日线", "中证1000距120日高点回撤", "中证全指20日波动率", "融资余额60日变化", "近 20 日", "2008-10-29"):
        assert LF._cond(same) == same


def test_answer_comes_before_the_limits(tmp_path):
    """首屏先是几条到过阈值，再是五个限定标签；尺子图例旁写明各条之间不可比。"""
    _fixture(tmp_path)
    html = LF.view_lowfreq(_mon(tmp_path), "", view_header)
    big, tags, tiers = html.index('class="an lq-an"'), html.index('class="lq-tags"'), html.index('class="lq-tr"')
    assert big < tags < tiers
    row = html[tags:html.index("</p>", tags)]
    assert re.findall(r'<span class="tag-q">([^<]+)</span>', row) == ["研究结果", "候选，未证实", "没有一条显著", "期望偏乐观", "不接入状态判断"]
    key = html[html.index('class="lq-key lq-rk"'):]
    assert '<span class="tag-q">各条之间不可比</span>' in key[:key.index("</p>")]


def test_figures_sit_in_one_fold(tmp_path):
    """白底的矩阵图收在一个不用脚本就能展开的折叠里，标题写几张；没有图就不出这一段。"""
    d = _fixture(tmp_path)
    assert 'id="lq-mx"' not in LF.view_lowfreq(LF.load_lowfreq(tmp_path), "", view_header)
    for n, _ in LF.FIGS[:2]:
        (d / n).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + (1400).to_bytes(4, "big") + (900).to_bytes(4, "big"))
    html = LF.view_lowfreq(LF.load_lowfreq(tmp_path), "", view_header)
    fold = re.search(r'<details class="disc" id="lq-mxd">(<summary>.*?</summary>)(.*?)</details>', html, re.S)
    assert "指标矩阵</h3>" in fold[1] and "2 张图" in fold[1] and fold[2].count("<img ") == 2 == html.count('class="lq-fig"')


@needs_lf
def test_ruler_matches_monitor_table():
    """「离阈值几倍」和监控表自带的「还差(相对阈值)」逐条相同；同一天触发的并成一行后，条数一条不少。"""
    lf = LF.load_lowfreq(DER)
    rows = [r for r in lf.monitor if r["类型"] == "单"]
    assert rows
    for r in rows:
        assert LF._rel(r) == pytest.approx(float(r["还差(相对阈值)"]), abs=1e-9), r["编号"]
        assert (LF._rel(r) <= 0) == LF._yes(r["当前已到"]), r["编号"]
    html = LF.view_lowfreq(lf, "", view_header)
    assert html.count('class="lq-ch"') == len(lf.oos)
    assert html.count('data-g="') == len(rows) == html.count('data-e="')
    ids = re.findall(r'\bid="([^"]+)"', html)
    assert len(ids) == len(set(ids)) and set(re.findall(r'class="lq-ch" href="#([^"]+)"', html)) <= set(ids)
