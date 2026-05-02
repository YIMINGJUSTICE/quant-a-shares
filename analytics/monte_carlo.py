"""Monte Carlo路径模拟。基于历史日收益的Bootstrap抽样。"""
from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class MonteCarloResult:
    n_simulations: int
    terminal_values: list[float]
    var_5: float
    var_95: float
    median: float
    prob_positive: float  # terminal_value > 1.0 的概率


def simulate(
    daily_returns: pd.Series,
    n_simulations: int = 1000,
    n_days: int = 252,
    seed: int = 42,
) -> MonteCarloResult:
    """Bootstrap Monte Carlo: sample with replacement from historical daily returns."""
    if len(daily_returns) == 0:
        raise ValueError("daily_returns不能为空")
    rng = np.random.RandomState(seed)
    returns_array = daily_returns.values
    sampled = rng.choice(returns_array, size=(n_simulations, n_days), replace=True)
    terminal_values = np.prod(1 + sampled, axis=1).tolist()
    return MonteCarloResult(
        n_simulations=n_simulations,
        terminal_values=terminal_values,
        var_5=float(np.percentile(terminal_values, 5)),
        var_95=float(np.percentile(terminal_values, 95)),
        median=float(np.median(terminal_values)),
        prob_positive=float(np.mean([v > 1.0 for v in terminal_values])),
    )
