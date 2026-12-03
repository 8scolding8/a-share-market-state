---
name: A股全市场状态 · 研究工作台
description: 深色、高密度的单页研究工作台，把 v3.1 方案在截止日的状态、子指标、确认条件和历史验证如实摊开。
colors:
  ground-black: "#0d0f12"
  sunken-slate: "#101317"
  panel-slate: "#13161a"
  raised-slate: "#1a1e24"
  hover-slate: "#20252c"
  pressed-slate: "#272d35"
  hairline: "#252a31"
  hairline-strong: "#323943"
  track-slate: "#1f242b"
  band-gray: "#6b7380"
  paper-ink: "#e6e8eb"
  quiet-ink: "#aeb5bf"
  faint-ink: "#8b939e"
  trend-down-blue: "#3a86e3"
  trend-flat-gray: "#5f6670"
  trend-flat-text: "#aeb5bf"
  trend-up-gold: "#b98a1c"
  temp-low-violet: "#6a60d6"
  temp-mid-violet: "#968cf4"
  temp-high-lilac: "#c9c2ff"
  return-up-red: "#f0645f"
  return-down-green: "#3fb37a"
  warning-amber: "#e2a336"
typography:
  state-title:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: 0.03em
  view-title:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 1.25rem
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: 0.02em
  reading:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 1.5rem
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: 0.01em
    fontFeature: "tnum"
  section-title:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 0.8125rem
    fontWeight: 600
    letterSpacing: 0.02em
  body:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 0.875rem
    fontWeight: 400
    lineHeight: 1.6
    fontFeature: "tnum"
  prose:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 0.8125rem
    fontWeight: 400
    lineHeight: 1.6
  label:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
    fontSize: 0.75rem
    fontWeight: 400
    lineHeight: 1.6
  micro:
    fontFamily: "system-ui, -apple-system, PingFang SC, Hiragino Sans GB, Microsoft YaHei, Noto Sans CJK SC, Source Han Sans SC, sans-serif"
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
    backgroundColor: "{colors.raised-slate}"
    textColor: "{colors.paper-ink}"
    rounded: "{rounded.sm}"
  segment-tab:
    backgroundColor: transparent
    textColor: "{colors.quiet-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: 4px 12px
  segment-tab-selected:
    backgroundColor: "{colors.raised-slate}"
    textColor: "{colors.paper-ink}"
  pill-confirmed:
    backgroundColor: "{colors.paper-ink}"
    textColor: "{colors.ground-black}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: 0 8px 0 4px
    height: 20px
  pill-unconfirmed:
    backgroundColor: transparent
    textColor: "{colors.paper-ink}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: 0 8px 0 4px
    height: 20px
  tag-position:
    backgroundColor: transparent
    textColor: "{colors.paper-ink}"
    typography: "{typography.micro}"
    rounded: "{rounded.pill}"
    padding: 0 8px
    height: 17px
  tag-qualifier:
    backgroundColor: transparent
    textColor: "{colors.quiet-ink}"
    typography: "{typography.micro}"
    rounded: "{rounded.sm}"
    padding: 0 4px
    height: 18px
  pane:
    backgroundColor: "{colors.panel-slate}"
    textColor: "{colors.paper-ink}"
    rounded: "{rounded.md}"
    padding: 12px 16px 16px
  matrix-cell:
    backgroundColor: "{colors.panel-slate}"
    textColor: "{colors.paper-ink}"
    padding: 12px
  matrix-cell-selected:
    backgroundColor: "{colors.raised-slate}"
    textColor: "{colors.paper-ink}"
  table-head:
    backgroundColor: "{colors.sunken-slate}"
    textColor: "{colors.faint-ink}"
    typography: "{typography.label}"
    padding: 8px 12px
---

# Design System: A股全市场状态 · 研究工作台

## Overview

**Creative North Star: "仪器读数台"**

界面是一台灰色的仪器机箱，颜色只出现在读数上。研究员坐在桌前、用大屏细看截止日的 A 股处在 3×3 网格的哪一格，再一路下钻到子指标、确认条件和历史验证。所以版面密、安静、可追溯：每一个数字都来自模型输出，每一个结论都能点开看到它的公式、阈值和缺数据处理。

