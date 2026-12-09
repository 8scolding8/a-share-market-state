"""方案 v3.1 的合成规则与状态机：第二、三章打分，3.3 二次确认与 override，第四章网格，
第五章阈值带 + 连续确认 + 置信度，第六章底部修复，第七章每日输出。

档位内部编号：0 = 低端（下行 / 低温），1 = 中间（走平 / 常温），2 = 高端（上行 / 高温）。
网格编号：行 = 趋势（上行、走平、下行），列 = 温度（低温、常温、高温），① 为上行·低温，⑨ 为下行·高温。
"""
from __future__ import annotations

import copy
import math

import numpy as np
import pandas as pd

CIRCLED = "①②③④⑤⑥⑦⑧⑨"
TREND_NAMES = {2: "上行", 1: "走平", 0: "下行"}
TEMP_NAMES = {0: "低温", 1: "常温", 2: "高温"}
SEMANTIC = {1: "牛市初期·低波上涨", 2: "牛市上行", 3: "过热冲顶", 4: "低波震荡·变盘酝酿", 5: "震荡市",
            6: "高波震荡·剧烈分歧", 7: "阴跌", 8: "熊市主跌", 9: "恐慌出清"}
TREND_SUBS = ["t_wa_ma", "t_ew_ma", "t_slope", "t_breadth", "t_mom"]
TREND_SUB_NAMES = {"t_wa_ma": "加权均线位置", "t_ew_ma": "等权均线位置", "t_slope": "60日线斜率",
                   "t_breadth": "站上60日线占比", "t_mom": "中期动量"}   # 方案原文的叫法；页面按参数用 trend_sub_names(p)
TEMP_ITEMS = {"rv": "RV 分位", "iv": "IV 分位", "corr": "平均相关性分位", "senti": "情绪极端度"}
IV_CODES = ("MS-15-01", "MS-15-02", "MS-15-04")   # 300ETF、50ETF、500ETF 期权 30 日平值 IV

# 趋势分各项取哪一列（P0-1 编号）。均线长度、斜率回看、动量期限由 params.yaml 的 trend.ma / slope_lag / mom 给出：
# 方案原文 60 / 20 / [60, 120]；经理 12-09 通知 60 日线滞后太多、改 20 日线，用户 12-09 定 20 / 5 / [20]（先看效果，P0-1 暂不改）。
ORIGINAL_TREND = {"ma": 60, "slope_lag": 20, "mom": [60, 120]}
MA_DEV = {"WA": {20: "MS-01-01", 60: "MS-01-02", 120: "MS-01-03", 250: "MS-01-04"},
          "EW": {20: "MS-01-05", 60: "MS-01-06", 120: "MS-01-07", 250: "MS-01-08"}}
BREADTH = {20: "MS-05-01", 60: "MS-05-02"}   # 个股面板只算了这两条（mstate/inputs.py stock_block）
RET = {"WA": {20: "OS-01-05", 40: "OS-01-16", 60: "MS-03-01", 120: "MS-03-02"},
       "EW": {20: "OS-01-06", 40: "OS-01-19", 60: "MS-03-03", 120: "MS-03-04"}}


def slope_code(side: str, n: int, k: int) -> str:
    """均线斜率 MA(n)_t ÷ MA(n)_{t−k} − 1 的列名。P0-1 只有 60 日线的 20 日变化率（MS-02-05/06）；
    其余是方案层的派生量，不占 P0-1 编号，记作 TS-加权或等权-均线长度-回看。"""
    return {("WA", 60, 20): "MS-02-05", ("EW", 60, 20): "MS-02-06"}.get((side, n, k), f"TS-{side}-{n}-{k}")


def trend_spec(p: dict) -> tuple[int, int, list[int]]:
    t = p["trend"]
    o = ORIGINAL_TREND
    return int(t.get("ma", o["ma"])), int(t.get("slope_lag", o["slope_lag"])), [int(h) for h in t.get("mom", o["mom"])]


def trend_cols(p: dict) -> dict:
    """五项子打分各用哪几列。动量的顺序是加权各期限在前、等权在后（与原来 MS-03-01～04 的顺序相同）。"""
    n, k, mom = trend_spec(p)
    return {"wa_ma": MA_DEV["WA"][n], "ew_ma": MA_DEV["EW"][n],
            "slope": [slope_code("WA", n, k), slope_code("EW", n, k)],
            "breadth": BREADTH[n],
            "mom": [RET["WA"][h] for h in mom] + [RET["EW"][h] for h in mom]}


