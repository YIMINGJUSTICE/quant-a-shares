"""
analytics/metrics.py — 专业量化指标模块

公式参考：
- QuantStats: https://github.com/ranaroussi/quantstats
- Bailey & López de Prado (2014): "The Deflated Sharpe Ratio: Correcting for Selection
  Bias, Backtest Overfitting, and Non-Normality"
"""
from __future__ import annotations

import math
from typing import List

import numpy as np
import pandas as pd
from scipy import stats

from backtest import TradeRecord


def sharpe_ratio(returns: pd.Series, rf: float = 0.02) -> float:
    """
    年化夏普比率。
    公式：(Rp - Rf) / σp × √252

    其中 Rp 为年化收益（252×日均），σp 为日收益标准差年化（×√252）。
    """
    if len(returns) < 2:
        return 0.0
    std = float(returns.std())
    if std == 0:
        return 0.0
    annual_return = float(returns.mean()) * 252
    annual_std = std * math.sqrt(252)
    return (annual_return - rf) / annual_std


def sortino_ratio(returns: pd.Series, rf: float = 0.02) -> float:
    """
    年化索提诺比率。

    下行标准差仅计算超额收益为负的部分（ALL days，不只有负收益日）：
      downside = np.minimum(excess, 0)
      downside_std = sqrt(mean(downside²)) × √252

    注意：若收益序列为常数（std=0），视为无波动，返回 0.0。
    """
    if len(returns) < 2:
        return 0.0
    # 常数收益序列（如 flat nav 的全零日收益）：无波动，返回 0.0
    if float(returns.std()) == 0:
        return 0.0
    daily_rf = rf / 252
    excess = returns - daily_rf
    downside = np.minimum(excess, 0.0)
    downside_variance = float(np.mean(downside ** 2))
    if downside_variance == 0:
        return 0.0
    downside_std = math.sqrt(downside_variance) * math.sqrt(252)
    annual_return = float(returns.mean()) * 252
    return (annual_return - rf) / downside_std


def calmar_ratio(annual_return: float, max_dd: float) -> float:
    """
    卡玛比率 = 年化收益 / 最大回撤。
    max_dd 为正数（如 0.25 表示 25% 回撤）。
    """
    if max_dd == 0:
        return 0.0
    return annual_return / max_dd


def max_drawdown(nav_series: pd.Series) -> float:
    """
    最大回撤 = max((peak - trough) / peak)。
    返回正数（如 0.25 表示 25% 回撤）。
    """
    if nav_series.empty:
        return 0.0
    rolling_peak = nav_series.cummax()
    drawdowns = (rolling_peak - nav_series) / rolling_peak.replace(0, np.nan)
    return float(drawdowns.max()) if not drawdowns.empty else 0.0


def max_dd_duration(nav_series: pd.Series) -> int:
    """
    最大回撤持续天数：净值连续低于历史最高点的最长天数（交易日）。
    """
    if nav_series.empty:
        return 0
    rolling_peak = nav_series.cummax()
    # 1 表示当前净值低于历史高点（处于回撤中）
    underwater = (nav_series < rolling_peak).astype(int)
    max_duration = 0
    current = 0
    for v in underwater:
        if v == 1:
            current += 1
            max_duration = max(max_duration, current)
        else:
            current = 0
    return max_duration


def profit_factor(trades: List[TradeRecord]) -> float:
    """
    盈利因子 = Σ正收益 / Σ|负收益|。
    无交易返回 0.0；无亏损返回 inf。
    """
    if not trades:
        return 0.0
    gross_profit = sum(t.pnl_ratio for t in trades if t.pnl_ratio > 0)
    gross_loss = sum(abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0)
    if gross_loss == 0:
        return math.inf
    return gross_profit / gross_loss


def win_loss_ratio(trades: List[TradeRecord]) -> float:
    """
    盈亏比 = 平均盈利 / 平均亏损（绝对值）。
    无盈利或无亏损时返回 0.0。
    """
    wins = [t.pnl_ratio for t in trades if t.pnl_ratio > 0]
    losses = [abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0]
    if not wins or not losses:
        return 0.0
    return float(np.mean(wins)) / float(np.mean(losses))


