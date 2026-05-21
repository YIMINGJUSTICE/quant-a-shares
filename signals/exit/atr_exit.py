# signals/exit/atr_exit.py
"""ATRExit：ATR 跟踪止损出场（CTA 经典手法）。

设计动机：响应 CSDN 网红话术「MACD 加 ATR 止损让回报率增加 197 倍」。

逻辑：从入场起记录持有期内最高收盘价 (position.peak_price，由 Portfolio 自动维护)，
     当 close < peak_price - atr_mult × ATR(14) 时触发 T+1 开盘出场。

依赖：daily_bars 必须含预计算列 `_atr_14`（Wilder EMA 平滑的 14 日 ATR）。
     预计算在 run/run_strategy.py 中按 cfg.key/exits 触发。
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class ATRExit(ExitSignal):
    """ATR 跟踪止损：close < peak_price - atr_mult × ATR 时触发出场。"""

    def __init__(self, atr_mult: float = 2.0, atr_period: int = 14):
        if atr_mult <= 0:
            raise ValueError(f"atr_mult 必须 > 0，收到 {atr_mult}")
        if atr_period not in (14,):
            # MVP 仅支持 14 日 ATR（与预计算列 _atr_14 对齐）
            raise ValueError(f"atr_period 当前仅支持 14，收到 {atr_period}")
        self.atr_mult = atr_mult
        self.atr_period = atr_period

    def required_columns(self) -> frozenset:
        return frozenset({f"_atr_{self.atr_period}"})

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        close = today_row.get("close")
        atr = today_row.get(f"_atr_{self.atr_period}")
        peak = getattr(position, "peak_price", None)

        if pd.isna(close) or pd.isna(atr) or peak is None or peak <= 0:
            return ExitDecision(should_exit=False, reason="")

        trail_stop = float(peak) - self.atr_mult * float(atr)
        if float(close) < trail_stop:
            return ExitDecision(
                should_exit=True,
                reason=f"atr_trail_{self.atr_mult:g}x",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
