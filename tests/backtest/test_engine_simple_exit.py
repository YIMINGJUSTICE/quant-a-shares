# tests/backtest/test_engine_simple_exit.py
"""
测试 BacktestEngine 的 simple_exit_mode。
"""
import pytest
from datetime import date
from unittest.mock import MagicMock

import pandas as pd

from backtest.engine import BacktestEngine
from signals import SignalResult


@pytest.fixture
def simple_params():
    return {
        "backtest": {
            "buy_cost_rate": 0.0003,
            "sell_cost_rate": 0.0013,
            "initial_cash": 1_000_000,
        },
        "risk": {
            "position_sizing": {"base_pct": 0.10, "max_positions": 10},
            "circuit_breaker": {
                "consecutive_losses": 3,
                "weekly_loss_pct": 0.05,
                "monthly_loss_pct": 0.10,
            },
            "reduced_ratio": 0.5,
        },
    }


@pytest.fixture
def trading_days():
    return [
        date(2022, 1, 4),  # 周二
        date(2022, 1, 5),  # 周三
        date(2022, 1, 6),  # 周四
    ]


def test_simple_exit_mode_exits_next_day(simple_params, trading_days):
    """T日信号 → T+1 日开盘出场，exit_reason = "next_open_exit"。"""
    engine = BacktestEngine(simple_params)

    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="EOD", score=1.0, query_date=d)]
        return []

    def prev_close_fn(code, d):
        return 10.0

    def next_day_open_fn(code, d):
        return 10.5

    def daily_bar_fn(code, d):
        return pd.Series({"open": 10.5, "high": 11.0, "low": 10.2, "close": 10.8,
                          "is_limit_down": False})

    result = engine.run(
        start_date=date(2022, 1, 4),
        end_date=date(2022, 1, 6),
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.exit_reason == "next_open_exit"
    assert trade.buy_date == date(2022, 1, 4)
    assert trade.sell_date == date(2022, 1, 5)
    expected_sell = 10.5 * (1 - 0.0013)
    assert abs(trade.sell_price - expected_sell) < 0.01


def test_simple_exit_mode_backfills_opportunity_cost(simple_params, trading_days):
    """出场后 sell_day_high 和 intraday_upside 应被正确回填。"""
    engine = BacktestEngine(simple_params)

    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="EOD", score=1.0, query_date=d)]
        return []

    def prev_close_fn(code, d): return 10.0
    def next_day_open_fn(code, d): return 10.5

    def daily_bar_fn(code, d):
        return pd.Series({"open": 10.5, "high": 11.2, "low": 10.3, "close": 10.9,
                          "is_limit_down": False})

    result = engine.run(
        start_date=date(2022, 1, 4),
        end_date=date(2022, 1, 6),
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True,
        next_day_open_fn=next_day_open_fn,
    )

    assert len(result.trades) == 1
    trade = result.trades[0]
    assert trade.sell_day_high == 11.2
    assert trade.sell_day_open == trade.sell_price
    expected_sell = 10.5 * (1 - 0.0013)
    expected_upside = (11.2 - expected_sell) / expected_sell
    assert abs(trade.intraday_upside - expected_upside) < 1e-6


def test_simple_exit_mode_requires_next_day_open_fn(simple_params, trading_days):
    """simple_exit_mode=True 时如未提供 next_day_open_fn 应报 AssertionError。"""
    engine = BacktestEngine(simple_params)
    with pytest.raises(AssertionError, match="next_day_open_fn required"):
        engine.run(
            start_date=date(2022, 1, 4),
            end_date=date(2022, 1, 6),
            trading_days=trading_days,
            signal_fn=lambda d: [],
            intraday_filter_fn=None,
            market_regime_fn=None,
            data_fn=None,
            prev_close_fn=lambda c, d: 10.0,
            daily_bar_fn=lambda c, d: pd.Series({"open": 10.0, "high": 10.5, "low": 9.8, "close": 10.2, "is_limit_down": False}),
            simple_exit_mode=True,
            next_day_open_fn=None,
        )


def test_simple_exit_mode_no_exit_on_buy_day(simple_params, trading_days):
    """T日建仓（hold_days=0），当日不应出场；T+1 才出场。"""
    engine = BacktestEngine(simple_params)

    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="EOD", score=1.0, query_date=d)]
        return []

    result = engine.run(
        start_date=date(2022, 1, 4),
        end_date=date(2022, 1, 5),  # only 2 days
        trading_days=[date(2022, 1, 4), date(2022, 1, 5)],
        signal_fn=signal_fn,
        intraday_filter_fn=None,
        market_regime_fn=None,
        data_fn=None,
        prev_close_fn=lambda c, d: 10.0,
        daily_bar_fn=lambda c, d: pd.Series({"open": 10.5, "high": 11.0, "low": 10.2, "close": 10.8, "is_limit_down": False}),
        simple_exit_mode=True,
        next_day_open_fn=lambda c, d: 10.5,
    )

    # Position opened on 2022-01-04, should exit on 2022-01-05
    assert len(result.trades) == 1
    assert result.trades[0].sell_date == date(2022, 1, 5)
