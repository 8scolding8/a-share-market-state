"""三级指标库：P0-1 目录、读数格式、卡片模型、三级指标页 HTML 和按需加载的数据文件。

固定测试数据（设计说明 F1–F9，预期答案先写好再做页面，dashboard-design 第 1 步）：
  F1 MS-03-01  分位 3.1%、这一档 6 次、涨 71% / 平时 53%、2 星        → 极端档（需要注意）
  F2 MS-01-03  分位 97.2%、这一档只有 2 次                          → 极端但样本少
  F3 MS-02-01  多头排列                                             → 不是触发型取值，安静
  F4 OS-11-01  确认、4 次                                           → 触发（需要注意）
  F5 MS-31-01  待接入（12-23 起真实数据里已接入，这里仍当待接入，留着测这种状态的画法） → 不出任何读数
  F6 MS-15-01  按 P0-1 计算、分位 45%                                 → 安静，不标口径
  F7 OS-06-01  替代口径（用户文件）、数据到 2024-08-16                → 标「数据到 2024-08-16」，没有当前档
  （12-15 P0-1 删了原来的 F5 MS-20-02、F6 MS-20-01、F7 MS-21-03，换成同类状态的这三个，预期不变；
   12-16 P0-1 又删了 F7 MS-21-01 北向资金净买入，P0-1 里已没有「部分覆盖」的指标，F7 换成文件停在某天的负向泡沫置信指标，
   页头「替代 · 部分覆盖」仍是 3）
  F8 OS-01-17  复用 MS-03-01                                        → 跟着 F1 需要注意，但页头只按独立指标计数
  F9 MS-30-01  兴证股债性价比 3.0 分位数 0.03（替代口径，12-10 起用户文件）、3 次 → 极端档（需要注意）
预期：页头「极端档」3（低端 2 · 高端 0 · 触发 1）；替代 · 部分覆盖 3；待接入 1；独立指标 8、共 9 行；
     分位地图实心 4 格（含复用行）、虚线 1 格、斜纹 1 格。
"""
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.lib import catalog as C
from mstate.lib import evidence as EV
from mstate.site import lib_page as LG
from mstate.site import lib_payload as LP
from mstate.site import lib_view as LV
from mstate.site.fmt import num, pct
from mstate.site.views import view_header

ROOT = Path(__file__).resolve().parents[1]
PENDING = set()   # MS-31-01 12-23 起由 tushare 券商盈利预测计算； MS-27-03/04 12-08 起由 tushare 数据计算；MS-20-02、MS-25-01/04、MS-26-01 P0-1 12-15 版删除


# ---------------------------------------------------------------------- P0-1 目录
def test_catalog_shape_follows_p01():
    cat = C.catalog()
    items = C.items()
    codes = [it["code"] for it in items]
    assert len(items) == 145 and len(set(codes)) == 145            # 12-15 版删 6 个（原 153）；12-16 版再删北向、南向 2 个
    reuse = [it for it in items if it.get("reuse_of")]
    assert len(reuse) == 15 and len(C.independent()) == 130
    ind = {it["code"] for it in C.independent()}
    assert all(it["reuse_of"] in ind for it in reuse)              # 复用只指向独立指标
    assert len(cat["l2"]) == 43 and {g["dim"] for g in cat["l2"]} == {"市场状态", "超跌反弹"}   # 删 MS-20、MS-25、MS-26（原 47），12-16 删 MS-21
    gone = {"MS-20-01", "MS-20-02", "MS-21-01", "MS-21-02", "MS-21-03", "MS-25-01", "MS-25-04", "MS-26-01"}
    assert not gone & set(codes) and not gone & set(C.status()["items"])
    assert len({g["l1"] for g in cat["l2"]}) == 9
    # 同一个二级的行连在一起，二级的先后与 l2 表一致（页面按这个顺序分组）
    seen = []
    for it in items:
        if not seen or seen[-1] != it["l2_code"]:
            seen.append(it["l2_code"])
    assert seen == [g["code"] for g in cat["l2"]]
    assert all(it["status"] in C.STATUS_CN for it in items)
    assert {it["code"] for it in C.independent() if it["status"] == "pending"} == PENDING
    st = C.status()["items"]
    assert all("unit" in st.get(c, {}) for c in ind), "每个独立指标都要在 p01_status.yaml 里写单位"
    for it in reuse:                                                # 复用行继承被复用指标的单位和状态
        assert it["unit"] == st[it["reuse_of"]]["unit"]


XLSX = ROOT.parent / "择时指标体系搭建任务" / "P0-1" / "P0-1_最终版_12-16.xlsx"


