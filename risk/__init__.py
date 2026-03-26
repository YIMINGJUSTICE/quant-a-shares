# risk/__init__.py
from dataclasses import dataclass
from typing import List


@dataclass
class Position:
    """单只持仓记录。current_price 由 M5 在每日收盘后填入。"""
    code: str
    cost_price: float     # 买入均价（元/股）
    current_price: float  # 当日收盘价（元/股），用于计算持仓市值
    quantity: int         # 持仓股数（整手）
    days_held: int        # 持仓天数（买入次日起算为第1天）
    signal_type: str      # "A" / "B" / "C"


@dataclass
class Portfolio:
    """账户当前状态快照。net_value 须在每日收盘后更新。"""
    net_value: float           # 账户净值（现金 + 持仓市值，元）
    positions: List[Position]  # 当前持仓列表（空列表代表空仓）


@dataclass
class RiskState:
    """跨日风控状态，由 M5 回测引擎维护并传入。"""
    weekly_pnl_ratio: float = 0.0    # 本周已实现盈亏 / 净值（负数为亏）
    monthly_pnl_ratio: float = 0.0   # 本月已实现盈亏 / 净值
    consecutive_losses: int = 0       # 当前连续亏损笔数


@dataclass
class SizedOrder:
    """带仓位的买入订单，M4 输出给 M5 执行。"""
    code: str
    signal_type: str
    score: float
    size_yuan: float   # 建议买入金额（元）
