# signals/exit/kdj_macd_exit.py
"""KDJ+MACD 组合出场信号（ep15）。

两个变体：
  KDJMACDDualExit   — 双确认：KDJ 死叉 AND MACD 红转绿，5 日窗口内均触发
  KDJMACSingleExit  — 单确认：KDJ 死叉 OR MACD 红转绿，任一当日触发

依赖预计算列（由 run_strategy._load_data 注入，key 含 "macd_kdj" 时生效）：
  _kdj_death_cross      bool  当日 KDJ 死叉（K 下穿 D）
  _macd_red_to_green    bool  当日 MACD 红柱转绿柱（histogram 正转负）
  _kdj_death_5d         bool  过去 5 日内任意一日 KDJ 死叉
  _macd_red_to_green_5d bool  过去 5 日内任意一日 MACD 红转绿
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class KDJMACDDualExit(ExitSignal):
    """双确认出场：5 日窗口内 KDJ 死叉 AND MACD 红转绿都出现。"""

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        kdj_5d = today_row.get("_kdj_death_5d")
        macd_5d = today_row.get("_macd_red_to_green_5d")
        if pd.notna(kdj_5d) and pd.notna(macd_5d) and bool(kdj_5d) and bool(macd_5d):
            return ExitDecision(
                should_exit=True,
                reason="dual_exit_kdj_macd",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")


class KDJMACSingleExit(ExitSignal):
    """单确认出场：当日 KDJ 死叉 OR MACD 红转绿，任一触发即出场。"""

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        kdj = today_row.get("_kdj_death_cross")
        macd = today_row.get("_macd_red_to_green")
        kdj_fired = pd.notna(kdj) and bool(kdj)
        macd_fired = pd.notna(macd) and bool(macd)
        if kdj_fired or macd_fired:
            reason = "kdj_death" if kdj_fired else "macd_red_to_green"
            return ExitDecision(
                should_exit=True,
                reason=reason,
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
