"""ExitSignal 抽象基类 + ExitDecision 数据类的契约测试。"""
import pytest
import pandas as pd
from signals.exit.base import ExitSignal, ExitDecision


class TestExitDecision:
    def test_default_price_basis_is_next_open(self):
        d = ExitDecision(should_exit=True, reason="x")
        assert d.price_basis == "next_open"

    def test_explicit_today_close_basis(self):
        d = ExitDecision(should_exit=True, reason="x", price_basis="today_close")
        assert d.price_basis == "today_close"

    def test_fields_are_present(self):
        d = ExitDecision(should_exit=False, reason="")
        assert d.should_exit is False
        assert d.reason == ""


class TestExitSignalAbstract:
    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError, match="abstract"):
            ExitSignal()

    def test_subclass_must_implement_should_exit(self):
        class Incomplete(ExitSignal):
            pass
        with pytest.raises(TypeError, match="abstract"):
            Incomplete()

    def test_subclass_with_should_exit_can_instantiate(self):
        class OK(ExitSignal):
            def should_exit(self, position, today_row):
                return ExitDecision(False, "")
        instance = OK()
        result = instance.should_exit(None, pd.Series())
        assert result.should_exit is False
