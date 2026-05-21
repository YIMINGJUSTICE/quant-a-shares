# signals/exit/stop_loss.py
"""StopLossExit：固定比例止损出场。

收盘价跌破买入价 × (1 - stop_pct) 时，T+1 开盘卖出。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class StopLossExit(ExitSignal):
    """固定止损：收盘价较买入成本跌幅超过 stop_pct 时触发。"""

    def __init__(self, stop_pct: float = 0.08):
        if not 0 < stop_pct < 1:
            raise ValueError(f"stop_pct 应在 (0, 1) 之间，收到 {stop_pct}")
        self.stop_pct = stop_pct

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        close = today_row.get("close")
        buy_price = getattr(position, "buy_price", None) or getattr(position, "cost_price", None)
        if pd.isna(close) or not buy_price or buy_price <= 0:
            return ExitDecision(should_exit=False, reason="")
        loss = (float(close) - buy_price) / buy_price
        if loss <= -self.stop_pct:
            return ExitDecision(
                should_exit=True,
                reason=f"stop_loss_{self.stop_pct:.0%}",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
