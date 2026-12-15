# A股全市场状态判断（方案 v3.1 · 3×3 网格）

按《A股全市场状态全覆盖择时体系优化方案（v3.1·落地精简版）》重做的市场状态判断，指标口径一律按 P0-1 三级指标与符号说明。

- 网站（一次性快照，不自动更新）：<https://8scolding8.github.io/a-share-market-state/>
- 评估报告：[docs/评估报告.md](docs/评估报告.md)
- 口径核对（与旧系统 v0.3 对照、按 P0-1 公式独立复算、三级指标与 v0.3 逐列对照）：[docs/口径核对.md](docs/口径核对.md)
- 三级指标数据状态（138 个独立指标逐条）：[docs/三级指标数据状态.md](docs/三级指标数据状态.md)
- 产品背景（用户、用途、硬约束）：[PRODUCT.md](PRODUCT.md)
- 看板设计规范（令牌、语义色、组件、交互与无障碍）：[DESIGN.md](DESIGN.md)
- 第一次看：打开 <https://8scolding8.github.io/a-share-market-state/#help>，一屏导览写了看板回答什么、先看哪页、每页回答的问题和颜色的意思（侧栏「怎么看」或按 `?` 也能打开）。

页面上只放名称、数字、单位、短标签和紧凑的数字事实；说明收在 ⓘ 提示和折叠里，「方法与数据」页是口径的唯一出处（用户 2026-12-09 定，规则见 DESIGN.md「文字规则」，`tests/test_words.py` 检查）。

## 做了什么

| 方案章节 | 实现 | 代码 |
|---|---|---|
| 二、趋势分 | 五项 clip 子打分等权，分上行 / 走平 / 下行；均线用 20 日（原文 60 日，见下面「与方案原文不同的地方」） | `mstate/model.py::scores`、`trend_cols` |
| 三、温度分 | RV、IV、平均相关性、情绪极端度（热合成、恐慌合成取大）分位可用项等权；IV 分位 = MS-15-01/02/04 三者已出分位的等权平均 | 同上 |
| 3.3 | 过热 / 恐慌 override（跨格）、恐慌辅助确认、点位高位代理；③ ⑨ 语义名经确认才生效 | `mstate/model.py::run` |
| 四、网格 | 3×3，中性格名 + 语义名 | 同上 |
| 五、切换 | 阈值带 + 连续确认（趋势 5 日、温度 3 日）、置信度、过渡态与方向 | `Band`、`run` |
| 六、底部修复 | 触发、升级（直接升为走平档）、回退 | `run` |
| 七、每日输出 | 日期、两维得分与档位、网格、语义状态、置信度、过渡态 / 方向、数据质量、预警 | `run` 的输出列 |
| 八、验证 | 前段定参后段验证、各格未来收益 vs“单用 60 日线”、切换稳定性、转移矩阵漂移、关键时点；趋势分 20 日线 vs 60 日线对照、映射常数寻优 | `mstate/evaluate.py` |

指标（编号同 P0-1）在 `mstate/inputs.py`：MS-01-02、MS-01-06、MS-02-05、MS-02-06、MS-03-01～04、MS-04-01、MS-05-01、MS-05-02、MS-08-01、MS-08-03、MS-10-01、MS-11-01、MS-18-01、MS-27-01、OS-01-09、OS-04-02、OS-04-03、OS-07-01、OS-08-01、OS-13-02；
趋势分用 20 日线时另算 MS-01-01、MS-01-05、OS-01-05、OS-01-06 和 20 日线斜率 TS-WA-20-5、TS-EW-20-5（`add_trend`，P0-1 没有 20 日线斜率，所以不占编号）。
分位 Pct(X,W) 在 `mstate/pct.py`（“≤ 当日值”的占比，有效值不足 40% 窗口不出数）。方案层参数在 `config/params.yaml`，除下面一节以外取原文数值。

## 与方案原文不同的地方

