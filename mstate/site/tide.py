"""侧栏里的两样（用户 2026-12-29 定）：可以切换指标的水位（清单在 config/tide.yaml），和股债性价比圆盘。

- 水位有两把尺。占比的满格是全部股票，分位的满格是近 3 年最高，同一个 38% 意思完全不同：数字下面的单位、顶线、底线的字跟着换。
- 每一天的数和字都在这里算好：截止日写进页面，近 20 日写进 docs/home-data.js，docs/home.js 只换上去，不做判断。
- 读数和分位取三级指标库（derived/lib_*），与三级指标页同一份，不另算。没有指标库时水位只剩站上 20 日线（模型输出里就有），没有标签和圆盘。
"""
from __future__ import annotations

import math
import re
from functools import lru_cache

import numpy as np
import pandas as pd
import yaml

from ..config import ROOT
from ..lib import evidence as EV
from ..lib.catalog import STATUS_CN
from ..lib import erp3 as E3
from ..lib.erp3 import N_SPREAD
from .fmt import E, num, pct
from .icons import icon
from .lib_payload import ERP, EXTREME_K

BR = "MS-05-01"     # 站上20日线占比：默认的那一个；窄侧栏、手机上也只写它
# 尺：(数字下面写的单位, 顶线, 底线)
SCALES = {"share": ("占全部股票", "全部股票 100%", "0"), "pct3y": ("3 年分位", "3 年最高", "3 年最低")}
WIN = f"近 {N_SPREAD} 日"      # 股债性价比在多长的窗口里排位次
ERP_TIP = "兴证金工「股债性价比 3.0」的公式，每天自己算，不是兴证公布的原数。{check}股票端（股息率）减债券端（中美 10 年国债），看这个差在近 {n} 个交易日里从低到高排在哪。越高，股票相对债券越划算。"


@lru_cache(maxsize=1)
def metrics() -> tuple[dict, ...]:
    """水位的指标清单。写错了在生成时就报，不等到页面上看出来。"""
    ms = yaml.safe_load((ROOT / "config" / "tide.yaml").read_text(encoding="utf-8"))["metrics"]
    for m in ms:
        if m["scale"] not in SCALES:
            raise ValueError(f"config/tide.yaml：{m['code']} 的 scale 只能是 {' 或 '.join(SCALES)}")
    runs = [m["scale"] for i, m in enumerate(ms) if not i or ms[i - 1]["scale"] != m["scale"]]
    if len(runs) != len(set(runs)) or len({m["code"] for m in ms}) != len(ms) or ms[0]["code"] != BR:
        raise ValueError("config/tide.yaml：同一把尺的指标要排在一起，编号不重复，第一个是 " + BR)
    return tuple(ms)


def _f(x):
    x = float(x)
    return x if math.isfinite(x) else None


def _nb(s: str) -> str:
    """数字和后面的中文单位之间用不换行空格：脚本换上去的字和写在页面里的（_typeset）一样。"""
    return re.sub(r"(\d%?) (?=[\u4e00-\u9fff])", "\\1\u00a0", s)


# ---------------------------------------------------------------------- 每天的数和字
def _has(lib, m: dict) -> bool:
    return lib is not None and m["code"] in lib.vals and (m["scale"] != "pct3y" or m["code"] in lib.pct)


