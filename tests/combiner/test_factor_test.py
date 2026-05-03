"""测试因子质量检验模块。"""
import numpy as np
import pandas as pd
import pytest
from combiner.factor_test import compute_ic, compute_ic_series, compute_icir


@pytest.fixture
def factor_and_returns():
    """有预测力因子：fwd_return = factor * 0.02 + noise * 0.01"""
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=20).strftime("%Y-%m-%d").tolist()
    codes = [f"sz.{i:06d}" for i in range(50)]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])
    factor_vals = np.random.randn(len(idx))
    factor_df = pd.DataFrame({"alpha": factor_vals}, index=idx)
    returns_vals = factor_vals * 0.02 + np.random.randn(len(idx)) * 0.01
    returns_df = pd.DataFrame({"fwd_return": returns_vals}, index=idx)
    return factor_df, returns_df


@pytest.fixture
def random_factor_and_returns():
    """无预测力的随机因子。"""
    np.random.seed(123)
    dates = pd.bdate_range("2022-01-04", periods=20).strftime("%Y-%m-%d").tolist()
    codes = [f"sz.{i:06d}" for i in range(50)]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])
    factor_df = pd.DataFrame({"noise": np.random.randn(len(idx))}, index=idx)
    returns_df = pd.DataFrame({"fwd_return": np.random.randn(len(idx)) * 0.01}, index=idx)
    return factor_df, returns_df


class TestComputeIC:
    def test_perfect_correlation(self):
        factor = pd.Series([1, 2, 3, 4, 5])
        returns = pd.Series([0.01, 0.02, 0.03, 0.04, 0.05])
        ic = compute_ic(factor, returns)
        assert ic == pytest.approx(1.0, abs=0.01)

    def test_no_correlation(self):
        np.random.seed(42)
        factor = pd.Series(np.random.randn(100))
        returns = pd.Series(np.random.randn(100))
        ic = compute_ic(factor, returns)
        assert abs(ic) < 0.3


class TestComputeICSeries:
    def test_returns_series(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        assert isinstance(ic_series, pd.Series)
        assert len(ic_series) == 20

    def test_predictive_factor_positive_ic(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        assert ic_series.mean() > 0.1


class TestComputeICIR:
    def test_predictive_factor_high_icir(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        icir = compute_icir(ic_series)
        assert icir > 0.3

    def test_random_factor_low_icir(self, random_factor_and_returns):
        factor_df, returns_df = random_factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "noise")
        icir = compute_icir(ic_series)
        assert abs(icir) < 1.0
