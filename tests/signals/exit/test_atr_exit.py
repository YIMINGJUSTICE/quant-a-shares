"""ATRExit 单元测试：ATR×N 跟踪止损。"""
from dataclasses import dataclass

import pandas as pd
import pytest

from signals.exit.atr_exit import ATRExit


@dataclass
class FakePosition:
    peak_price: float


class TestConstruction:
    def test_valid(self):
        e = ATRExit(atr_mult=2.0, atr_period=14)
        assert e.atr_mult == 2.0

    def test_rejects_nonpositive_mult(self):
        with pytest.raises(ValueError, match="atr_mult"):
            ATRExit(atr_mult=0)

    def test_rejects_unsupported_period(self):
        with pytest.raises(ValueError, match="atr_period"):
            ATRExit(atr_period=20)


class TestShouldExit:
    def setup_method(self):
        self.e = ATRExit(atr_mult=2.0)

    def test_triggers_when_close_below_trail_stop(self):
        # peak=11.0, atr=0.30 → trail_stop = 11.0 - 0.6 = 10.4；close=10.3 < 10.4 触发
        pos = FakePosition(peak_price=11.0)
        row = pd.Series({"close": 10.3, "_atr_14": 0.30})
        d = self.e.should_exit(pos, row)
        assert d.should_exit is True
        assert "atr_trail" in d.reason
        assert d.price_basis == "next_open"

    def test_no_trigger_when_close_above_trail_stop(self):
        pos = FakePosition(peak_price=11.0)
        row = pd.Series({"close": 10.8, "_atr_14": 0.30})  # 10.8 > 10.4
        assert self.e.should_exit(pos, row).should_exit is False

    def test_nan_safe_when_atr_missing(self):
        pos = FakePosition(peak_price=11.0)
        row = pd.Series({"close": 10.3})  # 无 _atr_14
        assert self.e.should_exit(pos, row).should_exit is False

    def test_no_trigger_when_peak_missing(self):
        pos = FakePosition(peak_price=None)
        row = pd.Series({"close": 10.3, "_atr_14": 0.30})
        assert self.e.should_exit(pos, row).should_exit is False
