from __future__ import annotations

import datetime as dt
import math
from datetime import date

import numpy as np
import pandas as pd
import pytest

from backtest import TradeRecord
from backtest.metrics import MetricsCalculator


def make_trade(pnl: float, signal: str = "A") -> TradeRecord:
    return TradeRecord(
        code="000001.XSHE", signal_type=signal,
        buy_date=date(2025, 1, 2), buy_price=100.0,
        sell_date=date(2025, 1, 3), sell_price=100.0 * (1 + pnl),
        exit_reason="trailing", pnl_ratio=pnl,
    )


class TestMetricsCalculator:

    def test_all_wins(self):
        """全胜 → win_rate=1.0。"""
        trades = [make_trade(0.02), make_trade(0.03), make_trade(0.01)]
        nav = pd.Series({date(2025, 1, i): 1.0 + i * 0.01 for i in range(1, 11)})
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        assert overall["win_rate"] == 1.0
        assert overall["trade_count"] == 3

    def test_all_losses(self):
        """全败 → win_rate=0.0。"""
        trades = [make_trade(-0.03), make_trade(-0.02)]
        nav = pd.Series({date(2025, 1, i): 1.0 - i * 0.01 for i in range(1, 6)})
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        assert overall["win_rate"] == 0.0

    def test_max_drawdown_correct(self):
        """用已知净值序列验证最大回撤公式。"""
        # 净值：1.0→1.2→0.9→1.1，最大回撤 = (1.2-0.9)/1.2 = 0.25
        nav = pd.Series({
            date(2025, 1, 1): 1.0,
            date(2025, 1, 2): 1.2,
            date(2025, 1, 3): 0.9,
            date(2025, 1, 4): 1.1,
        })
        calc = MetricsCalculator()
        overall, _ = calc.compute([make_trade(0.01)], nav)
        assert overall["max_drawdown"] == pytest.approx(0.25, rel=1e-3)

    def test_by_signal_grouping(self):
        """by_signal 按信号类型正确分组。"""
        trades = [
            make_trade(0.02, "A"), make_trade(-0.01, "A"),
            make_trade(0.03, "B"),
        ]
        nav = pd.Series({date(2025, 1, i): 1.0 for i in range(1, 5)})
        calc = MetricsCalculator()
        _, by_signal = calc.compute(trades, nav)
        assert by_signal["A"]["trade_count"] == 2
        assert by_signal["A"]["win_rate"] == pytest.approx(0.5)
        assert by_signal["B"]["trade_count"] == 1
        assert by_signal["C"]["trade_count"] == 0

    def test_empty_trades(self):
        """无交易时返回零指标，不崩溃。"""
        nav = pd.Series({date(2025, 1, i): 1.0 for i in range(1, 5)})
        calc = MetricsCalculator()
        overall, _ = calc.compute([], nav)
        assert overall["win_rate"] == 0.0
        assert overall["trade_count"] == 0

    def test_annual_return_and_sharpe_numerical(self):
        """
        用已知数值验证年化收益和夏普比率计算公式。
        净值序列：252个交易日，从1.0线性增长到1.15（年化收益≈15%）。
        """
        import math
        n = 252
        navs = {date(2024, 1, 1) + dt.timedelta(days=i): 1.0 + 0.15 * i / (n - 1) for i in range(n)}
        nav = pd.Series(navs)
        trades = [make_trade(0.02)]
        calc = MetricsCalculator()
        overall, _ = calc.compute(trades, nav)
        # 年化收益应约为 15%
        assert overall["annual_return"] == pytest.approx(0.15, abs=0.01)
        # 夏普比率 > 0
        assert overall["sharpe_ratio"] > 0
