"""Monte Carlo模拟单元测试。"""
import pytest
import numpy as np
import pandas as pd

from analytics.monte_carlo import simulate, MonteCarloResult


def make_returns(values):
    return pd.Series(values, dtype=float)


def test_returns_correct_type():
    result = simulate(make_returns([0.01] * 100))
    assert isinstance(result, MonteCarloResult)


def test_n_simulations_count_matches():
    n = 500
    result = simulate(make_returns([0.01] * 100), n_simulations=n)
    assert result.n_simulations == n
    assert len(result.terminal_values) == n


def test_positive_returns_prob_positive_gt_half():
    # 全为正收益，终值应大部分 > 1.0
    result = simulate(make_returns([0.005] * 200), n_simulations=1000, n_days=252)
    assert result.prob_positive > 0.5


def test_negative_returns_prob_positive_lt_half():
    # 全为负收益，终值应大部分 < 1.0
    result = simulate(make_returns([-0.005] * 200), n_simulations=1000, n_days=252)
    assert result.prob_positive < 0.5


def test_var5_le_median_le_var95():
    result = simulate(make_returns(np.random.default_rng(0).normal(0.001, 0.02, 300).tolist()))
    assert result.var_5 <= result.median <= result.var_95


def test_seed_reproducibility():
    returns = make_returns(np.random.default_rng(1).normal(0.0005, 0.01, 250).tolist())
    r1 = simulate(returns, seed=99)
    r2 = simulate(returns, seed=99)
    assert r1.terminal_values == r2.terminal_values
    assert r1.median == r2.median


def test_different_seeds_differ():
    returns = make_returns(np.random.default_rng(2).normal(0.001, 0.015, 250).tolist())
    r1 = simulate(returns, seed=1)
    r2 = simulate(returns, seed=2)
    assert r1.terminal_values != r2.terminal_values


def test_empty_raises_value_error():
    with pytest.raises(ValueError, match="daily_returns不能为空"):
        simulate(make_returns([]))