- **趋势分改用 20 日线**（经理 2026-12-09 通知：原文的 60 日线滞后太多，会让整个系统失效）。用户 12-09 定：五项全部用 20 日，均线位置 MS-01-01 / MS-01-05，斜率取 20 日线的 5 日变化率，站上均线占比 MS-05-01，动量取 OS-01-05 / OS-01-06（20 日涨跌幅，分位窗口 1260 日）；映射常数先照原文。先看效果再决定改不改 P0-1。
  - 参数：`config/params.yaml` 的 `trend.ma`、`trend.slope_lag`、`trend.mom`，改回 60 / 20 / [60, 120] 就是原文。
  - 不跟着改的：第六章底部修复的两处“60 日线斜率”（`bottom_repair.slope_ma`）、第八章“单用 60 日线”基准。
  - 对照（同一区间的 η²、秩相关、切换次数、顶和底之后的滞后）和映射常数寻优在「模型验证」页「趋势分 20 日线 vs 60 日线」和 `docs/评估报告.md` 5b 节；寻优结果是修改建议，没有上线。

## 方案没写明、按以下口径落地（待确认）

1. ③ 没有触发过热 override 时，“过热冲顶”需同时满足点位高位代理（距250日高点回撤 > −5%）和全A PE 分位 > 85%。⑨ 没有触发恐慌 override 时，需满足恐慌辅助确认（破净率分位 > 90% 且 5 日上升 > 2 个百分点）。
2. override 跨格生效：当日网格直接记为 ③ / ⑨，原网格另存；override 不经连续确认。
3. 底部修复：
   - “⑨ 向 ④/⑤ 转换”取为趋势在下行档且近 20 个交易日内到过 ⑨。
   - RV“≤ 5 个交易日内从 > 90% 回落到 < 70%”取为前 5 日最高分位 > 90% 且当日 < 70%。
   - IV 分位均值“连续 3 日下降”取连续 3 个交易日每天都比前一天低，缺数据按不满足（2026-12-09 接入 IV 之前这一条跳过）。
4. 过渡方向：取离边界更近的维度。分数已越过边界但档位还没切换时，方向指向分数所在的档。
5. 个股均线（站上 20/60 日线占比）：用后复权价，窗口内有效价不少于 75% 才算。
6. 退市整理期：按摘牌前最后 15 个交易日近似。

## 数据与替代口径

- **2026-12-14 起数据整段换成 tushare**（用户 12-14 要求采集换成 tushare，并定「个股和指数历史整段换」：一次全量重算、列差异清单）。`python -m mstate collect` 把 tushare 各接口增量取进原始层 `qe/data/p2-raw/tushare/`（每行带来源和采集时间，取完做完整性校验），`python -m mstate build` 整理成工作数据目录（`panel/`、`fund/`、`meta/`、`bars/`、`series/`；每类数据的来源写在 `source.json`）。换源前后的输入逐格对账在作业目录 `qe/_jobs/20261214-12-tushare-migrate/compare-inputs.json`，指标差异清单见同目录的 `compare-derived-R3.json`。
- **加权全A**：中证全指 000985 日线，tushare 指数日线（2004-12-31 基日起）。12-14 以前 2015 年起取中证指数公司的那份，重叠期收盘逐日全同。
- **个股**：tushare 全市场日线（不复权收盘、交易所前收盘、成交额、最高价）和每日指标（换手率），2002-01-04 起，沪深 A 股，不含北交所、B 股。除权参考价直接用交易所前收盘（先取整到分）。12-14 以前 2014-04-16 起是腾讯不复权日线 + 除权信息自算复权；对账收盘价、最高价 1,687 万格全同；换手率有 2% 的格子差超过 2%（流通股本口径和变更日不同），全市场合计（Σ成交额 ÷ Σ流通市值）逐日相对差中位数 0.006%、99% 分位 1.8%。
- **ST 与破净率**：ST 取 tushare 每日 ST 名单（`stock_st`），只记有行情的日子；名单为空的日子由历次更名还原（名称以 ST、*ST、SST、S*ST、PT 开头的区间）。市净率取每日指标的 pb（MRQ）。12-14 以前 2013-11 起用 baostock 的 isST 和市净率，对账 ST 99.9% 一致。实际用的来源写在网站“方法与数据”里。
- **tushare 没有或口径对不上、仍用原来源的**：中证全指滚动市盈率、10 年国债收益率、南向资金、中证行业指数 000986～000995 等日线（`scripts/update_collect.py`，`mstate build` 原样复制）；股东增减持明细（东方财富，12-15 起逐条存 `raw/insider_em.parquet`，金额由 `mstate build` 算，见下面「三级指标库」）；交易所期权分品种统计、中证风格指数、申万行业归属（`scripts/fetch_lib.py`）。旧的 `hist/` 补历史（`scripts/fetch_hist.py`、`build_hist.py`）换源后不再需要，`mstate/data.py` 读旧目录时仍认。
- **全A PE（MS-27-01）**：用三级指标库按 P0-1 由 tushare 个股总市值和归母净利润算的值（2026-12-09 起；此前用中证全指官方滚动市盈率代替）。
- **国家队 ETF 份额（OS-07-01、OS-08-01）**：用三级指标库的 tushare 10 只 ETF 全部历史份额（2026-12-09 起；此前只有上交所 7 只，深交所 3 只没有历史）。
- **期权 IV（MS-15-01、02、04）**：用户 2026-12-09 要求接进温度分（12-02 曾定先不用），数据是三级指标库的 30 日平值 IV（用户提供的 iFinD 合约级 IV，按 P0-1 插值；iFinD 文件以后的日子接 tushare 期权收盘价反推，见下面「三级指标库」的期权 IV 一条）。
- 上面三项由 `mstate/bridge.py` 从 `derived/lib_values.parquet` 读入，所以要先跑 `mstate lib` 再跑 `mstate run`；没有指标库结果时退回原来的口径，温度分按其余 3 项。

