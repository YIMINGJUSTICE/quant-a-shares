"""SymmetricTargetExit 单元测试。"""
from dataclasses import dataclass

import pandas as pd
import pytest

from signals.exit.symmetric_target import SymmetricTargetExit


@dataclass
class FakePos:
    buy_price: float


def _row(high: float, low: float, open_: float = 10.0, close: float = 10.0) -> pd.Series:
    return pd.Series({"high": high, "low": low, "open": open_, "close": close})


class TestConstruction:
    def test_default_3pct(self):
        e = SymmetricTargetExit()
        assert e.target_pct == 0.03

    def test_custom_pct(self):
        e = SymmetricTargetExit(target_pct=0.05)
        assert e.target_pct == 0.05

    def test_zero_pct_raises(self):
        with pytest.raises(ValueError):
            SymmetricTargetExit(target_pct=0.0)

    def test_one_pct_raises(self):
        with pytest.raises(ValueError):
            SymmetricTargetExit(target_pct=1.0)


class TestNoExit:
    def test_within_range(self):
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        row = _row(high=10.25, low=9.8)  # high < 10.3, low > 9.7
        result = e.should_exit(pos, row)
        assert result.should_exit is False

    def test_missing_high_low(self):
        e = SymmetricTargetExit()
        pos = FakePos(buy_price=10.0)
        result = e.should_exit(pos, pd.Series(dtype=float))
        assert result.should_exit is False

    def test_zero_high_low(self):
        e = SymmetricTargetExit()
        pos = FakePos(buy_price=10.0)
        result = e.should_exit(pos, _row(high=0, low=0))
        assert result.should_exit is False

    def test_no_buy_price(self):
        e = SymmetricTargetExit()
        pos = FakePos(buy_price=0.0)
        result = e.should_exit(pos, _row(high=12, low=8))
        assert result.should_exit is False


class TestStopLoss:
    def test_low_exactly_at_stop(self):
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        # stop_price = 9.7; low = 9.7 (exactly)
        row = _row(high=10.0, low=9.7)
        result = e.should_exit(pos, row)
        assert result.should_exit is True
        assert "stop_loss" in result.reason

    def test_low_below_stop(self):
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        row = _row(high=10.0, low=9.5)  # low < 9.7 = stop
        result = e.should_exit(pos, row)
        assert result.should_exit is True
        assert result.price_basis == "next_open"

    def test_stop_loss_reason_includes_pct(self):
        e = SymmetricTargetExit(target_pct=0.05)
        result = e.should_exit(FakePos(buy_price=10.0), _row(high=10.0, low=9.4))
        assert "5%" in result.reason


class TestTakeProfit:
    def test_high_exactly_at_take(self):
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        row = _row(high=10.3, low=9.9)  # high >= 10.3 = take
        result = e.should_exit(pos, row)
        assert result.should_exit is True
        assert "take_profit" in result.reason

    def test_high_above_take(self):
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        row = _row(high=10.5, low=9.9)
        result = e.should_exit(pos, row)
        assert result.should_exit is True
        assert result.price_basis == "next_open"


class TestStopLossPriority:
    def test_both_triggered_stop_wins(self):
        """同日止盈止损都触及，止损优先（保守假设）。"""
        e = SymmetricTargetExit(target_pct=0.03)
        pos = FakePos(buy_price=10.0)
        # low=9.5 < 9.7 (stop); high=10.5 > 10.3 (take)
        row = _row(high=10.5, low=9.5)
        result = e.should_exit(pos, row)
        assert result.should_exit is True
        assert "stop_loss" in result.reason
