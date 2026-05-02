# backtest/permutation_test.py
"""随机化检验（Permutation Test）。

将真实交易序列的盈亏随机打乱 N 次，重新计算夏普比率，
比较真实夏普在随机分布中所处的百分位数。

百分位数含义：
  >= 95%  → 策略显著有效（或显著差于随机）
  50%-95% → 结果无法排除随机因素
  <= 5%   → 策略显著差于随机基准

用法：
    from backtest.permutation_test import run as run_permutation
    result = run_permutation(backtest_result, n_iter=1000)
    print(result["percentile"])   # 真实夏普在随机分布中的百分位
"""
from __future__ import annotations

import numpy as np

from backtest import BacktestResult


def _sharpe(returns: np.ndarray, trading_days_per_year: int = 252) -> float:
    """年化夏普比率（无风险利率 = 0）。"""
    if len(returns) < 2:
        return 0.0
    mean = returns.mean()
    std  = returns.std(ddof=1)
    if std == 0:
        return 0.0
    return float(mean / std * np.sqrt(trading_days_per_year))


def run(
    result: BacktestResult,
    n_iter: int = 1000,
    seed: int = 42,
) -> dict | None:
    """对 BacktestResult 运行 Permutation Test。

    原理：保留 daily_nav 的收益分布（均值、方差），
    随机打乱时间顺序 n_iter 次，比较真实夏普在随机分布中的百分位。

    Returns:
        dict，包含：
          real_sharpe   — 真实年化夏普
          random_mean   — 随机分布均值
          random_std    — 随机分布标准差
          percentile    — 真实夏普在随机分布中的百分位（0~1）
          significant   — 百分位 >= 0.95 或 <= 0.05（统计显著）
        None，如果数据不足（< 20 个交易日）
    """
    nav = result.daily_nav
    if nav is None or len(nav) < 20:
        return None

    returns = nav.pct_change().dropna().values.astype(float)
    if len(returns) < 10:
        return None

    real_sharpe = _sharpe(returns)

    rng = np.random.default_rng(seed)
    random_sharpes = np.empty(n_iter)
    shuffled = returns.copy()
    for i in range(n_iter):
        rng.shuffle(shuffled)
        random_sharpes[i] = _sharpe(shuffled)

    percentile = float((random_sharpes < real_sharpe).mean())

    return {
        "real_sharpe":  real_sharpe,
        "random_mean":  float(random_sharpes.mean()),
        "random_std":   float(random_sharpes.std()),
        "percentile":   percentile,
        "significant":  percentile >= 0.95 or percentile <= 0.05,
    }


def run_combined(
    results: list[BacktestResult],
    n_iter: int = 1000,
    seed: int = 42,
) -> dict | None:
    """对多段回测结果合并后运行 Permutation Test（用于三段拼合）。"""
    import pandas as pd

    navs = [r.daily_nav for r in results if r.daily_nav is not None and not r.daily_nav.empty]
    if not navs:
        return None

    combined_nav = pd.concat(navs)
    combined_nav = combined_nav / combined_nav.iloc[0]  # 重新归一化

    from backtest import BacktestResult
    mock = BacktestResult(trades=[], daily_nav=combined_nav, metrics={}, by_signal={})
    return run(mock, n_iter=n_iter, seed=seed)
