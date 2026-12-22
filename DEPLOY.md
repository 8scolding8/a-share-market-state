# 每日自动更新与部署

整套流程在这个仓库里：抓数据 → 计算 → 更新网站 → 检查 → 提交 → 推送到 GitHub。Windows 和 Ubuntu 用同一套命令，路径都写在一份配置里，整个文件夹可以搬到别的机器。

## 每天发生什么

| 步骤 | 做什么 | 出问题时 |
|---|---|---|
| 1. 定日期 | 北京时间 18:00 以后更新到当天，之前更新到上一个交易日。网站已经到这一天就直接结束 | — |
| 2. 抓数据 | tushare 增量采集并校验 | 当天的数据没出齐，或只出了一部分：停下，下一档再试 |
| 3. 计算 | 平时只算新增的几天；距上次整段重算满 7 天，这次整段重算 | — |
| 4. 检查 | 新增的每个交易日指标齐不齐、有没有离谱的数、旧日子的市场状态变没变、每份网站数据都到截止日、有没有泄露本机信息、数据和网站的全部自动测试 | 增量没过就整段重算再查一遍；还不过就不发布，网站保持上一版 |
| 5. 提交 | 只提交 `docs/` 里的网站文件，时间记 UTC | 有别的改动就停下 |
| 6. 推送 | 只推检查通过的提交，再核对线上网站和提交里的一致 | 中间夹着没检查过的提交就停下，等人推 |

- 时间：周一到周五，北京时间 18:30、19:30、20:30、21:30、22:30 五档。前一档做完了，后面几档发现没有新交易日就直接结束。
- 关机错过的，开机后补跑；漏掉的几个交易日一次补齐。
- 同一天用同一版代码算出来两次都没过检查，就不再自动重试，等人处理。
- 旧日子的市场状态和第一次发布时比，累计改了 3 天以上就不发布。改了公式或参数、历史本来就该变时，用 `--accept-history` 放行。
- 有数据没出齐、或有指标当天没有读数但不影响市场状态时照常发布，并在结果和提交说明里写明缺了什么；下一个交易日更新时会自动补上。
- 检查没过、数据没出齐或中途断电，计算结果都会退回这次运行之前的样子，下一次从干净的状态开始。所以 `runtime/undo.txt` 还在时不要手工重算，先让它自动跑一次。

## 命令

在仓库根目录运行。最后一行只有三种：`FLOW OK`（做完了）、`FLOW WAIT`（等数据，会自动再试）、`FLOW HUMAN`（要人处理，后面写明原因）。

| 命令 | 作用 |
|---|---|
| `python -m ops status` | 看最近一次的结果；该更新没更新、提交了没推送也会在这里报出来 |
| `python -m ops daily` | 手动跑一次；`--full` 整段重算，`--force` 没有新交易日也跑，`--accept-history` 改了公式或参数、历史状态本来就该变时放行 |
| `python -m ops push` | 推送检查通过的提交，核对线上 |
| `python -m ops doctor --online` | 体检：依赖、数据、令牌、磁盘、仓库、网络 |
| `python -m ops timers install` | 装定时器（`status` 查看，`remove` 卸掉） |
| `python -m ops pack --to <新目录>` | 打包成能搬走的文件夹 |
| `python -m ops verify` | 搬完以后按清单核对数据 |

## 文件放在哪

| 位置 | 内容 | 进仓库 |
|---|---|---|
| `config/ops.toml` | 默认配置 | 是 |
| `config/local.toml` | 这台机器的配置，同名项以它为准 | 否 |
| `data/` | 数据，约 2.5 GB。可以用 `[paths] data` 指到别处 | 否 |
| `secrets/tushare_token.txt` | tushare 令牌（文件里只有一个令牌），也可以用环境变量 `TUSHARE_TOKEN` | 否 |
| `runtime/` | `today.txt` 三行结论，`last.json` 最近一次的详细记录，`runs/` 最近 3 次的日志和备份 | 否 |

## 搬到新机器（例如 Ubuntu 工作站）

要求：Python 3.13、git、能访问 tushare、中证指数、东方财富和 GitHub；内存 24 GB 以上最好：平时每天的增量峰值约 3 GB、测试约 4 GB，每周一次的整段重算约 13 GB；Linux 上可用内存不够时会自动跳过整段重算并在结果里说明，磁盘留 15 GB。

1. 旧机器上打包，然后把整个文件夹拷过去：

   ```
   python -m ops pack --to <新目录>
   ```

2. 新机器上，在这个文件夹里装依赖、核对数据：

   ```
   python3 -m venv .venv
   .venv/bin/python -m pip install -r requirements.lock
   .venv/bin/python -m ops verify
   ```

3. 把 tushare 令牌放进 `secrets/tushare_token.txt`；给 git 配好能推送这个仓库的凭据（例如只对这个仓库有写权限的部署密钥）。
4. 体检，通过后跑一次，再装定时器：

   ```
   .venv/bin/python -m ops doctor --online
   .venv/bin/python -m ops daily
   .venv/bin/python -m ops timers install
   ```

5. 旧机器上卸掉定时器：`python -m ops timers remove`。同一时间只能有一台机器在跑，否则两边的提交会分叉。

## 计算和推送分在两台机器

计算的机器上没有 GitHub 凭据时用这种方式：在 `config/local.toml` 写

```toml
[publish]
push = "other"
```

计算的机器装 `timers install`；能推送的那台（要能看到同一个仓库文件夹）装 `timers install --role push`，每 10 分钟检查一次，有检查通过的提交就推。

把每日更新搬到 Linux、只把整段重算留在 Windows 的做法还没写进代码，试跑结论和设计见 [DEPLOY-LINUX.md](DEPLOY-LINUX.md)。

## 数据库建好以后换哪里

现在第 2 步直接从 tushare 抓到 `data/p2-raw/tushare/`。以后改由数据库供数，只换这一步，后面的计算、检查、发布都不动：

- 看板用到的 27 张表，自建数据库 EAQS-db 的登记里都有（2026-12-22 核对过）。表和字段见 `mstate/collect/specs.py` 的 `SPECS` 和 `F`；文件怎么放见 `skills/ashare-timing-collect/SKILL.md` 的「原始层」。
- 从数据库按同样的格式写出这些文件，再运行 `mstate collect` 里的同一套校验。
- 切换前用同一个截止日各算一遍，全部指标逐值相同才换。

## 仍要人给的文件

这几样没有自动来源，停在文件给到的那天，不影响其余指标更新：

- 兴证金工股债性价比、LPPLS 负向泡沫置信：给新文件后用 `scripts/import_user_xlsx.py` 导入（见 README「用户提供的文件」）。
- 期权 IV 不用再给：iFinD 文件以后的日子由 tushare 期权收盘价反推，ETF 除息也会自动处理。
