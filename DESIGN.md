---
name: A股全市场状态 · 冰蓝荧光研究台
description: 深色、高密度的单页研究台，把 v3.1 方案在截止日的状态、子指标、确认条件、历史验证和三级指标库如实摊开；冰蓝标位置和选中，荧光黄只给需要注意的读数（用户 2026-12-08 定）。
colors:
  ground-navy: "#05101a"
  sunken-navy: "#071420"
  panel-navy: "#0a1a28"
  raised-navy: "#0f2233"
  hover-navy: "#132a3e"
  pressed-navy: "#18324a"
  hairline: "#16304a"
  hairline-strong: "#22425f"
  track-navy: "#10263a"
  band-gray: "#5d7a92"
  ice-ink: "#e0f2fe"
  quiet-ink: "#a9c3d6"
  faint-ink: "#7f9bb1"
  ice-blue: "#38bdf8"
  fluoro-yellow: "#f5ff3a"
  fluoro-ink: "#05101a"
  l1-trend-cyan: "#0aa5c8"
  l1-breadth-indigo: "#7357e0"
  l1-vol-teal: "#14a394"
  l1-liquidity-blue: "#3d5ce6"
  l1-valuation-sky: "#43a3de"
  l1-style-violet: "#9b5de5"
  l1-oversold-orange: "#e06d1f"
  l1-national-magenta: "#c0397d"
  l1-right-orchid: "#c868e4"
  trend-down-blue: "#3a86e3"
  trend-flat-gray: "#5f6670"
  trend-up-gold: "#b98a1c"
  temp-low-violet: "#6a60d6"
  temp-mid-violet: "#968cf4"
  temp-high-lilac: "#c9c2ff"
  return-up-red: "#f0645f"
  return-down-green: "#3fb37a"
  warning-amber: "#e2a336"
typography:
  state-title:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.35
  view-title:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 1.25rem
    fontWeight: 600
    lineHeight: 1.3
  reading:
    fontFamily: "Oxanium, system-ui, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.2
    fontFeature: "tnum"
  card-reading:
    fontFamily: "Oxanium, system-ui, sans-serif"
    fontSize: 1.25rem
    fontWeight: 600
    lineHeight: 1.2
  section-title:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"
    fontSize: 0.8125rem
    fontWeight: 600
  body:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.6
    fontFeature: "tnum"
  prose:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"
    fontSize: 0.8125rem
    fontWeight: 400
    lineHeight: 1.7
  label:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"
    fontSize: 0.75rem
    fontWeight: 400
    lineHeight: 1.6
  micro:
    fontFamily: "Oxanium, system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"
    fontSize: 0.6875rem
    fontWeight: 400
    lineHeight: 1.45
rounded:
  xs: 2px
  sm: 4px
  md: 6px
  pill: 999px
spacing:
  "0": 2px
  "1": 4px
  "2": 8px
  "3": 12px
  "4": 16px
  "5": 24px
  "6": 32px
  "7": 48px
  "8": 64px
components:
  nav-link:
    backgroundColor: transparent
    textColor: "{colors.quiet-ink}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: 8px
    height: 36px
  nav-link-current:
    backgroundColor: "ice-blue 8%"
    textColor: "{colors.ice-ink}"
    indicator: "3px ice-blue bar with glow, slides between links"
    rounded: "{rounded.sm}"
  segment-tab:
    backgroundColor: transparent
    textColor: "{colors.quiet-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: 4px 12px
  segment-tab-selected:
    backgroundColor: "ice-blue 15%"
    textColor: "{colors.ice-blue}"
    shadow: "glow-1"
  pill-confirmed:
    backgroundColor: "{colors.ice-ink}"
    textColor: "{colors.ground-navy}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: 0 8px 0 4px
    height: 20px
  pill-unconfirmed:
    backgroundColor: transparent
    textColor: "{colors.ice-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: 0 8px 0 4px
    height: 20px
  tier-hot:
    backgroundColor: "{colors.fluoro-yellow}"
    textColor: "{colors.fluoro-ink}"
    shadow: "glow-hot"
  pane:
    backgroundColor: "{colors.panel-navy}"
    textColor: "{colors.ice-ink}"
    rounded: "{rounded.md}"
    padding: 12px 16px 16px
  matrix-cell:
    backgroundColor: "{colors.panel-navy}"
    textColor: "{colors.ice-ink}"
    padding: 12px
  matrix-cell-selected:
    backgroundColor: "ice-blue 7%"
    ring: "inset 2px ice-blue + glow"
  lib-card:
    backgroundColor: "{colors.panel-navy}"
    border: "1px {colors.hairline}"
    rounded: "{rounded.md}"
  lib-card-hot:
    border: "1px {colors.fluoro-yellow}"
    shadow: "glow-hot"
  lib-group:
    border: "1px l1 35% + 4px l1 left bar"
    backgroundColor: "l1 4% over sunken"
    rounded: "{rounded.md}"
  table-head:
    backgroundColor: "{colors.sunken-navy}"
    textColor: "{colors.faint-ink}"
    typography: "{typography.label}"
    padding: 8px 12px
