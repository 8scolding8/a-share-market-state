"""三级指标页右上的趋势线（用户 2026-12-29）：近 1 年每个交易日有几个独立指标到了极端。和左边的「几个到了极端」是同一个数，末点就是它。

个数是把页面自己的规则逐日重放一遍，不另立口径（tests/test_lib_hist.py 拿页面原来的函数逐日核对）：
- 到了极端：当天的分位（或 0–1 的取值）≤ 5% 或 ≥ 95%；取值类指标出现规定的取值。当天没有读数时沿用最近一个，最多 120 天（evidence.now_state）。
- 次数：这一档此前至少 3 次才算（evidence.MIN_EP），只数持有期满、涨跌当天收盘时已经知道的那些。
- 不看未来：分位是向后看的滚动窗口（mstate/pct.py），次数只数当天已知的。读数本身是现在重算的，来源事后修订过的照修订后的算。
次数跟着页面上选的标的和持有期数，六种各一份（默认中证全指、20 日）；哪一种，最后一天都和页头的个数相同。

默认那条由这里画进页面；换持有期或标的、指着看某一天由 docs/lib.js 接手（数据在 lib-index.js 的 trend）。本块的 class 以 lx- 开头。
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..lib import catalog as C
from ..lib import evidence as EV
from .fmt import E
from .lib_payload import DEFAULT, EXTREME_K, TRIGGER

__all__ = ["Hist", "build", "last_year", "trend", "line_html"]

HOLD = 120          # 没有新读数时最多沿用多少天，同 evidence.now_state
MIN_OBS = 250       # 满多少个读数才评估，同 evidence.spec_for
KEY = f"{DEFAULT[0]}_{DEFAULT[1]}"


@dataclass
class Hist:
    days: pd.DatetimeIndex
    by: dict             # {标的_持有期: 逐日个数}


def _third(b: np.ndarray, rows: np.ndarray, k: int) -> int | None:
    """第 k 档第 3 次出现是第几天；不到 3 次返回 None。rows：有分档、又有持有期收益的行（bucket_table 用的行），同一档隔 10 行以上才算另一次（episode_count）。"""
    i = np.flatnonzero(b[rows] == k)
    if not len(i):
        return None
    first = i[np.r_[True, np.diff(i) > EV.EP_GAP]]
    return int(rows[first[EV.MIN_EP - 1]]) if len(first) >= EV.MIN_EP else None


def build(lib) -> Hist | None:
    """指标库日历上的每一天各有几个到了极端；没有中证全指时返回 None。"""
    if DEFAULT[0] not in lib.vals:
        return None
    cal = lib.vals.index
    n = int(cal.searchsorted(pd.Timestamp(lib.asof), side="right"))
    cal = cal[:n]
    fwd = {}                                              # {(标的, 持有期): 哪些天有持有期收益}
    for t in EV.TARGETS:
        if t in lib.vals:
            for h, z in EV.target_paths(lib.vals[t].iloc[:n]).items():
                fwd[(t, h)] = z["fwd"].reindex(cal).notna().to_numpy()
    days = cal.to_numpy().astype("datetime64[D]").astype(int)
    by = {f"{t}_{h}": np.zeros(n, int) for t, h in fwd}
    for it in lib.items:
        code = it["code"]
        if it.get("reuse_of") or it["status"] in C.NO_VALUE or code not in lib.vals:
            continue
        raw = lib.vals[code].iloc[:n]
        pc = lib.pct[code].iloc[:n] if code in lib.pct else None
        sp = EV.spec_for(code, raw, pc)
        if sp is None:                                    # 累计线、家数这类水平值，和读数不满 250 个的，页面不评估
            continue
        if sp["kind"] == "label":                         # 只有几种取值：出现规定的取值才算，没有规定的不算
            ks = [i for i, v in enumerate(sorted(EV.LABELS[code])) if v in TRIGGER.get(code, ())]
        else:
            ks = sorted(EXTREME_K)
        b = sp["b"].to_numpy(float)
        ok = ~np.isnan(b)
        at = np.maximum.accumulate(np.where(ok, np.arange(n), -1))   # 最近一个有分档的日子
        use = (at >= 0) & (days - days[np.maximum(at, 0)] <= HOLD) & (raw.notna().to_numpy().cumsum() >= MIN_OBS)
        if sp["kind"] == "pct":
            use &= pc.notna().to_numpy().cumsum() >= MIN_OBS
        now = np.where(use, b[np.maximum(at, 0)], -1)
        for (t, h), f in fwd.items():
            rows = np.flatnonzero(ok & f)
            for k in ks:
                d3 = _third(b, rows, k)
                if d3 is not None:                        # 第 d3 天的信号次日收盘买入、再持有 h 日：第 d3 + 1 + h 天收盘时这一次才有结果，从那天起够 3 次
                    by[f"{t}_{h}"][d3 + 1 + h:] += now[d3 + 1 + h:] == k
    return Hist(cal, by)


def last_year(h: Hist) -> int:
    """近 1 年从第几天起（和主图的「近 1 年」同一天）。"""
    return int(h.days.searchsorted(h.days[-1] - pd.DateOffset(years=1), side="right"))


def trend(h: Hist) -> dict:
    """lib-index.js 的 trend：近 1 年的日期，和各种标的、持有期的个数；和默认那份完全相同的不带。"""
    i = last_year(h)
    base = h.by[KEY][i:]
    return {"d": [str(t.date()) for t in h.days[i:]], "v": {k: v[i:].tolist() for k, v in h.by.items() if k == KEY or (v[i:] != base).any()}}


def line_html(h: Hist) -> str:
    """一条线：横向一天一格、纵向一个指标一格，按格子的宽高拉伸，线的粗细不变。docs/lib.js 的 paintLine 写同一套标记，换回默认时和这里一样。"""
    i0 = last_year(h)
    v, d = h.by[KEY][i0:].tolist(), h.days[i0:]
    n, m = len(v) - 1, max(max(v), 1)
    hi, lo = v.index(max(v)), v.index(min(v))
    say = (f"近 1 年（{d[0].date()} 至 {d[-1].date()}）每天到了极端的指标个数：最多 {v[hi]} 个（{d[hi].date()}），最少 {v[lo]} 个（{d[lo].date()}），现在 {v[-1]} 个")
    path = "M" + "L".join(f"{i} {m - x}" for i, x in enumerate(v))
    return (f'<figure class="lx" role="img" aria-label="{E(say)}"><svg viewBox="0 0 {n} {m}" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
            f'<path class="lx-b" d="M0 {m}H{n}"/><path class="lx-l" d="{path}"/><path class="lx-e" d="M{n} {m - v[-1]}h0"/><path class="lx-h"/></svg>'
            f'<span class="lx-p" style="--x:{hi / n * 100:.1f}%">最高 {v[hi]}</span><figcaption class="lx-c">近 1 年每天的个数</figcaption></figure>')
