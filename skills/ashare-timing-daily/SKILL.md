---
name: ashare-timing-daily
description: 值守 A股择时看板的每日自动更新。系统定时器每个交易日晚上自动抓数据、计算、检查、发布；用本技能查看当天结果、报告异常、在新机器上接手。用户问“看板今天更新了吗”“为什么没更新”，或每晚例行查看时用。
version: 1.0.0
license: Proprietary
metadata:
  hermes:
    tags: [A股, 择时, 每日更新, 运维]
    related_skills: [ashare-timing-collect, ashare-timing-compute, ashare-timing-signal]
---

# 每日更新值守（ashare-timing-daily）

所有命令在看板仓库的文件夹里执行。Linux 用 `.venv/bin/python`，Windows 用装好依赖的 python。只看命令的最后一行。

## 规则

1. `FLOW OK`：正常，把这一行报告给负责人。
2. `FLOW WAIT`：数据还没出齐，定时器下一档会自动再试，不用处理。
3. `FLOW HUMAN`：把这一行原样发给负责人，停下。
4. 不改代码、数据和配置；不删任何东西；不把令牌写进文件或消息。
5. 不要自己另外定时跑 `daily`：触发只由系统定时器负责。

## 每天（北京时间 23:00 以后）

```
python -m ops status
```

休市日没有新结果，看到的是上一个交易日的。

## 负责人让你重跑时

```
python -m ops daily --force
```

一轮约半小时，整段重算约 50 分钟，放后台跑。

## 接手新机器

照 `DEPLOY.md` 的「搬到新机器」一步一步做，每条命令的最后一行都要是 `FLOW OK` 才做下一步。
