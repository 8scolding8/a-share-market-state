"""三级指标库：P0-1 目录、读数格式、卡片模型、07 页 HTML 和按需加载的数据文件。

固定测试数据（设计说明 F1–F9，预期答案先写好再做页面，dashboard-design 第 1 步）：
  F1 MS-03-01  分位 3.1%、这一档 6 次、涨 71% / 平时 53%、2 星        → 极端档（需要注意）
  F2 MS-01-03  分位 97.2%、这一档只有 2 次                          → 极端但样本少
  F3 MS-02-01  多头排列                                             → 不是触发型取值，安静
  F4 OS-11-01  确认、4 次                                           → 触发（需要注意）
  F5 MS-20-02  待接入                                               → 不出任何读数
  F6 MS-36-12  替代口径、分位 45%                                    → 安静，标「替代口径」
  F7 MS-21-03  部分覆盖、数据到 2024-08-16                           → 标「数据到 2024-08-16」，没有当前档
  F8 OS-01-17  复用 MS-03-01                                        → 跟着 F1 需要注意，但页头只按独立指标计数
  F9 MS-30-01  标准分 −1.90、3 次                                    → 极端档（需要注意）
预期：页头「极端档」3（低端 2 · 高端 0 · 触发 1）；替代 · 部分覆盖 2；待接入 1；独立指标 8、共 9 行；
     分位地图实心 4 格（含复用行）、虚线 1 格、斜纹 1 格。
"""
import hashlib
import importlib.util
import json
import math
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from mstate.lib import catalog as C
from mstate.lib import evidence as EV
from mstate.site import lib_payload as LP
from mstate.site import lib_view as LV
from mstate.site.views import view_header

ROOT = Path(__file__).resolve().parents[1]
PENDING = {"MS-20-02", "MS-25-01", "MS-25-04", "MS-26-01", "MS-27-03", "MS-27-04", "MS-31-01"}


# ---------------------------------------------------------------------- P0-1 目录
def test_catalog_shape_follows_p01():
    cat = C.catalog()
    items = C.items()
    codes = [it["code"] for it in items]
    assert len(items) == 153 and len(set(codes)) == 153
    reuse = [it for it in items if it.get("reuse_of")]
    assert len(reuse) == 15 and len(C.independent()) == 138
    ind = {it["code"] for it in C.independent()}
    assert all(it["reuse_of"] in ind for it in reuse)              # 复用只指向独立指标
    assert len(cat["l2"]) == 47 and {g["dim"] for g in cat["l2"]} == {"市场状态", "超跌反弹"}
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


XLSX = ROOT.parent / "择时指标体系搭建任务" / "P0-1" / "P0-1_最终版.xlsx"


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
    assert LV.fact_text({"k": 0, "win": 71, "base": 53, "ep": 6}, 20) == "20日后涨 71% · 平时 53% · 6次"
    assert LV.fact_text({"k": None}, 20) == "—"
    assert LV.fact_text({}, 5, no_eval=True) == "不做统计"


