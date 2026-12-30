"""侧栏的水位和股债性价比圆盘（mstate/site/tide.py、config/tide.yaml，用户 2026-12-29 定）。核四件事：

- 清单没写错：编号在指标表里，「3 年分位」的指标在指标表里真是 3 年窗口，晚一天的真是用前一天的数。
- 页面上 20 天的每个数都和三级指标库同一天的读数一致；没有数时写「—」，不当成 0。
- 两把尺的单位和刻度字不混。清单写错时在生成时就报。
- 首屏底光没有暖色；鱼的脚本不占主线程（不逐帧跑、不定时轮询），颜色只取样式表里的令牌。
鱼怎么游、换指标的过程、教程、窄栏和手机由浏览器脚本测，这里不跑浏览器。
"""
import json
import math
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from mstate.lib import catalog as C
from mstate.lib import evidence as EV
from mstate.site import tide
from mstate.site.lib_payload import ERP, EXTREME_K, Lib

DOCS = Path(__file__).resolve().parents[1] / "docs"
DER = Path(os.environ.get("MSTATE_DATA", "~/data/a-share-market-state")).expanduser() / "derived"
needs_data = pytest.mark.skipif(not (DER / "daily.parquet").exists(), reason="本机没有 derived/ 计算结果")
CAT = {it["code"]: it for it in C.items()}


@pytest.fixture(scope="module")
def html():
    return (DOCS / "index.html").read_text("utf-8")


@pytest.fixture(scope="module")
def data():
    t = (DOCS / "home-data.js").read_text("utf-8").strip()
    return json.loads(t[len("window.MSHome="):-1])


def _css():
    return re.sub(r"/\*.*?\*/", "", (DOCS / "style.css").read_text("utf-8"), flags=re.S)


def _rgb(token):
    h = re.search(re.escape(token) + r":\s*#([0-9a-f]{6});", _css())[1]
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def _lum(rgb):
    v = [x / 255 / 12.92 if x / 255 <= .03928 else ((x / 255 + .055) / 1.055) ** 2.4 for x in rgb]
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]


# ---------------------------------------------------------------------- 清单
def test_list_says_what_the_catalogue_says():
    for m in tide.metrics():
        it = CAT[m["code"]]
        assert (m["scale"] == "pct3y") == ("（3 年）" in it["pct_window"]), m["code"]      # 写「3 年分位」的，指标表里就得是 3 年窗口
        assert bool(m.get("lag")) == ("用 t−1 日数据" in it["available"]), m["code"]        # 晚一天的要写 lag，不晚的不能写
        assert len(m["tab"].replace(" ", "")) <= 4 and len(m["name"].replace("{day}", "今天").replace(" ", "")) <= 8, m["code"]
        assert not re.search("[。；]", m["tab"] + m["name"]) and m["tip"].endswith("。"), m["code"]
    assert "MS-05-02" not in [m["code"] for m in tide.metrics()]                          # 站上 60 日线用户让拿掉


@pytest.mark.parametrize("change, say", [
    (lambda ms: ms[0].update(scale="pct5y"), "scale"), (lambda ms: ms.insert(1, ms.pop()), "排在一起"),
    (lambda ms: ms.append(dict(ms[-1])), "不重复"), (lambda ms: ms.pop(0), "第一个")])
def test_a_wrong_list_fails_at_build(monkeypatch, change, say):
    d = yaml.safe_load((tide.ROOT / "config" / "tide.yaml").read_text("utf-8"))
    change(d["metrics"])
    tide.metrics.cache_clear()
    monkeypatch.setattr(tide.yaml, "safe_load", lambda _: d)
    try:
        with pytest.raises(ValueError, match=say):
            tide.metrics()
    finally:
        tide.metrics.cache_clear()


# ---------------------------------------------------------------------- 每天的数和字
DAYS = pd.DatetimeIndex(["2026-12-24", "2026-12-25", "2026-12-28"])


def _lib(vals, pct=None, parts=None):
    vals = {k: pd.Series(v, index=DAYS, dtype=float) for k, v in vals.items()}
    pct = {k: pd.Series(v, index=DAYS, dtype=float) for k, v in (pct or {}).items()}
    lib = Lib.__new__(Lib)
    lib.vals, lib.pct, lib.items, lib.parts, lib.meta = pd.DataFrame(vals), pd.DataFrame(pct), [CAT[c] for c in vals], parts or {}, {}
    return lib