@pytest.mark.skipif(not XLSX.exists(), reason="本机没有 P0-1 最终版 xlsx")
def test_catalog_json_is_regenerated_from_xlsx():
    spec = importlib.util.spec_from_file_location("build_catalog", ROOT / "scripts" / "build_catalog.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    built = json.loads(json.dumps(mod.build(XLSX), ensure_ascii=False))
    cat = C.catalog()
    assert built["items"] == cat["items"] and built["l2"] == cat["l2"]


def test_direction_sign_and_pct_window():
    assert C.direction_sign("越高越偏多") == 1
    assert C.direction_sign("越高越拥挤（偏空）") == -1
    assert C.direction_sign("越低越超跌") == -1
    assert C.direction_sign("越高越超跌（恐慌齐跌时冲高）") == 1
    assert C.direction_sign("越高外资参与越多（作参考，结合指数涨跌看，不单独判断多空）") is None
    assert C.direction_sign("+1 多头排列偏多；−1 空头排列偏空") == 1
    assert C.pct_window("近 1260 个交易日（5 年）") == 1260
    assert C.pct_window("不做分位") is None and C.pct_window("近 60 个月（5 年）") is None


# ---------------------------------------------------------------------- 读数格式
def test_fmt_value_by_unit():
    f = LP.fmt_value
    assert f(-0.18341, "ret") == "−18.34%"
    assert f(0.0812, "share") == "8.1%"
    assert f(1.0, "label", "MS-02-01") == "多头排列"
    assert f(-3.2e8, "label", "OS-07-01") == "净卖出"                # ETF 净申赎按正负号
    assert f(0.5, "frac6") == "3/6" and f(0.375, "frac8") == "3/8"
    assert f(1.234e9, "yuan") == "12.3 亿元" and f(-56.78, "yi") == "−56.8 亿"
    assert f(-1.9, "z") == "−1.90" and f(1.85, "mult") == "1.85"
    assert f(float("nan"), "ret") == "—" and f(None, "share") == "—"


def test_scale_position():
    assert LP._pos("pct", 123.0, 0.031) == 0.031
    assert LP._pos("value", 1.7, None) == 1.0 and LP._pos("value", -0.2, None) == 0.0
    assert abs(LP._pos("z", -1.645, None) - 0.05) < 1e-3              # 标准分的档界正好落在 5 / 20 / 40 % 刻线上
    assert abs(LP._pos("z", -0.842, None) - 0.20) < 1e-3
    assert LP._pos("label", 1.0, None) is None and LP._pos("pct", 1.0, None) is None


def test_fact_text():
    assert LV.fact_text({"k": 0, "win": 71, "base": 53, "ep": 6}, 20) == "20日后涨 71% · 平时 53% · 6 次"
    assert LV.fact_text({"k": None}, 20) == "—"
    assert LV.fact_text({}, 5, no_eval=True) == "不做统计"


# ---------------------------------------------------------------------- 固定测试数据
FIX = {"MS-01-03", "MS-02-01", "MS-03-01", "MS-31-01", "OS-06-01", "MS-30-01", "MS-15-01", "OS-01-17", "OS-11-01"}
ASOF = "2026-12-01"


def _now(k, ep, win, base, stars, label):
    return {"bucket": k, "asof": ASOF, "label": label, "n": ep * 7, "ep": ep, "win": win, "lo": None, "hi": None, "median": 0.01,
            "mae": -0.03, "dwin": None if win is None else win - base, "enough": ep >= EV.MIN_EP, "base_win": base,
            "base_median": 0.004, "stars": stars, "corrected": False}


def _ind(kind, labels, now):
    keys = [f"{tk}_{h}" for tk in EV.TARGETS for h in EV.HORIZONS]
    res = {tk: {str(h): {"buckets": [{"k": i, "label": lab, "n": 10, "ep": 3} for i, lab in enumerate(labels)],
                         "base": {"win": 0.53}, "ic": 0.05, "p": 0.2, "p_adj": 0.5, "stars": now["stars"] if now["bucket"] is not None else 0}
                for h in EV.HORIZONS} for tk in EV.TARGETS}
    return {"kind": kind, "labels": labels, "now": {k: dict(now) for k in keys}, "res": res}


@pytest.fixture(scope="module")
def lib():
    items = [{**it, "status": "pending"} if it["code"] == "MS-31-01" else it for it in C.items() if it["code"] in FIX]
    l2 = [g for g in C.catalog()["l2"] if g["code"] in {it["l2_code"] for it in items}]
    cal = pd.bdate_range("2015-01-05", ASOF)
    n = len(cal)
    t = np.arange(n, dtype=float)
    wave = np.sin(t / 37.0)
    vals = pd.DataFrame(index=cal)
    vals["WA"] = 4000 + 400 * wave
    vals["EW"] = 3000 + 300 * np.cos(t / 41.0)
    vals["MS-03-01"] = 0.08 * wave
    vals["MS-01-03"] = 0.05 * np.cos(t / 29.0)
    vals["MS-02-01"] = np.sign(wave)
    vals["OS-11-01"] = (t % 97 == 0).astype(float)
    vals["MS-15-01"] = 0.2 + 0.03 * wave
    vals["OS-06-01"] = np.where(cal <= pd.Timestamp("2024-08-16"), 0.3 + 0.2 * wave, np.nan)
    vals["MS-30-01"] = 0.5 + 0.45 * wave
    vals.loc[cal[-1], ["MS-03-01", "MS-01-03", "MS-02-01", "OS-11-01", "MS-15-01", "MS-30-01"]] = [-0.18, 0.12, 1.0, 1.0, 0.185, 0.03]
    pc = pd.DataFrame(index=cal)
    for c in ("MS-03-01", "MS-01-03", "MS-15-01"):
        pc[c] = vals[c].rank(pct=True)
    pc.loc[cal[-1], ["MS-03-01", "MS-01-03", "MS-15-01"]] = [0.031, 0.972, 0.45]
    B = EV.BUCKET_CN
    ev = {"indicators": {
        "MS-03-01": _ind("pct", B, _now(0, 6, 0.71, 0.53, 2, B[0])),
        "MS-01-03": _ind("pct", B, _now(6, 2, 0.40, 0.53, 1, B[6])),
        "MS-02-01": _ind("label", ["空头排列", "其他", "多头排列"], _now(2, 9, 0.58, 0.53, 0, "多头排列")),
        "OS-11-01": _ind("label", ["未确认", "确认"], _now(1, 4, 0.75, 0.53, 1, "确认")),
        "MS-15-01": _ind("pct", B, _now(3, 12, 0.52, 0.53, 0, B[3])),
        "OS-06-01": _ind("value", EV.VALUE_CN, {"bucket": None}),     # 最后一档早于截止日 120 天以上：没有当前档
        "MS-30-01": _ind("value", EV.VALUE_CN, _now(0, 3, 0.80, 0.53, 2, EV.VALUE_CN[0])),
    }, "clusters": {"MS-03-01": [["MS-01-03", 0.81]]},
        "dir_check": {"MS-01-03": {"WA_20": "相反·存疑"}, "OS-01-17": {"WA_20": "一致"}}}
    meta = {"asof": ASOF, "cover": {"OS-06-01": {"first": "2015-01-05", "last": "2024-08-16", "n": 2000}}}
    return LP.Lib(items, l2, vals, pc, ev, meta, v31={"MS-03-01"})


@pytest.fixture(scope="module")
def cards(lib):
    return LP.card_models(lib)


def test_cards_keep_p01_order_and_reuse(cards):
    by = {c["code"]: c for c in cards}
    assert [c["code"] for c in cards] == [it["code"] for it in C.items() if it["code"] in FIX]
    r = by["OS-01-17"]
    assert r["reuse"] and r["src"] == "MS-03-01" and r["value"] == by["MS-03-01"]["value"] == "−18.00%"
    assert r["dir"] == "越低越超跌" and r["l2_code"] == "OS-01" and r["dim"] == "超跌反弹"   # 方向和分类用复用行自己的
    assert r["v31"]                                                   # 被复用的指标 v3.1 用到


def test_attention_rules(cards):
    by = {c["code"]: c for c in cards}
    assert by["MS-03-01"]["hot"] == "hot"          # R1：极端档，事件 ≥ 3
    assert by["MS-01-03"]["hot"] == "thin"         # R1′：极端档，事件 < 3
    assert by["MS-02-01"]["hot"] == ""             # 多头排列不是触发型取值
    assert by["OS-11-01"]["hot"] == "hot"          # R2：确认
    assert by["MS-30-01"]["hot"] == "hot"
    assert by["MS-15-01"]["hot"] == "" and by["MS-15-01"]["status"] == "computed"
    assert by["OS-01-17"]["hot"] == "hot"
    f7 = by["OS-06-01"]
    assert f7["stale"] == "2024-08-16" and f7["facts"]["WA_20"]["k"] is None and f7["hot"] == ""   # R3
    p = by["MS-31-01"]
    assert p["pending"] and p["value"] == "—" and p["facts"] == {} and p["spark"] == []            # R5：待接入不出读数
    assert abs(by["MS-30-01"]["pos"] - 0.03) < 1e-9 and by["MS-30-01"]["status"] == "substitute"   # 0–1 取值直接定位
    assert by["MS-01-03"]["facts"]["WA_20"]["dir_check"] == "相反·存疑"


def test_header_counts(cards):
    k = LP.counts(cards)
    assert k == {"hot": 3, "hot_lo": 2, "hot_hi": 0, "strong": 2, "sub": 2, "pending": 1, "fetching": 0, "n": 8, "rows": 9}


def _view(lib, cards):
    return LV.view_lib(lib, cards, ASOF, view_header)


def test_view_has_every_code_once_and_quiet_pending(lib, cards):
    h = _view(lib, cards)
    for c in FIX:
        assert h.count(f'id="lib/{c}"') == 1
        assert h.count(f'href="#lib/{c}"') == 2                      # 卡片一处、分位地图一处
    pend = re.search(r'<li id="lib/MS-31-01".*?</a>', h).group(0)   # 卡片正面（不含可展开的公式原文）
    assert "lc-v" not in pend and "分位" not in pend and "data-fact" not in pend and "待接入" in pend
    assert 'class="lc is-hot"' in h and h.count('class="lc is-hot"') == 4   # F1、F4、F8、F9
    assert 'class="lb-kc is-hot" data-k="hot"' in h and h.count("is-hot") == 5   # 页头「极端档」格（12-09）
    stale = re.search(r'<li id="lib/OS-06-01".*?</li>', h).group(0)
    assert "数据到 2024-08-16" in stale and "替代口径" in stale
    assert "方向存疑" in re.search(r'<li id="lib/MS-01-03".*?</li>', h).group(0)
    assert "复用 MS-03-01" in re.search(r'<li id="lib/OS-01-17".*?</li>', h).group(0)


def test_view_header_cells_and_map(lib, cards):
    h = _view(lib, cards)
    kv = dict(re.findall(r'data-k="(\w+)".*?<b data-kv>(\d+)</b>', h))
    assert kv == {"hot": "3", "strong": "2", "sub": "2", "pending": "1"}
    assert "低端 2 · 高端 0 · 触发 1" in h
    sq = re.findall(r'<a class="pm-s([^"]*)"', h)
    assert len(sq) == 9
    assert sum("pm-hot" in s for s in sq) == 4 and sum("pm-thin" in s for s in sq) == 1 and sum("pm-na" in s for s in sq) == 1
    outline = re.search(r'<nav class="lb-o".*?</nav>', h).group(0)
    assert sum(int(x) for x in re.findall(r'data-n>(\d+)<', outline)) == 9
    # 页面上不出现 NaN / None 这类漏网值
    assert not re.search(r"\bnan\b|NaN|\bNone\b|\binf\b", h)


def test_map_dots_sit_on_their_percentile(lib, cards):
    """总图：有分位的点落在自己的分位上；没有分位的、待接入的排在行尾，不当 0 画；极端档的名字和分位直接写出来。"""
    fig = re.search(r'<figure class="pm".*?</figure>', _view(lib, cards), re.S).group(0)
    at = {m[1]: m[2] for m in re.finditer(r'<a class="pm-s[^"]*" href="#lib/([A-Z0-9-]+)"[^>]*?(?: style="left:([\d.]+)%[^"]*")? aria-label', fig)}
    assert set(at) == FIX
    for c in cards:
        x = at[c["code"]]
        assert (x is None) == (c["pending"] or c["pos"] is None)
        assert x is None or abs(float(x) - c["pos"] * 100) < 0.006
    tail = "".join(re.findall(r'<span class="pm-nv">(.*?)</span>', fig))
    assert set(re.findall(r'data-code="([^"]+)"', tail)) == {c for c, x in at.items() if x is None} >= {"MS-31-01", "MS-02-01"}
    named = dict(re.findall(r'<span class="pm-nm[^"]*" data-for="([^"]+)">.*?<b>([^<]*)</b>', fig))
    assert named["MS-03-01"] == "3.1" and named["MS-01-03"] == "97.2" and named["MS-30-01"] == "3.0" and "MS-15-01" not in named
    # 挨着的点换道错开：同一道里圆心距不小于间隔
    assert LG.lanes([1, 1.5, 2, 9], 2) == [0, 1, 2, 0]


def test_list_is_ordered_by_distance_to_the_edge(lib, cards):
    """清单默认按极端程度：分段先后、段内离两端由近到远，复用的一行紧跟原来那一行；没有分位的在最后，待接入垫底。"""
    h = _view(lib, cards)
    rows = re.findall(r'<li id="lib/([^"]+)"[^>]*data-b="(\d)"', h)
    assert [c for c, _ in rows] == [c["code"] for b in LG.by_extreme(cards) for c in b] and len(rows) == len(cards)
    assert [int(b) for _, b in rows] == sorted(int(b) for _, b in rows)
    order = [c for c, _ in rows]
    assert order[:4] == ["MS-01-03", "MS-30-01", "MS-03-01", "OS-01-17"] and order[-1] == "MS-31-01"
    by = {c["code"]: c for c in cards}
    for b in LG.by_extreme(cards)[:4]:
        d = [round(LG.edge_dist(by[c["code"]]["pos"]), 6) for c in b]
        assert d == sorted(d)


@pytest.mark.parametrize("k,pos,ep", [(3, .5, 9), (0, .01, 9), (6, .99, 1), (None, None, 0)])
def test_view_survives_any_number_of_extremes(lib, cards, k, pos, ep):
    """0 个极端、全是极端、全是样本少、全都没有当前档：页面都要能生成，页头个数跟着变，不出现 None、NaN。"""
    many = []
    for i in range(6):                     # 同一批卡片重复几份，凑出一行里挤很多点的情形
        for c in cards:
            hot = LP._hot(c["code"], "pct", {"k": k, "enough": ep >= EV.MIN_EP}, None)
            fs = {} if c["pending"] else {key: {**f, "k": k, "ep": ep, "hot": hot, "win": f.get("win") if ep else None} for key, f in c["facts"].items()}
            many.append({**c, "code": f'{c["code"][:-2]}{int(c["code"][-2:]) + 10 * i:02d}', "facts": fs, "hot": hot if fs else "",
                         "pos": None if c["pending"] else pos, "pct": None if c["pending"] else pos, "spark": [None, 1.0, None] if i else []})
    h = LV.view_lib(lib, many, ASOF, view_header)
    kv = dict(re.findall(r'data-k="(\w+)".*?<b data-kv>(\d+)</b>', h))
    n_ok = sum(1 for c in many if c["hot"] == "hot" and not c["reuse"])
    assert int(kv["hot"]) == n_ok and (n_ok > 0) == (k == 0)
    assert h.count('<li id="lib/') == len(many) and not re.search(r"\bnan\b|NaN|\bNone\b|\binf\b", h)
    if n_ok > LG.MANY:                     # 到极端的很多时每行每侧只写一个名字，其余写「另几个」
        assert max(r.count('class="pm-nm') for r in re.findall(r'<span class="pm-nl".*?<span class="pm-ax">', h)) == 1 and "另 " in h


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_rounds_like_the_generator():
    """同一个数在清单上由生成器写、切换持有期和展开详情时由脚本写：恰好在一半上的（52.5、−2.25）两边要写成同一个字。"""
    src = (ROOT / "docs" / "lib.js").read_text(encoding="utf-8")
    fn = src[src.index("  function minus(s)"):src.index("  function loadJs(")]
    vals = [x / 400 * s for x in range(0, 401) for s in (1, -1)] + [0.625, 0.125, 2.5, 3.5, 1e-9, 1234.5]
    shares = [i / 12 for i in range(13)] + [i / 16 for i in range(17)]
    js = (fn + f"const v={json.dumps(vals)},q={json.dumps(shares)};process.stdout.write(JSON.stringify({{p:[0,1,2].map(d=>v.map(x=>fpct(x,d,d>0))),"
          "n:[0,1,2,3].map(d=>v.map(x=>fnum(x,d,true))),u:['frac6','frac8'].map(u=>q.map(x=>fmtV(u,x))),c:v.map(x=>fmtV('count',Math.abs(x)))}));")
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    assert got["p"] == [[pct(x, d, d > 0) for x in vals] for d in (0, 1, 2)] and "52%" in got["p"][0]
    assert got["n"] == [[num(x, d, True) for x in vals] for d in (0, 1, 2, 3)]
    assert got["u"] == [[LP.fmt_value(x, u) for x in shares] for u in ("frac6", "frac8")]
    assert got["c"] == [LP.fmt_value(abs(x), "count") for x in vals]


@pytest.mark.skipif(shutil.which("node") is None, reason="没有 node")
def test_script_fact_matches_the_generator():
    """切换持有期后脚本重写的那几格，和生成器写的是同一段 HTML；次数写成「7 次」；组名只横跨「这一档、平时」两列。"""
    src = (ROOT / "docs" / "lib.js").read_text(encoding="utf-8")
    fn = src[src.index("  function factText(f)"):src.index("  function paintTag(")]
    facts = [{"k": 0, "win": w, "base": b, "ep": n} for w, b, n in ((71, 53, 6), (40, 53, 2), (100, 45, 167), (53, 53, 7), (0, 50, 3))]
    js = (f"const S={{h:20}},IDX={{min_ep:{EV.MIN_EP}}};" + fn + f"process.stdout.write(JSON.stringify({json.dumps([[f['k'], f['win'], f['base'], f['ep']] for f in facts])}"
          ".map(f=>{const b={};paintFact(b,f);return [b.className,b.title,b.innerHTML]})));")
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True, encoding="utf-8").stdout)
    for f, (cls, title, inner) in zip(facts, got):
        assert LG.fact_html(f, 20) == f'<span class="{cls}" data-fact title="{title}">{inner}</span>'
        assert f'<u>{f["ep"]} 次</u>' in inner
    head = LG.head_html()
    assert re.search(r'<i class="lh-fg"><span data-lh-h>20</span> 日后上涨 %</i>.*?<b>这一档</b><em>平时</em><u>次数</u>', head) and "各自缩放" in head


