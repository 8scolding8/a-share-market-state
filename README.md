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

- **加权全A**：中证全指 000985 日线。2015 年起取中证指数公司；2004-12-31（中证全指基日，再早没有）~ 2014-12-31 取 tushare 指数日线，与中证指数公司官网的那份逐日对账（2,427 天，收盘差不超过 0.005 点）。中证指数公司那份下载在起始日 2015-01-01（元旦，不是交易日）多一行，开高低收量额全抄自 2015-01-05，18 个指数文件都有；读的时候去掉与下一行六项全同的行（`mstate/data.py` 的 `drop_copied_rows`，全部指数文件只命中这 18 行）。
- **个股**：2014-04-16 起是腾讯不复权日线 + 除权信息，自算复权、涨跌停价；2002-01-04 ~ 2014-04-15 是 tushare 全市场日线（不复权价、成交额、换手率），除权参考价直接用交易所前收盘。接缝取腾讯数据覆盖率首次达到 85% 的日子，接缝以后的数一格不换。
- **补历史**（用户 2026-12-09 要求，补齐「方法与数据」页「已知缺口」里 PE 分位和前段长度两条）：`scripts/fetch_hist.py` 从 tushare 抓，`scripts/build_hist.py` 整理成工作数据目录下的 `hist/` 并对账，`mstate/data.py` 读的时候接到现有数据前面；没有 `hist/` 时一切照旧。2014-04-16 ~ 12-31 两份数据逐格对账（`check.json`）：收盘价、最高价 409,389 格全同，成交额只有 1 格差 > 0.1%；换手率逐格差的中位数 0.14%，全市场合计（Σ成交额 ÷ Σ流通市值）差的中位数 1%，流通股本口径和变更日不同所致。
- **ST 与破净率**：2013-11-01 起用 baostock 个股日度 isST、市净率（MRQ）。更早的 ST 由 tushare 历次更名还原（名称以 ST、*ST、SST、S*ST、PT 开头的区间），与 baostock 重叠的 726,158 格全部一致；没有更名记录可判的格子（各年 0.1%～0.3%）按当前名称近似。更早的市净率用 tushare 每日指标，重叠期全市场破净率逐日最大差 0.53 个百分点。没下载到 baostock 时，ST 退回当前名称近似，破净率退回乐咕乐股的全部A股破净率。实际用的来源写在网站“方法与数据”里。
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

