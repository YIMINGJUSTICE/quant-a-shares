"""SignalGenerator测试。"""
import pytest
import pandas as pd
import numpy as np
from datetime import date
from signals import SignalResult
from signals.generator import SignalGenerator


@pytest.fixture
def kdj_factor_values():
    """模拟KDJ因子值，含超卖。"""
    dates = ["2022-01-10", "2022-01-11"]
    codes = ["sz.000001", "sz.000002", "sz.000003"]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])
    return pd.DataFrame({
        "kdj_k": [15.0, 55.0, 18.0, 25.0, 60.0, 12.0],
        "kdj_d": [20.0, 50.0, 22.0, 20.0, 55.0, 15.0],
        "kdj_j": [5.0, 65.0, 10.0, 35.0, 70.0, 6.0],
    }, index=idx)


class TestSignalGenerator:
    def test_threshold_filter(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(["kdj_k", "kdj_d", "kdj_j"], rules, "KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        codes = [s.code for s in signals]
        assert "sz.000001" in codes  # K=15
        assert "sz.000002" not in codes  # K=55
        assert "sz.000003" in codes  # K=18

    def test_returns_signal_result(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(["kdj_k", "kdj_d", "kdj_j"], rules, "KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        assert all(isinstance(s, SignalResult) for s in signals)

    def test_no_match_empty(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 5}}
        gen = SignalGenerator(["kdj_k"], rules, "KDJ")
        assert gen.generate(kdj_factor_values, "2022-01-10") == []

    def test_missing_date_empty(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(["kdj_k"], rules, "KDJ")
        assert gen.generate(kdj_factor_values, "2099-01-01") == []

    def test_multiple_rules(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}, "kdj_d": {"op": "<", "value": 21}}
        gen = SignalGenerator(["kdj_k", "kdj_d"], rules, "KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        codes = [s.code for s in signals]
        assert "sz.000001" in codes  # K=15, D=20
        assert "sz.000003" not in codes  # K=18 but D=22 >= 21