层级靠排版和细线建立，不靠卡片和装饰。整页只有一个视觉焦点：总览顶部的状态条（格号、中性名、是否确认）。其余区域都是读数：刻度条、共用坐标行、条件清单、时间线、表格。深色是为了长时间盯数时减少眩光，也让为数不多的数据色更容易读出来。

这个系统明确拒绝：行情终端式的满屏闪烁、营销式 hero 区、玻璃拟态、紫蓝渐变、bento 网格、卡片套卡片，以及任何把「未确认」的状态写成已确认语义名的做法。

**Key Characteristics:**
- 灰阶界面，五套语义色只表达数据：趋势档、温度档、收益涨跌、缺失、预警。
- 每种含义都有颜色以外的第二编码：▲ ▬ ▼、1 / 2 / 3 格刻度、实心勾 / 空心叉 / 虚线圈、斜纹、三角图标。
- 高密度：数据区 11–14px，说明文字桌面 13px、手机 16px。
- 一次性快照：每个视图头部都写数据截止日，不假装是实时监控；界面一律说「截止日」，不说「今日」。
- 没开脚本时六个视图依次全部显示，仍然完整可读。

## Colors

灰阶石板做底，数据色按「发散的趋势、有序的温度、A 股的涨跌」三条逻辑各自成组，互不借用。

### Primary

