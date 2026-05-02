"""
tests/analytics/test_tearsheet.py — tearsheet聚合器单元测试

覆盖：build_tearsheet 返回正确结构、含全部12个键、trade_count和win_rate正确。
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from backtest import BacktestResult, TradeRecord
from analytics.tearsheet import build_tearsheet


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------

def _make_trade(pnl: float) -> TradeRecord:
    return TradeRecord(
        code="000001.XSHE",
        signal_type="A",
        buy_date=date(2024, 1, 2),
        buy_price=10.0,
        sell_date=date(2024, 1, 12),
        sell_price=10.0 * (1 + pnl),
        exit_reason="trailing",
        pnl_ratio=pnl,
    )


@pytest.fixture
def simple_result() -> BacktestResult:
    """2笔交易（盈+5%，亏-3%），60天随机NAV（seed=0）。"""
    rng = np.random.default_rng(0)
    daily_returns = rng.normal(0.0005, 0.01, 59)  # 59个日收益生成60个净值点
    nav_values = np.cumprod(1 + daily_returns)
    nav_values = np.insert(nav_values, 0, 1.0)[:60]
    start = date(2024, 1, 2)
    index = [start + timedelta(days=i) for i in range(60)]
    nav = pd.Series(nav_values, index=index)

    trades = [_make_trade(0.05), _make_trade(-0.03)]
    metrics = {"annual_return": 0.12}

    return BacktestResult(
        trades=trades,
        daily_nav=nav,
        metrics=metrics,
        by_signal={},
    )


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------

EXPECTED_KEYS = {
    "annual_return",
    "trade_count",
    "win_rate",
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "max_drawdown",
    "max_dd_duration",
    "profit_factor",
    "win_loss_ratio",
    "expectancy",
    "tail_ratio",
}


class TestBuildTearsheet:
    def test_returns_dict(self, simple_result):
        result = build_tearsheet(simple_result)
        assert isinstance(result, dict)

    def test_has_all_12_keys(self, simple_result):
        result = build_tearsheet(simple_result)
        assert set(result.keys()) == EXPECTED_KEYS

    def test_trade_count(self, simple_result):
        result = build_tearsheet(simple_result)
        assert result["trade_count"] == 2

    def test_win_rate(self, simple_result):
        result = build_tearsheet(simple_result)
        assert result["win_rate"] == pytest.approx(0.5)