# ---------------------------------------------------------------------- 固定测试数据
FIX = {"MS-01-03", "MS-02-01", "MS-03-01", "MS-20-02", "MS-21-03", "MS-30-01", "MS-36-12", "OS-01-17", "OS-11-01"}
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
    items = [it for it in C.items() if it["code"] in FIX]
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
    vals["MS-36-12"] = 2.0 + 0.3 * wave
    vals["MS-21-03"] = np.where(cal <= pd.Timestamp("2024-08-16"), 0.06 + 0.01 * wave, np.nan)
    vals["MS-30-01"] = 1.2 * wave
    vals.loc[cal[-1], ["MS-03-01", "MS-01-03", "MS-02-01", "OS-11-01", "MS-36-12", "MS-30-01"]] = [-0.18, 0.12, 1.0, 1.0, 1.85, -1.90]
    pc = pd.DataFrame(index=cal)
    for c in ("MS-03-01", "MS-01-03", "MS-36-12", "MS-21-03"):
        pc[c] = vals[c].rank(pct=True)
    pc.loc[cal[-1], ["MS-03-01", "MS-01-03", "MS-36-12"]] = [0.031, 0.972, 0.45]
    B = EV.BUCKET_CN
    ev = {"indicators": {
        "MS-03-01": _ind("pct", B, _now(0, 6, 0.71, 0.53, 2, B[0])),
        "MS-01-03": _ind("pct", B, _now(6, 2, 0.40, 0.53, 1, B[6])),
        "MS-02-01": _ind("label", ["空头排列", "其他", "多头排列"], _now(2, 9, 0.58, 0.53, 0, "多头排列")),
        "OS-11-01": _ind("label", ["未确认", "确认"], _now(1, 4, 0.75, 0.53, 1, "确认")),
        "MS-36-12": _ind("pct", B, _now(3, 12, 0.52, 0.53, 0, B[3])),
        "MS-21-03": _ind("pct", B, {"bucket": None}),                 # 最后一档早于截止日 120 天以上：没有当前档
        "MS-30-01": _ind("z", EV.Z_CN, _now(0, 3, 0.80, 0.53, 2, EV.Z_CN[0])),
    }, "clusters": {"MS-03-01": [["MS-01-03", 0.81]]},
        "dir_check": {"MS-01-03": {"WA_20": "相反·存疑"}, "OS-01-17": {"WA_20": "一致"}}}
    meta = {"asof": ASOF, "cover": {"MS-21-03": {"first": "2015-01-05", "last": "2024-08-16", "n": 2000}}}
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
    assert by["MS-36-12"]["hot"] == "" and by["MS-36-12"]["status"] == "substitute"
    assert by["OS-01-17"]["hot"] == "hot"
    f7 = by["MS-21-03"]
    assert f7["stale"] == "2024-08-16" and f7["facts"]["WA_20"]["k"] is None and f7["hot"] == ""   # R3
    p = by["MS-20-02"]
    assert p["pending"] and p["value"] == "—" and p["facts"] == {} and p["spark"] == []            # R5：待接入不出读数
    assert abs(by["MS-30-01"]["pos"] - 0.0287) < 1e-3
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
    pend = re.search(r'<li id="lib/MS-20-02".*?</a>', h).group(0)   # 卡片正面（不含可展开的公式原文）
    assert "lc-v" not in pend and "分位" not in pend and "data-fact" not in pend and "待接入" in pend
    assert 'class="lc is-hot"' in h and h.count("is-hot") == 4        # F1、F4、F8、F9
    stale = re.search(r'<li id="lib/MS-21-03".*?</li>', h).group(0)
    assert "数据到 2024-08-16" in stale and "部分覆盖" in stale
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
    assert "f" not in idx["rows"]["MS-20-02"]                         # 待接入：没有任何统计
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
    pend = grp("MS-20")["MS-20-02"]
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
    assert len(cards) == 153 and LP.counts(cards)["n"] == 138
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


@needs_lib
def test_real_lib_matches_v31_on_overlap():
    """与方案 v3.1 重合的编号，数值与 derived/indicators.parquet 完全相同（计划验收）。"""
    ind = pd.read_parquet(DER / "indicators.parquet")
    vals = pd.read_parquet(DER / "lib_values.parquet")
    common = [c for c in ind.columns if c in vals.columns and re.fullmatch(r"(MS|OS)-\d{2}-\d{2}", c)]
    assert common
    for c in common:
        a, b = ind[c].dropna(), vals[c].reindex(ind.index)
        b = b.loc[a.index]
        # 逐位相同；唯一例外是滚动标准差在指数日线加长后的浮点累积误差（12-08 实测 MS-10-01 最大差 6.7e-16），
        # 所以容差只放到 1e-12（远小于页面显示精度）
        assert np.allclose(a.to_numpy(dtype=float), b.to_numpy(dtype=float), rtol=1e-12, atol=1e-15, equal_nan=True), c