本系统没有品牌主色。`--accent` 就是 **纸白墨** (#e6e8eb)：焦点环、选中格的内描边、已确认标签的底色都用它。实心白底只表示「已确认 / 已触发 / 满足」，其他标签一律只描边。界面上最强的「颜色」是白，不是某个色相。

### Secondary：趋势档（发散，两端有色相，中点中性灰）

- **下行蓝** (#3a86e3)：趋势分下行档的图形，▼ 图标、发散条负段、状态平面上的下行区。对面板 4.92 : 1。
- **走平灰** (#5f6670)：走平档的图形，对面板 3.13 : 1。需要着色的走平文字改用 **走平文字灰** (#aeb5bf)。
- **上行金** (#b98a1c)：上行档的图形，▲ 图标、发散条正段。最早用橙色，和收益红色差太近（ΔE 8.1），改成金色。

### Tertiary：温度档（单一紫色相，暗 → 亮）

- **低温紫** (#6a60d6)、**常温紫** (#968cf4)、**高温淡紫** (#c9c2ff)：温度刻度 1 / 2 / 3 格、百分位条、时间线温度带。三阶单调变亮，对面板分别 3.68 / 6.35 / 10.92 : 1，对刻度轨道 `track-slate` 也都 ≥ 3 : 1。

### 收益涨跌与状态色

- **涨红** (#f0645f)、**跌绿** (#3fb37a)：只用于收益数字和收益图形，红涨绿跌是 A 股习惯（ui-ux-pro-max 默认绿涨红跌，按任务书保留 A 股习惯）。
- **预警琥珀** (#e2a336)：只配三角图标出现，不单独当文字色。
- **缺失斜纹**：135° 灰色斜纹 `repeating-linear-gradient(135deg, faint-ink 30% 0 1.5px, transparent 1.5px 6px)`，配「未接入 / 无数据」文字。

### Neutral

- **地底黑** (#0d0f12)：页面底色。
- **下沉石板** (#101317)：侧栏、顶栏、表头、矩阵行列头、分段控件底。
- **面板石板** (#13161a)：面板、指标格、矩阵格，是读数的「纸」。所有对比度都以它为基准。
- **抬升石板** (#1a1e24)：当前导航、选中的页签和矩阵格、浮层读数。
- **悬停石板** (#20252c) / **按下石板** (#272d35)：只用于交互的瞬时状态。
- **细线** (#252a31) / **强细线** (#323943)：分隔线 / 轴线、分段控件外框、虚线标签框。
- **轨道石板** (#1f242b)：刻度条和百分位条的空轨。
- **档界灰** (#6b7380)：图里的档界虚线，对面板 3.79 : 1。
- **纸白墨** (#e6e8eb) / **次墨** (#aeb5bf) / **淡墨** (#8b939e)：主文字 / 次文字 / 辅助文字，对面板 14.78 / 8.78 / 5.85 : 1。

### Named Rules

**灰阶机箱规则。** 界面本身（导航、面板、按钮、线）只用灰阶。出现色相的地方一定是数据。

**一种含义一套色规则。** 趋势色不拿去表示收益，温度紫不拿去做强调，涨红不拿去做预警。五套语义色互不借用。

**不单靠颜色规则。** 每种着色的含义都同时有形状或文字。色觉异常、打印、强制颜色模式下页面仍然读得懂。强制颜色模式下，原本用背景色画的确认点、刻度、份额条和格线改用系统色（`CanvasText` / `GrayText`）画出。

## Typography

**字体：** 只用系统中文无衬线（system-ui → 苹方 → 冬青黑 → 微软雅黑 → 思源黑体），不加载外部字体，不用 CDN。全页 `font-variant-numeric: tabular-nums`，数值列右对齐。

**性格：** 像仪器面板上的铭牌字，规整、不抢戏。层级靠字号、字重和墨色深浅分出来，不靠字体对比。

### Hierarchy

字号是 8 级 rem 阶梯：11 / 12 / 13 / 14 / 16 / 20 / 24 / 28 px（`--fs-2xs` … `--fs-3xl`）。11–14 之间按 1px 步进，是给高密度数据区的；16 以上按约 1.2 倍放大。

- **状态标题**（600，24px，行高 1.35）：总览状态条里的「⑨ 下行·高温」，整页唯一的视觉焦点。手机上降到 20px。
- **视图标题**（600，20px，行高 1.3）：每个视图头部，前面带 01–06 编号。
- **读数**（600，24px，行高 1.2，等宽数字）：总览四格里的趋势分、温度分、置信度。不做「巨大数字 + 小标签」的模板写法：读数旁边总有刻度条和档界。
- **小标题**（600，13px）：面板和区块标题。
- **正文 / 数据**（400，14px，行高 1.6）：表格、条件清单、矩阵格内容。
- **说明文字**（400，13px；≤ 700px 时 16px）：视图说明、图表摘要、解读须知。行长不超过 46 个汉字（`--measure: 46em`）。
- **标签**（400，12px）：表头、刻度标注、图例、注释。
- **微字**（400，11px）：刻度条数值、矩阵格里的小字、`须确认` / `口径待确认` 这类限定标签。只用于数据旁的标注，不承载说明。

### Named Rules

**等宽数字规则。** 所有数字一律等宽，列内右对齐，负号用 U+2212（−），数字和中文单位之间用不换行空格。

**说明有底线规则。** 说明性文字桌面不小于 13px、手机不小于 16px；11px 只给贴着数据的标注。例外：四格读数下的距离说明（`.kpi-n`）和状态平面 / 状态轨迹的图注属于贴着数据的标注，桌面和手机都用 12px；02 详情里截止日那句状态说明、手机上的注释走说明字号。

## Layout

**桌面（> 960px）：** 左侧 232px 固定导航栏（下沉石板），主区最宽 1360px、居中，内边距 24 / 32px。01–04 是研判，05–06 是验证与方法，导航里用一条细线隔开。

**节奏：** 间距只取 2 / 4 / 8 / 12 / 16 / 24 / 32 / 48 / 64（`--sp-0` … `--sp-8`）。同一组内 8–12，组与组之间 16–24，视图之间 64。

**总览：** 状态条 → 四格读数（细线分隔的一整条，不是四张卡片）→ 三栏：状态平面或状态轨迹（下方带近 20 日确认条）、迷你矩阵、预警与确认条件摘要（截止日所在一侧在前）。截止日在 ③ / ⑨ 且未确认时，状态条底部加一行通栏说明：两条确认路径各差在哪一条，以及这条口径方案未写明、待经理确认（链到 06 待确认清单的对应条）。1280×800 下一屏放下（800px）。四格读数的标题、每条预警、「期权 IV 暂未接入」都是链接，直达 04 对应分区或 06 的缺口说明。

**状态矩阵：** 左边 3×3 网格（格间 1px 线、行头是趋势档、列头是温度档），右边 392px 详情栏随滚动吸附。

**断点：**
- ≤ 1200px：三栏收窄。
- ≤ 1100px：四格读数改两列；预警栏提到最前并占满一行；矩阵详情改到网格下方，选格后若详情在视口外，自动滚到详情顶部（减少动效时不平滑）。
- ≤ 960px：导航栏换成顶栏 + 底部 6 项标签栏（每项触控区 52px，留出安全区）。同时高度 ≤ 480px（手机横屏）时，标签栏图标和文字并排，触控区 44px，给内容多留一行。
- ≤ 700px：各区单列；共用坐标行改成两行式；哑铃图换成不带数值列的窄版；时间线默认显示近 250 日。

**底线：** 任何宽度都不能出现整页横向滚动。宽表和时间线只在自己的容器里横滑，容器只有真的溢出时才可聚焦。

**锚点与焦点：** 全局 `scroll-padding-top` 16px；04 指标拆解打开时（以及不开脚本时）改为 64px，让出吸顶的分段导航，键盘聚焦的行和 `#subitems-*` 锚点都不会被盖住。下钻到分区后焦点跟到落点（落点本身不画焦点框）。预警直链到具体的指标行或条件（如 `#si-rv`、`#lf-<组>-<编号>`），「置信度」链到 06 的置信度规则（`#me-conf`）；被锚点选中的指标行、条件行和 06 列表项抬升石板底。链接里的位置不存在时落到总览，地址栏改写为 `#today`。离开前把滚动位置记进 `history.state`，浏览器后退时回到原处。

**视图切换与页内查找：** 当前视图之外的五个视图用 `hidden="until-found"` 收起：不占高度，但浏览器的页内查找仍能搜到，命中时切到那个视图并记一条历史（可后退）。不支持的浏览器按普通 `hidden` 处理。生成的页面默认把总览标为当前视图，慢网下脚本还没执行就能读到总览；带锚点打开时，head 里先给根元素加 `deep` 类收起默认视图，正文之后的一小段内联脚本把锚点所在视图设为当前再显示，不会先闪一下总览。

## Elevation & Depth

系统是平的，深度靠色阶表达：地底 → 下沉 → 面板 → 抬升，越往上越亮。面板之间用 1px 细线分开，不用阴影分层。

### Shadow Vocabulary

- **浮层阴影**（`box-shadow: 0 8px 24px color-mix(in srgb, #000 45%, transparent)`）：只给真正浮在内容上方的东西：时间线的十字线读数、指标拆解页吸顶的分段导航。
- **选中内描边**（`box-shadow: inset 0 0 0 2px #e6e8eb`）：矩阵里被选中的格。
- **刻度游标描边**（`box-shadow: 0 0 0 2px #13161a`）：刻度条上当前值的竖线，用面板色描一圈，压在档区色上也看得清。

### Named Rules

**静止即平规则。** 静止的面板没有阴影。阴影只说明「这个东西浮在内容上方」。

## Shapes

圆角四级（`--r-xs` … `--r-pill`）：2px 只给数据图形的端头（刻度游标、占比条、发散 / 百分位条、图例色块）；4px 给控件、限定标签和焦点环；6px 给面板、表格容器和矩阵外框；999px 给状态标签、位置标记和刻度轨道。

线是这个系统的主要造型手段：
- 实线：分隔和轴线；
- 虚线：档界、退出线、「未确认」标签、截止日未确认时的位置标记，以及「须确认」「样本少」「口径待确认」限定标签的边框；
- 1px 格间线：矩阵、四格读数、验证统计，把一个整体切成几格，而不是摆几张卡片。

### Named Rules

**虚线即未定规则。** 虚线表示「尚未成立或须保留看待」：未确认的状态、须经二次确认的语义名（淡墨 + 虚下划线）、口径待确认的条件、样本少的数字（加淡墨虚下划线，05 头条里再降一级字号）、档界和退出线。已确认的东西用实心。

## Components

### 状态标签（Pill）
- **已确认**：纸白墨底、地底黑字、600 字重，配实心勾图标；圆角 999px，高 20px。
- **未确认**：透明底、1px 次墨虚线框，配虚线圈图标。截止日的「下行·高温（未确认）」用的就是它。
- **无数据 / 未接入**：淡墨虚线框 + 缺失斜纹底。
- **位置标记**：`截止日`、`截止日属此组`。透明底、1px 次墨实线描边、999px 圆角、600 字重。它们只说明截止日落在哪一格、哪一组，不是状态，所以不用实心白。截止日未确认时描边改成虚线，写作 `截止日 · 未确认`（手机矩阵格里拆成两行、4px 圆角）。
- **限定标签**：透明底、1px 淡墨虚线框、4px 圆角、11px 次墨字。`须确认`（放在 ③ ⑨ 语义名前）、`样本少`（③ / ⑨ 各自两组里天数更少的一组，以及只有 1 段的分组；05 头条、05 表格、02 详情表同一规则；05 头条里用 12px）、`前后段反向`（矩阵格里前段与后段之后 20 日平均收益方向相反、两段都超过 ±0.05% 时，旁边写前段数值）、`口径待确认`（可点，跳到方法页的待确认清单；悬停描边变亮、按下变按下石板底）。

### 面板与容器
- **面板**：面板石板底、1px 细线、6px 圆角、内边距 12 / 16 / 16px。只有总览三栏、矩阵详情、指标拆解的区块用面板。
- **格组**：四格读数、验证统计、矩阵用「1px 间隙露出细线色」的方式切格，外面一个 6px 圆角框。
- **解读须知**：整圈强细线框 + 左上信息图标。不用单侧色条。

### 导航
- **侧栏链接**：次墨文字，左侧 16px 图标和两位编号；悬停变悬停石板底；当前页抬升石板底 + 1px 内描边、600 字重，并带 `aria-current="page"`。
- **手机标签栏**：底部固定，6 项等宽，图标 18px + 11px 文字，当前项抬升石板底。横屏矮屏时图标 16px，与 12px 文字并排。
- **分段控件**：下沉石板底、1px 强细线外框；选中项抬升石板底、600 字重；← → 切换。指标拆解页的分段链接吸顶。
- **下钻链接**：总览四格读数的标题和预警条目是普通链接（次墨字、淡墨下划线（对面板 5.85 : 1），悬停变纸白墨），跳到 04 对应分区（`#subitems-trend` / `-temp` / `-confirm`）或 06 的规则与缺口说明。

### 状态矩阵（招牌组件）
3×3 单选网格，`role="radiogroup"`。每格显示格号、中性名、趋势 / 温度记号、语义名、历史占比和天数、后段之后 20 日的平均收益，底部一条占比条。③ ⑨ 的语义名前加 `须确认`，语义名本身用淡墨加 1px 虚下划线，和其余七格的生效语义名区分开。悬停变亮一级，选中格抬升 + 2px 白色内描边。点击或方向键选格，详情跟着切换（格子带 `aria-controls` 指向详情），地址同步成 `#grid-c1` … `#grid-c9`。截止日所在格带位置标记 `截止日 · 未确认`（虚线描边）。格里的收益标「20 日后」，下方小字写「后段」（手机上只隐去天数，「后段」保留）；前后段方向相反的格多一行 `前后段反向` + 前段数值。总览的迷你矩阵里，截止日格是 2px 纸白墨框，未确认时改成虚线框。

### 刻度条
6px 轨道，档区按趋势或温度色半透明着色，档界处 1px 刻度，退出线用虚线，当前值是 3×18px 的白色竖线。刻度上方标退出线数值，下方标档界数值。读数下方写「距档界 x、距退出线 y；连续 K 日越过退出线才换档」，三位小数，「距档界」与置信度同一口径（离当前档的档界有多远）；置信度格写明「不是概率，换档看退出线」。

### 状态轨迹
总览三栏的第一栏默认是放大到截止日附近的状态平面。近 20 日某一维一直顶在同一个值（变化不到这一维量程的 0.5%）、另一维还在动时，改画一维轨迹：横轴是这 20 个交易日，纵轴是还在动的那一维；当前档着色深一级，档界实线、当前档的退出线虚线并加粗标注数值；点的实心 / 空心规则与状态平面相同，最后一天画大点并标「MM-DD 数值」。标题写「状态轨迹」，副标题写明哪一维不变、取值多少。两种图共用一句只陈述数据的摘要。

### 近 20 日确认条
只在截止日处于 ③ 或 ⑨ 时出现，放在总览状态平面的说明文字最前面。一天一个点，左旧右新，记号和状态平面上的点一致：8px 实心点 = 经确认；8px 空心圈 = 在 ③ / ⑨ 但未确认；4px 淡墨小点 = 当天不在 ③ / ⑨。左边写「确认」，右边写「经确认天数 / 20」；每个点的 `title` 是「MM-DD 状态」，整条是 `role="img"`，`aria-label` 列出经确认的日期。

### 事件对照格
05 模型验证的头条格。两组（经确认 / 未确认）并列，截止日所属的一组放第一个并加 `截止日属此组`；每组依次写组名、「N 段 · N 天」、平均收益、胜率，样本量在数值之前。样本少的一组在组名旁加 `样本少`（12px）。两组的各行用 subgrid 对齐。下方一句说明样本量和计算口径。旁边的样本外秩相关格把九格和基准并列，并用一句算出的话写明谁高、差多少。

### 共用坐标行
指标拆解页每行一个子指标：名称、当前值、发散条（趋势，−1…+1，±0.33 虚线贯穿各行）或百分位条（温度，0–100%，33% / 66% 线贯穿各行）、原始值、展开箭头。每行是 `<details>`，展开看指标编号、公式、窗口和来源。

### 条件清单
按恐慌一侧、过热一侧、底部修复分组；AND / OR 用 1px 竖线缩进块嵌套。每条给出当前值、阈值和判定：实心勾（满足）、空心叉（不满足）、虚线圈加斜纹（无数据 / 跳过）。

### 时间线
多面板共用一条时间轴，`role="slider"`。悬停、点按或 ← → 移动十字线，浮层读数显示当天格号、两维得分和起点 = 100 的累计值；Shift 或 PageUp / PageDown 每次 20 日，Home / End 到两端，Esc 收起读数；滑块朗读日期、格号、确认状态和两维得分，中性名只读一次。上方有一句只陈述数据的文字摘要，全部历史和近 250 个交易日各一句，随区间页签切换。≤ 960px 时图按 1 : 1 画（最小宽 980px，文字不小于 11px），在自己的容器里横滑，左侧纵轴栏冻结；允许双指缩放。

### 表格
放在可横滑的 `.tw` 容器里，首列吸附；表头下沉石板底、12px 淡墨字；行悬停变亮；数值列右对齐。基准行用下沉石板底和淡墨字区分。

### 交互状态（所有控件）
- **悬停**：背景亮一级（悬停石板），120ms。
- **按下**：再亮一级（按下石板）。
- **焦点**：2px 纸白墨焦点环，外偏 2px；矩阵格内偏 6px。
- **动效**：只用于视图淡入（160ms，位移 3px）和悬停、展开；`prefers-reduced-motion: reduce` 时全部关闭。

## Do's and Don'ts

### Do:
- **Do** 所有字号、间距、圆角、颜色、动效都取 `docs/style.css` 顶部 `:root` 的令牌；组件里不写原始值（图形几何尺寸除外）。
- **Do** 语义名只在模型确认或 override 时当作状态显示；未确认时写「下行·高温（未确认）」，语义名前加 `须确认`。
- **Do** 实心白底只给「已确认 / 已触发 / 满足」；位置标记（截止日、属此组）和限定标签一律只描边。
- **Do** 档界、阈值、缺项数等写进文字的数字也从参数取（`params.yaml`），不在模板里写死。
- **Do** 数字、档位、确认与否、条件结论一律取模型输出和评估结果；逐条展示与模型结论不一致时建站直接报错。
- **Do** 每个视图头部写「数据截至 YYYY-MM-DD · 一次性快照，不自动更新」。
- **Do** 图表配一句只陈述数据、不加解读的文字摘要；同一句完整版放进 `aria-label`。
- **Do** 收益用红涨绿跌（涨红 #f0645f / 跌绿 #3fb37a）。
- **Do** 改界面只改 `mstate/site/`、`docs/style.css`、`docs/app.js`，`docs/index.html` 只由生成器产出。

### Don't:
- **Don't** 把「下行·高温（未确认）」写成「恐慌出清」。
- **Don't** 用单侧色条（卡片左边、格子底边的彩色粗线）表达档位或强调。
- **Don't** 卡片套卡片、bento 网格、玻璃拟态、紫蓝渐变、霓虹、营销式 hero 区。
- **Don't** 在标题上方放小字眉标（kicker / eyebrow）。
- **Don't** 只用颜色表达含义，也不用 emoji 或 ✓ ✗ ! 这类文字符号当图标；图标是 1.5px 描边的内联 SVG：常规 16px，贴着小字的 12–14px，手机标签栏 18px；和文字首行光学对齐时允许 3px 上边距，这是间距阶梯之外唯一的例外。
- **Don't** 加载外部字体或 CDN 资源。
- **Don't** 让整页出现横向滚动。
