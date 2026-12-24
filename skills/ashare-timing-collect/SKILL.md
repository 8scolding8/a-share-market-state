---
name: ashare-timing-collect
description: A股择时看板的原始数据采集（任务书 P2-2～P2-4）。用 tushare 按模块增量采集个股、指数、基金、衍生品、资金、财报到原始层，回取最近几天核对修订，最后做完整性校验。要更新看板数据、补采某个模块、或检查原始数据缺没缺时用。
version: 1.0.0
license: Proprietary
required_environment_variables:
  - name: TUSHARE_TOKEN
    prompt: tushare token
    help: 在 tushare 个人主页复制；只放环境变量，不写进任何文件或日志
  - name: ASHARE_DATA_DIR
    prompt: 数据根目录（下面有 p2-raw/）
    help: 例如 Windows 的 C:\Users\<用户>\Desktop\qe\data，Ubuntu 工作站上的 /srv/ashare/data
metadata:
  hermes:
    tags: [A股, 择时, 数据采集, tushare]
    related_skills: [ashare-timing-compute, ashare-timing-signal]
---

# 原始数据采集（ashare-timing-collect）

代码在仓库 `mstate/collect/`，命令是 `python -m mstate collect`。在仓库根目录运行。

## 什么时候用

- 平时不用单独跑：每天的自动更新（`ashare-timing-daily`，`python -m ops daily`）已经把采集、计算、网站、检查和推送串好。
- 只补某一类数据：用 `--modules` 只跑那几个模块。
- 怀疑原始数据缺了或被改过：看本次的 `report.json` 和 `revisions` 日志。

## 原始层（P2-3）

`$ASHARE_DATA_DIR/p2-raw/tushare/<接口>/`：

| 取法 | 文件 | 例子 |
|---|---|---|
| 逐交易日 | `<接口>[_<变体>]_<年>.parquet` | daily、adj_factor、daily_basic、stk_limit、stock_st、opt_daily_SSE |
| 一个代码一个文件 | `<代码，点换下划线>.parquet` | index_daily/000985_CSI、sw_daily、fund_daily、fund_share |
| 按区间、按年一个文件 | `<接口>_<年>.parquet` | report_rc（券商盈利预测，回取 20 天） |
| 一个文件按区间 | `<名>.parquet` | margin_SSE、index_dailybasic_000985_CSI、fut_daily_CFFEX、shibor、stk_holdertrade |
| 整表快照 | `<名>.parquet` | stock_basic_L/D/P、namechange_all、fund_basic_E、opt_basic、cn_gdp |
| 按报告期 | `<名>.parquet` | income_vip、balancesheet_vip（每次重取最近 6 期） |

- 每行带 `_src`（来源）和 `_fetched_utc`（采集时间）；回取时值没变的行保留原采集时间。任一数值都能追到来源和第一次采到的时间。
- `p2-raw/_log/`：`runs.jsonl`（每次运行一行）、`state.json`（不定期数据取到哪天）。
- `p2-raw/tushare/_log/revisions.parquet`：历次修订（哪个文件、哪一行、哪一列、旧值、新值、采集时间）。

## 步骤

1. 设好 `TUSHARE_TOKEN`、`ASHARE_DATA_DIR`。
2. 运行（截止日省略时：今天日线已发布就取今天，否则取前一个交易日）：

   ```
   python -m mstate collect --raw "$ASHARE_DATA_DIR/p2-raw" --log <本次日志目录> [--end YYYYMMDD] [--modules stock,index]
   ```

   模块：`cal`（交易日历）、`meta`（股票 / 基金 / 期权 / 期货合约表、改名、GDP、申万成分）、`stock`、`index`、`fund`、`deriv`（期权、期货、shibor）、`flow`（两融、股东增减持）、`fin`（财报）。每个模块可以单独运行、单独重跑。
3. 看结果：退出码 0 = 全部通过；2 = 有失败或校验不通过，**停下，不要往下算**。
   本次日志目录里有 `report.json`（逐数据集的新增 / 修订 / 校验）、`calls.jsonl`（每次调用）、改动文件的备份。

## 增量规则

- 每个数据集从「已存最后一天往前 5 个交易日」取到截止日（`--refetch` 可改）。回取的日子与已存的逐值比，不同的写进修订日志并用新值，不会悄悄覆盖。
- 从不整份覆盖历史。改动的文件先备份到本次日志目录。
- 快照表整表重取，只增改不删（已存有、这次没取到的行保留，并在报告里计数）。
- 一年没数的代码（退市、停发）不再每天去取。

