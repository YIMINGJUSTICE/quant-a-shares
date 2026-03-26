# tests/backtest/test_exit_tracker.py
from __future__ import annotations

import datetime as dt
import pytest
from datetime import date
from typing import Optional, List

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


class TestConfirmTrailingExit:
    """_confirm_trailing_exit 三条件测试。"""

    def _make_scenario(
        self,
        buy_price: float = 100.0,
        peak_price: float = 102.0,
        current_close: float = 101.4,
        current_volume: float = 2000.0,
        hist_volumes=None,
        min5_closes=None,
    ):
        """
        构造追踪止盈场景：peak=102，close=101.4，pullback=(102-101.4)/102=0.588% > 0.5%。
        默认5min bars 均值(103) > close(101.4)，确保条件2满足。
        """
        n1 = 236  # ⚠️ 必须是236，对齐 make_exit_min1_bars
        closes_1min = [100.0] * n1
        # 第10根bar涨到102.1（激活），最后一根=current_close
        closes_1min[10] = 102.1
        closes_1min[-1] = current_close

        volumes_1min = [1000.0] * n1
        if hist_volumes:
            for i, v in enumerate(hist_volumes[-5:]):
                volumes_1min[-(6 - i)] = v
        volumes_1min[-1] = current_volume

        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes_1min, volumes=volumes_1min)

        n5 = 48  # ⚠️ 必须是48，对齐 make_exit_min5_bars
        if min5_closes is None:
            # MA5 = 103（高于 current_close=101.4），条件2满足
            min5_closes = [103.0] * n5
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE, closes=min5_closes)

        pos = make_open_position(
            buy_price=buy_price, hold_days=2,
            peak_price=peak_price, trailing_activated=True,
        )
        return min1, min5, pos

    def test_trailing_all_conditions_pass(self, sample_params):
        """三条件全满足时，触发追踪出场。"""
        min1, min5, pos = self._make_scenario(
            current_close=101.4,
            current_volume=2000.0,   # > 近5根均值1000 × 1.0 ✓
        )
        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        assert event is not None
        assert event.exit_reason == "trailing"

    def test_trailing_fails_condition2_close_above_ma5(self, sample_params):
        """条件2不满足（close >= MA5）时，不触发追踪出场。"""
        # MA5 = 100.0（低于 close=101.4），条件2不满足
        min5_closes = [100.0] * 48
        min1, min5, pos = self._make_scenario(
            current_close=101.4,
            min5_closes=min5_closes,
        )
        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        assert event is None or event.exit_reason != "trailing"

    def test_trailing_fails_condition3_low_volume(self, sample_params):
        """条件3不满足（当前量不放量）时，不触发追踪出场。"""
        # 使peak_price足够高，使得早期bar0虽然条件1和2可能满足，但在bar100时：
        # - 条件1：peak=103 > close=101.4，pullback = (103-101.4)/103 = 1.55% > 0.5% ✓
        # - 条件2：close=101.4 < MA5=103 ✓
        # - 条件3：volume=800 <= avg_vol=1000 ✗
        #   至关重要：bar0时peak_price=103，close=100，pullback=(103-100)/103 = 2.91% > 0.5%
        #   但这会导致bar0也有可能满足条件1...
        # 所以需要让peak_price接近100，使得bar0的回撤不足
        # 或者让peak_price很低，但这样在bar100时回撤就不满足
        #
        # 解决方案：让高peak_price（102+）， 但让bar0-99的所有close都很接近102，
        # 使得回撤始终<0.5%，直到bar100时close=101.4，回撤才>0.5%
        n1 = 236
        closes_1min = [101.95] * n1  # 全部接近102，使得回撤<0.5%
        closes_1min[100] = 101.4     # 只在bar100回撤到101.4

        volumes_1min = [1000.0] * n1
        volumes_1min[100] = 800.0    # bar100低量

        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes_1min, volumes=volumes_1min)
        min5_closes = [103.0] * 48
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE, closes=min5_closes)

        pos = make_open_position(
            buy_price=100.0, hold_days=2,
            peak_price=102.0, trailing_activated=True
        )

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)
        assert event is None or event.exit_reason != "trailing"

    def test_stop_loss_still_triggers_when_trailing_activated(self, sample_params):
        """追踪止盈已激活后，止损仍然生效（极端行情）。"""
        closes = [100.0] * 236
        closes[10] = 101.5   # 激活追踪
        closes[20] = 97.0    # 跌破止损
        min1 = make_exit_min1_bars("000001.XSHE", QUERY_DATE, closes=closes)
        min5 = make_exit_min5_bars("000001.XSHE", QUERY_DATE)
        pos = make_open_position(buy_price=100.0, hold_days=1, trailing_activated=True, peak_price=101.5)

        tracker = ExitTracker()
        event, _, _ = tracker.simulate_day(pos, min1, min5, sample_params)

        assert event is not None
        assert event.exit_reason == "stop_loss"
