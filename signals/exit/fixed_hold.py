"""FixedHoldExit：持有 N 日后强制 T+1 开盘出场。

这是兜底机制——防止 SignalDrivenExit 的信号永不触发导致永久持仓。
也等价于现有 ep01-11 的"持有 N 日"逻辑（回归测试基准）。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class FixedHoldExit(ExitSignal):
    """持有 N 日后强制 T+1 开盘出场。"""

    def __init__(self, hold_days: int):
        if hold_days < 1:
            raise ValueError(f"hold_days must be >= 1, got {hold_days}")
        self.hold_days = hold_days

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        if position.hold_days >= self.hold_days:
            return ExitDecision(
                should_exit=True,
                reason=f"fixed_hold_{self.hold_days}d",
                price_basis="today_open",
            )
        return ExitDecision(should_exit=False, reason="")
