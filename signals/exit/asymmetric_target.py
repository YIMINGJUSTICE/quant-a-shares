# signals/exit/asymmetric_target.py
"""AsymmetricTargetExit：非对称止盈止损出场。

take_pct 可以不等于 stop_pct，实现「宽止盈+窄止损」或任意组合。
检测逻辑与 SymmetricTargetExit 一致（日线 high/low，次日开盘执行）。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class AsymmetricTargetExit(ExitSignal):
    """非对称止盈止损：take_pct 止盈，stop_pct 止损，次日开盘执行。

    同日两者都触及时止损优先（保守假设）。
    """

    def __init__(self, take_pct: float = 0.10, stop_pct: float = 0.05):
        if not 0 < take_pct < 1:
            raise ValueError(f"take_pct 需在 (0,1)，收到 {take_pct}")
        if not 0 < stop_pct < 1:
            raise ValueError(f"stop_pct 需在 (0,1)，收到 {stop_pct}")
        self.take_pct = take_pct
        self.stop_pct = stop_pct

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        buy_price = getattr(position, "buy_price", None) or getattr(position, "cost_price", None)
        if not buy_price or buy_price <= 0:
            return ExitDecision(should_exit=False, reason="")

        high = today_row.get("high")
        low = today_row.get("low")

        if pd.isna(high) or pd.isna(low) or float(high) == 0 or float(low) == 0:
            return ExitDecision(should_exit=False, reason="")

        stop_price = buy_price * (1.0 - self.stop_pct)
        take_price = buy_price * (1.0 + self.take_pct)

        # 止损优先（同日两者触及时保守处理）
        if float(low) <= stop_price:
            return ExitDecision(
                should_exit=True,
                reason=f"stop_loss_{self.stop_pct:.0%}",
                price_basis="next_open",
            )
        if float(high) >= take_price:
            return ExitDecision(
                should_exit=True,
                reason=f"take_profit_{self.take_pct:.0%}",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
