"""看板颜色分不分得开：文字对底、线和点对图底、线和线之间、线压在填色上，都按数算，不靠眼睛。

门槛：文字对比度 ≥ 4.5，线和图形 ≥ 3（WCAG 2.2 AA）；要靠颜色认的两样东西，正常视觉色差 ≥ 15，红、绿、蓝弱视下 ≥ 8（OKLab × 100）。
颜色只在 docs/style.css 的 :root（亮色）和 :root[data-theme="dark"]（黑夜，没写的沿用亮色）里写，两版过同一套门槛；改色后先跑这个文件。
"""
import itertools
import math
import re
from pathlib import Path

import pytest

CSS = re.sub(r"/\*.*?\*/", "", (Path(__file__).resolve().parents[1] / "docs" / "style.css").read_text(encoding="utf-8"), flags=re.S)


def _block(sel: str) -> dict[str, str]:
    body = re.search(re.escape(sel) + r"\s*\{([^{}]*)\}", CSS).group(1)
    return {k: v.strip() for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body)}


LIGHT, DARK = _block(":root"), _block(':root[data-theme="dark"]')
THEMES = {"亮色": LIGHT, "黑夜": {**LIGHT, **DARK}}
T: dict[str, str] = {}


@pytest.fixture(autouse=True, params=list(THEMES))
def theme(request):
    T.clear()
    T.update(THEMES[request.param])
    return request.param


# Machado 等 2009，严重度 1.0，作用在线性 RGB 上
CVD = {"红弱": ((.152286, 1.052583, -.204868), (.114503, .786281, .099216), (-.003882, -.048116, 1.051998)),
       "绿弱": ((.367322, .860646, -.227968), (.280085, .672501, .047413), (-.011820, .042940, .968881)),
       "蓝弱": ((1.255528, -.076749, -.178779), (-.078411, .930809, .147602), (.004733, .691367, .303900))}


def _hex(name: str) -> str:
    v = T[name]
    while (m := re.fullmatch(r"var\((--[\w-]+)\)", v)):
        v = T[m[1]]
    assert re.fullmatch(r"#[0-9a-f]{6}", v), (name, v)
    return v


def _srgb(h: str) -> list[float]:
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def _lin(h: str) -> list[float]:
    return [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in _srgb(h)]


def _contrast(a: str, b: str) -> float:
    x, y = sorted((sum(w * c for w, c in zip((.2126, .7152, .0722), _lin(h))) for h in (a, b)), reverse=True)
    return (x + .05) / (y + .05)


def _lab(c) -> tuple[float, float, float]:
    r, g, b = (max(x, 0) for x in c)
    k = [(p * r + q * g + s * b) ** (1 / 3) for p, q, s in ((.4122214708, .5363325363, .0514459150), (.2119034982, .6806995451, .1073969566), (.0883024619, .2817188376, .6299787005))]
    return tuple(sum(w * x for w, x in zip(row, k)) for row in ((.2104542553, .7936177850, -.0040720468), (1.9779984951, -2.4285922050, .4505937099), (.0259040371, .7827717662, -.8086757660)))


def _delta(a: str, b: str, cvd: str | None = None) -> float:
    pts = []
    for h in (a, b):
        c = _lin(h)
        if cvd:
            c = [min(max(sum(w * x for w, x in zip(row, c)), 0), 1) for row in CVD[cvd]]
        pts.append(_lab(c))
    return 100 * math.dist(*pts)


def _over(top: str, alpha: float, under: str) -> str:
    """top 以 alpha 盖在 under 上之后的颜色。"""
    return "#" + "".join(f"{round(255 * (alpha * a + (1 - alpha) * b)):02x}" for a, b in zip(_srgb(top), _srgb(under)))


def _under() -> dict[int, str]:
    """走势图线下的填色：一档一个颜色平涂。"""
    return {i: _over(_hex(f"--t{i}"), float(T[f"--c-un{i}"]), _hex("--c-plot")) for i in range(3)}


LINES = ("--c-wa", "--c-ew", "--c-erp")


@pytest.mark.parametrize("ink", ["--ink", "--ink-2", "--ink-3", "--main", "--hot", "--up", "--dn"])
def test_text_is_readable_on_every_surface(ink):
    low = {s: round(_contrast(_hex(ink), _hex(s)), 2) for s in ("--bg", "--sunken", "--plot", "--raised", "--hover", "--active", "--zone") if _contrast(_hex(ink), _hex(s)) < 4.5}
    assert not low, (ink, low)
    assert _contrast(_hex("--hot-ink"), _hex("--hot")) >= 4.5


