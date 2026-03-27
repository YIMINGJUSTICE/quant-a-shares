# backtest/__init__.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, time
from typing import Dict, List

import pandas as pd


@dataclass
class ExitEvent:
    """ExitTracker.simulate_day() 返回的出场信号。"""
    exit_price: float
    exit_reason: str       # "stop_loss" / "trailing" / "hard_exit"
    exit_bar_time: time


@dataclass
class OpenPosition:
    """
    回测引擎内部持仓记录（比 M4 的 Position 含更多追踪止盈状态）。
    hold_days：买入当日=0，次日起算=1，以此类推。
    """
    code: str
    signal_type: str
    buy_date: date
    buy_price: float           # 含买入成本（actual_buy_price = raw × 1.0013）
    shares: int
    peak_price: float          # 历史最高价，engine 跨日维护
    trailing_activated: bool   # 追踪止盈是否已激活
    hold_days: int             # 持仓天数（买入当日=0）
    status: str                # "active" / "limit_down_pending"


@dataclass
class TradeRecord:
    """每笔已完成交易记录。"""
    code: str
    signal_type: str
    buy_date: date
    buy_price: float           # 含买入成本
    sell_date: date
    sell_price: float          # 含卖出成本（已扣除）
    exit_reason: str           # "trailing"/"stop_loss"/"hard_exit"/"limit_down_exit"
    pnl_ratio: float           # (sell_price - buy_price) / buy_price
    # 机会成本追踪字段（simple_exit_mode 日末回填，其他模式保持 0.0）
    sell_day_open: float = 0.0   # = sell_price（引擎日末显式赋值）
    sell_day_high: float = 0.0   # T+1 当日最高价
    intraday_upside: float = 0.0 # (sell_day_high - sell_price) / sell_price
    market_cap_b: float = 0.0    # 买入时流通市值（亿元）


@dataclass
class BacktestResult:
    """回测引擎最终输出。"""
    trades: List[TradeRecord]
    daily_nav: pd.Series       # index=date, value=净值比（初始=1.0）
    metrics: Dict[str, float]  # overall 指标
    by_signal: Dict[str, Dict[str, float]]  # 按信号类型分组指标


__all__ = ["ExitEvent", "OpenPosition", "TradeRecord", "BacktestResult"]