def test_spark_breaks_where_data_is_missing():
    d = re.search(r'<path d="([^"]*)"', LG.spark([1.0, 2.0, None, float("nan"), 3.0, 1.0])).group(1)
    assert d.count("M") == 2 and d.startswith("M0 ") and "M4 " in d   # 断成两段，缺的两天不画，也不当 0
    assert "<path" not in LG.spark([None, 1.0]) and "<path" not in LG.spark([])


def _l1_blocks(h):
    """按出现顺序返回 [(一级名, 分组色编号, [该块里的二级编号…])]，并核对每个二级框都直接放在一级块里（用户 12-08：二级各自成框，按一级分色）。"""
    out, stack = [], []
    h = h[h.index('id="lib-grid"'):]          # 只看卡片网格；网格之后的区块（别的视图）不算
    for m in re.finditer(r'<section class="([^"]*)"([^>]*)>|</section>', h):
        if m.group(0) == "</section>":
            if not stack:
                break                          # 走出了网格所在的视图
            stack.pop()
            continue
        kind, attrs = m.group(1), m.group(2)
        if kind not in ("lb-l1", "lb-g"):
            assert not stack, f"一级块、二级框里不应再有别的区块：{kind}"
            break
        if kind == "lb-l1":
            assert not stack, "一级块不能套在别的区块里"
            n = re.search(r'style="--l1:var\(--l1-(\d+)\)"', attrs)
            out.append((re.search(r'data-l1="([^"]*)"', attrs).group(1), int(n.group(1)) if n else None, []))
        else:
            assert stack == ["lb-l1"], "二级框必须直接放在一级块里"
            out[-1][2].append(re.search(r'data-g="([^"]*)"', attrs).group(1))
        stack.append(kind)
    assert not stack
    return out


