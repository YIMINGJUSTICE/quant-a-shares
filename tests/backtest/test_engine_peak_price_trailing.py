"""回归测试：simple_exit_mode 必须维护 peak_price，使 ATRExit 成为真正的跟踪止损。

锁住 2026-05-21 修复的 bug：simple_exit_mode 路径从不更新 peak_price（恒=建仓价），
导致 ATRExit 的 `peak - N×ATR` 退化为「建仓价 - N×ATR」固定止损，而非跟踪最高价的
trailing stop。修复后 engine 在出场判断前用当日 high 更新 peak_price。
"""
from datetime import date

import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from signals import SignalResult
from signals.exit.atr_exit import ATRExit
from signals.exit.fixed_hold import FixedHoldExit


@pytest.fixture
def params():
    return {
        "backtest": {"buy_cost_rate": 0.0003, "sell_cost_rate": 0.0013, "initial_cash": 1_000_000},
        "risk": {
            "position_sizing": {"base_pct": 0.10, "max_positions": 10},
            "circuit_breaker": {"consecutive_losses": 3, "weekly_loss_pct": 0.05, "monthly_loss_pct": 0.10},
            "reduced_ratio": 0.5,
        },
    }


def test_atr_trailing_uses_updated_peak(params):
    """建仓后价格冲高(high=12)再回落(close=10.8)，trailing stop 应跟随高点上移到
    12-2×0.5=11 并触发 atr_trail。若 peak 没更新（=建仓价10），trail=9 不会触发。"""
    engine = BacktestEngine(params)
    days = [date(2022, 1, 4), date(2022, 1, 5), date(2022, 1, 6), date(2022, 1, 7)]

    def signal_fn(d):
        if d == date(2022, 1, 4):
            return [SignalResult(code="sh.600000", signal_type="MACD", score=1.0, query_date=d)]
        return []

    bars = {
        date(2022, 1, 5): {"open": 10.0, "high": 12.0, "low": 9.9, "close": 11.8, "_atr_14": 0.5},
        date(2022, 1, 6): {"open": 11.0, "high": 11.5, "low": 10.5, "close": 10.8, "_atr_14": 0.5},
        date(2022, 1, 7): {"open": 10.8, "high": 10.9, "low": 10.5, "close": 10.7, "_atr_14": 0.5},
    }

    def daily_bar_fn(c, d):
        b = bars.get(d, {"open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "_atr_14": 0.5})
        return pd.Series({**b, "is_limit_down": False})

    def next_open(c, d):
        return bars.get(d, {}).get("open", 10.0)

    r = engine.run(
        start_date=days[0], end_date=days[-1], trading_days=days,
        signal_fn=signal_fn, intraday_filter_fn=None, market_regime_fn=None, data_fn=None,
        prev_close_fn=lambda c, d: 10.0, daily_bar_fn=daily_bar_fn,
        simple_exit_mode=True, next_day_open_fn=next_open,
        exits=[ATRExit(atr_mult=2.0), FixedHoldExit(hold_days=30)],
    )

    assert len(r.trades) == 1
    # 关键断言：基于上移后的 peak(12) 触发 ATR 跟踪止损，而非建仓价(10)固定止损
    assert r.trades[0].exit_reason == "atr_trail_2x"
