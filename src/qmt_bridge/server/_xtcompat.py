"""xtquant.xtdata 兼容层。

不同版本的 xtquant 暴露的函数名 / 参数差异较大。本模块提供：

1. ``safe_call(name, *args, default=, **kwargs)`` —— 调用 xtdata.<name>；
   不存在或失败时返回 default
2. ``NOT_AVAILABLE`` 哨兵：用于区分 "API 不存在" 与 "API 返回空"
3. 一组对 xtquant 不存在的接口的兜底实现（用 hardcoded 数据或派生实现）

设计原则：
- 不在 import 阶段引发任何异常
- API 不存在时优先返回合理空值（[]/{}）+ 写 warning，让客户端不挂掉
- 真正"调用了但底层失败"的场景，仍透传异常
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("qmt_bridge")


NOT_AVAILABLE = object()


# 主要市场列表（xtquant 不暴露 get_markets，使用 hardcoded 常量）
HARDCODED_MARKETS: list[str] = ["SH", "SZ", "BJ", "CFE", "DCE", "SHFE", "CZCE", "INE", "GFE"]

# K 线周期列表（xtquant 不暴露 get_period_list）
HARDCODED_PERIODS: list[str] = [
    "tick",
    "1m",
    "5m",
    "15m",
    "30m",
    "60m",
    "1d",
    "1w",
    "1mon",
    "1q",
    "1hy",
    "1y",
]

# 财务报表常用表名列表（xtquant 不暴露 get_financial_table_list）
HARDCODED_FINANCIAL_TABLES: list[str] = [
    "Balance",        # 资产负债表
    "Income",         # 利润表
    "CashFlow",       # 现金流量表
    "Capital",        # 股本结构表
    "Holdernum",      # 股东人数表
    "Top10holder",    # 前十大股东
    "Top10flowholder", # 前十大流通股东
    "PershareIndex",  # 每股指标
]

# A 股标准交易时段（上交所/深交所，xtquant 不暴露 get_trading_period 时使用）
DEFAULT_TRADING_PERIOD = [
    ["09:30:00", "11:30:00"],
    ["13:00:00", "15:00:00"],
]


def safe_call(xtdata, name: str, *args, default: Any = None, **kwargs) -> Any:
    """调用 ``xtdata.<name>(*args, **kwargs)``，不存在或失败时返回 default。

    Args:
        xtdata: ``xtquant.xtdata`` 模块。
        name: 要调用的属性名。
        *args, **kwargs: 转发给目标函数。
        default: API 不存在或调用失败时返回的默认值。

    Returns:
        函数调用结果，或 default。
    """
    fn = getattr(xtdata, name, None)
    if fn is None:
        logger.warning("xtdata.%s 在当前 xtquant 版本中不可用，返回默认值", name)
        return default
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        logger.warning("xtdata.%s 调用失败: %s", name, exc)
        return default


def has_attr(xtdata, name: str) -> bool:
    """xtdata 是否暴露了指定函数。"""
    return getattr(xtdata, name, None) is not None
