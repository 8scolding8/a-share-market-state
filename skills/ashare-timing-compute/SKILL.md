---
name: ashare-timing-compute
description: A股择时看板的指标计算（任务书 P3-1）。把原始层整理成计算用的工作数据，再按 P0-1 最终版算全部三级指标、分位和历史证据；平时只算新增的几天（增量），每周整段重算一次兜底。采集完成后、生成信号之前用。
version: 1.0.0
license: Proprietary
required_environment_variables:
  - name: ASHARE_DATA_DIR
    prompt: 数据根目录（下面有 p2-raw/、a-share-market-state-ts/ 等）
    help: 例如 Windows 的 C:\Users\<用户>\Desktop\qe\data，Ubuntu 工作站上的 /srv/ashare/data
metadata:
  hermes:
    tags: [A股, 择时, 指标计算]
    related_skills: [ashare-timing-collect, ashare-timing-signal]
---

# 指标计算（ashare-timing-compute）

两步，都在仓库根目录运行：`python -m mstate build`（原始层 → 工作数据）、`python -m mstate lib`（三级指标库）。
平时用 `scripts/update.py` 串起来跑。

## 目录

| 用途 | 位置 | 说明 |
|---|---|---|
| 原始层 | `$ASHARE_DATA_DIR/p2-raw/tushare` | `ashare-timing-collect` 写的 |
| 工作数据 | `$ASHARE_DATA_DIR/a-share-market-state-ts` | `build` 写；`lib`、`run` 的 `--data` |
| 补充来源 | `$ASHARE_DATA_DIR/a-share-market-state` | tushare 没有的序列、日线，`build` 原样复制过来 |
| 补抓数据 | `$ASHARE_DATA_DIR` | `lib` 的 `--extra`。有 `p2-raw/tushare/trade_cal` 时，ETF 份额和收盘、期权成交量 PCR、中金所期指、沪深300 成分、估值（财报、每日指标）都从原始层读；其余仍读 lib-extra、iv-*、user-xlsx、etf-ms24（深交所份额对照）。设 `MSTATE_OLD_EXTRA=1` 退回旧目录（对账用） |
| 结果 | `<工作数据>/derived/lib_*` | lib_values / lib_pct（parquet）、lib_eval / lib_meta（json） |

## 步骤

1. 工作数据（默认只重建最后 40 个交易日并接到已存宽表上；`--full` 整段重建，约 10 分钟）：

   ```
   python -m mstate build --raw "$ASHARE_DATA_DIR/p2-raw/tushare" --out <工作数据> --supp <补充来源> [--end YYYYMMDD] [--full]
   ```

   生成 `panel/`（收盘、前收盘、成交额、换手率、最高价宽表）、`fund/`（ST、市净率、市盈率宽表）、`meta/stocks.parquet`、
   `bars/`（指数、申万一级、ETF 日线）、`series/`（两融、ETF 份额，按公布日）、`source.json`（每类数据的来源）、`build_report.json`（与已存宽表的差异）。
2. 三级指标库：

   ```
   python -m mstate lib --data <工作数据> --extra "$ASHARE_DATA_DIR" --incremental [--boot auto|always|never]
   ```

   - `--incremental`：个股面板只读最后 750 个交易日，按原公式算，倒数 250 行起替换已存结果、接上新日子；分位和历史证据按整段重算。
   - `--boot`：历史证据里两端分档的 bootstrap 检验最慢。`auto`（增量时默认）距上次超过 7 天才做，否则沿用上次的结果，`lib_eval.json` 的 `meta.boot_asof` 记统计截至日，网页上写明；`always` 每次都做。
   - 不加 `--incremental` 就是整段重算（约 20 分钟，内存峰值约 13 GB）。

## 什么时候必须整段重算

- 每周一次（兜底；也吸收原始层更早日期的修订）。
- 改了公式、参数、指标清单，或换了数据源。
- 增量报错「列与已存结果不同」或「没有对齐日」。
- 增量报告（`derived/lib_incremental.json`）里替换段改动的列很多、或改动出现在很早的日子，先查原始层修订日志。

## 增量是怎么保证对的

- 指标值只依赖过去的数据，旧日子的值不会因为新数据而变；回看期 500 行 ≥ 最长回看 400 行（微盘 400 选股、250 日高低点等）。
- 等权全A、微盘指数（累乘）按比例、涨跌家数线（累加）按差值在替换段第一天对齐已存的值；它们只以比值或差值进入指标，对齐不改变任何指标。
- 回看比 750 行还长的指标（现在只有 OS-14-01：MS-15-02 的 1260 日分位）列在 `mstate/lib/compute.py` 的 `POST_SPLICE`：先用已存结果 + 新算的依赖列拼成整段，再重算尾部。新加长回看指标要登记在这里。
- 长期停牌股的流通市值：窗口内一直停牌的股票没有成交额可反推，`Data.fmv_seed` 从窗口以前取最后一个有效值作起点（整段算时也是向前沿用这个值）。
- 分位排序前把数值取到 12 位有效数字（`pct.snap`）：滚动均值在整段算和从中间算时会差 1e-16，不取整会让并列名次翻转、分位差一档。
- 验收方法（12-14 做过）：把整段结果截到 12-07，用增量算到 12-11，和整段算到 12-11 的结果逐值比。

## 常见坑

- **pandas 必须关 numexpr**（`pd.set_option("compute.use_numexpr", False)`，`mstate/__init__.py` 已设）。12-09 查实：多线程 numexpr 在大宽表上偶尔算错，结果每次不同。自己写的大表脚本也要加。
- **前收盘先取整到分再用**（float32 存储会让涨跌停价半分进位出错），`round_cents` 已处理。
- **风格板块 MS-35-02/11**（P0-1 12-15 版）：6 个板块由申万一级行业按前一日流通市值加权拼成（`compute.py` 的 `SW_BOARDS`；权重取 tushare sw_daily 的指数流通市值 `extra.sw_l1_float_mv`，不是 MS-35-06 的个股加总 `ctx["weights"]`），板块内任一行业缺日收益或权重就记空；2014-02-21 以前 tushare 申万日线不全，没有读数。板块日收益存 `SWB_*` 辅助列。
- **按公布日的「20日累计」**（股东增减持 MS-23-01；新发基金 MS-20-01 12-15 删除前也用）用 `release_sum` 按时点算：首次公布日在近 20 日内的各期之和，每期取当时已公布的最新值，出了窗口以后的修订不计。12-14 修：以前把修订行按修订日整笔再计一次（旧采集任务重抓时把变了的旧期按抓取日记成修订），MS-20-01 在 12-11 读成 1,584，修后 70.0；只计差额也不对（旧期更正挤进当天，读成 221）。
- `--end` 要给交易日；不给时取中证全指日线最后一天。
- 机器忙时同步命令会超时：整段重算放后台跑，看日志。

## 验收

- 日志最后一行「指标库：N 个指标，起 ~ 止」，N 与上次相同（12-15 P0-1 删 6 个后为 131，原 133）。
- 增量：`lib_incremental.json` 的 `new_days` 等于新增交易日数；`changed_cols` 通常为 0，非 0 时 `changed` 里列出哪几列、哪几天，对照原始层修订日志能解释。
- 每周整段重算后和增量结果逐值比（`compare_derived.py` 的做法），差异 ≤ 1e-9；p 值类只在 bootstrap 截至日不同时有差。
