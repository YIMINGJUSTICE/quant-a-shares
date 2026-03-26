# tests/backtest/conftest.py
"""
共享 fixture 和 K线构造工具，供 ExitTracker / PortfolioState 测试使用。
"""
from __future__ import annotations

import datetime as dt
from datetime import date
from typing import List, Optional

import numpy as np
import pandas as pd
import pytest

from backtest import OpenPosition
from risk import SizedOrder


def make_exit_min1_bars(
    code: str,
    query_date: date,
    closes: Optional[List[float]] = None,
    volumes: Optional[List[float]] = None,
    highs: Optional[List[float]] = None,
    opens: Optional[List[float]] = None,
) -> pd.DataFrame:
    """
    构造 ExitTracker 测试用的1分钟K线（09:30~14:55，共236根）。
    上午：09:30~11:29 = 120根；下午：13:00~14:55 = 116根。
    默认 close=100.0，volume=1000，high=close+0.5，open=close。
    """
    # 上午 09:30-11:29
    times_am = (
        [dt.time(9, m) for m in range(30, 60)]    # 30根
        + [dt.time(10, m) for m in range(0, 60)]  # 60根
        + [dt.time(11, m) for m in range(0, 30)]  # 30根
    )
    # 下午 13:00-14:55（含14:55兜底清仓 bar）
    times_pm = (
        [dt.time(13, m) for m in range(0, 60)]    # 60根
        + [dt.time(14, m) for m in range(0, 56)]  # 56根（14:00-14:55）
    )
    all_times = times_am + times_pm
    timestamps = [dt.datetime.combine(query_date, t) for t in all_times]

    n = len(timestamps)
    if closes is None:
        closes = [100.0] * n
    if volumes is None:
        volumes = [1000.0] * n
    if highs is None:
        highs = [c + 0.5 for c in closes]
    if opens is None:
        opens = closes[:]

    df = pd.DataFrame({
        "code": code,
        "open": opens,
        "high": highs,
        "low": [c - 0.5 for c in closes],
        "close": closes,
        "volume": volumes,
        "money": [c * v for c, v in zip(closes, volumes)],
    }, index=pd.DatetimeIndex(timestamps))
    return df


def make_exit_min5_bars(
    code: str,
    query_date: date,
    closes: Optional[List[float]] = None,
    opens: Optional[List[float]] = None,
) -> pd.DataFrame:
    """
    构造 ExitTracker 测试用的5分钟K线（09:30~14:55，共48根）。
    上午：09:30~11:25 = 24根；下午：13:00~14:55 = 24根。
    """
    times_am = (
        [dt.time(9, m) for m in range(30, 60, 5)]   # 6根
        + [dt.time(10, m) for m in range(0, 60, 5)] # 12根
        + [dt.time(11, m) for m in range(0, 30, 5)] # 6根
    )
    times_pm = (
        [dt.time(13, m) for m in range(0, 60, 5)]   # 12根
        + [dt.time(14, m) for m in range(0, 56, 5)] # 12根（14:00~14:55）
    )
    all_times = times_am + times_pm
    timestamps = [dt.datetime.combine(query_date, t) for t in all_times]

    n = len(timestamps)
    if closes is None:
        closes = [100.0] * n
    if opens is None:
        opens = closes[:]

    df = pd.DataFrame({
        "code": code,
        "open": opens,
        "high": [c + 0.5 for c in closes],
        "low": [c - 0.5 for c in closes],
        "close": closes,
        "volume": [2000.0] * n,
        "money": [c * 2000 for c in closes],
    }, index=pd.DatetimeIndex(timestamps))
    return df


def make_open_position(
    code: str = "000001.XSHE",
    buy_price: float = 100.0,
    hold_days: int = 1,
    peak_price: Optional[float] = None,
    trailing_activated: bool = False,
    signal_type: str = "A",
) -> OpenPosition:
    """构造测试用 OpenPosition。"""
    return OpenPosition(
        code=code,
        signal_type=signal_type,
        buy_date=date(2025, 1, 1),
        buy_price=buy_price,
        shares=1000,
        peak_price=peak_price if peak_price is not None else buy_price,
        trailing_activated=trailing_activated,
        hold_days=hold_days,
        status="active",
    )


@pytest.fixture
def sample_params():
    """最小化 params 供 ExitTracker / Engine 测试使用。"""
    return {
        "risk": {
            "stop_loss_pct": 0.03,
            "max_holding_days": 3,
        },
        "exit": {
            "trailing_activation": 0.01,
            "trailing_stop_pct": 0.005,
            "volume_lookback": 5,
            "volume_confirm_ratio": 1.0,
        },
        "backtest": {
            "initial_cash": 1_000_000,
            "buy_cost_rate": 0.0013,
            "sell_cost_rate": 0.0023,
        },
    }


def make_sized_order(
    code: str = "000001.XSHE",
    signal_type: str = "A",
    size_yuan: float = 100_000,
) -> SizedOrder:
    """构造测试用 SizedOrder（仓位已计算的买入指令）。"""
    return SizedOrder(code=code, signal_type=signal_type, score=0.8, size_yuan=size_yuan)