def day_levels(lib, t: pd.Timestamp, br: float | None, last: bool) -> list[dict]:
    """某一天的几个水位，顺序同清单。w 水面高度（0–1，没有数是 None）、t 写出来的数、n 名字、s 名字下面的小字（只写数据日不是当天的）、tip ⓘ 的说明。"""
    out, items = [], {it["code"]: it for it in lib.items} if lib is not None else {}
    for m in metrics():
        code, lag, sub, extra = m["code"], int(m.get("lag") or 0), "", ""
        if code == BR:
            v = br                        # 和总览条件、手机上那一行是同一个数：模型输出的 breadth20
        elif not _has(lib, m):
            continue
        else:
            v = raw = _f(lib.vals[code].get(t, np.nan))
            if m["scale"] == "pct3y":
                v = _f(lib.pct[code].get(t, np.nan))
                extra = f"原值 {pct(raw, 2)}。" if raw is not None else ""
        if lag:                           # 交易所第二天才公布：写它自己的数据日
            i = int(lib.cal.get_loc(t)) - lag
            sub = f"{lib.cal[i].strftime('%m-%d')} 收盘" if i >= 0 else ""
            extra += f"交易所第二天才公布，所以写的是 {sub}的数。" if sub else ""
        full = items[code]["name"] if code in items else "站上20日线占比"
        unit, hi, lo = SCALES[m["scale"]]
        name = m["name"].replace("{day}", "今天" if last else t.strftime("%m-%d "))
        out.append({"c": code, "tab": m["tab"], "scale": m["scale"], "w": None if v is None else round(v, 4), "t": "—" if v is None else num(v * 100, 1),
                    **{k: _nb(x) for k, x in (("n", name), ("s", sub), ("u", unit), ("hi", hi), ("lo", lo), ("tip", f"{full}（{code}）。{m['tip']}{extra}"))}})
    return out


def day_erp(lib, t: pd.Timestamp) -> dict | None:
    """某一天的股债性价比。v 指针（0–1，没有数是 None）、t 写出来的数、hot 到了两端各 5%（和三级指标页同一条线）、d 日期；
    sub 圆盘旁边那行小字：哪项用的不是当天的（都是当天的就空着）、stop 有没有哪项停了、late ⓘ 里每项用的是哪天的；
    name、tag、tip 是标题、口径标签和 ⓘ 的说明。标签照三级指标页的状态给：哪天不再是替代口径，它自己就没了。"""
    if lib is None or ERP not in lib.vals:
        return None
    it = next(x for x in lib.items if x["code"] == ERP)
    v, late, sub, stop = _f(lib.vals[ERP].get(t, np.nan)), "", "", False
    if ERP in lib.parts and v is not None and t in lib.parts[ERP].index:
        late, sub, stop = erp_dates(lib.parts[ERP], t)
    c = (lib.meta.get("info") or {}).get("erp3_check")
    check = f"和原数对过（{c['first'][:7]} 到 {c['last'][:7]}）：平均差 {c['mean']:.1f} 个百分点，最多差 {c['max']}。" if c else ""
    return {"v": v, "t": "—" if v is None else num(v * 100, 1), "hot": v is not None and int(EV.bucketize(pd.Series([v])).iloc[0]) in EXTREME_K,
            "d": t.strftime("%m-%d"), "late": late, "sub": sub, "stop": stop,
            "name": it["name"], "tag": STATUS_CN[it["status"]] if it["status"] in ("substitute", "partial") else "", "tip": ERP_TIP.format(check=check, n=N_SPREAD)}


SHORT = {"cn10": "中债", "us10": "美债", "fx": "汇率", "loan": "贷款"}
LONG = {"cn10": "中国国债", "us10": "美国国债", "fx": "汇率", "loan": "中长期贷款"}


def erp_dates(z: pd.DataFrame, t: pd.Timestamp) -> tuple[str, str, bool]:
    """（ⓘ 里的一段, 圆盘旁边的短字, 有没有停了的）。每项都是当天的、以后也不会再改，就都空着。
    后来已经有了更晚的报价，说明那天本来就没有（美国放假），这一天的数不会再改，也不提。"""
    r = z.loc[t]
    u, tmp = E3.used(r, t, z.index), bool(r.get("fx_tmp", False))
    done = {k for k, c in (("cn10", "cn_date"), ("us10", "us_date"), ("fx", "fx_date")) if z[c].max() > t}
    old = [x for x in u if x["st"] and x["k"] not in done]
    if not old and not tmp:
        return "", "", False
    say = "，".join(f"{LONG[x['k']]} {x['d'] or '没有'}{'（停了，没抓到新的）' if x['st'] == 2 else ''}" for x in u)
    end = "没公布的先用前一次的" + ("、汇率先用新浪财经的收盘价" if tmp else "") + "，公布以后这一天的数会改。"
    stop = [x for x in old if x["st"] == 2]
    pick = stop or old
    sub = "" if not pick else f"{SHORT[pick[0]['k']]}等 {len(pick)} 项{'停了' if stop else '较早'}" if len(pick) > 1 else \
        f"{SHORT[pick[0]['k']]}{'停在' if stop else '用'} {pick[0]['d']}" if pick[0]["d"] else f"{SHORT[pick[0]['k']]}没有数"
    return _nb(f"这一天用到的数据：{say}。{end}"), _nb(sub), bool(stop)