以上是方案 v3.1（市场状态各页）的数据。超跌分级、三级指标库见下面两节。

## 超跌分级

- 《框架(1).xlsx》判定标准第 10–13 行的超跌分级（用户 2026-12-08 要求做进看板）。口径按经理 12-08 通知：一级 = 任一类 ≥ 2 个指标进入 5% 分位；二级 = 价格、广度、波动三类各 ≥ 1 个进入 5%；三级 = ≥ x 个指标进入 1% 分位，x 现取 5（试算后选，待经理确认）。不用综合分位，右侧确认暂缓。
- 指标是超跌确认四类（OS-01～04）里有分位的 28 个，分位直接用三级指标库的 `derived/lib_pct.parquet`；「越高越超跌」的取 1 − 分位。门槛、不计入的指标和每项出处都在 `config/oversold.yaml`。
- 不单独计算：`mstate site` 每次生成网站时读指标库的结果现算（`mstate/lib/oversold.py`）；没有指标库结果时不加这一页，加 `--no-oversold` 也可以不加。
- 主图上叠加股债性价比（12-10 会议要求）：取指标库读数里 `config/oversold.yaml` 的 `overlay.code`（MS-30-01）那一列，只画，不参与分级；没有这列时不画。
- 页面代码在 `mstate/site/oversold_view.py`；试算器在 `docs/oversold.js`，进到本页时才加载生成的 `docs/oversold-data.js`。`tests/test_oversold.py` 用 node 核对脚本和 Python 的计算一致。

## 三级指标库