- 按 P0-1 最终版 153 行（138 个独立指标 + 15 个复用）逐条计算。分类、顺序、公式取 `config/p01_catalog.json`（`scripts/build_catalog.py` 由 xlsx 生成）；每个指标的单位、数据状态、来源和口径说明在 `config/p01_status.yaml`。
- 计算：`python -m mstate lib --data <工作数据目录> --extra <补充数据目录>`，写 `derived/lib_values.parquet`、`lib_pct.parquet`、`lib_eval.json`、`lib_meta.json`，不动方案 v3.1 原有的 5 个文件。代码在 `mstate/lib/`，页面在 `mstate/site/lib_view.py`、`lib_payload.py` 和 `docs/lib.js`。
- 数据状态（截至 2026-12-11）：按 P0-1 计算 122，替代口径 7（MS-20-01；MS-30-01、OS-06-01 用用户 xlsx；MS-15-01、MS-15-02、MS-15-04、OS-14-01 的期权 IV 2026-12-08 起由 tushare 收盘价反推），部分覆盖 4（MS-21-01、MS-21-03：北向数据 2024-08 起不再公布；MS-35-02、MS-35-11：申万大类风格指数公开数据 2022-12 起），待接入 5（MS-20-02、MS-25-01、MS-25-04、MS-26-01、MS-31-01）。逐条的状态、来源、有值区间见 [docs/三级指标数据状态.md](docs/三级指标数据状态.md)，由 `scripts/status_table.py --data <工作数据目录> --extra <补充数据目录>` 从目录和状态表生成。
- 补充数据来源（2026-12-08 起）：
  - **tushare**（用户提供 token）：场内 ETF 份额和日线（MS-24、OS-07、OS-08），中金所期指逐合约日线（MS-16），个股每日总市值和股息率、合并报表归母净利润和归母净资产、季度名义 GDP（MS-27-01～04、MS-28-01、MS-32-01、MS-36-12～14）。脚本 `scripts/fetch_tushare.py` 直接调 HTTPS 接口，token 运行时从文件读进内存，不写盘、不打印，不用 tushare 包（它的 `set_token` 会把 token 存到用户目录）。
    - 深交所 ETF 份额与深交所公布值逐只核对：tushare 精确到 1 份、深交所精确到 100 份，按 100 份容差全部一致。tushare 2025-07-08 的深交所 ETF 份额原样照抄了 07-07，有深交所数据可对照的 22 只按深交所修正（`szse_fix`，修了哪些记在 `check.json`）；没有对照的 36 只不修，这一天的变化并进下一个交易日。
  - **期权 IV**（MS-15-01、02、04，OS-14-01）：用户提供的 iFinD 合约级日频 IV（由期权收盘价反推），按 P0-1 插值成 30 日平值 IV，剔除非标准合约。2015-02～2021-06 与上交所公布的 IV 对比：50ETF 相关系数 0.999、差值中位数 −0.19 个百分点；300ETF 相关系数 0.985。原始文件不在仓库里。
    - iFinD 文件以后的日子（文件到 2026-12-07；用户 2026-12-14 定「这 4 天用 tushare 反推」，这四个指标因此标「替代口径」）：`scripts/build_iv_ts.py --qe <qe 目录> --end <截止日> --check-from 2024-01-01` 用 tushare 期权日线收盘价反推合约 IV（Black-Scholes 欧式，不计分红，r 取当日 Shibor 3 个月，期限按自然日 / 365），写 `<qe 目录>/data/iv-ts/`，指标库只取 iFinD 最后一天以后的日子。
    - 合约条款用 iFinD 的：tushare 合约表只有一份当前值，而且 2026-12-02 50ETF 除息后，12 月有 20 个合约 iFinD 已记为调整后的「…2947A」（行权价 2.947、非标准），tushare 合约表仍是「…3000」（3.00、标准）。所以 iFinD 里有的合约用 iFinD 最后一天的行权价和标准标记，没有的（接缝后新挂牌）才用 tushare 合约表；接缝以后标的 ETF 再除息，脚本就停下。
    - 与 iFinD 重叠期（2024-01-02～2026-12-07，709 天）按同一套 iv30 比：tushare 反推的 30 日平值 IV 差值中位数 50ETF +0.31、300ETF +0.30、500ETF +0.39 个百分点，相关系数 0.959 / 0.963 / 0.943，95% 的日子差在 3.6 / 3.2 / 5.3 个百分点以内。iFinD 有新的一期时，照旧转存成 `qe/data/iv-user/user_contracts.parquet`，再重跑这一步，接缝自动后移。
- 估值的落地口径（`mstate/lib/valuation.py` 开头有全文）：财报从首次公告日起可用；归母净利润 TTM = 最新报告期累计 + 上年年报 − 上年同期累计；亏损公司计入。核对：抽 6 个日子，97%～99.5% 的个股 TTM 净利润与 tushare 滚动市盈率反推的值相差不到 1%。
- 与方案 v3.1 的关系：2026-12-09 起 v3.1 改用指标库的 MS-15-01/02/04、MS-27-01、OS-07-01、OS-08-01（此前 MS-27-01 用中证公布的滚动市盈率，2026-12-01 为 16.4，指标库为 19.9），全部重合编号由测试 `test_real_lib_matches_v31_on_overlap` 要求逐位相同。

## 更新到最新数据

2026-12-14 更新到 2026-12-11（用户要求「将上线的网站看板数据更新到最新的行情」；12-11 是更新时最近一个收盘的交易日）。上一次是 2026-12-09 更新到 2026-12-07（当时截止日取 12-07，因为用户的 iFinD IV 文件只到 12-07）。顺序如下，每步都只追加截止日以前的新日子，写入前先整份备份数据目录：