---

# Design System: A股全市场状态 · 冰蓝荧光研究台

（2026-12-08 按用户要求整份重写：原「安静的研究工作台 / 灰阶仪器机箱」风格作废，换成冰蓝·荧光黄的科技风。数据口径、编码含义、版面结构和全部文字内容不变。）

## Overview

**Creative North Star: "夜间的仪器台"**

深海军蓝的台面上画着一层很淡的冰蓝网格，刻度、读数和光标是冰蓝的；整页只有真正需要注意的读数才亮起荧光黄。研究员在大屏上看截止日的 A 股处在 3×3 网格的哪一格，再一路下钻到子指标、确认条件、历史验证、超跌分级和 153 个三级指标。版面仍然密、可追溯：每一个数字都来自模型输出，每一个结论都能点开看到公式、阈值和缺数据处理。

层级靠排版、细线和亮度建立。发光是信号，不是装饰：冰蓝的外晕只给「你在这里 / 你选了这个」，荧光黄的外晕只给「这一项到了极端」。静止的页面没有循环动画，数字加载即终值。

这个系统明确拒绝：行情终端式的满屏闪烁和跑马灯、营销式 hero 区、玻璃拟态和模糊滤镜、紫蓝渐变大色块、bento 网格、卡片套卡片、3D 倾斜，以及任何把「未确认」的状态写成已确认语义名的做法。

**Key Characteristics:**
- 界面色只有两种意思：**冰蓝** = 位置、选中、可点（当前页、焦点环、选中格、截止日所在格、十字线）；**荧光黄** = 需要注意（08 页的极端档、07 页今天所在的超跌级别）。
- 数据编码沿用原来的五套语义色：趋势档、温度档、收益涨跌、缺失、预警；每种含义都有颜色以外的第二编码（▲ ▬ ▼、1 / 2 / 3 格刻度、实心勾 / 空心叉 / 虚线圈、斜纹、三角图标）。
- 数字和西文用开源字体 Oxanium（放在仓库里同源加载），中文用系统字体。
- 高密度：数据区 11–14px，说明文字桌面 13px、手机 16px。
- 一次性快照：每个视图头部都写数据截止日，界面一律说「截止日」，不说「今日」。
- 渐进增强：生成时画好的静态图和表格是底；脚本和图表库（Apache ECharts，同源加载）就绪后才换成可交互的图。没开脚本时各视图依次全部显示，仍然完整可读。

## Colors

冰蓝调的深底做面，界面色两种（冰蓝、荧光黄），数据色按「发散的趋势、有序的温度、A 股的涨跌」三条逻辑各自成组，08 页另有 9 个一级指标的分组色。全部写在 `docs/style.css` 顶部的 `:root`，组件里不写色值（有测试守着）。

### 界面色