def test_marks_stand_out_from_the_plot():
    names = (*LINES, "--c-tr", "--c-te", "--c-hp", "--c-pn", "--c-bar", "--c-cf", "--c-nc", "--ev-pan", "--ev-hot", "--t0", "--t2", "--m0", "--m2", "--mk", "--band", "--c-axis")
    low = {n: round(_contrast(_hex(n), _hex("--c-plot")), 2) for n in names if _contrast(_hex(n), _hex("--c-plot")) < 3}
    assert not low, low
    assert _contrast(_over(_hex("--c-erp"), float(T["--a-erp"]), _hex("--c-plot")), _hex("--c-plot")) >= 3   # 区间长时放淡的股债性价比
    for i, fill in _under().items():                                                  # 约 3 ~ 5 年：还压在线下的填色上
        assert _contrast(_over(_hex("--c-erp"), float(T["--a-erp3"]), fill), fill) >= 3, i
    assert _contrast(_hex("--tm1"), _hex("--c-plot")) >= 1.8                                                  # 图底细柱里的走平：大块，旁边两档都更深
    for n in ("--mk", "--band", "--ink", "--hot"):                                   # 尺子、点图画在页面底色和「到极端」那一段上
        assert min(_contrast(_hex(n), _hex(s)) for s in ("--bg", "--zone")) >= 3, n


def test_lines_stand_out_from_the_fill_below_them():
    """用户 12-23：图上的线和背景颜色分不开。三条线和恐慌三角压在线下的填色上，仍要 ≥ 3。"""
    for n, (i, fill) in itertools.product((*LINES, "--ev-pan"), _under().items()):
        assert _contrast(_hex(n), fill) >= 3, (n, i, fill, round(_contrast(_hex(n), fill), 2))
    # 温度档给指数线上色时，线和过热三角外面都有一圈图底色，压在填色上放低到 2.5
    for n, (i, fill) in itertools.product(("--m0", "--m2", "--ev-hot"), _under().items()):
        assert _contrast(_hex(n), fill) >= 2.5, (n, i, fill, round(_contrast(_hex(n), fill), 2))


def test_things_told_apart_by_colour_are_far_apart():
    def check(pairs, normal, cvd):
        for a, b in pairs:
            assert _delta(a, b) >= normal, (a, b, round(_delta(a, b), 1))
            assert min(_delta(a, b, k) for k in CVD) >= cvd, (a, b, {k: round(_delta(a, b, k), 1) for k in CVD})

    named = [("--t0", "--t2"), ("--t0", "--t1"), ("--t1", "--t2"), ("--m0", "--m1"), ("--m1", "--m2"), ("--m0", "--m2"), ("--up", "--dn"),
             ("--m0", "--c-wa"), ("--m2", "--c-wa"), ("--m0", "--c-ew"), ("--m2", "--c-ew"), ("--m0", "--c-erp")]   # 后五对：温度档给指数线上色时，低温、高温和同一张图里的线
    check([*itertools.combinations([_hex(n) for n in LINES], 2), *((_hex(a), _hex(b)) for a, b in named)], 15, 8)
    check([(_hex("--ev-pan"), _hex("--ev-hot"))], 15, 6)                              # 两种三角另有朝向和上下位置
    check([(_hex("--m2"), _hex("--c-erp"))], 15, 6)                                   # 高温线和股债性价比另有粗细、虚实
    check([(_hex("--t0"), _hex("--dn"))], 9, 2.5)                                     # 年历里下行的青和跌的绿挨着：意思同向，另有上下位置
    # 大块填色要让线看得清，只能淡，门槛放低一半；旁边另有实色条、天数或上下位置帮着认
    fills = [*itertools.combinations(_under().values(), 2), *itertools.combinations([_hex(f"--tb{i}") for i in range(3)], 2), *itertools.combinations([_hex(f"--tm{i}") for i in range(3)], 2)]
    check(fills, 8, 6)
    assert min(_delta(_under()[i], _hex("--c-plot")) for i in (0, 2)) >= 12                          # 有趋势的填色和没有填色的白底


def test_dark_only_recolours():
    """黑夜版只换颜色：不带来新的令牌名；亮色版里每个写死的颜色都有黑夜版的对应（线粗、字号、间距这些不换）。"""
    assert set(DARK) <= set(LIGHT), set(DARK) - set(LIGHT)
    colour = {k for k, v in LIGHT.items() if re.fullmatch(r"#[0-9a-fA-F]{3,8}|rgba\(.*\)", v)}
    same = {"--zt1", "--zm1"}                                                         # 走平、常温不填色：两版都是全透明
    assert colour - set(DARK) == same, colour - set(DARK) - same