def test_view_two_level_groups(lib, cards):
    h = _view(lib, cards)
    blocks = _l1_blocks(h)
    l1_of = {g["code"]: g["l1"] for g in lib.l2}
    assert [g for _, _, gs in blocks for g in gs] == list(dict.fromkeys(c["l2_code"] for c in cards))   # 二级顺序同 P0-1
    for i, (l1, n, gs) in enumerate(blocks, 1):
        assert n == i and all(l1_of[g] == l1 for g in gs)
        head = re.search(rf'<h3 class="lb-l1h" id="lb-l1-{i}">([^<]*)<span class="lb-l1n">(\d+) 个</span></h3>', h)
        assert head and head.group(1) == l1 and int(head.group(2)) == sum(1 for c in cards if c["l1"] == l1)
    # 组头个数：data-tot 是组里的卡片数，与显示的「N 个」一致（lib.js 筛选时写成「3 / 6 个」，不筛选时恢复原文）
    gn = re.findall(r'<p class="lb-gn" data-tot="(\d+)">(\d+)\s个[^<]*</p>', h)
    assert len(gn) == h.count('class="lb-gn"') == len(lib.l2) and all(a == b for a, b in gn) and "<h4" in h


def test_l1_colours_follow_p01_order():
    l2 = C.catalog()["l2"]
    idx = LV.l1_index(l2)
    assert list(idx) == list(dict.fromkeys(it["l1"] for it in C.items())) and list(idx.values()) == list(range(1, 10))
    css = (ROOT / "docs" / "style.css").read_text(encoding="utf-8")
    for n in idx.values():
        assert re.search(rf"--l1-{n}:\s*#[0-9a-f]{{6}};", css), f"style.css 没有定义 --l1-{n}"
    # 生成好的页面（docs/index.html）里 9 个一级块按 P0-1 顺序，各带自己的分组色
    page = (ROOT / "docs" / "index.html").read_text(encoding="utf-8")
    blocks = _l1_blocks(page)
    assert [(l1, n) for l1, n, _ in blocks] == list(idx.items())
    assert sorted(g for _, _, gs in blocks for g in gs) == sorted(g["code"] for g in l2)


