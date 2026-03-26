from __future__ import annotations

from typing import Dict, List, Tuple

import numpy as np
import pandas as pd

from backtest import TradeRecord


class MetricsCalculator:
    """统计指标计算器（无状态）。"""

    def compute(
        self,
        trades: List[TradeRecord],
        daily_nav: pd.Series,
        risk_free_rate: float = 0.02,
    ) -> Tuple[Dict[str, float], Dict[str, Dict[str, float]]]:
        """
        计算总体指标和按信号分组指标。

        Returns:
            (overall_metrics, by_signal)
        """
        overall = self._overall(trades, daily_nav, risk_free_rate)
        by_signal = self._by_signal(trades)
        return overall, by_signal

    def _overall(
        self,
        trades: List[TradeRecord],
        daily_nav: pd.Series,
        risk_free_rate: float,
    ) -> Dict[str, float]:
        n = len(trades)
        if n == 0:
            return {
                "win_rate": 0.0, "annual_return": 0.0,
                "max_drawdown": 0.0, "sharpe_ratio": 0.0,
                "pnl_ratio": 0.0, "trade_count": 0.0,
            }

        wins = [t for t in trades if t.pnl_ratio > 0]
        win_rate = len(wins) / n

        # 年化收益
        n_days = len(daily_nav)
        if n_days > 1 and daily_nav.iloc[-1] > 0 and daily_nav.iloc[0] > 0:
            annual_return = (daily_nav.iloc[-1] / daily_nav.iloc[0]) ** (252 / (n_days - 1)) - 1
        else:
            annual_return = 0.0

        # 最大回撤
        rolling_max = daily_nav.cummax()
        drawdowns = (rolling_max - daily_nav) / rolling_max.replace(0, np.nan)
        max_drawdown = float(drawdowns.max()) if not drawdowns.empty else 0.0

        # 夏普比率
        daily_returns = daily_nav.pct_change().dropna()
        std = float(daily_returns.std())
        if len(daily_returns) > 1 and std > 0:
            sharpe = (annual_return - risk_free_rate) / (std * np.sqrt(252))
        else:
            sharpe = 0.0

        # 盈亏比
        losses = [t for t in trades if t.pnl_ratio < 0]
        if wins and losses:
            avg_win = float(np.mean([t.pnl_ratio for t in wins]))
            avg_loss = abs(float(np.mean([t.pnl_ratio for t in losses])))
            pnl_ratio = avg_win / avg_loss if avg_loss > 0 else 0.0
        else:
            pnl_ratio = 0.0

        return {
            "win_rate": win_rate,
            "annual_return": annual_return,
            "max_drawdown": max_drawdown,
            "sharpe_ratio": sharpe,
            "pnl_ratio": pnl_ratio,
            "trade_count": float(n),
        }

    def _by_signal(self, trades: List[TradeRecord]) -> Dict[str, Dict[str, float]]:
        result = {}
        for sig in ("A", "B", "C"):
            group = [t for t in trades if t.signal_type == sig]
            if not group:
                result[sig] = {"win_rate": 0.0, "trade_count": 0.0, "avg_pnl": 0.0}
            else:
                wins = [t for t in group if t.pnl_ratio > 0]
                result[sig] = {
                    "win_rate": len(wins) / len(group),
                    "trade_count": float(len(group)),
                    "avg_pnl": float(np.mean([t.pnl_ratio for t in group])),
                }
        return result
