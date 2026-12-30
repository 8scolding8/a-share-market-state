"""三级指标页用的数据：读 derived/lib_*（`python -m mstate lib` 的结果），整理成每个指标一份的模型，写出按需加载的数据文件。

- 分类、名称、公式、方向一律取 config/p01_catalog.json（由 P0-1 最终版生成）；单位、数据状态、来源取 config/p01_status.yaml。
- 读数、分位、各档统计一律取 derived/lib_values.parquet、lib_pct.parquet、lib_eval.json，这里只做格式化和挑选，不另算口径。
- 写出的文件：
  docs/lib-index.js   每个指标在 2 个标的 × 3 个持有期下的短事实、星级、是否极端（切换持有期和标的时用），以及各组数据文件的版本戳；
  docs/lib/_base.js   交易日历和两个统计标的的收盘价（详情里「同一档的日子」那张图用）；
  docs/lib/<二级>.js  这一组每个独立指标的逐日读数、分位、分档和各档统计（展开详情时才加载）。
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..lib import catalog as C
from ..lib import erp3 as E3
from ..lib import evidence as EV
from ..pct import SIGNED_PE
from .fmt import num, pct

__all__ = ["Lib", "load_lib", "card_models", "write_lib_assets", "fmt_value", "LIB_ASSETS", "TRIGGER", "STALE_DAYS", "SPARK_N"]

LIB_ASSETS = ("lib.js", "lib-index.js")
STALE_DAYS = 10      # 最后一个读数早于截止日 10 个交易日以上：标「数据到 …」（设计说明 R3，我定）
SPARK_N = 250        # 清单里的小走势线：近 250 个交易日
DEFAULT = ("WA", 20)  # 默认标的和持有期：中证全指、20 日（与旧看板一致）
# 触发型取值（设计说明 R2）：右侧确认的「确认」、A/D 背离的顶背离 / 底背离
TRIGGER = {**{k: {1} for k in ("OS-09-01", "OS-10-02", "OS-11-01", "OS-12-02", "OS-13-03", "OS-14-01")}, "MS-08-03": {-1, 1}}
ERP = "MS-30-01"
EXTREME_K = {0, 6}   # 分位类、取值类、标准分类：第 0 档和第 6 档（≤ 5% / ≥ 95%）


@dataclass
class Lib:
    items: list[dict]
    l2: list[dict]
    vals: pd.DataFrame
    pct: pd.DataFrame
    ev: dict
    meta: dict
    v31: set = field(default_factory=set)
    parts: dict[str, pd.DataFrame] = field(default_factory=dict)   # 某个指标的全部分项（目前只有 MS-30-01），详情里「怎么算出来的」用

    @property
    def asof(self) -> str:
        return self.meta["asof"]

    @property
    def cal(self) -> pd.DatetimeIndex:
        return self.vals.index


def boot_asof(lib: Lib) -> str:
    """两端分档 bootstrap 检验（及据此的 FDR、星级）的统计截至日（用户 12-14 定：每周算）；旧结果没有这个字段时与 asof 相同。"""
    return (lib.ev.get("meta") or {}).get("boot_asof") or lib.asof


def load_lib(der: Path, v31_cols=()) -> Lib | None:
    """derived/ 里没有指标库结果就返回 None（网站不加三级指标页）。"""
    der = Path(der)
    need = [der / n for n in ("lib_values.parquet", "lib_pct.parquet", "lib_eval.json", "lib_meta.json")]
    if not all(p.exists() for p in need):
        return None
    vals = pd.read_parquet(need[0])
    pc = pd.read_parquet(need[1])
    ev = json.loads(need[2].read_text(encoding="utf-8"))
    meta = json.loads(need[3].read_text(encoding="utf-8"))
    cat = C.catalog()
    codes = {it["code"] for it in cat["items"]}
    ep = der / "lib_erp3.parquet"
    parts = {ERP: pd.read_parquet(ep)} if ep.exists() else {}
    return Lib(C.items(), cat["l2"], vals, pc, ev, meta, v31={c for c in v31_cols if c in codes}, parts=parts)


# ---------------------------------------------------------------------- 格式
def _f(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def fmt_value(v, unit: str, code: str = "") -> str:
    """按 p01_status.yaml 的单位写读数；负号 U+2212，缺失写「—」。"""
    x = _f(v)
    if x is None:
        return "—"
    if unit == "label":
        lab = EV.LABELS.get(code, {})
        key = int(np.sign(x)) if code == "OS-07-01" else int(round(x))
        return lab.get(key, num(x, 0))
    if unit == "frac6":
        return f"{int(round(x * 6))}/6"
    if unit == "frac8":
        return f"{int(round(x * 8))}/8"
    if unit == "share" or unit == "vol":
        return pct(x, 1)
    if unit == "ret":
        return pct(x, 2, sign=True)
    if unit == "pctnum":
        return num(x, 2, sign=True) + "%"
    if unit == "corr":
        return num(x, 2)
    if unit == "mult":
        return num(x, 2)
    if unit == "yuan":
        return num(x / 1e8, 1, sign=x < 0) + " 亿元"
    if unit == "yi":
        return num(x, 1, sign=x < 0) + " 亿"
    if unit == "count":
        return f"{int(round(x))}"
    if unit == "z":
        return num(x, 2, sign=True)
    return num(x, 2)


def _sig(x, n=5):
    """有效数字 n 位（写进数据文件，省体积；页面显示另按单位格式化）。"""
    x = _f(x)
    if x is None:
        return None
    if x == 0:
        return 0
    d = max(0, n - 1 - int(math.floor(math.log10(abs(x)))))
    return round(x, d)


def short_dir(text: str) -> str:
    """方向标签：取表里「方向」列第一句（到第一个逗号或分号），不改写原意；断在括号里的把括号补上。"""
    t = str(text or "").strip()
    for sep in ("，", "；", "。", ",", ";"):
        t = t.split(sep)[0]
    return t + "）" if t.count("（") > t.count("）") else t


# ---------------------------------------------------------------------- 每个指标一份的模型
def _fact(now: dict | None) -> dict:
    """一条短事实（文字由页面拼，数字在这里定好）。now 为 lib_eval.json 的 now.{标的}_{h}。"""
    if not now or now.get("bucket") is None:
        return {"k": None}
    w, b = _f(now.get("win")), _f(now.get("base_win"))
    return {"k": int(now["bucket"]), "label": now.get("label"), "win": None if w is None else round(w * 100),
            "base": None if b is None else round(b * 100), "ep": now.get("ep"), "enough": bool(now.get("enough")),
            "stars": int(now.get("stars") or 0), "corr": bool(now.get("corrected"))}


def _hot(code: str, kind: str | None, fact: dict, raw_last) -> str:
    """'hot'：需要注意（R1 / R2）；'thin'：在极端档但事件少于 3 次（R1′）；''：其余。"""
    k = fact.get("k")
    if k is None:
        return ""
    if kind == "label":
        if code not in TRIGGER:
            return ""
        x = _f(raw_last)
        key = None if x is None else (int(np.sign(x)) if code == "MS-08-03" else int(round(x)))
        if key not in TRIGGER[code]:
            return ""
    elif k not in EXTREME_K:
        return ""
    return "hot" if fact.get("enough") else "thin"


def _pos(kind: str | None, raw, pc) -> float | None:
    """7 段刻度尺上的位置（0–1）：分位类用分位；取值类用取值；标准分用正态分布函数（档界 ±0.25 / 0.84 / 1.64 正好落在 40 / 20 / 5 % 处）。"""
    if kind == "pct":
        return _f(pc)
    if kind == "value":
        x = _f(raw)
        return None if x is None else min(max(x, 0.0), 1.0)
    if kind == "z":
        x = _f(raw)
        return None if x is None else 0.5 * (1 + math.erf(x / math.sqrt(2)))
    return None


def card_models(lib: Lib) -> list[dict]:
    """153 行（含 15 个复用行），顺序与 P0-1 最终版一致。"""
    cal = lib.cal
    asof = pd.Timestamp(lib.asof)
    n_cal = int(cal.searchsorted(asof, side="right"))
    inds = lib.ev.get("indicators", {})
    dirc = lib.ev.get("dir_check", {})
    cover = lib.meta.get("cover", {})
    out = []
    for it in lib.items:
        code, src = it["code"], it["src_code"]
        m = {"code": code, "src": src, "reuse": bool(it.get("reuse_of")), "l2_code": it["l2_code"], "dim": it["dim"], "l1": it["l1"],
             "l2": it["l2"], "name": it["name"], "status": it["status"], "status_cn": C.STATUS_CN[it["status"]], "unit": it.get("unit", ""),
             "dir": short_dir(it.get("direction", "")), "dir_sign": it.get("dir_sign"), "v31": src in lib.v31 or code in lib.v31,
             "v31_diff": bool(it.get("v31_differs")),   # 指标库按 P0-1 用了更全的数据，读数与「指标拆解」页（方案 v3.1）不同

             "formula": it.get("formula", ""), "formula_text": it.get("formula_text", ""), "note": it.get("note", ""),
             "source": it.get("source", "")}
        if it["status"] in C.NO_VALUE or src not in lib.vals:
            m.update({"pending": True, "facts": {}, "hot": "", "value": "—", "spark": [], "pos": None, "kind": None, "last": None})
            out.append(m)
            continue
        s = lib.vals[src].iloc[:n_cal]
        sv = s.dropna()
        last = sv.index[-1] if len(sv) else None
        raw = sv.iloc[-1] if len(sv) else None
        pc_s = lib.pct[src].iloc[:n_cal] if src in lib.pct else None
        pc = None
        if pc_s is not None and last is not None:
            pc = _f(pc_s.loc[last])
        e = inds.get(src)
        kind = e["kind"] if e else None
        facts = {f"{tk}_{h}": _fact(e["now"].get(f"{tk}_{h}")) if e else {"k": None} for tk in EV.TARGETS for h in EV.HORIZONS}
        for key, f in facts.items():
            f["hot"] = _hot(src, kind, f, raw)
            f["dir_check"] = dirc.get(code, {}).get(key)
        stale = None
        if last is not None:
            lag = n_cal - 1 - int(cal.get_loc(last))
            if lag > STALE_DAYS:
                stale = str(last.date())
        m.update({"pending": False, "kind": kind, "labels": e["labels"] if e else None, "facts": facts,
                  "hot": facts[f"{DEFAULT[0]}_{DEFAULT[1]}"]["hot"], "value": fmt_value(raw, m["unit"], src), "raw": _f(raw),
                  "pct": pc, "pos": _pos(kind, raw, pc), "last": None if last is None else str(last.date()), "stale": stale,
                  "spark": [_f(x) for x in s.iloc[-SPARK_N:]], "cover": cover.get(src, {}), "no_eval": e is None})
        out.append(m)
    return out


def counts(cards: list[dict], key: str = "WA_20") -> dict:
    """页头四格：只按 138 个独立指标计数（复用行不重复计）。"""
    ind = [c for c in cards if not c["reuse"]]
    hot = [c for c in ind if not c["pending"] and c["facts"].get(key, {}).get("hot") == "hot"]
    strong = [c for c in ind if not c["pending"] and (c["facts"].get(key, {}).get("stars") or 0) >= 2]
    ext = [c for c in hot if c["kind"] != "label"]   # 取值类的「确认」「背离」不算低端或高端
    return {"hot": len(hot), "hot_lo": sum(1 for c in ext if c["facts"][key].get("k") == 0),
            "hot_hi": sum(1 for c in ext if c["facts"][key].get("k") == 6), "strong": len(strong),
            "sub": sum(1 for c in ind if c["status"] in ("substitute", "partial")),
            "pending": sum(1 for c in ind if c["status"] in C.NO_VALUE),
            "fetching": sum(1 for c in ind if c["status"] == "fetching"), "n": len(ind), "rows": len(cards)}


# ---------------------------------------------------------------------- 数据文件
def _js(name: str, obj) -> str:
    return f"window.{name}=" + json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("</", "<\\/") + ";\n"


def _arr(s: pd.Series, n=5) -> list:
    return [_sig(x, n) for x in s]


def _bucket_series(code: str, e: dict, raw: pd.Series, pc: pd.Series | None) -> list:
    """逐日所在档（与 evidence.spec_for 同一套规则），JS 端直接用，不再自己分档。"""
    sp = EV.spec_for(code, raw, pc)
    if sp is None:
        return []
    return [None if v != v else int(v) for v in sp["b"]]


def group_payload(lib: Lib, l2_code: str, cards: list[dict]) -> dict:
    cal = lib.cal
    n_cal = int(cal.searchsorted(pd.Timestamp(lib.asof), side="right"))
    inds = lib.ev.get("indicators", {})
    clus = lib.ev.get("clusters", {})
    out = {}
    cat = {it["code"]: it for it in lib.items}
    for c in cards:
        if c["l2_code"] != l2_code:
            continue
        code = c["code"]
        it = cat[code]
        # 详情「公式与口径」一节：照 P0-1 原文；复用行另外到被复用指标所在的组文件取数据
        d = {k: it.get(k, "") for k in ("name", "dim", "l1", "l2", "formula", "formula_text", "params", "freq", "pct_window", "direction", "available")}
        if it.get("formula_p01"):
            d["formula_p01"] = it["formula_p01"]
        d.update({"status": c["status"], "status_cn": c["status_cn"], "note": c["note"], "source": c["source"], "reuse_of": it.get("reuse_of"),
                  "src_g": cat[c["src"]]["l2_code"], "unit": c["unit"], "cover": c.get("cover", {})})
        if not c["reuse"] and not c["pending"] and code in lib.vals:
            raw = lib.vals[code].iloc[:n_cal]
            first = raw.first_valid_index()
            i0 = 0 if first is None else int(cal.get_loc(first))
            pc = lib.pct[code].iloc[:n_cal] if code in lib.pct else None
            e = inds.get(code)
            d.update({"i0": i0, "v": _arr(raw.iloc[i0:]), "p": [] if pc is None else [None if x != x else round(float(x), 4) for x in pc.iloc[i0:]],
                      "b": [] if e is None else _bucket_series(code, e, raw, pc)[i0:], "kind": c["kind"], "labels": c["labels"],
                      "res": None if e is None else e["res"], "clusters": clus.get(code, [])})
            if code in SIGNED_PE:
                d["inv"] = True      # 图上画 1 ÷ 市盈率（lib.js 的 earnYield），读数、最高最低仍是市盈率
            if code in lib.parts:
                d["calc"] = erp_calc(lib.parts[code], cal[i0:n_cal], lib.meta.get("info", {}).get("erp3_check"), lib.meta.get("info", {}).get("erp3_shares"))
        out[code] = d
    return out


def erp_inputs(r, t: pd.Timestamp, days: pd.DatetimeIndex, seen: list | None) -> list[list]:
    """「每项数据到哪天」：[名字, 从哪来, 用到哪天, 0 当天的 / 1 正常的暂用 / 2 停了, 什么时候有新的]。"""
    u, tmp = {x["k"]: x for x in E3.used(r, t, days)}, bool(r.get("fx_tmp", False))
    one = lambda k, name, src, when: [name, src, (str(r["loan_month"]) if k == "loan" else u[k]["d"]) or "没有", u[k]["st"], when]  # noqa: E731
    out = [["个股市值、分红", "tushare", t.strftime("%m-%d"), 0, "每个交易日晚上"]]
    if seen:
        out.append(["H 股、B 股股本", "新浪财经", f"{seen[0][5:]} 到 {seen[1][5:]}", 2 if (t - pd.Timestamp(seen[0])).days > 75 else 0, "逐家核对的最早和最近一天。总股本变了当晚重取，其余一个多月轮一遍"])
    return out + [one("loan", "中长期贷款余额", "央行月报，东方财富转载", "每月中旬公布上个月的，15 日起用"),
                  one("cn10", "中国 10 年国债", "东方财富", "每个交易日晚上"),
                  one("us10", "美国 10 年国债", "tushare", "美国收盘后才有，第二天晚上补"),
                  one("fx", "美元兑人民币", "新浪财经收盘价" if tmp else "美联储", "每个交易日。每周二换成美联储的" if tmp else "美联储每周二补上一周，中间用新浪财经的收盘价")]


def erp_calc(z: pd.DataFrame, days: pd.DatetimeIndex, check: dict | None, seen: list | None = None) -> dict:
    """股债性价比的分项：s 是逐日序列（对齐到读数的日子），last 是最后一个有读数那天的整套数，last.inputs 是每项数据到哪天。"""
    cal = z.index
    z = z.reindex(days)
    dig = {"dy": 3, "dloan": 3, "eq": 3, "cn10": 4, "us10": 3, "fx": 4, "fx_rank": 3, "w": 4, "bond": 3, "spread": 3}
    s = {k: [None if x != x else round(float(x), n) for x in z[k]] for k, n in dig.items()}
    ok = z["q"].last_valid_index()
    out = {"s": s, "check": check}
    if ok is not None:
        r = z.loc[ok]
        day = lambda k: None if pd.isna(r[k]) else str(pd.Timestamp(r[k]).date())  # noqa: E731
        out["last"] = {"date": str(ok.date()), "cash": round(float(r["cash"]) / 1e8, 3), "cap": round(float(r["cap"]) / 1e8, 2), "n": int(r["n_stock"]),
                       "nf": int(r["n_foreign"]), "loan_month": r["loan_month"], "loan": round(float(r["loan"]), 2),
                       **{k: _sig(r[k], 6) for k in ("dy", "loan_yoy", "dloan", "eq", "cn10", "us10", "fx", "fx_rank", "w", "bond", "spread", "q")},
                       "us_date": day("us_date"), "fx_date": day("fx_date"), "inputs": erp_inputs(r, ok, cal, seen)}
    return out


def index_payload(lib: Lib, cards: list[dict], files: dict, trend: dict | None = None) -> dict:
    """trend：页头那条趋势线的数据（lib_hist.trend）；没有时不带。"""
    rows = {}
    g_of = {c["code"]: c["l2_code"] for c in cards}
    for c in cards:
        r = {"s": c["status"], "g": c["l2_code"], "src": c["src"], "src_g": g_of[c["src"]], "unit": c["unit"]}
        if not c["pending"]:
            # f[标的_持有期] = [档, 上涨概率 %, 平时 %, 事件数, 星级, 需要注意 2 / 样本少 1 / 0, 方向核对]
            r["f"] = {k: [v.get("k"), v.get("win"), v.get("base"), v.get("ep"), v.get("stars"), {"hot": 2, "thin": 1}.get(v.get("hot"), 0),
                          v.get("dir_check")] for k, v in c["facts"].items()}
            r.update({"labels": c["labels"], "kind": c["kind"], "no_eval": c.get("no_eval", False)})
        rows[c["code"]] = r
    return {"asof": lib.asof, "boot_asof": boot_asof(lib), "targets": EV.TARGETS, "horizons": EV.HORIZONS, "buckets": EV.BUCKET_CN, "files": files,
            "default": f"{DEFAULT[0]}_{DEFAULT[1]}", "rows": rows, "counts": {f"{tk}_{h}": counts(cards, f"{tk}_{h}") for tk in EV.TARGETS for h in EV.HORIZONS},
            "min_ep": EV.MIN_EP, "ep_gap": EV.EP_GAP, "fdr_alpha": EV.FDR_ALPHA, "oos_split": str(EV.OOS_SPLIT.date()),
            "subperiods": [s[2] for s in EV.SUBPERIODS], **({"trend": trend} if trend else {})}


def write_lib_assets(docs: Path, lib: Lib, cards: list[dict], trend: dict | None = None) -> dict:
    """写 docs/lib/*.js 和 docs/lib-index.js；返回 {文件: 版本戳}。旧的组文件先清掉，不留过期数据。"""
    d = docs / "lib"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("*.js"):
        f.unlink()
    files = {}
    n_cal = int(lib.cal.searchsorted(pd.Timestamp(lib.asof), side="right"))
    base = {"cal": [str(t.date()) for t in lib.cal[:n_cal]],
            "close": {k: _arr(lib.vals[k].iloc[:n_cal], 6) for k in EV.TARGETS if k in lib.vals}}
    txt = _js("MSLibBase", base)
    (d / "_base.js").write_text(txt, encoding="utf-8", newline="\n")
    files["_base"] = hashlib.sha1(txt.encode()).hexdigest()[:8]
    for g in lib.l2:
        payload = group_payload(lib, g["code"], cards)
        txt = f"window.MSLibD=window.MSLibD||{{}};MSLibD[{json.dumps(g['code'])}]=" + _js("_", payload)[len("window._="):]
        (d / f"{g['code']}.js").write_text(txt, encoding="utf-8", newline="\n")
        files[g["code"]] = hashlib.sha1(txt.encode()).hexdigest()[:8]
    (docs / "lib-index.js").write_text(_js("MSLibIdx", index_payload(lib, cards, files, trend)), encoding="utf-8", newline="\n")
    return files