def br_slope_cols(p: dict) -> list[str]:
    """第六章底部修复看的两条均线斜率（默认照原文：60 日线的 20 日变化率）。"""
    br = p["bottom_repair"]
    n, k = int(br.get("slope_ma", 60)), int(br.get("slope_lag", 20))
    return [slope_code("WA", n, k), slope_code("EW", n, k)]


def trend_sub_names(p: dict) -> dict:
    n, _, mom = trend_spec(p)
    m = "中期动量" if mom == ORIGINAL_TREND["mom"] else f"动量（{'、'.join(map(str, mom))}日）"
    return {"t_wa_ma": "加权均线位置", "t_ew_ma": "等权均线位置", "t_slope": f"{n}日线斜率",
            "t_breadth": f"站上{n}日线占比", "t_mom": m}


def used_codes(p: dict, cols) -> set:
    """三级指标页「v3.1 用到」：指标表里的 P0-1 列，去掉趋势分换口径后只留作对照的列（底部修复照原文用的除外）。"""
    def flat(tc):
        return {tc["wa_ma"], tc["ew_ma"], tc["breadth"], *tc["slope"], *tc["mom"]}
    orig = flat(trend_cols({**p, "trend": {**p["trend"], **ORIGINAL_TREND}}))
    keep = flat(trend_cols(p)) | set(br_slope_cols(p)) | {"MS-05-01"}   # 底部修复用站上20日线占比
    return {c for c in cols if c not in orig - keep}


def iv_cols(pct: pd.DataFrame) -> list[str]:
    """分位表里有的 IV 品种（没有指标库结果时为空，温度分按其余项）。"""
    return [c for c in IV_CODES if c in pct]


def cell_no(trend_lvl: int, temp_lvl: int) -> int:
    return (2 - trend_lvl) * 3 + temp_lvl + 1


def cell_levels(cell: int) -> tuple[int, int]:
    return 2 - (cell - 1) // 3, (cell - 1) % 3


def neutral_name(cell: int) -> str:
    t, m = cell_levels(cell)
    return f"{TREND_NAMES[t]}·{TEMP_NAMES[m]}"


def label(cell: int) -> str:
    return f"{CIRCLED[cell - 1]} {neutral_name(cell)}"


# ---------------------------------------------------------------------- 打分
def scores(ind: pd.DataFrame, pct: pd.DataFrame, p: dict) -> pd.DataFrame:
    m = p["trend"]["map"]
    tc = trend_cols(p)
    s = pd.DataFrame(index=ind.index)
    s["t_wa_ma"] = (ind[tc["wa_ma"]] / m["ma_dev"]).clip(-1, 1)
    s["t_ew_ma"] = (ind[tc["ew_ma"]] / m["ma_dev"]).clip(-1, 1)
    s["slope_mean"] = (ind[tc["slope"][0]] + ind[tc["slope"][1]]) / 2
    s["t_slope"] = (s["slope_mean"] / m["slope"]).clip(-1, 1)
    s["t_breadth"] = ((ind[tc["breadth"]] - m["breadth_mid"]) / m["breadth_scale"]).clip(-1, 1)
    s["mom_pct"] = pct[tc["mom"]].mean(axis=1, skipna=False)
    s["t_mom"] = ((s["mom_pct"] - m["mom_mid"]) / m["mom_scale"]).clip(-1, 1)
    s["trend"] = s[TREND_SUBS].mean(axis=1, skipna=False)
    bs = br_slope_cols(p)
    s["br_slope_mean"] = (ind[bs[0]] + ind[bs[1]]) / 2   # 第六章 6.2 的斜率均值（照原文 60 日线，不随趋势分换）

    s["rv"] = pct["MS-10-01"]
    ivc = iv_cols(pct)   # 方案 3.1：IV 分位 = MS-15-01/02/04 三者可用项分位的等权平均（某品种还没出分位就不算它，不补值）
    s["iv"] = pct[ivc].mean(axis=1) if (p["temperature"].get("use_iv") and ivc) else np.nan
    s["corr"] = pct["MS-11-01"]
    up, dn, to = pct["OS-13-02"], pct["OS-04-02"], pct["MS-18-01"]
    s["heat"] = (up + to + (1 - dn)) / 3
    s["panic"] = (dn + (1 - up) + to) / 3
    s["senti"] = np.fmax(s["heat"], s["panic"]).where(s["heat"].notna() & s["panic"].notna())
    items = list(TEMP_ITEMS)
    s["n_temp"] = s[items].notna().sum(axis=1)
    s["temp"] = s[items].mean(axis=1).where(s["n_temp"] > 0)
    return s


