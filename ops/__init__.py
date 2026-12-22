"""每日流程：抓数据 → 算 → 更新网站 → 检查 → 提交 → 推送，以及定时、体检、搬迁。用法见仓库根目录 DEPLOY.md。

  python -m ops doctor [--online]      体检：环境、数据、令牌、仓库、定时器
  python -m ops daily                  跑一次每日流程（没有新交易日就什么都不做）
  python -m ops push                   把检查通过的提交推送到 GitHub，并核对线上网站
  python -m ops status                 看最近一次的结果
  python -m ops timers install|status|remove|print      装或卸定时器（Linux 用 systemd，Windows 用任务计划程序）
  python -m ops pack --to <目录>       打成一个能搬走的文件夹（代码 + 数据 + 文件清单）
  python -m ops verify                 搬到新机器后，按清单核对数据文件

每条命令的最后一行只有三种：
  FLOW OK …      做完了
  FLOW WAIT …    数据还没出齐，下一档会自动再试，不用管
  FLOW HUMAN …   要人处理，后面写明原因
"""