- 按 P0-1 最终版（2026-12-15 版 `P0-1_最终版_12-15.xlsx`，用户 12-15 定稿）147 行（132 个独立指标 + 15 个复用）逐条计算。12-15 版删了取不到数据的 6 个：MS-20-01 新发基金、MS-20-02 公募份额、MS-21-03 北向成交额占比、MS-25-01、MS-25-04 量化私募、MS-26-01 港股卖空（二级 MS-20、MS-25、MS-26 随之删除）；改了 MS-35-02/11（板块改由申万一级拼）和 MS-23-01（缺均价用公告日收盘）。分类、顺序、公式取 `config/p01_catalog.json`（`scripts/build_catalog.py` 由 xlsx 生成）；每个指标的单位、数据状态、来源和口径说明在 `config/p01_status.yaml`。
- 计算：`python -m mstate lib --data <工作数据目录> --extra <补充数据目录>`，写 `derived/lib_values.parquet`、`lib_pct.parquet`、`lib_eval.json`、`lib_meta.json`，不动方案 v3.1 原有的 5 个文件。代码在 `mstate/lib/`，页面在 `mstate/site/lib_view.py`、`lib_payload.py` 和 `docs/lib.js`。
- 数据状态（2026-12-15 起）：按 P0-1 计算 124，替代口径 6（MS-30-01、OS-06-01 用用户 xlsx；MS-15-01、MS-15-02、MS-15-04、OS-14-01 的期权 IV 2026-12-08 起由 tushare 收盘价反推），部分覆盖 1（MS-21-01：北向数据 2024-08 起不再公布），待接入 1（MS-31-01）。逐条的状态、来源、有值区间见 [docs/三级指标数据状态.md](docs/三级指标数据状态.md)，由 `scripts/status_table.py --data <工作数据目录> --extra <补充数据目录>` 从目录和状态表生成。
- 补充数据来源（2026-12-08 起）：
  - **tushare**（用户提供 token）：场内 ETF 份额和日线（MS-24、OS-07、OS-08），期权逐合约成交量（MS-14-01/02），中金所期指逐合约日线（MS-16），沪深300 成分（MS-36-14，每月末快照；12-14 以前是 baostock 每月初快照），个股每日总市值和股息率、合并报表归母净利润和归母净资产、季度名义 GDP（MS-27-01～04、MS-28-01、MS-32-01、MS-36-12～14）。12-14 起都从原始层 `p2-raw/tushare/` 读（`mstate collect` 每天增量）；设环境变量 `MSTATE_OLD_EXTRA=1` 退回以前 `scripts/fetch_tushare.py` 生成的 `etf-ts/`、`tushare/raw/`（对账用）。采集直接调 HTTPS 接口，token 先读环境变量 `TUSHARE_TOKEN`、没有再从 `--token-file` 读，只放内存，不写盘、不打印，不用 tushare 包（它的 `set_token` 会把 token 存到用户目录）。
    - 期权持仓量 PCR（MS-14-04）仍用交易所每日统计（`scripts/fetch_lib.py` 的 opt_sse、opt_szse）：12-14 对账 tushare 逐合约持仓量汇总与交易所公布的未平仓数对不上——上交所到期日把当天到期的合约也算进去，去掉后 4,567 天里 4,021 天全同；深交所 1,690 天只有 36 天全同，中位数高 7.6%。成交量两边逐日全同，所以只换成交量。
    - 深交所 ETF 份额与深交所公布值逐只核对：tushare 精确到 1 份、深交所精确到 100 份，按 100 份容差全部一致。tushare 2025-07-08 的深交所 ETF 份额原样照抄了 07-07，有深交所数据可对照的 22 只按深交所修正（`szse_fix`，修了哪些记在 `check.json`）；没有对照的 36 只不修，这一天的变化并进下一个交易日。
  - **期权 IV**（MS-15-01、02、04，OS-14-01）：用户提供的 iFinD 合约级日频 IV（由期权收盘价反推），按 P0-1 插值成 30 日平值 IV，剔除非标准合约。2015-02～2021-06 与上交所公布的 IV 对比：50ETF 相关系数 0.999、差值中位数 −0.19 个百分点；300ETF 相关系数 0.985。原始文件不在仓库里。
    - iFinD 文件以后的日子（文件到 2026-12-07；用户 2026-12-14 定「这 4 天用 tushare 反推」，这四个指标因此标「替代口径」）：`scripts/build_iv_ts.py --qe <qe 目录> --end <截止日> --check-from 2024-01-01` 用 tushare 期权日线收盘价反推合约 IV（Black-Scholes 欧式，不计分红，r 取当日 Shibor 3 个月，期限按自然日 / 365），写 `<qe 目录>/data/iv-ts/`，指标库只取 iFinD 最后一天以后的日子。
    - 合约条款用 iFinD 的：tushare 合约表只有一份当前值，而且 2026-12-02 50ETF 除息后，12 月有 20 个合约 iFinD 已记为调整后的「…2947A」（行权价 2.947、非标准），tushare 合约表仍是「…3000」（3.00、标准）。所以 iFinD 里有的合约用 iFinD 最后一天的行权价和标准标记，没有的（接缝后新挂牌）才用 tushare 合约表；接缝以后标的 ETF 再除息，脚本就停下。
    - 与 iFinD 重叠期（2024-01-02～2026-12-07，709 天）按同一套 iv30 比：tushare 反推的 30 日平值 IV 差值中位数 50ETF +0.31、300ETF +0.30、500ETF +0.39 个百分点，相关系数 0.959 / 0.963 / 0.943，95% 的日子差在 3.6 / 3.2 / 5.3 个百分点以内。iFinD 有新的一期时，照旧转存成 `qe/data/iv-user/user_contracts.parquet`，再重跑这一步，接缝自动后移。
