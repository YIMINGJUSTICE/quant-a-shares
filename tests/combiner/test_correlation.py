"""测试因子间相关矩阵。"""
import numpy as np
import pandas as pd
import pytest
from combiner.correlation import compute_factor_correlation


@pytest.fixture
def factor_dfs():
    """3个因子的DataFrame，其中因子A和B高度相关。"""
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=10).strftime("%Y-%m-%d").tolist()
    codes = [f"sz.{i:06d}" for i in range(20)]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])
    base = np.random.randn(len(idx))
    return {
        "factor_a": pd.DataFrame({"val": base}, index=idx),
        "factor_b": pd.DataFrame({"val": base * 0.9 + np.random.randn(len(idx)) * 0.1}, index=idx),
        "factor_c": pd.DataFrame({"val": np.random.randn(len(idx))}, index=idx),
    }


class TestFactorCorrelation:
    def test_returns_dataframe(self, factor_dfs):
        corr = compute_factor_correlation(factor_dfs)
        assert isinstance(corr, pd.DataFrame)

    def test_diagonal_is_one(self, factor_dfs):
        corr = compute_factor_correlation(factor_dfs)
        for name in factor_dfs:
            assert corr.loc[name, name] == pytest.approx(1.0, abs=0.05)

    def test_high_correlation_detected(self, factor_dfs):
        corr = compute_factor_correlation(factor_dfs)
        assert corr.loc["factor_a", "factor_b"] > 0.7

    def test_low_correlation_independent(self, factor_dfs):
        corr = compute_factor_correlation(factor_dfs)
        assert abs(corr.loc["factor_a", "factor_c"]) < 0.5