def test_lib_assets_versions_and_payloads(lib, cards, tmp_path):
    files = LP.write_lib_assets(tmp_path, lib, cards)
    d = tmp_path / "lib"
    assert set(files) == {"_base"} | {g["code"] for g in lib.l2}
    for name, v in files.items():
        assert hashlib.sha1((d / f"{name}.js").read_bytes()).hexdigest()[:8] == v
    txt = (tmp_path / "lib-index.js").read_text(encoding="utf-8")
    assert txt.startswith("window.MSLibIdx=") and txt.endswith(";\n")
    idx = json.loads(txt[len("window.MSLibIdx="):-2])
    assert idx["files"] == files and idx["asof"] == ASOF and set(idx["rows"]) == FIX
    assert "f" not in idx["rows"]["MS-31-01"]                         # 待接入：没有任何统计
    assert idx["rows"]["MS-03-01"]["f"]["WA_20"][:6] == [0, 71, 53, 6, 2, 2]
    assert idx["rows"]["OS-01-17"]["src_g"] == "MS-03"
    assert idx["counts"]["WA_20"]["hot"] == 3

    def grp(code):
        t = (d / f"{code}.js").read_text(encoding="utf-8")
        m = re.match(r'window\.MSLibD=window\.MSLibD\|\|\{\};MSLibD\["([A-Z]{2}-\d{2})"\]=(.*);\n$', t, re.S)
        assert m and m.group(1) == code
        return json.loads(m.group(2))
    g = grp("MS-03")
    assert g["MS-03-01"]["v"][-1] == -0.18 and g["MS-03-01"]["b"][-1] == 0 and g["MS-03-01"]["p"][-1] == 0.031
    assert len(g["MS-03-01"]["v"]) == len(lib.cal) - g["MS-03-01"]["i0"]
    pend = grp("MS-31")["MS-31-01"]
    assert "v" not in pend and "p" not in pend and pend["status"] == "pending" and pend["formula"]
    reu = grp("OS-01")["OS-01-17"]
    assert "v" not in reu and reu["reuse_of"] == "MS-03-01" and reu["src_g"] == "MS-03"
    base = (d / "_base.js").read_text(encoding="utf-8")
    assert base.startswith("window.MSLibBase=") and "NaN" not in base


