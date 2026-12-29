"""一套自绘线性图标：16×16、1.5 px 描边、currentColor。页面开头放一次 sprite，各处用 <use> 引用。"""
from __future__ import annotations

_PATHS = {
    # 导航
    "overview": '<path d="M2.5 11.5a5.5 5.5 0 0 1 11 0"/><path d="M8 11.5l2.6-3.6"/><path d="M2 13.5h12"/>',
    "matrix": '<rect x="2.5" y="2.5" width="11" height="11" rx="1.5"/><path d="M6.17 2.5v11M9.83 2.5v11M2.5 6.17h11M2.5 9.83h11"/>',
    "timeline": '<path d="M2 13.5h12"/><path d="M2.5 10.5l3-3.5 2.5 2 3.5-4.5 2.5 2"/>',
    "breakdown": '<path d="M2.5 4h7M2.5 8h11M2.5 12h5"/>',
    "validate": '<path d="M6 2.5h4M6.5 2.5v4L3.1 12.3a1 1 0 0 0 .9 1.7h8a1 1 0 0 0 .9-1.7L9.5 6.5v-4"/><path d="M4.6 10h6.8"/>',
    "method": '<path d="M3 13V3.5a1 1 0 0 1 1-1h8.5v9H4a1 1 0 0 0-1 1.5 1 1 0 0 0 1 1h8.5"/>',
    "library": '<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><path d="M9 10h4.5M9 12.5h3"/>',
    "oversold": '<path d="M8 2.5v8M4.5 7.5 8 11l3.5-3.5"/><path d="M2.5 13.5h11"/>',   # 超跌分级：下探到底
    "signal": '<path d="M1.5 9h2.6l1.6-4.5 2.8 8 1.8-5.5 1 2h3.2"/>',   # 低频信号
    "folder": '<path d="M2.5 4.5a1 1 0 0 1 1-1h3l1.5 1.5h4.5a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-9a1 1 0 0 1-1-1z"/>',   # 03 依据与验证（市场状态里收了四页的组，用户 12-09）
    # 三级指标的工具条与展开的详情
    "search": '<circle cx="7" cy="7" r="4.25"/><path d="M10.2 10.2l3.3 3.3"/>',
    "filter": '<path d="M2.5 3.5h11L9.3 8.4v3.9l-2.6 1.2V8.4z"/>',
    "close": '<path d="M4 4l8 8M12 4l-8 8"/>',
    "prev": '<path d="M10 3.8 5.8 8l4.2 4.2"/>',
    # 状态
    # 图表放大（12-24）：四角向外 / 向内
    "expand": '<path d="M6 2.5H2.5V6M10 2.5h3.5V6M6 13.5H2.5V10M10 13.5h3.5V10"/>',
    "shrink": '<path d="M2.5 6H6V2.5M13.5 6H10V2.5M2.5 10H6v3.5M13.5 10H10v3.5"/>',
    "check": '<path d="M3.5 8.5l3 3 6-7"/>',
    "x": '<path d="M4.5 4.5l7 7M11.5 4.5l-7 7"/>',
    "dash": '<path d="M4.5 8h7"/>',
    "pending": '<circle cx="8" cy="8" r="5.75"/><path d="M8 4.9V8l2.1 1.4"/>',
    "alert": '<path d="M8 2.5l6.2 10.8H1.8z"/><path d="M8 6.6v3"/><path d="M8 11.4v.1"/>',
    "info": '<circle cx="8" cy="8" r="6"/><path d="M8 7.3v4"/><path d="M8 5v.1"/>',
    "chevron": '<path d="M6 3.8l4.2 4.2L6 12.2"/>',
    "external": '<path d="M9.5 2.5h4v4M13.5 2.5l-6 6M12 9.5v3a1 1 0 0 1-1 1H3.5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h3"/>',
    "arrow": '<path d="M3 8h9.5M9 4.5 12.5 8 9 11.5"/>',
    "calendar": '<rect x="2.5" y="3.5" width="11" height="10" rx="1.5"/><path d="M2.5 6.5h11M5.5 2v3M10.5 2v3"/>',
    "copy": '<rect x="5.5" y="5.5" width="8" height="8" rx="1"/><path d="M10.5 3.5v-1h-8v8h1"/>',
    "print": '<path d="M4.5 6V2.5h7V6M4.5 11.5h-2V6h11v5.5h-2"/><path d="M4.5 9.5h7v4h-7z"/>',
    # 侧栏和更新面板（12-28）
    "side": '<rect x="2" y="3" width="12" height="10" rx="2"/><path d="M6.5 3v10"/>',
    "wave": '<path d="M2 5.5c1.5-1.4 2.5-1.4 4 0s2.5 1.4 4 0 2.5-1.4 4 0M2 10c1.5-1.4 2.5-1.4 4 0s2.5 1.4 4 0 2.5-1.4 4 0"/>',
    "fish": '<path d="M13.8 8C12 5 8 4 5 8c3 4 7 3 8.8 0zM5 8 2.2 5.4v5.2z"/><path d="M11 7.4v.1"/>',   # 收起 / 放出侧栏的小鱼（12-29）；收起时样式表加一道斜杠
    # 「怎么看」导览（12-09；手机底栏的「更多」随分四块去掉）
    "help": '<circle cx="8" cy="8" r="6"/><path d="M6.2 6.3a1.9 1.9 0 0 1 3.7.5c0 1.3-1.9 1.6-1.9 2.8"/><path d="M8 11.4v.1"/>',
}

# 趋势方向形状（实心），与颜色一起表达档位，保证不只靠颜色；播放、停止也是实心
_SOLID = {
    "play": '<path d="M5 3.4v9.2a.6.6 0 0 0 .92.5l7.1-4.6a.6.6 0 0 0 0-1L5.92 2.9A.6.6 0 0 0 5 3.4z"/>',
    "stop": '<rect x="4" y="4" width="8" height="8" rx="1.4"/>',
    "t-up": '<path d="M8 3.5l5 8.5H3z"/>',
    "t-flat": '<rect x="2.5" y="6.8" width="11" height="2.4" rx="1.2"/>',
    "t-down": '<path d="M8 12.5l5-8.5H3z"/>',
}


def sprite() -> str:
    syms = [f'<symbol id="i-{k}" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" '
            f'stroke-linecap="round" stroke-linejoin="round">{v}</symbol>' for k, v in _PATHS.items()]
    syms += [f'<symbol id="i-{k}" viewBox="0 0 16 16" fill="currentColor">{v}</symbol>' for k, v in _SOLID.items()]
    return f'<svg class="sprite" aria-hidden="true" focusable="false" width="0" height="0">{"".join(syms)}</svg>'


def icon(name: str, cls: str = "ic") -> str:
    return f'<svg class="{cls}" aria-hidden="true" focusable="false"><use href="#i-{name}"/></svg>'


TREND_GLYPH = {2: "t-up", 1: "t-flat", 0: "t-down"}


def trend_mark(lvl: int) -> str:
    """趋势档：形状 + 颜色（class tc-0/1/2）。"""
    return f'<svg class="ic tg tc-{lvl}" aria-hidden="true" focusable="false"><use href="#i-{TREND_GLYPH[lvl]}"/></svg>'
