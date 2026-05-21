# signals/exit/fixed_hold_high.py
"""FixedHoldHighExit：持有 N 日后在当日最高价出场。

适合「次日找高点卖出」场景：尾盘买进（today_close entry），次日以日内最高价卖出。
price_basis="today_high" — 理想化假设，实盘需挂涨停单或追价。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class FixedHoldHighExit(ExitSignal):
    """持有满 N 个交易日后，以当日最高价出场。"""

    def __init__(self, hold_days: int = 1):
        if hold_days < 1:
            raise ValueError(f"hold_days 需 >=1，收到 {hold_days}")
        self.hold_days = hold_days

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        if position.hold_days >= self.hold_days:
            return ExitDecision(
                should_exit=True,
                reason=f"hold_{self.hold_days}d_high",
                price_basis="today_high",
            )
        return ExitDecision(should_exit=False, reason="")