# ---------------------------------------------------------------------- 本机有指标库结果时：真实数据的冒烟检查
DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_lib = pytest.mark.skipif(not (DER / "lib_meta.json").exists(), reason="本机没有 derived/lib_* 计算结果")


@needs_lib
def test_real_lib_cards_and_page():
    ind = pd.read_parquet(DER / "indicators.parquet")
    lib = LP.load_lib(DER, ind.columns)
    cards = LP.card_models(lib)
    assert len(cards) == 145 and LP.counts(cards)["n"] == 130   # P0-1 12-16 版
    h = LV.view_lib(lib, cards, lib.asof, view_header)
    cat = {it["code"]: it for it in C.items()}
    for c in cards:
        assert h.count(f'id="lib/{c["code"]}"') == 1
        it = cat[c["code"]]
        assert (c["dim"], c["l1"], c["l2"], c["l2_code"]) == (it["dim"], it["l1"], it["l2"], it["l2_code"])
        if c["status"] not in C.NO_VALUE:   # 待接入；初版里还在补抓的（draft_fetching）
            assert c["last"] is not None, f'{c["code"]} 没有任何读数'
    for p in [c for c in cards if c["pending"]]:
        assert p["value"] == "—" and p["code"] not in lib.vals
    # 与「指标拆解」页读数不同的卡片标「读数不同」，其余 v3.1 用到的照旧（12-09 起 v3.1 改用指标库的 IV、PE、ETF，已没有这类卡片）
    assert h.count("v3.1 用到 · 读数不同") == sum(1 for c in cards if c["v31"] and c["v31_diff"])
    # 温度分用到的三个 IV 品种在三级指标页标「v3.1 用到」（用户 12-09 要求接入）
    assert all(c["v31"] for c in cards if c["code"] in ("MS-15-01", "MS-15-02", "MS-15-04"))