- 估值的落地口径（`mstate/lib/valuation.py` 开头有全文）：财报从首次公告日起可用；归母净利润 TTM = 最新报告期累计 + 上年年报 − 上年同期累计；亏损公司计入。核对：抽 6 个日子，97%～99.5% 的个股 TTM 净利润与 tushare 滚动市盈率反推的值相差不到 1%。
- **风格板块（MS-35-02、MS-35-11）**：P0-1 12-15 版（用户 12-15 定）把 6 个板块定义为申万一级行业指数（2021 版）按前一日流通市值加权拼成：Y_{j,t} = Y_{j,t−1} × (1 + Σ ω_{s,t−1} × (S_{s,t}/S_{s,t−1} − 1))，ω 是板块内各行业前一日流通市值占比（取 tushare 申万一级日线里指数自身的流通市值 float_mv；12-15 试过 MS-35-06 那种个股流通市值加总，国有大股东持股多的周期、金融地产与官网日收益相关只有约 0.985，不用）。31 个行业的归属写在 `mstate/lib/compute.py` 的 `SW_BOARDS`（按申万大类风格成分股的多数所在板块）。原来用的申万大类风格指数 801271～801276 tushare 没有行情、申万官网 2022-12 起且缺 116 天，不再采集。tushare 申万一级日线 2014-02-21 起 31 个才齐，所以这两个指标从 2014 年 3 月起有读数；板块日收益存在 `lib_values.parquet` 的 `SWB_*` 列。与官网大类风格指数对照见 `qe/_jobs/20261215-06-p01-dashboard/`。
- **股东增减持（MS-23-01）**：东方财富股东增减持明细逐条（`scripts/update_collect.py insider`，存补充来源目录 `raw/insider_em.parquet`），`mstate build` 按 P0-1 12-15 版算金额：变动股数 × 成交均价，明细没有均价时用变动公告日该股不复权收盘价（公告日非交易日或停牌，用此前最近一个有收盘价的交易日；以前用明细里的收盘价，12-15 核对它是变动截止日附近的，不是公告日的）。不含北交所（我定，看板口径）；周末、节假日的公告计入下一个交易日（以前直接丢掉，我定）。tushare 的 stk_holdertrade 与东方财富对不上（20 日累计约差 11 倍、相关 0.17），不换。
- 按公布日汇总的「20日累计」（股东增减持 MS-23-01；新发基金 MS-20-01 删除前也用）按时点算（12-14 修，我定）：t 日 = 首次公布日落在近 20 个交易日内的各期之和，每期取 t 日已公布的最新值；这一期出了 20 日窗口以后才来的修订不计（`mstate/lib/compute.py` 的 `release_sum`）。旧采集任务每次重抓都会把变了的旧期按抓取日记成修订（新发基金 43 期，修订日中位数在期末 99 天以后），以前把修订行按修订日整笔再计一次，MS-20-01 在 2026-12-11 读成 1,584 亿份，修后 70.0（其中约 45 亿是近 20 日成立、首次公布为 0、后来补报规模的基金）。
- 申万一级行业类指标（MS-09-02、MS-35-03/04/06/07/08）在 31 个行业里有行情的不足 24 个（75%）的日子不计算（12-14 换 tushare 申万日线后加，我定）：tushare 日线 2014-02-21 起 31 个齐全，此前只有 4～20 个，行业太少时「上涨行业占比」「前 3 行业贡献」失去意义。12-14 以前用的申万宏源日线 2016-01-04 起。
- 与方案 v3.1 的关系：2026-12-09 起 v3.1 改用指标库的 MS-15-01/02/04、MS-27-01、OS-07-01、OS-08-01（此前 MS-27-01 用中证公布的滚动市盈率，2026-12-01 为 16.4，指标库为 19.9），全部重合编号由测试 `test_real_lib_matches_v31_on_overlap` 要求逐位相同。

