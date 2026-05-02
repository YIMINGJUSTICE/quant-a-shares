"""参数稳健性检验。核心参数±范围内的Sharpe稳定性分析。"""
from dataclasses import dataclass
from typing import Callable


@dataclass
class RobustnessResult:
    param_name: str
    param_values: list[float]
    sharpe_values: list[float]
    annual_return_values: list[float]
    is_robust: bool  # Sharpe max change < 30%


def robustness_check(
    strategy_key: str,
    param_name: str,
    param_range: list[float],
    run_backtest_fn: Callable,
) -> RobustnessResult:
    """Run backtest for each param value, check Sharpe stability.

    is_robust = True if (max_sharpe - min_sharpe) / max(abs(max), abs(min), 1e-10) < 0.30
    """
    sharpe_values = []
    annual_return_values = []
    for val in param_range:
        result = run_backtest_fn(val)
        sharpe_values.append(result.metrics.get("sharpe_ratio", 0.0))
        annual_return_values.append(result.metrics.get("annual_return", 0.0))

    if not sharpe_values:
        is_robust = False
    else:
        max_s, min_s = max(sharpe_values), min(sharpe_values)
        base = max(abs(max_s), abs(min_s), 1e-10)
        is_robust = (max_s - min_s) / base < 0.30

    return RobustnessResult(
        param_name=param_name,
        param_values=list(param_range),
        sharpe_values=sharpe_values,
        annual_return_values=annual_return_values,
        is_robust=is_robust,
    )