def test_words_and_numbers_of_one_day():
    lib = _lib({"MS-05-01": [.1, .2, .22], "MS-07-01": [.5, .4, .365], "MS-18-02": [.02, .018, .017], "MS-19-04": [.024, .025, .025]}, {"MS-18-02": [.5, .4, .382], "MS-19-04": [.6, .6, .614]})
    plain = lambda day: [{k: v.replace("\u00a0", " ") if isinstance(v, str) else v for k, v in x.items()} for x in day]  # noqa: E731
    raw = tide.day_levels(lib, DAYS[-1], .2197, True)
    br, up, turn, margin = plain(raw)                                                     # 清单里有、库里没有的（120 日线）自己不出现
    assert raw[0]["n"] == "站上 20\u00a0日线"                                             # 数字和单位之间是不换行空格，和写在页面里的一样
    assert (br["n"], br["t"], br["w"], br["u"], br["hi"], br["lo"]) == ("站上 20 日线", "22.0", .2197, "占全部股票", "全部股票 100%", "0")
    assert up["n"] == "今天上涨家数" and up["t"] == "36.5" and plain(tide.day_levels(lib, DAYS[1], .2, False))[1]["n"] == "12-25 上涨家数"
    assert (turn["t"], turn["u"], turn["hi"], turn["lo"], turn["s"]) == ("38.2", "3 年分位", "3 年最高", "3 年最低", "") and "原值 1.70%" in turn["tip"]
    assert margin["t"] == "61.4" and margin["s"] == "12-25 收盘" and "12-25 收盘的数" in margin["tip"] and "原值 2.50%" in margin["tip"]
    assert all(CAT[x["c"]]["name"] in x["tip"] and x["c"] in x["tip"] for x in (up, turn, margin))


def test_no_reading_is_a_dash_not_zero():
    lib = _lib({"MS-05-01": [.1, .2, np.nan], "MS-07-01": [.5, .4, 0], "MS-18-02": [.02, .018, np.nan]}, {"MS-18-02": [.5, .4, np.nan]})
    br, up, turn = tide.day_levels(lib, DAYS[-1], None, True)
    assert (br["w"], br["t"]) == (None, "—") and (up["w"], up["t"]) == (0, "0.0") and (turn["w"], turn["t"]) == (None, "—") and "原值" not in turn["tip"]
    assert [x["c"] for x in tide.day_levels(None, DAYS[-1], .2197, True)] == ["MS-05-01"] and tide.day_erp(None, DAYS[-1]) is None   # 没有指标库：只剩一个，没有标签，没有圆盘
    alone = tide.tide_block({"w": tide.day_levels(None, DAYS[-1], .2197, True)})
    assert "hx-tb" not in alone and "22.0" in alone and tide.tide_block({"w": [br]}) == "" and tide.erp_block({"q": None}) == ""


def test_dial_points_at_the_reading():
    at = lambda v: tide.day_erp(_lib({ERP: [.5, .5, v]}), DAYS[-1])  # noqa: E731
    q = at(.7768)
    assert (q["t"], q["hot"], q["d"]) == ("77.7", False, "12-28") and "--v:0.7768" in tide.dial(q) and 'class="hx-dial"' in tide.dial(q)
    for v in (.049, .951):                                                                  # 到两端各 5% 才点亮，和三级指标页的极端是同一条线
        assert at(v)["hot"] and EV.bucketize(pd.Series([v])).iloc[0] in EXTREME_K
    assert not at(.051)["hot"] and not at(.949)["hot"]
    none = at(np.nan)
    assert none["t"] == "—" and "none" in tide.dial(none).split(">")[0] and "没有读数" in tide.erp_row(none)
    x0, y0 = (float(v) for v in tide._pt(0, 41).split())                                    # 0 在左下、100 在右下，左右对称
    x1, y1 = (float(v) for v in tide._pt(1, 41).split())
    assert x0 < tide.CX < x1 and math.isclose(tide.CX - x0, x1 - tide.CX, abs_tol=.02) and y0 == y1 > tide.CY


def _parts(**last):
    """三天的分项：前两天每项都是当天的，最后一天按 last 改。"""
    z = pd.DataFrame({"cn_date": DAYS, "us_date": DAYS, "fx_date": DAYS, "loan_month": "2026-11", "fx_tmp": False}, index=DAYS)
    for k, v in last.items():
        z[k] = [*z[k][:-1], v]
    return z


def test_dial_says_which_input_is_not_of_the_day():
    """圆盘写着当天的日期，用的却是前几天的数时，旁边就写出来，不用点开 ⓘ（主人 2026-12-30）。"""
    lib = _lib({ERP: [.5, .5, .6]}, parts={ERP: _parts()})
    at = lambda **k: {n: v.replace("\u00a0", " ") if isinstance(v, str) else v for n, v in tide.day_erp(_lib({ERP: [.5, .5, .6]}, parts={ERP: _parts(**k)}), DAYS[-1]).items()}  # noqa: E731
    q = tide.day_erp(lib, DAYS[-1])
    assert (q["sub"], q["stop"], q["late"]) == ("", False, "") and '<small class="hx-es"></small>' in tide.erp_row(q)
    q = at(us_date=DAYS[-2])
    assert (q["sub"], q["stop"]) == ("美债用 12-25", False) and "美国国债 12-25，" in q["late"] and "中长期贷款 11 月" in q["late"] and "会改" in q["late"]
    q = at(us_date=DAYS[-2], loan_month="2026-10")                                          # 停了的先说
    assert (q["sub"], q["stop"]) == ("贷款停在 10 月", True) and "停了" in q["late"] and 'hx-es stop">贷款停在 10 月<' in tide.erp_row(q)
    assert at(us_date=DAYS[-2], fx_date=DAYS[-2])["sub"] == "美债等 2 项较早" and "美债等 2 项较早" in tide.erp_row(at(us_date=DAYS[-2], fx_date=DAYS[-2]))
    q = at(fx_tmp=True)                                                                     # 汇率是新浪的：日期是当天的，圆盘旁边不写，ⓘ 里说清楚以后会换
    assert q["sub"] == "" and "新浪财经" in q["late"]
    z = _parts()
    z.loc[DAYS[1], "us_date"] = DAYS[0]                                                     # 12-25 美国放假：后来有了更晚的报价，这天的数定了
    assert tide.day_erp(_lib({ERP: [.5, .5, .6]}, parts={ERP: z}), DAYS[1])["sub"] == ""