# 指标库按 P0-1 用了比方案 v3.1 更全的数据、读数有意不同的编号。12-08 有 MS-27-01、OS-07-01、OS-08-01 三个；
# 12-09 用户要求补上「方法与数据」页的缺口后，v3.1 改用指标库的这几列（mstate/bridge.py），所以现在没有，全部重合编号逐位相同。
V31_DIFFERS: set[str] = set()


@needs_lib
def test_real_lib_matches_v31_on_overlap():
    """与方案 v3.1 重合的编号，数值与 derived/indicators.parquet 完全相同（计划验收）；有意不同的几个要在口径说明里写明。"""
    ind = pd.read_parquet(DER / "indicators.parquet")
    vals = pd.read_parquet(DER / "lib_values.parquet")
    common = [c for c in ind.columns if c in vals.columns and re.fullmatch(r"(MS|OS)-\d{2}-\d{2}", c)]
    assert common
    notes = {it["code"]: str(it.get("note") or "") for it in C.items()}
    assert {it["code"] for it in C.independent() if it.get("v31_differs")} == V31_DIFFERS   # 状态表标记与这里一致（卡片上标「读数不同」）
    for c in common:
        if c in V31_DIFFERS:
            assert "方案 v3.1" in notes[c], c
            continue
        a, b = ind[c].dropna(), vals[c].reindex(ind.index)
        b = b.loc[a.index]
        # 逐位相同；唯一例外是滚动标准差在指数日线加长后的浮点累积误差（12-08 实测 MS-10-01 最大差 6.7e-16），
        # 所以容差只放到 1e-12（远小于页面显示精度）
        assert np.allclose(a.to_numpy(dtype=float), b.to_numpy(dtype=float), rtol=1e-12, atol=1e-15, equal_nan=True), c


# ---------------------------------------------------------------------- 估值（valuation.py）：构造数据
def test_valuation_ttm_falls_back_and_uses_first_announcement():
    from mstate.lib import valuation as V
    inc = pd.DataFrame({"code": ["A"] * 5, "end": [20230630, 20231231, 20240331, 20240630, 20241231],
                        "eff": pd.to_datetime(["2023-08-20", "2024-03-20", "2024-04-25", "2024-08-20", "2025-03-25"]),
                        "v": [40.0, 100.0, 30.0, 70.0, 120.0]})
    ev = V.ttm_events(inc).set_index("eff")["v"]
    assert np.isnan(ev[pd.Timestamp("2023-08-20")])          # 只有半年报、缺上年年报：算不出
    assert ev[pd.Timestamp("2024-03-20")] == 100             # 年报直接用
    assert ev[pd.Timestamp("2024-04-25")] == 100             # 一季报缺上年一季报：退回 2023 年报
    assert ev[pd.Timestamp("2024-08-20")] == 70 + 100 - 40   # 半年报 + 上年年报 − 上年半年报
    assert ev[pd.Timestamp("2025-03-25")] == 120


def test_valuation_clean_fin_takes_update_but_first_date():
    from mstate.lib import valuation as V
    raw = pd.DataFrame({"ts_code": ["600000.SH"] * 3, "end_date": ["20231231", "20231231", "20240331"],
                        "ann_date": ["20240320", "20250320", "20240331"], "f_ann_date": ["20240320", "20240320", "20240331"],
                        "update_flag": ["0", "1", "0"], "x": [100.0, 98.0, 30.0]})
    out, info = V.clean_fin(raw, "x")
    a = out.set_index("end")
    assert a.loc[20231231, "v"] == 98.0 and a.loc[20231231, "eff"] == pd.Timestamp("2024-03-20")
    assert a.loc[20240331, "eff"] == pd.Timestamp("2024-04-01")   # 公告日不晚于报告期末：改按次日
    assert info["periods_revised"] == 1 and info["early_ann_fixed"] == 1 and set(out["code"]) == {"600000"}


