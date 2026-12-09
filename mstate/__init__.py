"""A股全市场状态判断（按《全覆盖方案 v3.1》与 P0-1 三级指标口径）。"""
import pandas as pd

__version__ = "0.1.0"

# pandas 对超过 100 万个元素的运算默认交给 numexpr 多线程算。12-09 实测（numexpr 2.14.1、16 线程、个股宽表）：
# 同一份数据重复算同一段个股收益，numexpr 的 360 次调用里有 4 次结果与 numpy 不同（减、除、条件取值都出过错，
# 有的整块结果全错），等权全A 因此每次运行都可能不同；关掉 numexpr 后 30 次全同。只要导入 mstate 就关掉。
pd.set_option("compute.use_numexpr", False)