def expectancy(trades: List[TradeRecord]) -> float:
    """
    期望值（收益单位）= 胜率 × 平均盈利 - 败率 × 平均亏损。
    """
    if not trades:
        return 0.0
    n = len(trades)
    wins = [t.pnl_ratio for t in trades if t.pnl_ratio > 0]
    losses = [abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0]
    win_rate = len(wins) / n
    loss_rate = len(losses) / n
    avg_win = float(np.mean(wins)) if wins else 0.0
    avg_loss = float(np.mean(losses)) if losses else 0.0
    return win_rate * avg_win - loss_rate * avg_loss


def tail_ratio(returns: pd.Series) -> float:
    """
    尾部比率 = |第95百分位 / 第5百分位|。
    衡量右尾/左尾的不对称程度。
    """
    if len(returns) < 2:
        return 0.0
    p5 = float(np.percentile(returns, 5))
    p95 = float(np.percentile(returns, 95))
    if p5 == 0:
        return 0.0
    return abs(p95 / p5)


def deflated_sharpe(
    observed_sharpe: float,
    n_trials: int,
    n_returns: int,
    skewness: float,
    kurtosis: float,
) -> float:
    """
    缩减夏普比率（Deflated Sharpe Ratio，DSR）。

    来源：Bailey & López de Prado (2014)
    "The Deflated Sharpe Ratio: Correcting for Selection Bias,
     Backtest Overfitting, and Non-Normality"

    返回 p 值：观测到的夏普比率是否显著优于多次试验后的期望最大值。
    p < 0.05 表示在给定 n_trials 和样本分布下，该夏普比率统计显著。

    公式：
      SR* = E[max SR] ≈ ((1 - γ)·Φ⁻¹(1 - 1/n_trials) + γ·Φ⁻¹(1 - 1/(n_trials·e))) / √(1 - γ·Φ⁻¹(1 - 1/n_trials))
      其中 γ = Euler-Mascheroni constant ≈ 0.5772

      DSR = Φ(
        (SR_obs - SR*) × √(n_returns - 1)
        / √(1 - skewness·SR_obs + (kurtosis - 1)/4·SR_obs²)
      )

    参数：
      observed_sharpe: 观测到的（非年化）夏普比率（基于 n_returns 个样本）
      n_trials:        独立策略试验次数
      n_returns:       收益序列长度
      skewness:        收益序列偏度
      kurtosis:        收益序列峰度（excess kurtosis，正态=0）
    """
    euler_gamma = 0.5772156649

    # 期望最大夏普比率 SR*
    if n_trials == 1:
        sr_star = 0.0
    else:
        inv_1 = stats.norm.ppf(1.0 - 1.0 / n_trials)
        inv_2 = stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
        numerator = (1 - euler_gamma) * inv_1 + euler_gamma * inv_2
        denominator = math.sqrt(1.0 - euler_gamma * inv_1) if (1.0 - euler_gamma * inv_1) > 0 else 1.0
        sr_star = numerator / denominator

    # 分母：非正态调整项
    # 注意：kurtosis 这里使用 excess kurtosis（正态=0），对应论文中的 κ-3
    denom_sq = 1.0 - skewness * observed_sharpe + (kurtosis / 4.0) * observed_sharpe ** 2
    if denom_sq <= 0:
        denom_sq = 1e-8

    # DSR：计算 Phi(z)（策略真实有效的概率），返回 1 - Phi(z)（虚假发现的 p 值）
    # p 值 < 0.05 表示策略在给定多重检验下仍显著（不是随机噪声产生的）
    z = (observed_sharpe - sr_star) * math.sqrt(n_returns - 1) / math.sqrt(denom_sq)
    p_value = float(1.0 - stats.norm.cdf(z))
    return p_value


__all__ = [
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "max_drawdown",
    "max_dd_duration",
    "profit_factor",
    "win_loss_ratio",
    "expectancy",
    "tail_ratio",
    "deflated_sharpe",
]