@needs_data
def test_twenty_days_equal_the_library(data, html):
    from mstate.site.lib_payload import load_lib
    lib = load_lib(DER)
    br = pd.read_parquet(DER / "daily.parquet")["breadth20"]
    ms = tide.metrics()
    assert [c["c"] for c in data["tide"]] == [m["code"] for m in ms] and len(data["days"]) == 20
    for d in data["days"]:
        t = pd.Timestamp(d["d"])
        want = [br[t] if m["code"] == tide.BR else (lib.pct if m["scale"] == "pct3y" else lib.vals)[m["code"]].get(t, np.nan) for m in ms]
        for m, x, v in zip(ms, d["w"], want):
            assert (x[0] is None and math.isnan(v) and x[1] == "—") or (abs(x[0] - v) < 1e-4 and x[1] == f"{v * 100:.1f}"), (d["d"], m["code"])
        assert abs(d["q"][0] - lib.vals[ERP][t]) < 1e-4 and d["q"][3] == t.strftime("%m-%d")
    last = data["days"][-1]
    assert f'<span id="hx-br">{last["w"][0][1]}</span>' in html and html.count('class="hx-ev">' + last["q"][1]) == 2   # 圆盘两份：侧栏、手机


# ---------------------------------------------------------------------- 样子
def test_two_scales_never_share_a_word(data):
    a, b = ({(c["u"], c["hi"], c["lo"]) for c, m in zip(data["tide"], tide.metrics()) if m["scale"] == s} for s in tide.SCALES)
    assert len(a) == len(b) == 1 and not set(*a) & set(*b)


def test_marks_stay_readable_under_water():
    """水漫过去时，顶线、中线、底线旁的字压在水上，水最亮的那一头对比度仍不低于 4.5。"""
    css = _css()
    ink = _rgb(re.search(r"\.hx-tank i \{[^{}]*?color:\s*var\((--[\w-]+)\)", css)[1])
    water = re.findall(r"var\((--[\w-]+)\)", re.search(r"\.hx-water::before \{[^{}]*?linear-gradient\(([^{}]*)\);", css)[1])
    assert len(water) == 2
    for w in water + ["--shell"]:
        a, b = sorted((_lum(ink), _lum(_rgb(w))))
        assert (b + .05) / (a + .05) >= 4.5, w


def test_first_screen_glow_has_no_warm_colour(html):
    """首屏那团淡橙色底光 2026-12-29 用户让删：底光只剩底色和三档深冰蓝，不跟温度、趋势变。"""
    rules = [b for a, b in re.findall(r"([^{}]+)\{([^{}]*)\}", _css()) if ".hx-sky" in a and "background" in b]
    toks = {t for b in rules for t in re.findall(r"var\((--[\w-]+)\)", b)}
    assert len(rules) == 2 and toks <= {"--bg", "--sky-1", "--sky-2", "--sky-3"}
    assert all(_rgb(t)[2] > _rgb(t)[0] for t in toks) and not re.search(r"#[0-9a-f]{3,8}|rgba?\(", "".join(rules))
    assert '<div class="hx-sky" aria-hidden="true"></div>' in html


def test_fish_stays_off_the_main_thread_and_out_of_the_first_screen(html):
    """一直游，但不占住页面（用户 2026-12-29）：游法算好交给浏览器自己放，脚本里不逐帧跑、不定时轮询。首屏不等它。"""
    js = (DOCS / "fish.js").read_text("utf-8")
    code = re.sub(r"/\*.*?\*/|(?<![:\"'])//[^\n]*", "", js, flags=re.S)
    assert "requestAnimationFrame" not in code and "setInterval" not in code and ".animate(" in code
    assert "prefers-reduced-motion: reduce" in code and "hx-fish" in code                   # 减少动效时不动；能收起来
    assert not re.search(r"#[0-9a-f]{6}\b", code), "鱼的颜色只取样式表里的 --gf-*"
    assert len(re.findall(r"fish\.js\?v=", html)) == 1 and re.search(r'<script src="shell\.js\?v=\w+" data-fish="fish\.js\?v=\w+"></script>', html)
