"""StrategyResult dataclass测试。"""
import pandas as pd
from pipeline.result import StrategyResult


def test_creation_minimal():
    """最小参数创建StrategyResult。"""
    sr = StrategyResult(
        strategy_key="kdj",
        strategy_config=None,
        results={},
        factor_values=pd.DataFrame(),
    )
    assert sr.strategy_key == "kdj"
    assert sr.pro_metrics == {}
    assert sr.monte_carlo is None


def test_optional_fields_default():
    sr = StrategyResult(
        strategy_key="test",
        strategy_config=None,
        results={},
        factor_values=pd.DataFrame(),
    )
    assert sr.rolling is None
    assert sr.permutation is None
    assert sr.monte_carlo is None
    assert sr.robustness == []
    assert sr.findings == []