## 更新到最新数据

一条命令（用户 2026-12-14 要求：采集换成 tushare；平时只算新增的几天，不每次从 2002 年整段重算）：

```
python -X utf8 scripts/update.py --log <本次日志目录> [--end YYYYMMDD] [--supp-tasks <旧系统 v0.3 目录>] [--full] [--docs <网站目录>]
```

目录由环境变量 `ASHARE_DATA_DIR`（指到 `qe/data`）推出：原始层 `p2-raw/`、工作数据 `a-share-market-state-ts/`、补充来源 `a-share-market-state/`；也可以用 `--raw`、`--data`、`--supp`、`--extra` 逐个给。token 用环境变量 `TUSHARE_TOKEN`，或 `--token-file`。步骤如下，任一步失败就停：

1. **collect**（skill `ashare-timing-collect`）：tushare 原始层增量采集，每个数据集从已存最后一天往前回取 5 个交易日，回取的日子与已存的逐值比，不同的记修订日志；取完做完整性校验，不通过（退出码 2）就停，不往下算。
2. **supp**（给了 `--supp-tasks` 才跑）：tushare 没有的补充来源，调旧采集任务 `scripts/update_collect.py`。12-15 起只跑看板读得到的 5 个（我定，见 `scripts/update.py` 的 `SUPP_TASKS`）：中证全指滚动市盈率（只取 000985）、南向资金、增减持明细、中证全指股息率、国债收益率（新发基金随 MS-20-01 删除不再取）。其余旧任务（另外 17 个中证指数、腾讯日线、新浪期指、交易所期权统计、北向、乐咕乐股）写出的文件看板不读，不再每天取，补充来源里留着它们最后一次的数。
3. **iv**：iFinD 文件以后的日子用 tushare 期权收盘价反推 IV（`scripts/build_iv_ts.py`，只读原始层），见上面「三级指标库」的期权 IV 一条。接缝以后标的 ETF 又除息时会停下，要先请用户更新 iFinD 文件。
4. **build**：原始层 → 工作数据，只重建最后 40 个交易日，接到已存宽表上；重叠段和旧表不同的格子数写进 `build_report.json`。
5. **libextra**：`scripts/fetch_lib.py` 的 opt_sse、opt_szse、csi_style、sw_clf（交易所期权统计、中证风格指数、申万行业归属），只补新日子，不覆盖旧的（sw_style 申万大类风格 12-15 起不跑）。sw_l1（申万一级日报，约 4 分钟）只用来补 tushare 申万日线的缺口，换源后一格没补过，12-15 起只在 `--full` 时跑（我定）。
6. **lib**（skill `ashare-timing-compute`）：三级指标库增量——个股面板只读最后 750 个交易日，倒数 250 行起替换已存结果；分位和历史证据按整段重算。两端分档的 bootstrap 检验（及据此的多重检验校正、星级）距上次超过 7 天才重做（用户 12-14 定「便宜的每天算，p 值每周算」），网页上写「统计截至」。
7. **run**（skill `ashare-timing-signal`）：方案 v3.1 状态、评估、网站，增量同样只算尾段。

每步的日志、耗时和退出码在 `<日志目录>/update.json`，并追加一行到 `<工作数据>/derived/update_log.jsonl`。

