"""测试多因子分析报告。"""
import pandas as pd
import pytest
from combiner.report import factor_comparison_table
from pipeline.result import StrategyResult


class TestFactorComparisonTable:
    def test_returns_dataframe(self):
        results = {
            "kdj": StrategyResult(
                strategy_key="kdj", strategy_config=None,
                results={}, factor_values=pd.DataFrame(),
                overall_metrics={"sharpe_ratio": 0.5, "win_rate": 0.4},
            ),
            "macd": StrategyResult(
                strategy_key="macd", strategy_config=None,
                results={}, factor_values=pd.DataFrame(),
                overall_metrics={"sharpe_ratio": 0.8, "win_rate": 0.5},
            ),
        }
        table = factor_comparison_table(results)
        assert isinstance(table, pd.DataFrame)
        assert len(table) == 2
        assert "Sharpe" in table.columns