# ---------------------------------------------------------------------- 状态机
def raw_level(x: float, lo: float, hi: float) -> int:
    return 2 if x > hi else (0 if x < lo else 1)


def candidate(x: float, cur: int, enter_lo: float, enter_hi: float, exit_lo: float, exit_hi: float) -> int:
    """5.2：离开当前档用退出阈值判定，进入新档用进入阈值判定。"""
    if cur == 2:
        if x < exit_hi:
            return 0 if x < enter_lo else 1
        return 2
    if cur == 0:
        if x > exit_lo:
            return 2 if x > enter_hi else 1
        return 0
    return 2 if x > enter_hi else (0 if x < enter_lo else 1)


class Band:
    """单维度的阈值带 + 连续确认状态机。"""

    def __init__(self, enter_lo, enter_hi, exit_lo, exit_hi, k):
        self.enter_lo, self.enter_hi, self.exit_lo, self.exit_hi, self.k = enter_lo, enter_hi, exit_lo, exit_hi, k
        self.cur = None
        self.cnt = 0
        self.cand = None

    def step(self, x: float) -> bool:
        """推进一天，返回当天是否切换。分数缺失的日子不动。"""
        if x is None or math.isnan(x):
            return False
        if self.cur is None:
            self.cur = raw_level(x, self.enter_lo, self.enter_hi)
            self.cand, self.cnt = self.cur, 0
            return False
        c = candidate(x, self.cur, self.enter_lo, self.enter_hi, self.exit_lo, self.exit_hi)
        self.cand = c
        if c == self.cur:
            self.cnt = 0
            return False
        self.cnt += 1
        if self.cnt >= self.k:
            self.cur, self.cnt = c, 0
            return True
        return False

    def force(self, lvl: int):
        self.cur, self.cnt, self.cand = lvl, 0, lvl


def _near(x: float, bounds: tuple[float, float]) -> tuple[float, float]:
    """到最近档边界的距离和那条边界。"""
    d = [abs(x - b) for b in bounds]
    j = int(np.argmin(d))
    return d[j], bounds[j]