**每周一次 `--full` 兜底**（build、lib、run 都整段重算），改了公式、参数、指标清单或数据源时也必须用 `--full`；上次 `--full` 超过 7 天，`update.py` 会提醒。增量报「列与已存结果不同」「没有对齐日」时也改用 `--full`。

**更新完的核对分两档**（12-15 定，我定）：
- 只更新数据（代码没改）：`pytest` 全过，加浏览器冒烟验收（主图那一组，约 2.5 分钟：看板能打开、截止日和读数对、无报错），再看 `build_report.json`、`lib_incremental.json`、`incremental.json` 里截止日以前有没有改动。
- 改了代码、或每周 `--full` 之后：浏览器验收全部 7 组（约 20 分钟）。

耗时（12-15 第一次真实增量，截止日 2026-12-14，新增 1 个交易日）：collect 290 秒（tushare 网络约 95 秒，其余是并入年份文件和校验），supp 590 秒（12-15 精简后 89 秒），iv 16 秒，build 73 秒，libextra 294 秒（去掉 sw_l1 后约 66 秒），lib 209 秒，run 33 秒；精简后合计约 13 分钟，加 pytest 和冒烟验收约 17 分钟。

耗时（12-14 在作业目录实测，截止日 2026-12-11）：collect 全部模块约 5～6 分钟，build 增量 177 秒（整段 650 秒），lib 增量 540 秒（整段 1,212 秒），run 增量 123 秒（整段 671 秒）；supp、libextra 取决于补充来源的网站。对账：增量 build 与整段 build 489 个文件逐字节相同；把整段结果截到 12-07 再增量算到 12-11，与整段算到 12-11 的结果逐值相同（派生表 0 列不同，lib_eval 90,853 个数 0 差）（作业目录 `qe/_jobs/20261214-12-tushare-migrate/`）。

**用户提供的文件**照旧手动导入：`scripts/import_user_xlsx.py --out <qe 目录>/data/user-xlsx --erp <兴证金工改进股债性价比3.0 xlsx> --lppls <本周泡沫品种_LPPLS明细 xlsx>`（用户 2026-12-10 要求 MS-30-01、OS-06-01 改用它们）。MS-30-01 取「改进股债性价比3.0分位数」，OS-06-01 取 LPPLS 明细「万得全A」页的 neg_conf；文件只到提供那天，之后的日子没有值（不向后填），三级指标页超过 10 个交易日会标「数据到 …」。没有这两份文件时，OS-06-01 退回自己拟合（`mstate/lib/lppl.py`），MS-30-01 不出值。iFinD 有新的一期时，转存成 `qe/data/iv-user/user_contracts.parquet`，iv 步的接缝自动后移。

更新完重新生成 `docs/三级指标数据状态.md`（`scripts/status_table.py`）和 `docs/口径核对.md`（`scripts/compare_v03.py`）。

12-14 以前的更新办法（`update_collect.py` 全部任务 + baostock 的 `update_fundamentals.py` + `fetch_tushare.py` + `fetch_lib.py`，每次 `mstate lib`、`mstate run` 整段重算，一次约 2 小时）不再用；baostock 补到一半曾两次把本机列入黑名单（12-08 并发 12 个进程、12-09 6 个）。

## 复现

```bash
python -m venv .venv && .venv/bin/pip install -e ".[fetch,test]"
.venv/bin/python -m pytest -q
export ASHARE_DATA_DIR=<qe 目录>/data TUSHARE_TOKEN=<token>
# 原始层（tushare，可续跑；第一次是全量，以后只取新日子）
.venv/bin/python -m mstate collect --raw $ASHARE_DATA_DIR/p2-raw --log <日志目录>
# 原始层 → 工作数据（数据目录结构见 mstate/build.py 开头），再整段算指标库和方案 v3.1
.venv/bin/python -m mstate build --raw $ASHARE_DATA_DIR/p2-raw/tushare --out $ASHARE_DATA_DIR/a-share-market-state-ts --supp $ASHARE_DATA_DIR/a-share-market-state --full
.venv/bin/python -m mstate lib --data $ASHARE_DATA_DIR/a-share-market-state-ts --extra $ASHARE_DATA_DIR
.venv/bin/python -m mstate run --data $ASHARE_DATA_DIR/a-share-market-state-ts
# 以后每天：
.venv/bin/python -X utf8 scripts/update.py --log <日志目录>
```

