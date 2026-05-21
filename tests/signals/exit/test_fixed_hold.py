"""FixedHoldExit 的单元测试。覆盖 hold_days 边界、reason 字段、price_basis 默认值。"""
from dataclasses import dataclass

import pandas as pd
import pytest

from signals.exit.fixed_hold import FixedHoldExit


@dataclass
class FakePosition:
    """轻量 Position 替身，只暴露 FixedHoldExit 需要的字段。"""
    hold_days: int


class TestConstruction:
    def test_valid_hold_days(self):
        e = FixedHoldExit(hold_days=5)
        assert e.hold_days == 5

    def test_hold_days_zero_raises(self):
        with pytest.raises(ValueError, match=">= 1"):
            FixedHoldExit(hold_days=0)

    def test_hold_days_negative_raises(self):
        with pytest.raises(ValueError, match=">= 1"):
            FixedHoldExit(hold_days=-1)


class TestShouldExit:
    @pytest.fixture
    def empty_row(self):
        return pd.Series(dtype=float)

    def test_not_exit_before_hold_days(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=3), empty_row)
        assert result.should_exit is False
        assert result.reason == ""

    def test_exit_at_hold_days_boundary(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=5), empty_row)
        assert result.should_exit is True
        assert result.reason == "fixed_hold_5d"
        # FixedHoldExit 是纯计数触发，不读当日收盘指标，hold_days 达标当天开盘即可卖出，
        # 无 look-ahead 风险，故 price_basis = today_open（区别于依赖当日数据的信号驱动出场）。
        assert result.price_basis == "today_open"

    def test_exit_when_exceeds_hold_days(self, empty_row):
        e = FixedHoldExit(hold_days=5)
        result = e.should_exit(FakePosition(hold_days=10), empty_row)
        assert result.should_exit is True

    def test_reason_includes_hold_days_value(self, empty_row):
        e = FixedHoldExit(hold_days=30)
        result = e.should_exit(FakePosition(hold_days=30), empty_row)
        assert result.reason == "fixed_hold_30d"