# ---------------------------------------------------------------------- 圆盘
CX, CY = 46, 45      # 圆心；圆盘 92 × 90，1 单位 = 屏幕上 1 像素


def _pt(v: float, r: float) -> str:
    a = math.radians(135 + 270 * v)
    return f"{CX + r * math.cos(a):.2f} {CY + r * math.sin(a):.2f}"


def dial(q: dict) -> str:
    """开口 270° 的刻度盘：0 在左下，100 在右下，每 10 一格，两端各 5% 加粗。指针从盘心指到刻度跟前。没有数时不画指针。
    和换档进度的整圈环画法不同，免得读成「快换档了」。"""
    ticks = "".join(f'<path{" class=big" if i == 5 else ""} d="M{_pt(i / 10, 41)}L{_pt(i / 10, 32 if i == 5 else 35.5)}"/>' for i in range(1, 10))
    arc = lambda a, b, r: f"M{_pt(a, r)}A{r} {r} 0 {int(b - a > 2 / 3)} 1 {_pt(b, r)}"  # noqa: E731
    v = q["v"]
    return (f'<svg class="hx-dial{" hot" if q["hot"] else ""}{" none" if v is None else ""}" viewBox="0 0 92 90" aria-hidden="true" focusable="false" style="--v:{0 if v is None else round(v, 4)}">'
            f'<circle class="bg" cx="{CX}" cy="{CY}" r="45"/><path class="rim" d="{arc(0, 1, 41)}"/><g class="tk">{ticks}</g><path class="end" d="{arc(0, .05, 39.5)}"/><path class="end" d="{arc(.95, 1, 39.5)}"/>'
            f'<text x="24" y="83">0</text><text x="67" y="83">100</text><text class="rv" x="{CX}" y="82">{"—" if v is None else round(v * 100)}</text>'
            f'<g class="nd"><path d="M{CX - 9} {CY - 2.4}L{CX} {CY - 3}L{CX + 33} {CY - .9}V{CY + .9}L{CX} {CY + 3}L{CX - 9} {CY + 2.4}Z"/><circle cx="{CX}" cy="{CY}" r="5"/><circle class="hub" cx="{CX}" cy="{CY}" r="1.8"/></g></svg>')


def erp_tipv(q: dict) -> str:
    """指着圆盘时气泡里的第二行；窄侧栏只剩圆盘，哪项数据不是当天的也在这里说。"""
    return "没有读数" if q["v"] is None else f"{q['t']}% · {WIN}" + (f" · {q['sub']}" if q["sub"] else "")


def erp_row(q: dict) -> str:
    """圆盘和右边的字：数、怎么读、窗口和日期，有哪项数据不是当天的再加一行。侧栏和手机上各一份，脚本按类名一起换。"""
    return (f'<a class="hx-er{" hot" if q["hot"] else ""}{" none" if q["v"] is None else ""}" href="#lib/{ERP}" data-tip="{E(q["name"])}" data-tipv="{E(erp_tipv(q))}">{dial(q)}'
            f'<span class="hx-et"><b><span class="hx-ev">{q["t"]}</span><small>%</small></b><span>高 = 股票划算</span><small>{WIN} · <span class="hx-ed">{q["d"]}</span></small>'
            f'<small class="hx-es{" stop" if q["stop"] else ""}">{E(q["sub"])}</small></span></a>')


def erp_head(q: dict) -> str:
    tag = f'<span class="tag-q">{E(q["tag"])}</span>' if q["tag"] else ""
    return f'{E(q["name"])}<button type="button" class="ti" popovertarget="hx-tip-erp" aria-label="股债性价比怎么算">{icon("info")}</button>{tag}'


