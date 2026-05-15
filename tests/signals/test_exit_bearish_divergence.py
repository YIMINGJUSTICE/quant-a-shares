"""测试 SignalDrivenExit('bearish_divergence') 行为."""
import pandas as pd
import pytest

from signals.exit.signal_driven import SignalDrivenExit


class _FakePos:
    """ExitSignal 实际不读 pos，占位即可."""
    pass


def test_triggers_when_bearish_divergence_true():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": True})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == True
    assert decision.reason == "bearish_divergence"
    assert decision.price_basis == "next_open"


def test_no_trigger_when_false():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": False})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_no_trigger_when_nan():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"_is_bearish_divergence": float("nan")})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_no_trigger_when_missing_column():
    exit_ = SignalDrivenExit("bearish_divergence")
    row = pd.Series({"close": 100.0})
    decision = exit_.should_exit(_FakePos(), row)
    assert decision.should_exit == False


def test_unknown_check_raises():
    with pytest.raises(ValueError, match="unknown check"):
        SignalDrivenExit("nonexistent_check")
