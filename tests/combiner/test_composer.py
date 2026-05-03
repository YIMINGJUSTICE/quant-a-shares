"""测试多因子组合器。"""
import pandas as pd
import pytest
from combiner.composer import vote_combine, score_combine


@pytest.fixture
def signal_matrices():
    """3个策略的信号矩阵。"""
    dates = ["2022-01-04", "2022-01-05", "2022-01-06"]
    codes = ["sz.000001", "sz.000002", "sz.000003"]
    a = pd.DataFrame(
        [[True, False, True], [False, True, False], [True, False, False]],
        index=dates, columns=codes,
    )
    b = pd.DataFrame(
        [[True, False, False], [True, False, False], [False, True, False]],
        index=dates, columns=codes,
    )
    c = pd.DataFrame(
        [[True, True, False], [False, False, True], [False, False, True]],
        index=dates, columns=codes,
    )
    return {"strategy_a": a, "strategy_b": b, "strategy_c": c}


class TestVoteCombine:
    def test_min_votes_2(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=2)
        assert isinstance(result, pd.DataFrame)
        assert result.loc["2022-01-04", "sz.000001"] == True
        assert result.loc["2022-01-04", "sz.000002"] == False

    def test_min_votes_3(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=3)
        assert result.loc["2022-01-04", "sz.000001"] == True
        assert result.loc["2022-01-04", "sz.000003"] == False

    def test_returns_same_shape(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=2)
        assert result.shape == (3, 3)


class TestScoreCombine:
    def test_returns_list(self):
        factor_values = {
            "kdj": pd.DataFrame({"val": [0.8, 0.2, 0.5]}, index=["sz.000001", "sz.000002", "sz.000003"]),
            "macd": pd.DataFrame({"val": [0.3, 0.9, 0.4]}, index=["sz.000001", "sz.000002", "sz.000003"]),
        }
        weights = {"kdj": 0.6, "macd": 0.4}
        result = score_combine(factor_values, weights, top_n=2)
        assert isinstance(result, list)
        assert len(result) == 2

    def test_top_n_selection(self):
        factor_values = {"f1": pd.DataFrame({"val": [1.0, 0.5, 0.1]}, index=["A", "B", "C"])}
        result = score_combine(factor_values, {"f1": 1.0}, top_n=1)
        assert result[0] == "A"
