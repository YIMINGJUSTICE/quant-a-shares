"""测试参数稳健性检验模块。"""
import pandas as pd
import pytest

from backtest import BacktestResult, TradeRecord
from analytics.robustness import RobustnessResult, robustness_check


def _make_backtest_fn(sharpe_map: dict):
    """构造 mock run_backtest_fn，根据参数值返回指定 sharpe_ratio。"""
    def run_backtest(val):
        sharpe = sharpe_map.get(val, 1.0)
        return BacktestResult(
            trades=[],
            daily_nav=pd.Series(dtype=float),
            metrics={"sharpe_ratio": sharpe, "annual_return": 0.15},
            by_signal={},
        )
    return run_backtest


def test_returns_robustness_result_type():
    """返回值必须是 RobustnessResult 实例。"""
    fn = _make_backtest_fn({5: 1.0, 10: 1.1, 15: 1.05})
    result = robustness_check("macd", "fast_period", [5, 10, 15], fn)
    assert isinstance(result, RobustnessResult)


def test_stable_params_is_robust_true():
    """Sharpe 波动 < 30% 时 is_robust=True。"""
    # max=1.1, min=1.0, diff=0.1, base=1.1 → 0.1/1.1 ≈ 0.09 < 0.30
    fn = _make_backtest_fn({5: 1.0, 10: 1.1, 15: 1.05})
    result = robustness_check("macd", "fast_period", [5, 10, 15], fn)
    assert result.is_robust is True


def test_unstable_params_is_robust_false():
    """Sharpe 波动 >= 30% 时 is_robust=False。"""
    # max=2.0, min=0.5, diff=1.5, base=2.0 → 1.5/2.0 = 0.75 >= 0.30
    fn = _make_backtest_fn({5: 0.5, 10: 2.0, 15: 1.2})
    result = robustness_check("macd", "fast_period", [5, 10, 15], fn)
    assert result.is_robust is False


def test_output_lengths_match_param_range():
    """sharpe_values 和 annual_return_values 长度与 param_range 一致。"""
    param_range = [5, 10, 15, 20, 25]
    sharpe_map = {v: 1.0 + i * 0.05 for i, v in enumerate(param_range)}
    fn = _make_backtest_fn(sharpe_map)
    result = robustness_check("macd", "fast_period", param_range, fn)
    assert len(result.sharpe_values) == len(param_range)
    assert len(result.annual_return_values) == len(param_range)
    assert len(result.param_values) == len(param_range)


def test_param_values_preserved():
    """param_values 应与传入的 param_range 内容一致。"""
    param_range = [3, 7, 14]
    fn = _make_backtest_fn({v: 1.0 for v in param_range})
    result = robustness_check("rsi", "period", param_range, fn)
    assert result.param_values == param_range


def test_empty_param_range_is_not_robust():
    """空参数列表时 is_robust=False，输出列表为空。"""
    fn = _make_backtest_fn({})
    result = robustness_check("macd", "fast_period", [], fn)
    assert result.is_robust is False
    assert result.sharpe_values == []
    assert result.annual_return_values == []


def test_strategy_key_and_param_name_stored():
    """strategy_key 不存入结果，但 param_name 应正确存储。"""
    fn = _make_backtest_fn({10: 1.2})
    result = robustness_check("macd", "slow_period", [10], fn)
    assert result.param_name == "slow_period"
