---
name: ashare-timing-signal
description: A股择时看板的信号与看板（任务书 P3-2）。按方案 v3.1 合成趋势分和温度分、判定 3×3 市场状态（含确认、override、底部修复），按框架判定标准第 10–13 行给超跌分级，生成看板网站和评估报告；每天的判定都能回溯到具体指标。指标计算完成后用。
version: 1.0.0
license: Proprietary
required_environment_variables:
  - name: ASHARE_DATA_DIR
    prompt: 数据根目录（下面有 a-share-market-state-ts/）
    help: 例如 Windows 的 C:\Users\<用户>\Desktop\qe\data，Ubuntu 工作站上的 /srv/ashare/data
metadata:
  hermes:
    tags: [A股, 择时, 市场状态, 超跌, 看板]
    related_skills: [ashare-timing-collect, ashare-timing-compute]
---

# 信号与看板（ashare-timing-signal）

命令 `python -m mstate run`（v3.1 状态 + 评估 + 网站），在仓库根目录运行。要先跑完 `ashare-timing-compute` 的 `lib`：
v3.1 用到的 IV、全A PE、国家队 ETF 由指标库换入（`mstate/bridge.py`），超跌分级直接取指标库的分位。

## 步骤

```
python -m mstate run --data <工作数据> --incremental [--docs <网站目录>] [--end YYYY-MM-DD]
```

- `--incremental`：个股面板只读最后 750 个交易日，算法同指标库（见 `ashare-timing-compute`）；分位、状态机、评估按整段重算（状态机约 1 秒）。12-14 实测增量约 2 分钟（117 秒），与整段重算的结果逐值相同（差 ≤ 1e-9）。
  参数网格和趋势映射常数寻优只依赖前段（2015–2019），结果按输入哈希缓存在 `derived/eval_cache.json`，前段数据不变就直接用。
- 不加 `--incremental` 就整段重算（约 12 分钟）。每周一次，或改了参数、公式、数据源时必须整段。
- `--docs` 省略时写仓库的 `docs/`（线上网站就是它）；预览和测试时指到别处。
- 只改了页面、不用重算时：`python -m mstate site --data <工作数据> [--docs ...]`（约 20 秒）。

## 产物

| 文件 | 内容 |
|---|---|
| `derived/daily.parquet` | 每天的状态：趋势分、温度分、各子项打分、档位、网格 ①～⑨、确认计数、过渡态与方向、override、底部修复、提示 |
| `derived/indicators.parquet`、`percentiles.parquet` | v3.1 用到的指标原值和分位 |
| `derived/eval.json`、`info.json` | 前后段验证、切换稳定性、参数敏感性；数据来源与覆盖 |
| `derived/incremental.json` | 增量时：替换段、新增天数、有改动的列 |
| `docs/` | 看板（市场状态 01–03、超跌分级、三级指标、低频信号） |
| `docs/评估报告.md` | 评估报告 |

## 回溯：这一天的判定是被哪些指标触发的

- **市场状态**：`daily.parquet` 当天一行就是完整的判定链。
  - 趋势分 = 五项子打分均值（`t_wa_ma`、`t_ew_ma`、`t_slope`、`t_breadth`、`t_mom`），每项对应的三级指标编号和读数见看板「指标拆解」。
  - 温度分 = RV、IV、平均相关性、情绪极端度的分位等权（`rv`、`corr`、`senti`；`heat` / `panic` 是情绪的两边）。
  - `trend_cand` / `trend_cnt`、`temp_cand` / `temp_cnt` 是待切换的档和已连续确认的天数；`override`、`panic_ovr`、`panic_aux` 记恐慌 / 过热改判；`warnings` 列出当天提示。
- **超跌分级**：在 `mstate site` 时由 `mstate/lib/oversold.py` 现算，取 `lib_pct` 的分位，按价格、广度、波动、情绪四类数「进入 5% / 1% 分位」的指标；看板超跌分级页列出当天进入的每个指标。
- **三级指标卡片**：每张卡片写读数、分位、所在档和这一档之后的历史统计；星级与 p 值的统计截至日见页头。

## 规则从哪里来

- 判定规则一律按方案 v3.1 原文和框架判定标准原文；改口径要投资经理确认，看板上的偏离都写成「修改建议」。
- 参数在 `config/params.yaml`（趋势 20 日线、确认 5 天等是用户 12-09 定的），超跌分级在 `config/oversold.yaml`。
- 看板不出仓位建议（框架「仓位」表另议）。

## 常见坑

- **先 `lib` 再 `run`**：`run` 从 `derived/lib_values.parquet` 换入 IV、PE、ETF；顺序反了会用上一次的值。
- 状态从截止日的数据算，趋势分五项要齐全才出数；加权全A 日线比个股晚到时，状态截至日跟加权全A 走（方法页写明）。
- 改了 `docs/style.css`、`app.js`、`lib.js` 等手写文件后要重新 `site`，测试会核对 `?v=` 版本号与文件哈希。
- 增量报「列与已存结果不同」时整段重算。

## 验收

- `python -m pytest -q -p no:cacheprovider` 全过（真实数据测试要设 `MSTATE_DATA`、`MSTATE_EXTRA`）。
- 截止日以前的判定与上一次逐值相同（只有替换段内能被原始层修订解释的差异）。
- 看板截止日、读数与 `daily.parquet` 最后一行一致；浏览器打开无报错。
- 浏览器验收分两档（12-15 定）：只更新数据时跑主图冒烟那一组；改了代码或每周 `--full` 之后跑全部 7 组。
