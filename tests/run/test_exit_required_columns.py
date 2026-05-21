"""测试出场器预计算列依赖声明 + 启动校验（fail-fast 防御静默失效）。"""
import pytest

from run.run_strategy import _check_exit_required_columns
from signals.exit.atr_exit import ATRExit
from signals.exit.rsi_reverse import RSIReverseExit
from signals.exit.signal_driven import SignalDrivenExit
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.stop_loss import StopLossExit


class TestRequiredColumnsDeclaration:
    def test_atr_declares_atr_column(self):
        assert ATRExit(atr_mult=2.0).required_columns() == frozenset({"_atr_14"})

    def test_rsi_reverse_declares_rsi_column(self):
        assert RSIReverseExit(rsi_high=70).required_columns() == frozenset({"_rsi_14"})

    def test_signal_driven_dif_cross_columns(self):
        assert SignalDrivenExit("dif_cross_below_dea").required_columns() == frozenset(
            {"_dif", "_dea", "_dif_prev", "_dea_prev"}
        )

    def test_signal_driven_divergence_columns(self):
        assert SignalDrivenExit("bearish_divergence").required_columns() == frozenset(
            {"_is_bearish_divergence"}
        )

    def test_basic_exits_declare_nothing(self):
        # 仅用 close/hold_days/peak_price 的出场器无需预计算列
        assert FixedHoldExit(5).required_columns() == frozenset()
        assert StopLossExit(0.08).required_columns() == frozenset()
        assert ATRExit(2.0).required_columns() == frozenset({"_atr_14"})  # ATR 例外，需 _atr_14


class TestStartupValidation:
    def test_raises_when_atr_column_missing(self):
        cols = ["open", "high", "low", "close", "_dif", "_dea"]  # 无 _atr_14
        with pytest.raises(ValueError, match=r"_atr_14"):
            _check_exit_required_columns([ATRExit(2.0), FixedHoldExit(30)], cols, "test_strat")

    def test_raises_when_rsi_column_missing(self):
        cols = ["open", "high", "low", "close"]
        with pytest.raises(ValueError, match=r"_rsi_14"):
            _check_exit_required_columns([RSIReverseExit(70)], cols, "test_strat")

    def test_passes_when_columns_present(self):
        cols = ["open", "high", "low", "close", "_atr_14", "_rsi_14",
                "_dif", "_dea", "_dif_prev", "_dea_prev"]
        # 不应 raise
        _check_exit_required_columns(
            [ATRExit(2.0), RSIReverseExit(70), SignalDrivenExit("dif_cross_below_dea"),
             FixedHoldExit(30)],
            cols, "test_strat",
        )

    def test_passes_with_no_exits(self):
        _check_exit_required_columns(None, ["close"], "test_strat")

    def test_error_message_names_strategy_and_columns(self):
        with pytest.raises(ValueError, match=r"test_strat.*_atr_14"):
            _check_exit_required_columns([ATRExit(2.0)], ["close"], "test_strat")