def test_valuation_latest_and_asof():
    from mstate.lib import valuation as V
    bs = pd.DataFrame({"code": ["A"] * 3, "end": [20231231, 20240630, 20221231],
                       "eff": pd.to_datetime(["2024-03-20", "2024-06-01", "2024-07-01"]), "v": [8.0, 10.0, 5.0]})
    ev = V.latest_events(bs)
    assert list(ev["end"]) == [20231231, 20240630]                # 晚到的旧报告期不改变「最新报告期」
    dates = pd.bdate_range("2024-03-18", "2024-07-05")
    w = V.asof_wide(ev, dates, pd.Index(["A", "B"]))
    s = pd.Series(w[:, 0], index=dates)
    assert np.isnan(s["2024-03-19"]) and s["2024-03-20"] == 8.0   # 公告当天起可用
    assert s["2024-05-31"] == 8.0 and s["2024-06-03"] == 10.0     # 周六公告顺延到周一
    assert s["2024-07-05"] == 10.0 and np.isnan(w[:, 1]).all()


def test_valuation_ratio_whole_method():
    from mstate.lib import valuation as V
    mask = np.ones((2, 2), dtype=bool)
    good = np.array([True, True])
    mv = np.array([[10.0, 10.0], [10.0, 10.0]])
    ni = np.array([[1.0, -0.5], [1.0, -2.0]])
    pe = V._ratio(mask, mv, ni, False, good)
    assert pe[0] == 40.0 and np.isnan(pe[1])                     # 亏损计入；分母合计 ≤ 0 记空
    bv = np.array([[5.0, -1.0], [np.nan, 4.0]])
    pb = V._ratio(mask, mv, bv, True, good)
    assert pb[0] == 2.0 and pb[1] == 2.5                         # 只取净资产 > 0 的股票
    assert np.isnan(V._ratio(mask, mv, bv, True, np.array([False, True]))[0])


def test_valuation_gdp4_release_lag(tmp_path):
    from mstate.lib import valuation as V
    d = tmp_path / "tushare" / "raw" / "fin"
    d.mkdir(parents=True)
    pd.DataFrame({"quarter": ["2023Q1", "2023Q2", "2023Q3", "2023Q4", "2024Q1", "2024Q2"],
                  "gdp": [10.0, 25.0, 45.0, 70.0, 12.0, 30.0]}).to_parquet(d / "cn_gdp.parquet")
    dates = pd.bdate_range("2024-01-02", "2024-08-30")
    s, info = V.gdp4(tmp_path, dates)
    assert s["2024-01-30"] == 0 or np.isnan(s["2024-01-30"])     # 2023Q4 次月底（1-31）才公布，之前四季不全
    assert s["2024-01-31"] == 70e8                               # 2023 全年 10+15+20+25
    assert s["2024-04-29"] == 70e8 and s["2024-04-30"] == 72e8   # 2024Q1 公布：15+20+25+12
    assert s["2024-07-31"] == 75e8 and info["last_quarter"] == "2024Q2"


def test_micro_pe_shows_losses_as_negative():
    """用户 12-24：微盘PE 合计亏损时显示负值，不留空；排分位时负值算最贵。别的估值照旧，分母 ≤ 0 记空。"""
    from mstate.lib import valuation as V
    from mstate.pct import earn_yield, pe_order, rolling_pct
    m, mv = np.ones((3, 2), bool), np.array([[100.0, 50.0]] * 3)
    ni = np.array([[10.0, -5.0], [10.0, -40.0], [10.0, -10.0]])
    good = np.ones(3, bool)
    got = V._ratio(m, mv, ni, False, good, loss=True)
    assert np.allclose(got[:2], [30.0, -5.0]) and np.isnan(got[2])           # 正好为 0 才没有
    assert np.isnan(V._ratio(m, mv, ni, False, good)[1:]).all()
    x = pd.Series([50.0, 80.0, 60.0, 500.0, -900.0, -200.0, 70.0])
    p = rolling_pct(pe_order(x), 7)
    assert p.iloc[4] == 1.0 and p.iloc[5] == 1.0                             # 负值排在所有正值之上，亏得越多越高
    pos = x.iloc[:4]
    pd.testing.assert_series_equal(rolling_pct(pe_order(pos), 4), rolling_pct(pos, 4))      # 全是正数时和直接排一样
    assert earn_yield([50.0, None, float("nan"), -200.0, 0.0]) == [0.02, None, None, -0.005, None]
    it = {i["code"]: i for i in C.items()}["MS-36-13"]
    assert "负值" in it["formula_text"] and it["formula_p01"].endswith("记为空")


def test_lib_js_earn_yield_matches_python():
    """docs/lib.js 的 earnYield 和 mstate/pct.py 的 earn_yield 是同一个算法。"""
    import shutil
    import subprocess

    from mstate.pct import earn_yield
    node = shutil.which("node")
    if not node:
        pytest.skip("没有 node")
    js = (Path(__file__).resolve().parents[1] / "docs" / "lib.js").read_text("utf-8")
    fn = js[js.index("  function earnYield(v) {"):js.index("  function drawCharts(")]
    v = [None, 561.21, -153.09, 0.0, 38626.0]
    out = subprocess.run([node, "-e", fn + f"console.log(JSON.stringify(earnYield({json.dumps(v)})))"], capture_output=True, text=True, check=True).stdout
    got, want = json.loads(out), earn_yield(v)
    assert [x is None for x in got] == [x is None for x in want] and np.allclose([x for x in got if x is not None], [x for x in want if x is not None])

