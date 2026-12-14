"""评估报告（Markdown）：docs/评估报告.md。数字全部来自本次计算结果。"""
from __future__ import annotations

import math
from pathlib import Path

from .model import CIRCLED, ORIGINAL_TREND, label, trend_spec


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
    pe_ps = cov.get("pe_pct_start")
    L.append(f"- 全A PE 分位（2520 日窗口，满 1008 个有效日）{pe_ps} 起才有"
             + ("，早于第一个判定日。" if pe_ps and pe_ps <= ev["first"] else "，此前过热 override 不可能触发。"))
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
    t = ev.get("trend")
    if t and t.get("variants"):
        w, n = t["window"], t["spec"]["ma"]
        L.append(f"## 5b. 趋势分 {n} 日线 vs {t['original']['ma']} 日线（方案原文）\n")
        L.append(f"经理 12-09 通知：方案原文的 {t['original']['ma']} 日线滞后太多，趋势分改用 {n} 日线；用户 12-09 定斜率取 {n} 日线的 "
                 f"{t['spec']['slope_lag']} 日变化率、动量取 {'、'.join(map(str, t['spec']['mom']))} 日涨跌幅分位，映射常数先照原文。"
                 f"三组都从 {w['start']} 起算，前段 {w['train'][0]} ~ {w['train'][1]}，后段 {w['test'][0]} ~ {w['test'][1]}。"
                 f"顶和底：加权全A 从上一个极值反向走了 {_pc(t['turn_thr'], 0, False)} 以上，就把那个极值记为顶或底（事后才知道，只用来量滞后）。\n")

        def lg(v, k):
            s = v["lag"][k]
            return "—" if s["median"] is None else f"{_n(s['median'], 1)}（{s['n'] - s['missed']}/{s['n']}）"
        rows = [[v["name"], _n(v["前段"]["eta2_20"]), _n(v["后段"]["eta2_20"]), _n(v["ic20"], 3, True), _n(v["前段"]["sw"], 1), _n(v["后段"]["sw"], 1),
                 v["后段"]["flip"], _pc(v["后段"]["spread20"]), lg(v, "底"), lg(v, "顶")] for v in t["variants"]]
        L.append(_tbl(["做法", "η² 前段", "η² 后段", "后段 20 日秩相关", "每年切换·前", "每年切换·后", "5 日切回·后", "上行−下行 20 日·后",
                       "底 → 上行档（中位天数）", "顶 → 下行档（中位天数）"], rows, right=tuple(range(1, 10))))
        L.append("\n括号里是进入对应方向的次数 / 顶或底的个数；到下一个顶或底之前都没进入的不计入中位数。\n")
        L.append(_tbl(["日期", "顶 / 底", *[v["name"] for v in t["variants"]]],
                      [[x["date"], x["kind"], *[next((("没进" if y["enter"] is None else y["enter"]) for y in v["lags"] if y["date"] == x["date"]), "—")
                                                for v in t["variants"]]] for x in t["turns"]], right=tuple(range(2, 2 + len(t["variants"])))))
        sr = t.get("search")
        if sr and sr.get("top"):
            L.append(f"\n映射常数寻优（用户 12-09：多试几组；修改建议，没有上线）：{sr['n']} 组，前段每年切换不多于原文常数（{_n(sr['base_sw_train'], 1)} 次）的 "
                     f"{sr['n_ok']} 组里，前段 20 日 η² 最高的 {len(sr['top'])} 组：\n")
            L.append(_tbl(["均线偏离", "斜率", "占比", "动量", "η² 前段", "每年切换·前", "η² 后段", "每年切换·后", "后段秩相关", "备注"],
                          [[_pc(g["ma_dev"], 1, False), _pc(g["slope"], 1, False), _pc(g["breadth_scale"], 0, False), _pc(g["mom_scale"], 0, False),
                            _n(g["前段"]["eta2_20"]), _n(g["前段"]["sw"], 1), _n(g["后段"]["eta2_20"]), _n(g["后段"]["sw"], 1), _n(g["ic20"], 3, True),
                            "前段最优" if i == 0 else "原文常数" if g["is_original"] else ""] for i, g in enumerate(sr["top"])], right=tuple(range(0, 9))))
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
    h = info.get("hist") or {}
    ds = info.get("data_source") or {}
    L.append(f"- 个股面板：{info.get('panel_start')} ~ {info.get('panel_end')}"
             + (f"（{ds['panel']}；工作数据由 python -m mstate build 从 tushare 原始层生成，截至 {ds.get('end')}）" if ds.get("panel") else
                f"（{h['seam']} 以前为 tushare 不复权日线 + 交易所前收盘；之后为腾讯不复权日线 + 除权信息自算复权，从腾讯数据覆盖率达到 85% 的日子接上）"
                if h.get("seam") else "（早期个股文件不全，覆盖率达到 85% 的日子起算）")
             + f"，{info.get('n_codes')} 只。")
    if ds.get("panel"):
        L.append("- 加权全A（中证全指）：tushare 指数日线。")
    elif h.get("bars_000985_before"):
        L.append(f"- 加权全A（中证全指）：{h['bars_000985_before']} 以前为 tushare 指数日线（与中证指数公司官网逐日对账），之后为中证指数公司。")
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
    n, k, mom = trend_spec(p)
    o_ = ORIGINAL_TREND
    L.append(f"- 趋势分：均线 {n} 日，斜率取 {n} 日线的 {k} 日变化率，动量取 {'、'.join(map(str, mom))} 日涨跌幅分位"
             + ("（方案原文）。" if (n, k, mom) == (o_["ma"], o_["slope_lag"], o_["mom"]) else
                f"（方案原文 {o_['ma']} 日线、{o_['slope_lag']} 日变化率、{'、'.join(map(str, o_['mom']))} 日动量；经理 12-09 通知改 {n} 日线，"
                f"斜率和动量的取法用户 12-09 定）。底部修复的斜率条件仍看 {p['bottom_repair'].get('slope_ma', 60)} 日线，基准仍是“单用 60 日线”。"))
    L.append("- 方案没写明、按实现口径落地的地方见网站“方法与数据”一节和 README。")
    path.write_text("\n".join(L) + "\n", encoding="utf-8", newline="\n")   # Windows 上也写 LF