def run(ind: pd.DataFrame, pct: pd.DataFrame, p: dict) -> pd.DataFrame:
    """逐日运行，返回每日输出（第七章字段 + 中间量）。"""
    s = scores(ind, pct, p)
    tp, mp, ov, cf, br = p["trend"], p["temperature"], p["override"], p["confidence"], p["bottom_repair"]
    tb = (tp["bands"][0], tp["bands"][1])
    mb = (mp["bands"][0], mp["bands"][1])
    trend_m = Band(tp["enter"]["down"], tp["enter"]["up"], tp["exit"]["down"], tp["exit"]["up"], tp["confirm_days"])
    temp_m = Band(mp["enter"]["low"], mp["enter"]["high"], mp["exit"]["low"], mp["exit"]["high"], mp["confirm_days"])
    use_iv = bool(mp.get("use_iv")) and bool(iv_cols(pct))

    # 3.3 条件（逐日向量）
    pe_pct = pct["MS-27-01"]
    div_pct = pct["MS-04-01"]
    ad_div = ind["MS-08-03"]
    panic_ovr = (pct["OS-04-02"] > ov["panic_dn_pct"]) & (pct["MS-11-01"] > ov["panic_corr_pct"])
    pb = ind["OS-04-03"]
    pb_rise = pb - pb.shift(ov["aux_pb_days"])
    panic_aux = (pct["OS-04-03"] > ov["aux_pb_pct"]) & (pb_rise > ov["aux_pb_rise"])
    high_pos = ind["OS-01-09"] > ov["high_dd"]
    hot_base = (pe_pct > ov["hot_pe_pct"]) & (s["heat"] > ov["hot_heat"])
    hot_alt = (div_pct > ov["hot_div_pct"]) | (ad_div == -1)

    # 第六章条件
    rv = s["rv"]
    rv_was_high = rv.shift(1).rolling(br["rv_days"], min_periods=1).max() > br["rv_from"]
    rv_cond = rv_was_high & (rv < br["rv_to"])
    ew_cond = ind["EW_MIN5"] > ind["EW_MIN5"].shift(br["ew_low_days"])
    bs = br_slope_cols(p)
    slope_neg = (ind[bs[0]] < 0) & (ind[bs[1]] < 0)
    breadth20 = ind["MS-05-01"]
    if use_iv:
        ivm = s["iv"]
        iv_cond = (ivm.diff() < 0).astype(int).rolling(br["iv_fall_days"]).sum() == br["iv_fall_days"]
    else:
        iv_cond = None
    fund_cond = (ind["OS-07-01"] > 0) | (ind["OS-08-01"] > 0)

    A = {k: np.asarray(v, dtype=float) for k, v in {
        "breadth20": breadth20, "br_slope_mean": s["br_slope_mean"], "iv": s["iv"] if use_iv else pd.Series(np.nan, index=s.index),
        "pe_pct": pe_pct, "div_pct": div_pct, "ad_div": ad_div, "rv": rv, "corr": s["corr"],
        "heat": s["heat"], "panic": s["panic"], "n_temp": s["n_temp"]}.items()}
    B = {k: np.asarray(v.fillna(False), dtype=bool) for k, v in {
        "hot_base": hot_base, "hot_alt": hot_alt, "panic_ovr": panic_ovr, "panic_aux": panic_aux, "high_pos": high_pos,
        "rv_cond": rv_cond, "ew_cond": ew_cond, "slope_neg": slope_neg, "fund_cond": fund_cond,
        "iv_cond": iv_cond if iv_cond is not None else pd.Series(False, index=s.index)}.items()}

    rows = []
    last_nine = -10**9
    repair = None
    trend_v, temp_v = s["trend"].to_numpy(), s["temp"].to_numpy()
    for i, t in enumerate(s.index):
        x, y = trend_v[i], temp_v[i]
        rec = {"date": t}
        if np.isnan(x) or np.isnan(y):  # 任一维度缺数据：不推进状态机，当日不出判断
            rows.append(rec)
            continue
        tr_sw = trend_m.step(x)
        tp_sw = temp_m.step(y)
        events = []

        # 底部修复（第六章）：先处理进行中的修复，可能把趋势档直接升级为走平
        if repair is not None:
            if A["breadth20"][i] < br["rollback_breadth20"] or (use_iv and A["iv"][i] > br["rollback_iv"]):
                events.append("底部修复回退（站上20日线占比 < 20%" + ("或 IV 分位 > 90%" if use_iv else "") + "）")
                repair = None
            elif x >= tp["enter"]["down"] and A["br_slope_mean"][i] >= 0:
                if trend_m.cur == 0:
                    trend_m.force(1)
                    tr_sw = True
                events.append("底部修复确认，升级为走平档")
                repair = None
            elif trend_m.cur != 0:
                events.append("底部修复：趋势已离开下行档")
                repair = None

        base = cell_no(trend_m.cur, temp_m.cur)
        hot = bool(B["hot_base"][i] and (trend_m.cur == 2 or B["hot_alt"][i]))
        pan = bool(B["panic_ovr"][i])
        cell = 3 if hot else (9 if pan else base)
        if cell == 9 or base == 9:
            last_nine = i

        if repair is None and trend_m.cur == 0 and i - last_nine <= br["hot_lookback"]:
            ok = (A["breadth20"][i] > br["breadth20_min"]) and B["rv_cond"][i] and B["ew_cond"][i] and B["slope_neg"][i]
            if use_iv:
                ok = ok and B["iv_cond"][i]
            if ok:
                repair = {"start": t, "fund": bool(B["fund_cond"][i])}
                events.append("底部修复开始" + ("（国家队 ETF 净申购）" if repair["fund"] else ""))

        # 语义名（3.3）
        override = "过热" if hot else ("恐慌" if pan else "")
        if hot:
            semantic, confirmed = SEMANTIC[3], True
        elif pan:
            semantic, confirmed = SEMANTIC[9], True
        elif cell == 3:
            confirmed = bool(B["high_pos"][i] and A["pe_pct"][i] > ov["hot_pe_pct"])
            semantic = SEMANTIC[3] if confirmed else "上行·高温（未确认）"
        elif cell == 9:
            confirmed = bool(B["panic_aux"][i])
            semantic = SEMANTIC[9] if confirmed else "下行·高温（未确认）"
        else:
            semantic, confirmed = SEMANTIC[cell], None

        # 5.3 置信度与过渡态
        dx, bx = _near(x, tb)
        dy, by = _near(y, mb)
        conf = float(np.clip(min(dx / cf["scale"], dy / cf["scale"]), 0, 1))
        transition = min(dx, dy) <= cf["transition_band"]
        direction = ""
        if repair is not None:
            direction = f"{CIRCLED[cell - 1]} → 底部修复"
        elif transition:
            if dx <= dy:
                raw = raw_level(x, *tb)
                tgt_t = raw if raw != trend_m.cur else (1 if trend_m.cur != 1 else (2 if bx > 0 else 0))
                tgt = cell_no(tgt_t, temp_m.cur)
            else:
                raw = raw_level(y, *mb)
                tgt_m = raw if raw != temp_m.cur else (1 if temp_m.cur != 1 else (2 if by > 0.5 else 0))
                tgt = cell_no(trend_m.cur, tgt_m)
            if tgt != cell:
                direction = f"{CIRCLED[cell - 1]} → {CIRCLED[tgt - 1]}"

        # 关键预警
        warn = []
        if hot:
            warn.append("过热 override")
        if pan:
            warn.append("恐慌 override")
        if A["ad_div"][i] == -1:
            warn.append("A/D 顶背离")
        elif A["ad_div"][i] == 1:
            warn.append("A/D 底背离")
        if A["rv"][i] > 0.90:
            warn.append("波动极端（RV 分位 > 90%）")
        if A["corr"][i] > 0.90:
            warn.append("相关性冲高（分位 > 90%）")
        if A["div_pct"][i] > ov["hot_div_pct"]:
            warn.append("加权−等权背离（分位 > 90%）")
        if B["panic_aux"][i]:
            warn.append("破净率快速上升（恐慌辅助确认）")
        warn += events

        n_temp = int(A["n_temp"][i])
        rec.update({
            "trend": x, "trend_lvl": trend_m.cur, "trend_band": TREND_NAMES[trend_m.cur],
            "trend_cand": trend_m.cand, "trend_cnt": trend_m.cnt, "trend_switch": tr_sw,
            "temp": y, "temp_lvl": temp_m.cur, "temp_band": TEMP_NAMES[temp_m.cur],
            "temp_cand": temp_m.cand, "temp_cnt": temp_m.cnt, "temp_switch": tp_sw,
            "cell_base": base, "cell": cell, "cell_name": label(cell), "semantic": semantic,
            "confirmed": confirmed, "override": override,
            "confidence": conf, "transition": bool(transition or repair is not None), "direction": direction,
            "repair": repair is not None, "events": "；".join(events),
            "n_temp": n_temp, "low_conf": n_temp < mp["min_items"],
            "warnings": "；".join(warn),
            "heat": A["heat"][i], "panic": A["panic"][i],
            "panic_aux": bool(B["panic_aux"][i]), "high_pos": bool(B["high_pos"][i]),
            # 以下只供看板逐条展示判定过程（上面已经在用的中间量，判定逻辑不变）
            "hot_base": bool(B["hot_base"][i]), "hot_alt": bool(B["hot_alt"][i]), "panic_ovr": bool(B["panic_ovr"][i]),
            "rv_cond": bool(B["rv_cond"][i]), "ew_cond": bool(B["ew_cond"][i]), "slope_neg": bool(B["slope_neg"][i]),
            "near_nine": bool(i - last_nine <= br["hot_lookback"]), "breadth20": A["breadth20"][i],
        })
        rows.append(rec)
    out = pd.DataFrame(rows).set_index("date")
    keep = ["slope_mean", "br_slope_mean", "mom_pct", *TREND_SUBS, "rv", "iv", "corr", "senti"]
    return out.join(s[keep])


def with_params(p: dict, **changes) -> dict:
    """复制参数并按 'trend.confirm_days=3' 形式的键修改。"""
    q = copy.deepcopy(p)
    for k, v in changes.items():
        node = q
        parts = k.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = v
    return q
