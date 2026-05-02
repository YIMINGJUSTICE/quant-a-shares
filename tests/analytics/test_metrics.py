"""
tests/analytics/test_metrics.py — 专业指标单元测试

覆盖：sharpe_ratio / sortino_ratio / calmar_ratio / max_drawdown /
       max_dd_duration / profit_factor / win_loss_ratio / expectancy /
       tail_ratio / deflated_sharpe
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from analytics.metrics import (
    calmar_ratio,
    deflated_sharpe,
    expectancy,
    max_dd_duration,
    max_drawdown,
    profit_factor,
    sharpe_ratio,
    sortino_ratio,
    tail_ratio,
    win_loss_ratio,
)


# ---------------------------------------------------------------------------
# sharpe_ratio
# ---------------------------------------------------------------------------

class TestSharpeRatio:
    def test_flat_returns_zero(self, flat_nav):
        returns = flat_nav.pct_change().dropna()
        assert sharpe_ratio(returns) == 0.0

    def test_steady_up_high(self, steady_up_nav):
        returns = steady_up_nav.pct_change().dropna()
        result = sharpe_ratio(returns)
        assert result > 10, f"预期 sharpe > 10，实际 {result}"

    def test_volatile_finite(self, volatile_nav):
        returns = volatile_nav.pct_change().dropna()
        result = sharpe_ratio(returns)
        assert math.isfinite(result)

    def test_single_element_returns_zero(self):
        assert sharpe_ratio(pd.Series([0.01])) == 0.0

    def test_empty_returns_zero(self):
        assert sharpe_ratio(pd.Series([], dtype=float)) == 0.0


# ---------------------------------------------------------------------------
# sortino_ratio
# ---------------------------------------------------------------------------

class TestSortinoRatio:
    def test_flat_returns_zero(self, flat_nav):
        returns = flat_nav.pct_change().dropna()
        assert sortino_ratio(returns) == 0.0

    def test_steady_up_high_or_zero(self, steady_up_nav):
        """稳定上涨时下行波动极小，sortino 应 > 10 或因精度返回 0.0。"""
        returns = steady_up_nav.pct_change().dropna()
        result = sortino_ratio(returns)
        assert result > 10 or result == 0.0, f"预期 sortino > 10 或 0.0，实际 {result}"

    def test_volatile_finite(self, volatile_nav):
        returns = volatile_nav.pct_change().dropna()
        result = sortino_ratio(returns)
        assert math.isfinite(result)

    def test_empty_returns_zero(self):
        assert sortino_ratio(pd.Series([], dtype=float)) == 0.0


# ---------------------------------------------------------------------------
# calmar_ratio
# ---------------------------------------------------------------------------

class TestCalmarRatio:
    def test_normal(self):
        assert calmar_ratio(0.20, 0.10) == pytest.approx(2.0)

    def test_zero_drawdown(self):
        assert calmar_ratio(0.20, 0.0) == 0.0

    def test_negative_return(self):
        result = calmar_ratio(-0.10, 0.25)
        assert result == pytest.approx(-0.4)


# ---------------------------------------------------------------------------
# max_drawdown
# ---------------------------------------------------------------------------

class TestMaxDrawdown:
    def test_flat_nav_zero(self, flat_nav):
        assert max_drawdown(flat_nav) == pytest.approx(0.0, abs=1e-6)

    def test_drawdown_nav_approx_025(self, drawdown_nav):
        mdd = max_drawdown(drawdown_nav)
        assert mdd == pytest.approx(0.25, abs=0.01), f"预期 MDD ≈ 0.25，实际 {mdd}"

    def test_steady_up_near_zero(self, steady_up_nav):
        assert max_drawdown(steady_up_nav) < 0.001

    def test_empty_series(self):
        assert max_drawdown(pd.Series([], dtype=float)) == 0.0


# ---------------------------------------------------------------------------
# max_dd_duration
# ---------------------------------------------------------------------------

class TestMaxDdDuration:
    def test_flat_nav_zero(self, flat_nav):
        assert max_dd_duration(flat_nav) == 0

    def test_steady_up_zero(self, steady_up_nav):
        assert max_dd_duration(steady_up_nav) == 0

    def test_drawdown_nav_over_100(self, drawdown_nav):
        duration = max_dd_duration(drawdown_nav)
        assert duration > 100, f"预期持续天数 > 100，实际 {duration}"

    def test_empty_series(self):
        assert max_dd_duration(pd.Series([], dtype=float)) == 0


# ---------------------------------------------------------------------------
# profit_factor
# ---------------------------------------------------------------------------

class TestProfitFactor:
    def test_empty_trades(self):
        assert profit_factor([]) == 0.0

    def test_sample_trades_approx_145(self, sample_trades):
        pf = profit_factor(sample_trades)
        # 29 / 20 = 1.45
        assert pf == pytest.approx(1.45, abs=0.01), f"预期 profit_factor ≈ 1.45，实际 {pf}"

    def test_no_losses_returns_inf(self, sample_trades):
        wins_only = [t for t in sample_trades if t.pnl_ratio > 0]
        assert profit_factor(wins_only) == math.inf

    def test_no_wins_returns_zero_factor(self, sample_trades):
        losses_only = [t for t in sample_trades if t.pnl_ratio < 0]
        pf = profit_factor(losses_only)
        assert pf == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------------------
# win_loss_ratio
# ---------------------------------------------------------------------------

class TestWinLossRatio:
    def test_empty_trades(self):
        assert win_loss_ratio([]) == 0.0

    def test_sample_trades_approx_0967(self, sample_trades):
        wlr = win_loss_ratio(sample_trades)
        # avg_win = 29/6 ≈ 0.04833, avg_loss = 20/4 = 0.05
        # wlr ≈ 0.04833 / 0.05 ≈ 0.967
        assert wlr == pytest.approx(0.967, abs=0.01), f"预期 win_loss_ratio ≈ 0.967，实际 {wlr}"

    def test_no_losses_returns_zero(self, sample_trades):
        wins_only = [t for t in sample_trades if t.pnl_ratio > 0]
        assert win_loss_ratio(wins_only) == 0.0

    def test_no_wins_returns_zero(self, sample_trades):
        losses_only = [t for t in sample_trades if t.pnl_ratio < 0]
        assert win_loss_ratio(losses_only) == 0.0


# ---------------------------------------------------------------------------
# expectancy
# ---------------------------------------------------------------------------

class TestExpectancy:
    def test_empty_trades(self):
        assert expectancy([]) == 0.0

    def test_sample_trades_approx_0009(self, sample_trades):
        exp = expectancy(sample_trades)
        # 0.6 × (29/600) - 0.4 × (20/400) = 0.029 - 0.020 = 0.009
        assert exp == pytest.approx(0.009, abs=0.001), f"预期 expectancy ≈ 0.009，实际 {exp}"

    def test_all_losses_negative(self, sample_trades):
        losses_only = [t for t in sample_trades if t.pnl_ratio < 0]
        assert expectancy(losses_only) < 0

    def test_all_wins_positive(self, sample_trades):
        wins_only = [t for t in sample_trades if t.pnl_ratio > 0]
        assert expectancy(wins_only) > 0


# ---------------------------------------------------------------------------
# tail_ratio
# ---------------------------------------------------------------------------

class TestTailRatio:
    def test_normal_dist_near_one(self):
        """正态分布的 |p95/p5| ≈ 1.0（对称分布）。"""
        rng = np.random.default_rng(0)
        returns = pd.Series(rng.normal(0, 0.01, 1000))
        tr = tail_ratio(returns)
        assert tr == pytest.approx(1.0, abs=0.3), f"正态分布尾部比应接近 1.0，实际 {tr}"

    def test_positive_skew_gt_one(self):
        """正偏态分布（右尾更大），尾部比 > 1.0。"""
        rng = np.random.default_rng(1)
        base = rng.normal(-0.005, 0.01, 1000)
        # 添加正方向肥尾
        base[:50] = 0.08
        returns = pd.Series(base)
        tr = tail_ratio(returns)
        assert tr > 1.0

    def test_empty_returns_zero(self):
        assert tail_ratio(pd.Series([], dtype=float)) == 0.0

    def test_finite_result(self, volatile_nav):
        returns = volatile_nav.pct_change().dropna()
        assert math.isfinite(tail_ratio(returns))


# ---------------------------------------------------------------------------
# deflated_sharpe
# ---------------------------------------------------------------------------

class TestDeflatedSharpe:
    def test_single_trial_high_sharpe_significant(self):
        """n_trials=1, sharpe=2.0 → p 值应 < 0.05（单次试验高夏普显著）。"""
        p = deflated_sharpe(
            observed_sharpe=2.0,
            n_trials=1,
            n_returns=252,
            skewness=0.0,
            kurtosis=0.0,
        )
        assert p < 0.05, f"预期 p < 0.05，实际 {p}"

    def test_many_trials_low_sharpe_not_significant(self):
        """n_trials=100, sharpe=0.5 → p 值应 > 0.05（多次试验低夏普不显著）。"""
        p = deflated_sharpe(
            observed_sharpe=0.5,
            n_trials=100,
            n_returns=252,
            skewness=0.0,
            kurtosis=0.0,
        )
        assert p > 0.05, f"预期 p > 0.05，实际 {p}"

    def test_result_in_zero_one_range(self):
        """DSR p 值应在 [0, 1] 范围内。"""
        p = deflated_sharpe(1.5, 10, 500, 0.1, 0.5)
        assert 0.0 <= p <= 1.0

    def test_higher_trials_higher_p(self):
        """相同夏普比率，更多试验次数 → p 值更高（策略更可能是随机噪声）。"""
        p_few = deflated_sharpe(1.5, 5, 252, 0.0, 0.0)
        p_many = deflated_sharpe(1.5, 50, 252, 0.0, 0.0)
        assert p_few < p_many, f"更多试验应提高 p 值（降低显著性），p_few={p_few}, p_many={p_many}"
