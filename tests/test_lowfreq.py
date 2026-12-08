"""「低频信号」页：没有结果目录时不加页；有结果时能读、能渲染，数字取自结果文件。"""
from __future__ import annotations

import csv
import json

from mstate.site import lowfreq_view as LF
from mstate.site.views import view_header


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
    html = LF.view_lowfreq(lf, "08", view_header)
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
