# signals/exit/rsi_reverse.py
"""RSIReverseExit：RSI 反转出场（最朴素版）。

设计动机：散户传说「超买就跑」——RSI 超过阈值就出场，规避追高被套。

逻辑：T 日 RSI(14) > rsi_high 时触发 T+1 开盘出场。
     不依赖 buy_price / peak_price，纯指标阈值触发，与 StopLossExit/ATRExit 互补。

依赖：daily_bars 必须含预计算列 `_rsi_14`。
     预计算在 run/run_strategy.py 中按 cfg.key/exits 触发。

区别于 RSIMACDDynamicExit：
     - RSIMACDDynamicExit：RSI>60 OR MACD histogram<0（双触发，复合条件）
     - RSIReverseExit    ：仅 RSI>rsi_high（单触发，最朴素，便于归因）
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class RSIReverseExit(ExitSignal):
    """RSI 反转出场：RSI(14) > rsi_high 触发。"""

    def __init__(self, rsi_high: float = 70.0, rsi_period: int = 14):
        if not 50 < rsi_high < 100:
            raise ValueError(f"rsi_high 应在 (50, 100) 之间，收到 {rsi_high}")
        if rsi_period not in (14,):
            raise ValueError(f"rsi_period 当前仅支持 14，收到 {rsi_period}")
        self.rsi_high = rsi_high
        self.rsi_period = rsi_period

    def required_columns(self) -> frozenset:
        return frozenset({f"_rsi_{self.rsi_period}"})

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        rsi = today_row.get(f"_rsi_{self.rsi_period}")
        if pd.isna(rsi):
            return ExitDecision(should_exit=False, reason="")
        if float(rsi) > self.rsi_high:
            return ExitDecision(
                should_exit=True,
                reason=f"rsi_above_{self.rsi_high:g}",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
