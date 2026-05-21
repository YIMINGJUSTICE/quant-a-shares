# signals/exit/rsi_macd_exit.py
"""MACD+RSI 动态出场信号（ep16 动态版）。

出场条件（任一触发即出场）：
  RSIMACDDynamicExit — RSI(14) > 60（超买）OR MACD histogram < 0（动能转负）

依赖预计算列（由 run_strategy._load_data 注入，key 含 "macd_rsi" 时已生效）：
  _rsi_14     float  当日 RSI(14) 值
  _macd_hist  float  当日 MACD histogram（DIF - DEA）
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class RSIMACDDynamicExit(ExitSignal):
    """动态出场：RSI 反弹至超买区 OR MACD 动能转负，任一触发次日开盘卖出。"""

    RSI_EXIT_THRESHOLD = 60.0

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        rsi = today_row.get("_rsi_14")
        hist = today_row.get("_macd_hist")

        if pd.notna(rsi) and float(rsi) > self.RSI_EXIT_THRESHOLD:
            return ExitDecision(
                should_exit=True,
                reason="rsi_overbought",
                price_basis="next_open",
            )
        if pd.notna(hist) and float(hist) < 0:
            return ExitDecision(
                should_exit=True,
                reason="macd_hist_neg",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
