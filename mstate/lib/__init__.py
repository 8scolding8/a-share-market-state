"""三级指标库：按《P0-1 最终版》逐条计算 153 行（138 个独立指标 + 15 个复用）的读数、滚动分位和历史证据。

分类、顺序、公式文字一律取自 config/p01_catalog.json（scripts/build_catalog.py 从 xlsx 生成）；
数据状态、单位和来源说明在 config/p01_status.yaml。方案 v3.1 的计算（mstate/inputs.py 等）不受影响。
"""