## 完整性校验（P2-4）

截止日往前 10 个交易日：

- 每个交易日都有数（发布滞后以内的只记提醒：两融、ETF 份额是 T+1）；
- 行数不比前 20 天中位数少太多：个股日线、每日指标、复权因子 3%，ST 名单 50%，其余 10%；
- 个股日线没有整天照抄前一天（开高低收量额全同的比例 > 50% 记失败）；
- 深交所 ETF 份额没有整天照抄（tushare 2025-07-08 出过）；
- 收盘价 > 0、成交额 ≥ 0、换手率在 0～100。

核心数据（个股日线、复权因子、每日指标、ST 名单、指数日线）缺了记 FAIL，其余记 WARN。

## 常见坑

- **token 只从环境变量读**，不写进文件、日志、命令行参数。日志和报告里不出现 token。
- **单位**：daily 成交额是千元、成交量是手；index_daily、fund_daily 同样；sw_daily 成交量、成交额是万；fund_share 是万份。换算在 `mstate build` 里做，原始层保持接口原样。
- **ST 名单**用 `stock_st`（按交易日的当日名单，2002 年起每个交易日都有）。旧系统的 baostock 不再用。
- **财报接口**单次有行数上限，必须翻页到空；晚报、更正靠「每次重取最近 6 个报告期」补上。
- **限额**：hk_daily 每天 5 次（12-14 实测），不在每日采集里。券商盈利预测 report_rc 12-14 时每天只能取 10 次，12-15 起没有限制，12-23 起每天采（按年一个文件，回取 20 天）；它标了 `optional`，取不到时先等后面几档，最后一档用已存的数算。
- **tushare 没有、只能用补充来源的**（P1 第二版结论 + 12-14 换源对账）：
  - 用户 12-16 定「全部用 tushare」，补充来源只剩 tushare 确实没有的。由 `scripts/fetch_supp.py` 更新（`update.py` 的 supp 步），`mstate build` 原样复制：中证全指股息率、10 年国债收益率（东方财富，P1 定的替代源；yc_cb 要单独开通）。每天只取这 2 样（中证全指滚动市盈率 12-24 起用 tushare `index_dailybasic`，当日盘后可用）。南向资金随 MS-21-02 删除不再取；重要股东增减持 12-16 起用原始层的 `stk_holdertrade`（金额由 `mstate build` 的 `build_insider` 算，剔除不是二级市场买卖的变动，规则见该函数），不再取东方财富明细；新发基金随 MS-20-01 删除不再取；其余旧任务的文件看板不读，不再取；
  - `scripts/fetch_lib.py`（`update.py` 的 libextra 步）12-16 起只取中证风格指数（中证全指低波动 932833 tushare 只有 2026-11-24 起）；官网当晚没给到的日子，计算时用 tushare 同一只指数的收盘补（12-22 起）。交易所期权分品种统计（持仓量 PCR 改用 tushare `opt_daily` 的 oi，当天到期的合约不计）、申万官网行业归属（改用 tushare `index_member_all`）、申万一级日报 sw_l1 12-16 起不取；申万大类风格 801271～801276 12-15 起不取（MS-35-02/11 改由申万一级拼板块，用户 12-15 定）；
  - 要给补充来源加任务时，先在 `mstate/` 里查有没有代码读它（`series_pit`、`series_raw`、`bars`），没人读的不加进每日更新。
  - 股债性价比 3.0（MS-30-01，12-23 起自己算）：美元兑人民币在岸价、中长期贷款余额、H 股和 B 股股本 tushare 都没有，由 `scripts/fetch_erp3.py` 取（`update.py` 的 erp3 步）；美国国债（`us_tycr`）和 A+H 名单（`stk_ah_comparison`）走 tushare。
  - 期权 IV：2015 年起整段用 tushare 期权收盘价反推，历史合约条款借用户 iFinD 文件的记录（`scripts/build_iv_ts.py`，`update.py` 的 iv 步）。
- 数据源被封、被限流时不要加大并发；baostock 6 个进程就被拉黑过（12-14 起不再用 baostock）。

## 验收

- `report.json` 的 `ok` 为 true，`checks` 里没有 FAIL。
- 修订格数不大（日常是 0 或个位数）；大量修订先看 `revisions` 日志再决定要不要算。
- 截止日的个股日线行数 ≈ 当天上市交易的 A 股数（5,000 只以上）。