1. 旧系统采集的部分（指数日线、序列、股票列表、个股日线）：`scripts/update_collect.py <数据目录> <旧系统 v0.3 目录> <截止日>`。
2. 个股 ST、市净率：`scripts/update_fundamentals.py --data <数据目录> --end <截止日>`（baostock，进程别多于 2 个，见下）。
3. tushare：`scripts/fetch_tushare.py --token-file <token 文件> --qe <qe 目录> --end <截止日> --years <年>-<年> --stage fund_basic update daily_basic build`。`update` 按交易日补 ETF 份额、ETF 日线和中金所期指，`daily_basic` 补个股每日指标，`build` 重建 `etf-ts/`。财报（`fin`）和季度 GDP 只在有新报告期时才需要重抓。
4. 补充数据：`scripts/fetch_lib.py --data <数据目录> --out <qe 目录>/data/lib-extra --end <截止日> --stage opt_sse opt_szse csi_style sw_style sw_l1 sw_clf`。沪深300 成分（`hs300`，每月初快照）只在跨月时才需要重抓。
   - 用户提供的文件（用户 2026-12-10 要求这两个指标改用它们）：`scripts/import_user_xlsx.py --out <qe 目录>/data/user-xlsx --erp <兴证金工改进股债性价比3.0 xlsx> --lppls <本周泡沫品种_LPPLS明细 xlsx>`，规整成 parquet。MS-30-01 取「改进股债性价比3.0分位数」，OS-06-01 取 LPPLS 明细「万得全A」页的 neg_conf；文件只到提供那天，之后的日子没有值（不向后填），三级指标页超过 10 个交易日会标「数据到 …」。新的一期来了只要重跑这一步（换了哪份传哪份）和下面的 `mstate lib`、`mstate site`。没有这两份文件时，OS-06-01 退回自己拟合（`mstate/lib/lppl.py`），MS-30-01 不出值。
   - 期权 IV（iFinD 文件以后的日子）：`scripts/build_iv_ts.py --qe <qe 目录> --end <截止日> --check-from 2024-01-01`，读 `<qe 目录>/data/p2-raw/tushare/` 里的期权日线、合约表、ETF 日线和 Shibor（这几张表要先取到截止日），见上面「三级指标库」的期权 IV 一条。
5. 重算：`mstate lib --end <截止日>`，再 `mstate run --end <截止日>`，然后重新生成 `docs/三级指标数据状态.md` 和 `docs/口径核对.md`。

12-11 这次更新：baostock 2 个进程没有被拒；乐咕乐股照旧报 KeyError（只是退路）；期权 IV 12-08～12-11 是 tushare 反推（用户 12-14 选的，见上）。作业 `qe/_jobs/20261214-07`（备份）～`-11`（验收）。

12-07 这次更新的两处情况：
- baostock 补到一半把本机列入黑名单（「黑名单用户，请与管理员联系」；12-08 并发 12 个进程、这次 6 个，都触发过）。有 265 只股票 12-03、12-04、12-07 三天没取到，市净率和市盈率改用 tushare 每日指标补（12-01 两个来源对 5158 只股票「PB<1」的判定全部一致），ST 标记沿用前一天（代码本来就向前沿用最多 5 天）。补了哪些记在数据目录的 `meta/fundamentals_tushare_fill.json`；baostock 能用以后，`update_fundamentals.py --since 2026-12-03 --codes-file <该文件>` 可以换回 baostock 的数。不补的话，这三天的破净率会因为少算 265 只而偏高约 0.4 个百分点。
- 旧系统的股票列表这次带上了北交所 358 只（以前北交所列表一直取失败），已去掉；`update_collect.py` 以后写股票列表时都会去掉北交所。

## 复现

```bash
python -m venv .venv && .venv/bin/pip install -e ".[fetch,test]"
.venv/bin/python -m pytest -q
# 数据目录结构见 mstate/data.py 开头；个股 ST / 市净率用下面的脚本从 baostock 补（可续跑）
.venv/bin/python -I scripts/fetch_fundamentals.py --data ~/data/a-share-market-state
# 2014-04 以前的历史（tushare，token 从文件读；可续跑），整理成 <数据目录>/hist/ 并对账
.venv/bin/python -I scripts/fetch_hist.py --token-file <token 文件> --qe <qe 目录> --stage cal daily basic stock_basic namechange index db fin
.venv/bin/python -I scripts/build_hist.py --data ~/data/a-share-market-state --qe <qe 目录>
.venv/bin/python -m mstate lib --data ~/data/a-share-market-state --extra <qe 目录>/data
.venv/bin/python -m mstate run --data ~/data/a-share-market-state
```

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
