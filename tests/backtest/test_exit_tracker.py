# tests/backtest/test_exit_tracker.py
from __future__ import annotations

import datetime as dt
import pytest
from datetime import date

from backtest import ExitEvent, OpenPosition
from backtest.exit_tracker import ExitTracker
from tests.backtest.conftest import make_exit_min1_bars, make_exit_min5_bars, make_open_position


QUERY_DATE = date(2025, 3, 1)


class TestExitTrackerBasic:
    """止损、兜底清仓、激活线、peak_price 更新。"""

    def test_stop_loss_triggers(self, sample_params):
        """close 跌破 buy_price × 0.97 时，返回 stop_loss ExitEvent。"""
        buy_price = 100.0
        closes = [97.0] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=buy_price, hold_days=1)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "stop_loss"
        assert event.exit_price == pytest.approx(97.0)

    def test_hard_exit_at_day3_1455(self, sample_params):
        """hold_days=3 时，14:55 触发兜底清仓。"""
        closes = [100.0] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=3)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "hard_exit"
        assert event.exit_bar_time == dt.time(14, 55)

    def test_hard_exit_priority_over_trailing(self, sample_params):
        """兜底清仓优先级高于追踪止盈：hold_days=3，追踪已激活且回撤，应返回 hard_exit。"""
        # 注意：使用 n=236，对齐 make_exit_min1_bars 生成 236 根 bar
        n = 236
        closes = [100.0] * n
        closes[10] = 101.5
        closes[11] = 100.0
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=3, peak_price=101.5, trailing_activated=True)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "hard_exit"

    def test_trailing_activation(self, sample_params):
        """close 达到 buy_price × 1.01 后，new_trailing_activated=True。"""
        closes = [101.0] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, trailing_activated=False)

        tracker = ExitTracker()
        event, _, new_trailing = tracker.simulate_day(pos, min1, min5, sample_params)

        assert new_trailing is True

    def test_peak_price_updated(self, sample_params):
        """peak_price 正确更新为历史最高。"""
        closes = [100.0, 102.0, 101.0] + [100.0] * 233
        highs = [c + 0.3 for c in closes]
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes, highs=highs)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, peak_price=100.0)

        tracker = ExitTracker()
        _, new_peak, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert new_peak == pytest.approx(102.3)  # max(highs) = 102.0 + 0.3

    def test_no_exit_when_conditions_not_met(self, sample_params):
        """正常持仓，无触发条件时返回 None。"""
        closes = [100.5] * 236
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is None
