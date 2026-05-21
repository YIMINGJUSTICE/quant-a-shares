"""RSIReverseExit 单元测试：RSI>阈值 反转出场。"""
import pandas as pd
import pytest

from signals.exit.rsi_reverse import RSIReverseExit


class TestConstruction:
    def test_valid(self):
        e = RSIReverseExit(rsi_high=70.0)
        assert e.rsi_high == 70.0

    def test_rejects_out_of_range_high(self):
        with pytest.raises(ValueError, match="rsi_high"):
            RSIReverseExit(rsi_high=40.0)

    def test_rejects_unsupported_period(self):
        with pytest.raises(ValueError, match="rsi_period"):
            RSIReverseExit(rsi_period=6)


class TestShouldExit:
    def setup_method(self):
        self.e = RSIReverseExit(rsi_high=70.0)

    def test_triggers_above_threshold(self):
        row = pd.Series({"_rsi_14": 72.5})
        d = self.e.should_exit(None, row)
        assert d.should_exit is True
        assert "rsi_above_70" in d.reason
        assert d.price_basis == "next_open"

    def test_no_trigger_at_or_below_threshold(self):
        assert self.e.should_exit(None, pd.Series({"_rsi_14": 70.0})).should_exit is False
        assert self.e.should_exit(None, pd.Series({"_rsi_14": 55.0})).should_exit is False

    def test_nan_safe_when_rsi_missing(self):
        assert self.e.should_exit(None, pd.Series({"close": 10.0})).should_exit is False