- **冰蓝** (#38bdf8)：`--main`，对面板 8.2 : 1。焦点环（`--accent`）、侧栏当前页的竖条和图标、选中的分段按钮和矩阵格、截止日所在格、表头下沿和悬停行的行首线、提示框边、图上的十字线。派生令牌：`--main-soft`（15%，选中态的底）、`--main-line`（45% 混进强细线，描边）、`--select`（30%，文字选区）、`--grid`（4%，背景网格）。
- **荧光黄** (#f5ff3a)：`--hot`，对面板 16.2 : 1。只给需要注意的读数：08 页分位 ≤ 5% 或 ≥ 95% 且这一档事件 ≥ 3 次的卡片（边框、外晕、档位标签、读数的字晕、分位地图里的竖条），以及 07 页今天所在的超跌级别（1–3 级的级别徽标、框架对照表里今天那一行；0 级和 x 对照表的「现行」行不发光）。黄底上的字用 **荧光底墨** `--hot-ink`（#05101a，17.6 : 1）。
- 实心浅色底（冰白墨）仍然只表示「已确认 / 已触发 / 满足」，含义不变。

### 08 三级指标的分组色（`--l1-1` … `--l1-9`，按 P0-1 的顺序）

| 顺序 | 一级 | 色值 |
|---|---|---|
| 1 | 趋势维度 | #0aa5c8 青 |
| 2 | 广度维度 | #7357e0 靛紫 |
| 3 | 波动维度 | #14a394 青绿 |
| 4 | 量能与流动性维度 | #3d5ce6 蓝 |
| 5 | 估值维度 | #43a3de 天蓝 |
| 6 | 风格与内部结构 | #9b5de5 紫 |
| 7 | 超跌确认 | #e06d1f 橙 |
| 8 | 国家队资金 | #c0397d 洋红 |
| 9 | 右侧确认 | #c868e4 粉紫 |

- 市场状态的 6 个偏冷、超跌反弹的 3 个偏暖；不用正红、正绿、荧光黄。
- dataviz 的 `validate_palette.js` 在 `--surface` 和 `--sunken` 上都校验通过：相邻两色色盲下 ΔE ≥ 9.6、正常视力 ≥ 16.3，对面 ≥ 3 : 1。只有相邻的两个一级会挨着出现，所以只要求相邻两色分得开。
- 只用在 08 页的组框、竖条、一级标题前的色块、大纲圆点、分位地图下沿和卡片左上角的角标上，不用在文字上；一级名称一律写出来，颜色不单独承担含义。生成器按 P0-1 里第一次出现的顺序给一级编号（`lib_view.l1_index`），写成 `style="--l1:var(--l1-N)"`。

### 趋势档（发散，两端有色相，中点中性灰）

- **下行蓝** (#3a86e3)、**走平灰** (#5f6670，文字用次墨)、**上行金** (#b98a1c)。对新面板 4.8 / 3.0 / 5.6 : 1。色值沿用改版前。

### 温度档（单一紫色相，暗 → 亮）

- **低温紫** (#6a60d6)、**常温紫** (#968cf4)、**高温淡紫** (#c9c2ff)：单色相、亮度单调，对面板和刻度轨道都 ≥ 3 : 1。

### 收益涨跌与状态色

- **涨红** (#f0645f)、**跌绿** (#3fb37a)：只用于收益数字和收益图形，红涨绿跌是 A 股习惯；对新面板 5.6 / 6.7 : 1。绿色盲下两者 ΔE 4.5，靠正负号作第二编码。
- **预警琥珀** (#e2a336)：只配三角图标出现。07 超跌分级的级别底色取它的三档浓度（`--ov1` 16%、`--ov2` 38%、`--ov3` 72%，定义在 `.doc.ovs` 上）。已知旧问题（只记下不改）：琥珀和上行金正常视力下 ΔE 只有 9.8，两者在 01 页会同屏。
- **缺失斜纹**：135° 淡墨斜纹 `--hatch`，配「未接入 / 无数据」文字。

### Neutral

- **地底海军蓝** (#05101a)：页面底色，上面铺 32px 一格的冰蓝 4% 网格（两道 1px 线性渐变，不用 `background-attachment: fixed`）。
- **下沉** (#071420)：侧栏、顶栏、表头、矩阵行列头、分段控件底、08 组框的底。
- **面板** (#0a1a28)：面板、指标格、矩阵格、08 卡片，是读数的「纸」。对比度都以它为基准。
- **抬升** (#0f2233)：浮层读数、提示框。
- **悬停** (#132a3e) / **按下** (#18324a)：交互的瞬时状态。
- **细线** (#16304a) / **强细线** (#22425f) / **轨道** (#10263a)。
- **档界灰** (#5d7a92)：图里的档界虚线，对面板 3.9 : 1。
- **冰白墨** (#e0f2fe) / **次墨** (#a9c3d6) / **淡墨** (#7f9bb1)：对面板 15.4 / 9.6 / 6.1 : 1；最低的一对是淡墨对按下底，4.53 : 1。

### 派生色（`color-mix()`）

半透明色和混合色不另写色值，一律用 `color-mix(in srgb, <令牌> N%, transparent 或另一个令牌)` 从上面的令牌现场混出来。改一个基础令牌，派生色跟着变。

- **写在 `:root` 的派生令牌**：`--main-soft`（冰蓝 15%）、`--main-line`（冰蓝 45% 混进强细线）、`--select`（冰蓝 30%）、`--grid`（冰蓝 4%）、`--guide` / `--guide-2` / `--tick`（冰白墨 13% / 32% / 35%）、`--hatch`（淡墨 30% 的斜纹）、`--glow-1`、`--glow-hot`、`--shadow`（黑 55%，唯一混黑的一处）。
- **组件里就地混的**（只用于这一处，不单立令牌）：
  - 08 分组色：组框边 35% 混进细线，组框底 4% 混进下沉，组头底 7%，一级标题下沿 55%；
  - 抽屉头部：冰蓝 5% 混进下沉；
  - 分位地图极端档的轨道底：荧光黄 32% 混进轨道（第二阶段 F2）；
  - 07 级别底色：琥珀 16% / 38% / 72%。
- **Canvas 上**（ECharts）不认 `color-mix()`：`charts.js` 和 `lib.js` 各有一个 `alpha(hex, a)`，读令牌的十六进制值再加透明度，脚本里不写色值。

### Named Rules

**两种界面色规则。** 冰蓝只表示位置、选中、可点；荧光黄只表示需要注意。不拿冰蓝表示涨跌或档位，不拿荧光黄做装饰。

**只有需要注意的发荧光黄规则。** 全站发荧光黄的只有 08 极端档和 07 今天的超跌级别（1–3 级）。样本少的极端档（事件 < 3 次）是虚线框，不发光。

**一种含义一套色规则。** 趋势色不拿去表示收益，温度紫不拿去做强调，涨红不拿去做预警，分组色不拿去表示读数高低。

**不单靠颜色规则。** 每种着色的含义都同时有形状或文字。强制颜色模式下，所有发光、光斑、分组色和角线去掉，极端档改用 2px `CanvasText` 边框，组框用系统色描边；原本用背景色画的确认点、刻度、份额条和格线改用 `CanvasText` / `GrayText`。

## Typography

**字体：**
- **Oxanium**（SIL OFL 1.1，npm 包 `@fontsource-variable/oxanium` 5.3.1 的拉丁子集，可变字重 200–800，14 KB）放在 `docs/vendor/fonts/`，协议文件 `LICENSE-oxanium.txt` 同目录，文件名带版本号。`@font-face` 的 `unicode-range` 只含 ASCII 和几个常用符号（不换行空格、°、±、·、×、–、−），所以西文和数字走 Oxanium，中文自动落到系统字体（苹方 → 冬青黑 → 微软雅黑 → 思源黑体）。≥ ≤ 这两个符号字体里没有，也落到系统字体。
- `font-display: swap`，`<head>` 里预加载；版面不依赖它的字宽，字体晚到不引起跳动（CLS 实测 0）。
- 0–9 十个数字字宽相同（都是 578），本身就是等宽数字；全页另开 `font-variant-numeric: tabular-nums`，数值列右对齐。
- **公式**（`.fx`：08 卡片里展开的「公式」、抽屉「公式与口径」里的公式）用系统等宽字体栈 `ui-monospace, "SF Mono", Consolas, monospace`，12px、冰白墨、长公式按字断行。只这一处用等宽字体，所以不单立令牌；公式里的中文落到系统字体。
- 不加载外部字体，不走 CDN。

**性格：** 像仪器面板上的数码铭牌：数字和编号方正、带一点切角，中文保持系统黑体的规整。层级靠字号、字重和墨色深浅。

### Hierarchy

字号是 8 级 rem 阶梯：11 / 12 / 13 / 14 / 16 / 20 / 24 / 28 px（`--fs-2xs` … `--fs-3xl`）。

- **状态标题**（600，24px）：总览状态条里的「⑨ 下行·高温」，整页的视觉焦点。手机上 20px。
- **视图标题**（600，20px）：每个视图头部，前面带 01–09 编号。
- **读数**（600，24px，等宽数字）：总览四格读数。读数旁边总有刻度条和档界。
- **卡片读数**（600，20px）：08 卡片上的 `.lc-v`。
- **小标题**（600，13px）：面板和区块标题；08 的一级标题行、二级组头。
- **正文 / 数据**（400，14px，行高 1.6）。
- **说明文字**（400，13px；≤ 700px 时 16px）：行长不超过 40 个汉字（`--measure`），成段的说明行高 1.7。
- **标签**（400，12px）、**微字**（400，11px）：只用于贴着数据的标注。

### Named Rules

**等宽数字规则。** 所有数字一律等宽，列内右对齐，负号用 U+2212（−），数字和中文单位之间用不换行空格。

**中文排版规则。** 中文标题不加字距；成段的中文说明开 `text-autospace: normal` 和 `line-break: strict`；数学记号用 `<var>` 加上下标。

**说明有底线规则。** 说明性文字桌面不小于 13px、手机不小于 16px；11px 只给贴着数据的标注。

## Layout

**桌面（> 960px）：** 左侧 232px 固定导航栏（下沉底，与主区之间一条冰蓝 20% 的细线），主区最宽 1360px、居中。01–04 是研判，05–06 是验证与方法，07 超跌分级和 08 三级指标一组，09 低频信号单独一组，导航里用细线隔开。

**节奏：** 间距只取 2 / 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64（`--sp-0` … `--sp-8`）。同一组内 8–12，组与组之间 16–24，视图之间 64。

**总览：** 状态条 → 四格读数（细线分隔的一整条）→ 三栏：状态平面或状态轨迹、迷你矩阵、预警与确认条件摘要。状态条和四格读数的外框切掉右上、左下两个 10px 的角（见 Shapes）。1280×800 下一屏放下。

**状态矩阵：** 左边 3×3 网格，右边 392px 详情栏随滚动吸附。

**08 三级指标：** 两层分组（用户 2026-12-08 要求：二级之间要分得开）。
- 一级块（`.lb-l1`）纵向排列，块间 32px。每块开头一行一级标题：一级色方块 + 一级名称 + 个数，下沿一条一级色 55% 的细线。
- 每个二级是一个独立的框（`.lb-g`），组与组之间 24px：1px 边框（一级色 35% 混进细线）、左边 4px 一级色竖条、底色是一级色 4% 混进下沉。组头（编号、名称、个数，框架备注在第二行）横跨整行，吸在工具条下面（`top: var(--lb-th)`，工具条高度由 `lib.js` 量出来写上；手机上工具条不吸顶，组头吸在 0）。
- 每个框里有自己的卡片网格 `repeat(auto-fill, minmax(232px, 1fr))`，紧凑模式 196px，手机 160px。行末留白在框里，看得出这一组到此为止。
- 筛选时组头个数写成「3 / 6 个」，不筛选时恢复原文字；一个组都不剩的一级块整块藏起。

**断点：**
- ≤ 1200px：三栏收窄。
- ≤ 1100px：四格读数改两列；预警栏提到最前；矩阵详情改到网格下方。
- ≤ 960px：导航栏换成顶栏 + 底部标签栏（触控区 52px，留出安全区；当前项冰蓝字、冰蓝 15% 底、顶边一条冰蓝线）。
- ≤ 700px：各区单列；共用坐标行改成两行式；时间线默认近 250 日；08 组框竖条 3px。

**底线：** 任何宽度都不能出现整页横向滚动。宽表和时间线只在自己的容器里横滑。

**锚点与焦点：** 全局 `scroll-padding-top` 16px；04 打开时 64px，让出吸顶的分段导航。08 的卡片用方向键移过去或滚到时，停在吸顶的工具条和组头下面：`scroll-margin-top` = 工具条高 `--lb-th` + 最高组头高 `--lb-ghh` + 8px，两个高度都由 `lib.js` 用 `ResizeObserver` 量出来；手机上工具条不吸顶，只算组头。08 目录吸在工具条下 8px，最大高度也按 `--lb-th` 算（第二阶段 F4）。下钻到分区后焦点跟到落点。链接里的位置不存在时落到总览。离开前把滚动位置记进 `history.state`，后退时回到原处。

**视图切换与页内查找：** 当前视图之外的视图用 `hidden="until-found"` 收起，页内查找仍能搜到。带锚点打开时不会先闪一下总览。

## Elevation & Depth

深度靠色阶表达：地底 → 下沉 → 面板 → 抬升，越往上越亮；面板之间用 1px 细线分开。发光是第二套深度语言，只有两种。

### Glow Vocabulary

- **冰蓝晕 `--glow-1`**（1px 冰蓝 60% 描边 + 12px 冰蓝 30% 外晕）：截止日卡片、侧栏当前页竖条、选中的分段按钮和过滤按钮、迷你矩阵的截止日格。
- **荧光晕 `--glow-hot`**（1px 荧光黄描边 + 14px 42% + 32px 16% 两层外晕）：08 极端档卡片和档位标签、分位地图的极端竖条、07 今天的超跌级别徽标；07 框架对照表里今天那一行用 1px 荧光黄描边加 14px 外晕。
- **选中内晕**：矩阵选中格 = 冰蓝 7% 底 + 2px 冰蓝内描边 + 18px 冰蓝内晕。
- **悬停外晕**：08 卡片自带一个 `::after` 层，画好一级色（极端档是荧光黄）的描边和外晕，平时透明，悬停或键盘聚焦时只把透明度从 0 渐到 1；不对 `box-shadow` 本身做动画。
- **浮层阴影** `--shadow`（0 8px 24px 黑 55%）：只给浮在内容上方的东西（吸顶的分段导航、提示框、定义框）。提示框另加冰蓝细边和一圈淡冰蓝外晕；不用模糊滤镜。
- **图上的发光**：时间线的加权全A、08 抽屉里的读数线，浅色线芯加 8px 冰蓝外晕，线下一块从 18% 渐隐到 0 的冰蓝面积；别的线不发光（Canvas 上 `shadowBlur` 很耗时，只给主线）。
- **层级**只用五档（`--z-raise` 1、`--z-tip` 4、`--z-sticky` 5、`--z-bar` 10、`--z-skip` 20）。08 组头是 `--z-tip`：高于悬停时提一层的卡片，低于工具条。

### Named Rules

**发光有意思规则。** 冰蓝晕 = 位置或选中；荧光晕 = 需要注意。不为好看而发光，不发光的地方保持暗。

## Shapes

圆角四级（`--r-xs` … `--r-pill`）：2px 给数据图形的端头和切角面板的其余两个角；4px 给控件、限定标签和焦点环；6px 给面板、卡片、组框和表格容器；999px 给状态标签、位置标记和刻度轨道。

- **切角**（`.cut`，参考 augmented-ui 的做法，自己写）：01 页状态条和四格读数的外框用 `clip-path` 切掉右上、左下两个 10px 的角，切口处由 `::before` / `::after` 画一段冰蓝斜线。切角会裁掉焦点框和外发光，所以只用在不可聚焦的面板外框上。
- **角标**：08 卡片左上角 10px 的一级色角标（两条边）。
- **证据星**（`.pips`）：6 × 6px 的小方块，间隔 2px，圆角 1px（比 `--r-xs` 的 2px 小：6px 的方块倒 2px 角就接近圆点，读不出是「格」）。不亮的只有一圈 1px 淡墨内描边，亮的是实心冰蓝。这是几何尺寸，属于「图形的几何尺寸除外」，不进令牌。
- 实线：分隔和轴线；虚线：档界、退出线、「未确认」、样本少、口径待确认；1px 格间线：矩阵、四格读数、验证统计。

### Named Rules

**虚线即未定规则。** 虚线表示「尚未成立或须保留看待」。已确认的东西用实心。

## Motion

时长四档（`--dur-0` 70ms 按下、`--dur-1` 110ms 悬停、`--dur-2` 150ms 展开和视图淡入、`--dur-3` 240ms 面板），缓动 `--ease`；只给卡片放大的回弹缓动 `--ease-spring: cubic-bezier(.34, 1.56, .64, 1)`。

- **08 卡片悬停或键盘聚焦**：放大 1.04 倍、上移 2px、提一层，只动 `transform`；外圈泛光只渐变透明度。按下缩到 0.98。
- **光斑**（参考 Magic UI 的 Magic Card，自己写）：一层 `radial-gradient(220px circle at var(--mx) var(--my), 冰蓝 12%, transparent 70%)` 跟着指针走；`lib.js` 在网格上挂一个 `pointermove`（只认鼠标和触控笔），用 `requestAnimationFrame` 每帧最多写一次；指针离开时清掉。只在 `(hover: hover) and (pointer: fine)` 且没开减弱动效时挂监听。
- **侧栏当前页竖条**：`.nav` 上唯一的一个伪元素，换页时 `app.js` 写 `--nav-y / --nav-h`，竖条用 `transform` 滑过去（240ms）；首次定位不放动画。没开脚本时当前链接自带一条内描边竖条。
- **打开 08 详情**：支持 `document.startViewTransition` 时，被点的卡片「变成」抽屉头部（临时给两者同一个 `view-transition-name`，240ms）；不支持就直接打开。抽屉内容是异步加载的，过渡只管头部。
- **目录跳转**：点目录里的二级跳过去后，那一组的框亮一圈冰蓝，600ms，只一次。
- **抽屉骨架条**：加载时一道从左到右的微光，内容一到就停。
- **按下**：分段按钮、过滤按钮、清除、图例开关 `scale(.97)`，70ms。
- **不做**：数字滚动增长、循环动画、跑马灯、3D 倾斜（读数会跟着斜）、随滚动重排的效果、平滑滚动（会影响视图切换时的回到顶部）。
- **减弱动效**（`prefers-reduced-motion: reduce`）：放大、上移、光斑、竖条滑动、闪框、微光、视图过渡全部不做，只留静态的描边和极端档的发光。
- **性能**：只动 `transform` 和 `opacity`，指针事件节流到每帧一次；验收时悬停扫过 50 张卡片、滚动 08 整页没有超过 50ms 的长任务，CLS < 0.1。

## Components

### 状态标签（Pill）
- **已确认**：冰白墨底、地底海军蓝字、600 字重，配实心勾图标；圆角 999px，高 20px。
- **未确认**：透明底、1px 次墨虚线框，配虚线圈图标。
- **无数据 / 未接入**：淡墨虚线框 + 缺失斜纹底。
- **位置标记**：`截止日`、`截止日属此组`。透明底、1px 冰蓝描边、999px 圆角。截止日未确认时描边改成虚线，写作 `截止日 · 未确认`。
- **限定标签**：透明底、1px 淡墨虚线框、4px 圆角、11px 次墨字（`须确认`、`样本少`、`前后段反向`、`口径待确认`）。

### 面板与容器
- **面板**：面板底、1px 细线、6px 圆角、内边距 12 / 16 / 16px。
- **格组**：四格读数、验证统计、矩阵用「1px 间隙露出细线色」切格。
- **解读须知**：整圈强细线框 + 左上信息图标。

### 导航
- **侧栏链接**：次墨文字，左侧 16px 图标和两位编号；悬停变悬停底；当前页冰蓝 8% 底 + 冰蓝细内描边，图标和编号冰蓝，左边那根滑动的冰蓝竖条带冰蓝晕，`aria-current="page"`。
- **截止日卡片**（`.nowchip`）：冰蓝细边加冰蓝晕。它是「现在在哪一格」，属于位置，不用荧光黄。「已确认」小标签仍是实心浅色底。
- **手机标签栏**：底部固定，当前项冰蓝字、冰蓝 15% 底、顶边 2px 冰蓝线。
- **分段控件**：下沉底、1px 强细线外框；选中项冰蓝 15% 底、冰蓝字、冰蓝晕。04 的分段链接吸顶，当前分区冰蓝。

### 状态矩阵（招牌组件）
3×3 单选网格，`role="radiogroup"`，内容和交互同改版前。悬停：格子内部提亮、外框亮一圈冰蓝细线（格子不放大，放大会盖住相邻格的数字）；选中格冰蓝 7% 底 + 2px 冰蓝内描边 + 冰蓝内晕。截止日标记冰蓝描边。指标切换（历史占比 / 20 日后均值 / 20 日胜率 / 5 日后均值）的着色仍是红正绿负。

### 刻度条、状态轨迹、近 20 日确认条、情绪来源行、迷你走势线、术语定义框、事件对照格、共用坐标行、条件清单
画法和含义与改版前相同，颜色随令牌换成新底色上的对应值；刻度游标用面板色描一圈，压在档区色上也看得清。状态平面里截止日那一格冰蓝描边加外晕，未确认时仍用虚线。

### 08 三级指标卡片
- **静止**：面板底、1px 细线、6px 圆角；左上角一级色角标；读数 20px Oxanium；编号、分位、日期标签也用 Oxanium。分位刻度尺两端 5% 的极端区轨道冰蓝 15%，游标冰蓝；证据星亮的几颗冰蓝。
- **极端档**（`.lc.is-hot`）：荧光黄边框 + 荧光晕；档位标签荧光黄实心底、荧光底墨字；读数加一层荧光黄字晕，字色仍是冰白墨；分位地图里对应的竖条荧光黄。样本少的 `.tier-thin` 仍是虚线框，不发光。极端档悬停时外晕仍是荧光黄。
- **悬停 / 聚焦 / 按下**：见 Motion。触屏（`hover: none`）没有放大和光斑，只有按下反馈。
- **分位地图**：每组竖条下面一条一级色细线；悬停一根竖条时同组其他竖条变淡、细线变亮；原有的 `title` 提示保留。极端档的竖条整根轨道铺一层荧光黄 32% 混色底，实心部分仍按分位高度画荧光黄：低端极端档（实心很短）和高端极端档一样认得出来（第二阶段 F2，复核 A1）；图例同步。
- **大纲**：一级前一个一级色圆点；当前所在的二级冰蓝。
- **抽屉**：右侧滑出（240ms）；左边一条冰蓝细边加外晕；头部冰蓝 5% 底；读数图的主线发光（见 Elevation）。宽度 `--ldr-w` = min(600px, max(440px, 38vw))。按窗口宽度分两种（第二阶段 F1）：
  - **≥ 1200px 并排**：08 页整体让出抽屉的宽度，工具条、分位地图、卡片都不被盖；1200–1599px 时页内改单栏、收起目录。抽屉是非模态的侧栏，Tab 照常走完页面。让位直接生效，不做 margin 过渡（过渡期间每帧重排整页）。
  - **< 1200px 盖在内容上**（≤ 960px 占满整个宽度，底部让出标签栏）：被盖住的部分（08 页其余各块、手机顶栏、「跳到正文」链接）设 `inert`，并用 `filter: brightness(.45) saturate(.7)` 压暗（不用透明度：吸顶工具条半透明会透出底下的卡片）；点压暗处关闭。侧栏和底部标签栏没被盖，照常可用，所以 `aria-modal` 保持 `"false"`。
  - 两种都是：打开时焦点移到标题；Esc 关闭后先解除 `inert`，焦点回到原卡片；窗口宽度跨过 1200px 时即时切换，焦点若落在被盖住的地方就移回抽屉。

### 07 超跌分级
样式类名都用 `ovs-` 前缀。级别底色是 `--warn` 的三档浓度，一级最淡、三级最浓；级别同时用数字徽标和文字写出。今天所在的级别是 1–3 级时，级别徽标和框架对照表里今天那一行加荧光黄外晕（框架表现有的行底色和 3px 琥珀竖条保留）；徽标的边框也是荧光黄，不叠琥珀边框（同 08 的 `.lc.is-hot`）；0 级不加；x 对照表里「现行」那一行是现行门槛，不是今天的级别，也不加。

「放在历史上看」的图分上下两个面板（上：中证全指，对数刻度；下：每天进入所选极端分位的指标个数），两个面板之间有一条分隔线，各自的左上角写面板名（文字描一圈台面色），左侧刻度分属两个面板。开脚本后整张图是 `role="slider"`（同 03 页时间线）：值文本就是图下那行读数，← → / ↑ ↓ 逐日、Shift 或 PageUp / PageDown 每次 20 日、Home / End 到两头；窄屏需要横滑时，键盘移到的那一天自动滚进可见范围。指针移动按帧合并，图的屏幕位置只在进入图、横滑、改窗口大小后重新量。不开脚本时它是一张带文字说明的图（`role="group"`）。

### 时间线（交互图）
一张图、四个面板共用一条时间轴，`role="slider"`，内容、读数、固定、区间、事件跳转、键盘、图例、播报、地址栏、文字摘要的行为都同改版前。改版后的画法：加权全A 浅色线芯加冰蓝外晕、线下冰蓝渐隐面积；等权全A 仍是次墨虚线、不加面积；十字线冰蓝；区间滑块的选区冰蓝 8%，拖柄悬停冰蓝；坐标标签的边是冰蓝。趋势分、温度分面板不加发光，靠档位底色表达。

### 时间线（静态图，退路）
不开脚本、图表库加载失败、强制颜色模式或 `?static=1` 时用它，行为同改版前。

### 交互图表（通则）
- 图表库是 Apache ECharts 6.1.0 的 common 包，放在 `docs/vendor/`，同源加载，只在进到有交互图的视图时才加载。
- 颜色、字体全部读 `style.css` 的令牌；Canvas 不认 `color-mix()`，所以 `charts.js` 和 `lib.js` 各有一个 `alpha(hex, a)` 把令牌色加透明度，脚本里不写色值。
- 提示框：实色抬升底、冰蓝 45% 细边、一圈淡冰蓝外晕、6px 圆角，不用模糊滤镜（参考 Tremor 的暗色提示框）。
- 画的数只来自模型输出和评估结果，不另算口径；不放加载动画和入场动画。
- 第二编码：实心 = 后段 / 经确认 / 全段，空心 = 前段 / 未确认；样本少 = 淡色虚线框；两条线用实线和虚线区分。

### 表格
放在可横滑的 `.tw` 容器里，首列吸附；表头下沉底、12px 淡墨字、下沿一条冰蓝 30% 的线；悬停整行变悬停底、行首一条 2px 冰蓝竖线；数值列右对齐。

### 交互状态（所有控件）
- **悬停**：背景亮一级，110ms；可点的描边变冰蓝。
- **按下**：缩到 0.97（卡片 0.98），70ms。
- **选中**：冰蓝 15% 底 + 冰蓝字 + 冰蓝晕。
- **焦点**：2px 冰蓝焦点环，外偏 2px；矩阵格内偏 6px。

## Do's and Don'ts

### Do:
- **Do** 所有字号、间距、圆角、颜色、发光、动效都取 `docs/style.css` 顶部 `:root` 的令牌；组件里不写色值（唯一例外：09 页图片外框的白底，因为图本身是白底的 matplotlib 输出）。
- **Do** 冰蓝只给位置、选中、可点；荧光黄只给需要注意的读数。
- **Do** 发光只用两种令牌（`--glow-1`、`--glow-hot`）；悬停时只渐变透明度。
- **Do** 语义名只在模型确认或 override 时当作状态显示；未确认时写「下行·高温（未确认）」。
- **Do** 实心浅色底只给「已确认 / 已触发 / 满足」；位置标记和限定标签一律只描边。
- **Do** 数字、档位、确认与否、条件结论一律取模型输出和评估结果；档界、阈值等写进文字的数字也从参数取。
- **Do** 每个视图头部写「数据截至 YYYY-MM-DD · 一次性快照，不自动更新」。
- **Do** 收益用红涨绿跌（涨红 #f0645f / 跌绿 #3fb37a）。
- **Do** 改界面只改 `mstate/site/`、`docs/style.css`、`docs/app.js`、`docs/charts.js`、`docs/lib.js`；`docs/index.html`、`docs/chart-data.js`、`docs/lib/` 只由生成器产出；`docs/vendor/` 里的图表库和字体不改（有校验和测试）。
- **Do** 每个新动效都有减弱动效和强制颜色模式下的退路。

### Don't:
- **Don't** 把「下行·高温（未确认）」写成「恐慌出清」。
- **Don't** 用单侧色条表达档位或强调。单侧色条只用在两种地方：表示位置（侧栏当前页的竖条、08 目录当前项和表格悬停行的 2px 行首线）和表示分组（08 组框的左竖条，配整圈边框和一级名称）。
- **Don't** 让非极端的东西发荧光黄，或给静止的页面加循环动画、跑马灯、数字滚动。
- **Don't** 卡片套卡片、bento 网格、玻璃拟态和模糊滤镜、紫蓝渐变大色块、营销式 hero 区、3D 倾斜。
- **Don't** 在标题上方放小字眉标（kicker / eyebrow）。已知例外：08 组头标题上方的「维度 · 一级」和抽屉头部标题上方的「维度 · 一级 · 二级」是初版就有的文字，换肤时按「文字一字不改」保留；复核 A3 认为组头吸顶时太厚、和一级标题重复，列为 P2 待改。
- **Don't** 只用颜色表达含义，也不用 emoji 或 ✓ ✗ ! 这类文字符号当图标；图标是 1.5px 描边的内联 SVG。
- **Don't** 加载外部字体或 CDN 资源；字体和图表库都放在仓库里同源加载。
- **Don't** 在图表脚本里写死色值，或让图上的数和表里的数不一致。
- **Don't** 让整页出现横向滚动。
