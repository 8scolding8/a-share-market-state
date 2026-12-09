"""评估报告（Markdown）：docs/评估报告.md。数字全部来自本次计算结果。"""
from __future__ import annotations

import math
from pathlib import Path

from .model import CIRCLED, label


def _pc(x, d=2, sign=True):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return (f"{x * 100:+.{d}f}%" if sign else f"{x * 100:.{d}f}%").replace("-", "−")


def _n(x, d=3, sign=False):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return (f"{x:+.{d}f}" if sign else f"{x:.{d}f}").replace("-", "−")


def _p(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return "< 0.001" if x < 0.001 else f"{x:.3f}"


def _tbl(head, rows, right=()):
    al = ["---:" if i in right else "---" for i in range(len(head))]
    return "\n".join(["| " + " | ".join(head) + " |", "| " + " | ".join(al) + " |"] + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def write_report(path: Path, ind, pct, out, ev, info, p):
    o = out.dropna(subset=["cell"])
    last = o.iloc[-1]
    tr, te = ev["train"], ev["test"]
    a, b = {r["cell"]: r for r in ev["cells"]["前段"]}, {r["cell"]: r for r in ev["cells"]["后段"]}
    L = []
    L.append("# 评估报告：按《全覆盖方案 v3.1》重做的市场状态判断\n")
    L.append(f"数据截至 **{o.index[-1].date()}**；有判断的区间 {ev['first']} ~ {ev['last']}，共 {len(o)} 个交易日。"
             f"前段（定参）{tr[0]} ~ {tr[1]}，后段（验证）{te[0]} ~ {te[1]}。\n")
    L.append(f"今天：**{label(int(last['cell']))}**，语义状态「{last['semantic']}」，趋势分 {_n(last['trend'], 2, True)}（{last['trend_band']}），"
             f"温度分 {_n(last['temp'], 2)}（{last['temp_band']}），置信度 {_n(last['confidence'], 2)}。\n")
    L.append("## 1. 各格之后的等权全A 收益\n")
    rows = []
    for c in range(1, 10):
        x, y = a[c], b[c]
        rows.append([label(c), x["days"], y["days"], _pc(x["mean5"]), _pc(y["mean5"]), _pc(x["mean20"]), _pc(y["mean20"]),
                     _pc(x["median20"]), _pc(y["median20"]), _pc(x["win20"], 0, False), _pc(y["win20"], 0, False)])
    for k in ("60日线上", "60日线下"):
        x = {r["state"]: r for r in ev["base"]["前段"]}[k]
        y = {r["state"]: r for r in ev["base"]["后段"]}[k]
        rows.append([f"基准：等权全A {k}", x["days"], y["days"], _pc(x["mean5"]), _pc(y["mean5"]), _pc(x["mean20"]), _pc(y["mean20"]),
                     _pc(x["median20"]), _pc(y["median20"]), _pc(x["win20"], 0, False), _pc(y["win20"], 0, False)])
    L.append(_tbl(["网格", "天数·前", "天数·后", "5日均值·前", "5日均值·后", "20日均值·前", "20日均值·后", "20日中位数·前", "20日中位数·后",
                   "20日胜率·前", "20日胜率·后"], rows, right=tuple(range(1, 11))))
    L.append("\n未来收益按日重叠计算，相邻日的样本高度相关，下面的 p 值偏乐观，只作参考。\n")
    L.append("## 2. 增量信息：九格 vs “单用 60 日线”\n")
    rows = []
    for seg in ("前段", "后段"):
        for h in ("5", "20"):
            d = ev["info"][seg][h]
            w = d["within_base"]
            rows.append([f"{seg} {h} 日", _n(d["eta2_model"]), _n(d["eta2_base"]), _n(w["60日线上"]["eta2"]), _p(w["60日线上"]["p"]),
                         _n(w["60日线下"]["eta2"]), _p(w["60日线下"]["p"]), _p(d["p_model"]), _p(d["p_base"])])
    L.append(_tbl(["区间", "η² 九格", "η² 基准", "η² 九格｜60日线上", "p", "η² 九格｜60日线下", "p", "p 九格", "p 基准"], rows, right=tuple(range(1, 9))))
    L.append("\nη² = 组间平方和 ÷ 总平方和。组数越多 η² 天然越大，所以另看在 60 日线同一侧内部九格还能解释多少。\n")
    ic = ev["oos_ic"]
    L.append("样本外：把前段各格（基准各态）的平均未来收益当作预测值，看后段与实际收益的 Spearman 秩相关。\n")
    L.append(_tbl(["期限", "九格", "基准", "后段天数"], [[f"{h} 日", _n(ic[h]["ic_model"], 3, True), _n(ic[h]["ic_base"], 3, True), ic[h]["n"]] for h in ic], right=(1, 2, 3)))
    L.append("\n## 3. ③ / ⑨ 的确认与底部修复\n")
    L.append(_tbl(["分组（全样本）", "天数", "段数", "5 日后", "20 日后", "20 日胜率"],
                  [[r["group"], r["days"], r.get("episodes", ""), _pc(r["mean5"]), _pc(r["mean20"]), _pc(r["win20"], 0, False)] for r in ev["semantic"]], right=(1, 2, 3, 4, 5)))
    L.append("\n段数 = 连续出现的日子算一段。天数少、段数更少的组，均值和胜率只能看方向。")
    cov = ev["coverage"]
    L.append(f"\n- override：过热 {cov['override_hot']} 天，恐慌 {cov['override_panic']} 天。")
    L.append(f"- ③ 经确认 {cov['cell3_confirmed']} 天、未确认 {cov['cell3_unconfirmed']} 天；⑨ 经确认 {cov['cell9_confirmed']} 天、未确认 {cov['cell9_unconfirmed']} 天。")
    L.append(f"- 过渡态占 {_pc(cov['transition_share'], 0, False)} 的交易日；低置信 {cov['low_conf_days']} 天。")
    L.append(f"- 全A PE 分位（2520 日窗口，满 1008 个有效日）{cov['pe_pct_start']} 起才有，此前过热 override 不可能触发。")
    if ev["repairs"]:
        L.append("- 底部修复：" + "；".join(f"{r['start']} ~ {r['end'] or '进行中'}（{r['outcome']}）" for r in ev["repairs"]))
    else:
        L.append("- 底部修复：没有触发。")
    L.append("\n## 4. 切换稳定性\n")
    rows = []
    for k, v in ev["stability"].items():
        for seg in ("前段", "后段", "全段"):
            x = v[seg]
            rows.append([k, seg, _n(x["per_year"], 1), _n(x["mean_days"], 1), _n(x["median_days"], 0), x["flip_back_5d"]])
    L.append(_tbl(["做法", "区间", "每年切换", "平均持续天数", "中位数", "5 日内切回"], rows, right=(2, 3, 4, 5)))
    dr = ev["transition"]["drift"]
    L.append(f"\n转移矩阵漂移：前后两段都有 ≥ 5 次切出的格为 {', '.join(CIRCLED[int(k) - 1] for k in dr['by_row']) or '无'}，"
             f"行分布总变差距离平均 {_n(dr['mean_tvd'], 2)}（0 = 相同，1 = 完全不同）。\n")
    for seg in ("前段", "后段"):
        m = ev["transition"][seg]
        L.append(f"{seg}（切换次数，行 = 切出，列 = 切入）：\n")
        L.append(_tbl([""] + list(CIRCLED), [[CIRCLED[i]] + [m[i][j] or "" for j in range(9)] for i in range(9)], right=tuple(range(1, 10))))
        L.append("")
    s = ev.get("sensitivity")
    if s:
        bst = s["best"]
        L.append("## 5. 前段定参、后段验证\n")
        L.append(f"前段 {s['n_grid']} 组网格（阈值带宽度 ×0.5/×1/×1.5，映射常数 ×0.75/×1/×1.25，确认天数趋势 3/5/8、温度 2/3/5），"
                 f"目标：前段 20 日 η² 最大且每年切换不多于原参数。\n")
        L.append(_tbl(["参数", "前段 η²", "前段每年切换", "后段 η²", "后段每年切换"], [
            ["方案原参数", _n(s["orig_train"]["eta2"]), _n(s["orig_train"]["sw"], 1), _n(s["test"]["orig"]["eta2"]), _n(s["test"]["orig"]["sw"], 1)],
            [f"前段最优（带宽 ×{bst['g']}，常数 ×{bst['m']}，K={int(bst['kt'])}/{int(bst['km'])}）", _n(bst["eta2_train"]), _n(bst["sw_train"], 1),
             _n(s["test"]["best"]["eta2"]), _n(s["test"]["best"]["sw"], 1)]], right=(1, 2, 3, 4)))
        L.append("")
    L.append("## 6. 关键时点\n")
    rows = []
    for k in ev["key_dates"]:
        if k.get("cell") is None:
            rows.append([k["date"], k["note"], "—", k["semantic"], "", "", ""])
        else:
            rows.append([k["date"], k["note"], k["name"], k["semantic"], _n(k["trend"], 2, True), _n(k["temp"], 2),
                         "；".join(x for x in [k.get("pending", ""), k.get("direction", "")] if x)])
    L.append(_tbl(["日期", "事件", "网格", "语义状态", "趋势分", "温度分", "待确认 / 过渡"], rows, right=(4, 5)))
    L.append("\n## 7. 数据与口径\n")
    L.append(f"- 个股面板：{info.get('panel_start')} ~ {info.get('panel_end')}（早期个股文件不全，覆盖率达到 85% 的日子起算），{info.get('n_codes')} 只。")
    L.append(f"- ST：{info.get('st_source')}。破净率：{info.get('pb_source')}。全A PE：{info.get('pe_source')}。")
    if info.get("etf_source"):
        L.append(f"- 国家队 ETF 份额：{info['etf_source']}，{('、'.join(info.get('etf_used', [])))}。")
    else:
        L.append(f"- 国家队 ETF 份额：上交所 {('、'.join(info.get('etf_used', [])))}；深交所 3 只没有历史。")
    if p["temperature"].get("use_iv") and "MS-15-02" in pct:
        L.append(f"- 期权 IV：{info.get('iv_source', '')}。温度分为 RV、IV、平均相关性、情绪极端度 4 项可用项等权；"
                 "IV 分位 = 300ETF、50ETF、500ETF 期权 30 日平值 IV 三者已出分位的等权平均（用户 12-09 要求接入）。")
    else:
        L.append("- 期权 IV 未接入（用户 12-02 决定），温度分为 RV、平均相关性、情绪极端度 3 项。")
    L.append("- 方案没写明、按实现口径落地的地方见网站“方法与数据”一节和 README。")
    path.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")   # Windows 上也写 LF
