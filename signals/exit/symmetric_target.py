# signals/exit/symmetric_target.py
"""SymmetricTargetExit：固定比例对称止盈止损出场。

用当日 high/low 检测是否触及目标价，次日开盘执行（日线近似）。
同日两者都触及时止损优先（保守假设日内先跌）。

已知局限（日线约束）：
- 实际执行价为次日开盘价，非精确的 ±N% 目标价
- 买入当日（hold_days=0）被 engine 跳过，不检测当日目标
- 缺口开盘越过目标价时实际执行价可能更差
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class SymmetricTargetExit(ExitSignal):
    """对称止盈止损：high/low 分别触及 buy_price×(1±target_pct) 时次日开盘出场。"""

    def __init__(self, target_pct: float = 0.03):
        if not 0 < target_pct < 1:
            raise ValueError(f"target_pct 需在 (0,1)，收到 {target_pct}")
        self.target_pct = target_pct

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        buy_price = getattr(position, "buy_price", None) or getattr(position, "cost_price", None)
        if not buy_price or buy_price <= 0:
            return ExitDecision(should_exit=False, reason="")

        high = today_row.get("high")
        low = today_row.get("low")

        if pd.isna(high) or pd.isna(low) or float(high) == 0 or float(low) == 0:
            return ExitDecision(should_exit=False, reason="")

        stop_price = buy_price * (1.0 - self.target_pct)
        take_price = buy_price * (1.0 + self.target_pct)
        tag = f"{self.target_pct:.0%}"

        # 止损优先：同日两者都触及时保守处理（假设日内先跌再反弹）
        if float(low) <= stop_price:
            return ExitDecision(
                should_exit=True,
                reason=f"stop_loss_{tag}",
                price_basis="next_open",
            )
        if float(high) >= take_price:
            return ExitDecision(
                should_exit=True,
                reason=f"take_profit_{tag}",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