三个 skill 在 `skills/`（任务书 P2-2、P3-1、P3-2）：`ashare-timing-collect`（采集）、`ashare-timing-compute`（指标计算）、`ashare-timing-signal`（状态与信号），各自写了步骤、增量规则、常见坑和验收办法。

`run` 会计算指标、跑状态机、做评估，并生成 `docs/index.html` 和 `docs/评估报告.md`。只改界面时用 `python -m mstate site --data ...`，直接用上次的计算结果重新生成网站；网站代码在 `mstate/site/`，样式和交互在 `docs/style.css`、`docs/app.js`。

交互图（市场总览和历史时间线的主图、超跌分级页的主图、状态矩阵详情的分布图、模型验证页的图）：
- 主图（用户 2026-12-10 要求）：中证全指配趋势档、温度档、恐慌 / 过热、超跌分级、股债性价比，每项都能勾「叠加」（画在走势图上）或「副图」（走势图下面单独一格）。三页共用 `docs/charts.js` 的 `mainChart`；勾选框和默认勾哪几项由 `mstate/site/mainchart.py` 写进页面；超跌分级、股债性价比两列由 `mstate/site/payload.py` 的 `main_cols` 写进 `docs/chart-data.js`（超跌分级页用它自己的 `oversold-data.js`）。画法见 [DESIGN.md](DESIGN.md)「主图」。
- 图表库是 Apache ECharts 6.1.0 的 common 包，放在 `docs/vendor/echarts.common.min.js`，同源加载，不走 CDN；协议（Apache-2.0）和 NOTICE 在同一目录。这个文件不要改，测试里记着它的 SHA-256。
- `docs/charts.js` 是手写的图表配置；`docs/chart-data.js` 由生成器写出，是这些图要用的模型输出和评估结果。
- 改了 `docs/` 下任何一个样式、脚本或数据文件，都要重新运行 `mstate site`：页面按文件内容的哈希引用它们，测试会核对。
- 图表库只在进到有图的视图时才加载。关掉脚本、图表库加载失败、强制颜色模式，或在地址后加 `?static=1`，页面都退回生成时画好的静态图和表格。

字体：数字和西文用 Oxanium（SIL OFL 1.1），是 npm 包 `@fontsource-variable/oxanium` 5.3.1 里的拉丁子集可变字重文件，放在 `docs/vendor/fonts/`，协议文件在同一目录；中文用系统字体。这个文件同样不要改，测试里记着它的 SHA-256。配色、发光和动效的规则见 [DESIGN.md](DESIGN.md)（用户 2026-12-08 定的冰蓝·荧光黄风格）。

`scripts/compare_v03.py` 生成 `docs/口径核对.md`，需要旧系统 v0.3 的 `output/history.parquet`；第 4 节（三级指标与 v0.3 逐列对照）另需 `derived/lib_values.parquet`，没有时不出这一节。

「低频信号」页是另一项研究的结果：反推约两三年触发一次的极端行情信号（经理 12-04 通知的任务，用户 12-08 要求上线）。这一页不接入市场状态的判断。
- 先用 `scripts/sync_lowfreq.py --src <研究目录> --ev3 <第 3 步作业目录> --ev4 <第 4 步作业目录> --data <工作数据目录>` 把结果文件复制到 `<data>/derived/lowfreq/`。脚本会记下每个文件的 SHA-256，文本里出现本机路径就停下。
- 然后运行 `mstate site`，它会生成这一页，并把结果文件放进 `docs/lowfreq/` 供下载。没有 `derived/lowfreq/` 时不加这一页；加 `--no-lowfreq` 也可以不加。
- 页面代码在 `mstate/site/lowfreq_view.py`。

原始数据不在仓库里。网站是研究用的状态描述，不构成投资建议。