# ---------------------------------------------------------------------- 侧栏里的两块、手机上的一行。day：home.day_models 的一天
def erp_block(day: dict) -> str:
    return "" if day["q"] is None else f'<section class="hx-erp" aria-labelledby="hx-erp-t"><p class="hx-gh" id="hx-erp-t">{erp_head(day["q"])}</p>{erp_row(day["q"])}</section>'


def erp_phone(day: dict) -> str:
    """手机上没有侧栏：圆盘放进换档进度那张卡片。"""
    return "" if day["q"] is None else f'<div class="hx-erm"><p class="hx-gh">{erp_head(day["q"])}</p>{erp_row(day["q"])}</div>'


WAVE = '<svg viewBox="0 0 480 12" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="M0 7C40 1 80 1 120 6s80 6 120 1 80-6 120-1 80 6 120 1V12H0z"/></svg>'


def tide_block(day: dict) -> str:
    """水位：名字和数在水面以上的固定位置，池子里只有水、刻度线和鱼。池子从底到顶正好是 0–100%，水面高度 = 读数，不为别的东西让步。"""
    ws = day["w"]
    if not any(x["w"] is not None for x in ws):
        return ""
    x, tabs = ws[0], ""
    if len(ws) > 1:
        for sc in dict.fromkeys(y["scale"] for y in ws):
            btn = "".join(f'<button type="button" data-w="{i}" data-c="{y["c"]}" aria-pressed="{"false" if i else "true"}">{E(y["tab"])}</button>' for i, y in enumerate(ws) if y["scale"] == sc)
            tabs += f'<div role="group" aria-label="{E(SCALES[sc][0])}">{btn}</div>'
        tabs = f'<div class="hx-tb">{tabs}</div>'
    return (f'<section class="hx-tide" id="hx-tide" aria-labelledby="hx-tn" data-tip="{E(x["n"])}" data-tipv="{tipv(x)}"><div class="hx-th">{icon("wave")}<p><span id="hx-tn">{E(x["n"])}</span>'
            f'<button type="button" class="ti" popovertarget="hx-tip-tide" aria-label="这个数怎么算">{icon("info")}</button><small id="hx-ts">{E(x["s"])}</small></p>'
            f'<p class="hx-tv"><b><span id="hx-br">{x["t"]}</span><small>%</small></b><small id="hx-tu">{E(x["u"])}</small></p></div>{tabs}'
            f'<div class="hx-tank{" none" if x["w"] is None else ""}" id="hx-tank" aria-hidden="true"><div class="hx-water" id="hx-water" style="--w:{x["w"] or 0:.4f}">{WAVE}</div>'
            f'<i class="hi" id="hx-hi">{E(x["hi"])}</i><i class="mid">50%</i><i class="lo" id="hx-lo">{E(x["lo"])}</i></div></section>')


def tipv(x: dict) -> str:
    return "没有读数" if x["w"] is None else f'{x["t"]}% · {x["u"]}'


def tips(day: dict) -> str:
    """两颗 ⓘ 的说明，放在侧栏外面（侧栏自己会滚，提示不能被裁）。"""
    out = f'<span class="tpi" id="hx-tip-tide" popover>{E(day["w"][0]["tip"])}</span>' if tide_block(day) else ""
    q = day["q"]
    return out + ("" if q is None else f'<span class="tpi" id="hx-tip-erp" popover>{E(q["tip"])}<span id="hx-el">{E(q["late"])}</span></span>')


# ---------------------------------------------------------------------- 写进 home-data.js
def asset(days: list[dict]) -> dict:
    """tide：每个指标几天里都一样的几样，只存一次；days：每天的 w = 每个指标的 [水面, 数, 名字, 小字, 说明]，q = [指针, 数, 到没到两端, 日期, 每项用的是哪天的, 圆盘旁边的短字, 有没有停了的]。"""
    return {"tide": [{k: x[k] for k in ("c", "u", "hi", "lo")} for x in days[-1]["w"]],
            "days": [{"w": [[x[k] for k in ("w", "t", "n", "s", "tip")] for x in d["w"]],
                      "q": None if d["q"] is None else [d["q"]["v"], d["q"]["t"], int(d["q"]["hot"]), d["q"]["d"], d["q"]["late"], d["q"]["sub"], int(d["q"]["stop"])]} for d in days]}
