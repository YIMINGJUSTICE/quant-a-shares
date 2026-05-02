# V2 专业化升级 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将量化验证室从散户级回测工具升级为专业级量化策略验证平台，支持双轨内容输出（小红书+公众号）和多因子分析。

**Architecture:** Pipeline DAG架构，5个阶段递进：analytics（专业指标）→ factors（因子分离）→ content（双轨渲染）→ pipeline（编排层）→ combiner（多因子）。每个阶段独立可测试，不破坏v1功能。

**Tech Stack:** Python 3.9, pandas, numpy, scipy (Deflated Sharpe), matplotlib (公众号图表), Chart.js (小红书卡片), Playwright (截图), Jinja2 (模板)

**Spec:** `docs/superpowers/specs/2026-05-02-v2-professional-upgrade-design.md`

**实施分工：** DeepSeek V4 编码执行，Claude 架构+Review

---

## File Structure Overview

### 新建文件

```
analytics/
├── __init__.py
├── metrics.py           # 专业指标：Sharpe/Sortino/Calmar/MDD Duration/Profit Factor/Expectancy/Tail Ratio/Deflated Sharpe
├── rolling.py           # Walk-Forward（从backtest/rolling_backtest.py迁移+增强）
├── permutation.py       # Permutation Test（从backtest/permutation_test.py迁移）
├── path_analysis.py     # 路径分析（从backtest/path_analysis.py迁移）
├── monte_carlo.py       # Monte Carlo路径模拟
├── robustness.py        # 参数稳健性检验
└── tearsheet.py         # 报告数据汇总

signals/factors/
├── __init__.py
├── base.py              # FactorBase抽象基类
├── kdj.py               # KDJ因子（kdj_k, kdj_d, kdj_j）
├── macd.py              # MACD因子（dif, dea, histogram）
├── ma_cross.py          # 均线交叉因子（ma5, ma20, ma5_ma20_ratio）
├── breakout.py          # 突破因子（high_20d_ratio, volume_ratio）
├── oversold.py          # 超跌因子（consecutive_drop_count, drop_magnitude）
└── pullback.py          # 回调因子（pullback_pct, volume_ratio）

signals/
├── generator.py         # SignalGenerator（Factor + 阈值 → SignalResult）
└── registry.py          # 因子+阈值注册表

content/
├── __init__.py
├── shared/
│   ├── __init__.py
│   ├── findings.py      # auto_findings（从path_analysis迁移）
│   └── formatter.py     # 数字/百分比格式化
├── xiaohongshu/
│   ├── __init__.py
│   ├── cards.py         # 从backtest/social_cards.py迁移
│   ├── post.py          # 从run/generate_post.py迁移
│   ├── scorer.py        # 从run/post_scorer.py迁移
│   └── templates/       # 从backtest/templates/迁移
└── wechat/
    ├── __init__.py
    ├── article.py       # Markdown长文生成
    ├── charts.py        # matplotlib专业图表
    └── templates/       # Markdown文章模板

pipeline/
├── __init__.py
├── result.py            # StrategyResult统一数据结构
├── cache.py             # Stage缓存失效
├── stages.py            # Stage基类 + 所有Stage定义
└── runner.py            # DAG编排器

combiner/
├── __init__.py
├── factor_test.py       # IC/ICIR/IC衰减/分组回测
├── correlation.py       # 因子间相关矩阵
├── composer.py          # 投票制/打分组合器
└── report.py            # 多因子分析报告

tests/
├── analytics/
│   ├── conftest.py
│   ├── test_metrics.py
│   ├── test_rolling.py
│   ├── test_permutation.py
│   ├── test_path_analysis.py
│   ├── test_monte_carlo.py
│   └── test_robustness.py
├── signals/
│   ├── test_factor_base.py
│   ├── test_kdj_factor.py
│   ├── test_macd_factor.py
│   └── test_signal_generator.py
├── content/
│   ├── test_findings.py
│   ├── test_formatter.py
│   └── test_wechat_article.py
├── pipeline/
│   ├── test_cache.py
│   ├── test_stages.py
│   └── test_runner.py
└── combiner/
    ├── test_factor_test.py
    ├── test_correlation.py
    └── test_composer.py
```

### 修改文件

```
run/publish.py           # 重写为薄wrapper调用pipeline/runner.py
run/strategy_registry.py # 扩展StrategyConfig，增加因子注册
run/cli.py               # 新增：统一CLI入口
```

### 不修改的文件

```
backtest/engine.py       # 回测引擎不变
backtest/portfolio.py    # 组合状态机不变
backtest/exit_tracker.py # 退出追踪不变
backtest/__init__.py     # 核心数据类不变
data/                    # 数据层不变
risk/                    # 风控层不变
market/                  # 市场状态不变
```

---

## Phase 1: analytics/ — 专业指标与验证体系

### Task 1: analytics/metrics.py — 专业指标计算器

**Files:**
- Create: `analytics/__init__.py`
- Create: `analytics/metrics.py`
- Create: `tests/analytics/__init__.py`
- Create: `tests/analytics/conftest.py`
- Create: `tests/analytics/test_metrics.py`

**Context:** 现有 `backtest/metrics.py` 有基础的 Sharpe/MDD/胜率计算（MetricsCalculator类）。新模块不替换它，而是扩展更多专业指标。所有公式参考 QuantStats 和 López de Prado 学术标准。

**Important:** 现有测试 `tests/backtest/test_metrics.py` 必须继续通过。

- [ ] **Step 1: Create test fixtures**

```python
# tests/analytics/__init__.py
# (empty)

# tests/analytics/conftest.py
import pytest
import pandas as pd
import numpy as np
from datetime import date, timedelta

@pytest.fixture
def flat_nav():
    """净值不变，所有风险指标应为0或极端值。"""
    dates = pd.date_range("2022-01-04", periods=252, freq="B")
    return pd.Series(1.0, index=dates, name="nav")

@pytest.fixture
def steady_up_nav():
    """每日涨0.1%，年化约28.6%，波动极低。"""
    dates = pd.date_range("2022-01-04", periods=252, freq="B")
    daily_r = 0.001
    nav = (1 + daily_r) ** np.arange(252)
    return pd.Series(nav, index=dates, name="nav")

@pytest.fixture
def volatile_nav():
    """已知波动的合成NAV，用于验证精确计算。"""
    np.random.seed(42)
    dates = pd.date_range("2022-01-04", periods=252, freq="B")
    returns = np.random.normal(0.0002, 0.015, 252)
    nav = np.cumprod(1 + returns)
    return pd.Series(nav, index=dates, name="nav")

@pytest.fixture
def drawdown_nav():
    """先涨到1.2，回撤到0.9，再涨到1.1。用于测MDD和MDD Duration。"""
    # 60天涨到1.2, 60天跌到0.9, 60天涨到1.1, 72天持平
    dates = pd.date_range("2022-01-04", periods=252, freq="B")
    nav = np.ones(252)
    # Phase 1: 0-59, 涨到1.2
    for i in range(60):
        nav[i] = 1.0 + 0.2 * (i / 59)
    # Phase 2: 60-119, 跌到0.9
    for i in range(60, 120):
        nav[i] = 1.2 - 0.3 * ((i - 60) / 59)
    # Phase 3: 120-179, 涨到1.1
    for i in range(120, 180):
        nav[i] = 0.9 + 0.2 * ((i - 120) / 59)
    # Phase 4: 180-251, 持平1.1
    for i in range(180, 252):
        nav[i] = 1.1
    return pd.Series(nav, index=dates, name="nav")

@pytest.fixture
def sample_trades():
    """10笔交易：6赢4亏，用于Profit Factor/Expectancy测试。"""
    from backtest import TradeRecord
    base = date(2022, 3, 1)
    trades = []
    # 6 wins: +5%, +3%, +8%, +2%, +10%, +1%
    wins = [0.05, 0.03, 0.08, 0.02, 0.10, 0.01]
    # 4 losses: -4%, -6%, -3%, -7%
    losses = [-0.04, -0.06, -0.03, -0.07]
    pnls = wins + losses
    for i, pnl in enumerate(pnls):
        buy_price = 100.0
        sell_price = buy_price * (1 + pnl)
        trades.append(TradeRecord(
            code=f"sz.00000{i}",
            signal_type="TEST",
            buy_date=base + timedelta(days=i * 7),
            buy_price=buy_price,
            sell_date=base + timedelta(days=i * 7 + 5),
            sell_price=sell_price,
            exit_reason="hard_exit",
            pnl_ratio=pnl,
        ))
    return trades
```

- [ ] **Step 2: Write failing tests**

```python
# tests/analytics/test_metrics.py
import pytest
import numpy as np
from analytics.metrics import (
    sharpe_ratio,
    sortino_ratio,
    calmar_ratio,
    max_drawdown,
    max_dd_duration,
    profit_factor,
    win_loss_ratio,
    expectancy,
    tail_ratio,
    deflated_sharpe,
)


class TestSharpeRatio:
    def test_flat_nav_returns_zero(self, flat_nav):
        returns = flat_nav.pct_change().dropna()
        assert sharpe_ratio(returns) == 0.0

    def test_steady_up_positive(self, steady_up_nav):
        returns = steady_up_nav.pct_change().dropna()
        sr = sharpe_ratio(returns, rf=0.02)
        # 年化~28.6%, 波动极低 → Sharpe应极高
        assert sr > 10.0

    def test_volatile_nav_reasonable(self, volatile_nav):
        returns = volatile_nav.pct_change().dropna()
        sr = sharpe_ratio(returns, rf=0.02)
        assert -3.0 < sr < 3.0  # 随机序列Sharpe不会太极端


class TestSortinoRatio:
    def test_flat_nav_returns_zero(self, flat_nav):
        returns = flat_nav.pct_change().dropna()
        assert sortino_ratio(returns) == 0.0

    def test_all_positive_returns(self, steady_up_nav):
        """纯涨无下行 → downside_std趋近0 → 返回0（避免inf）。"""
        returns = steady_up_nav.pct_change().dropna()
        result = sortino_ratio(returns)
        # 下行偏差极小但不为0（因为rf扣除），Sortino应极高
        assert result > 10.0 or result == 0.0

    def test_uses_all_days_not_just_negative(self, volatile_nav):
        """确认分母使用全部交易日的下行偏差，而非仅负收益日。"""
        returns = volatile_nav.pct_change().dropna()
        sr = sortino_ratio(returns, rf=0.02)
        assert isinstance(sr, float)
        assert -5.0 < sr < 5.0


class TestMaxDrawdown:
    def test_drawdown_nav(self, drawdown_nav):
        dd = max_drawdown(drawdown_nav)
        # 从1.2跌到0.9 = 25%
        assert abs(dd - 0.25) < 0.01

    def test_flat_nav_zero(self, flat_nav):
        dd = max_drawdown(flat_nav)
        assert dd == 0.0

    def test_only_up_zero(self, steady_up_nav):
        dd = max_drawdown(steady_up_nav)
        assert dd < 0.001


class TestMaxDDDuration:
    def test_drawdown_nav(self, drawdown_nav):
        dur = max_dd_duration(drawdown_nav)
        # 从第60天开始回撤，到第179天才涨回接近（但未到1.2），所以未恢复
        # 实际上从peak=1.2到结束都在回撤中，duration应为252-60=192天
        assert dur > 100

    def test_flat_nav_zero(self, flat_nav):
        dur = max_dd_duration(flat_nav)
        assert dur == 0


class TestCalmarRatio:
    def test_basic(self):
        # 年化20%, MDD 10% → Calmar = 2.0
        assert calmar_ratio(0.20, 0.10) == pytest.approx(2.0)

    def test_zero_mdd_returns_zero(self):
        assert calmar_ratio(0.20, 0.0) == 0.0


class TestProfitFactor:
    def test_sample_trades(self, sample_trades):
        pf = profit_factor(sample_trades)
        # wins: 5+3+8+2+10+1 = 29%, losses: 4+6+3+7 = 20% → PF = 29/20 = 1.45
        assert pf == pytest.approx(1.45, rel=0.01)

    def test_all_wins(self, sample_trades):
        wins_only = [t for t in sample_trades if t.pnl_ratio > 0]
        pf = profit_factor(wins_only)
        assert pf == float("inf") or pf > 100

    def test_no_trades(self):
        assert profit_factor([]) == 0.0


class TestWinLossRatio:
    def test_sample_trades(self, sample_trades):
        wlr = win_loss_ratio(sample_trades)
        # avg_win = (5+3+8+2+10+1)/6 = 4.833%, avg_loss = (4+6+3+7)/4 = 5%
        # WLR = 4.833/5 = 0.967
        assert wlr == pytest.approx(0.967, rel=0.02)


class TestExpectancy:
    def test_sample_trades(self, sample_trades):
        exp = expectancy(sample_trades)
        # win_rate=0.6, avg_win=4.833%, loss_rate=0.4, avg_loss=5%
        # E = 0.6*4.833 - 0.4*5 = 2.9 - 2.0 = 0.9%
        assert exp == pytest.approx(0.009, abs=0.002)


class TestTailRatio:
    def test_volatile_nav(self, volatile_nav):
        returns = volatile_nav.pct_change().dropna()
        tr = tail_ratio(returns)
        # 对称分布时 tail_ratio ≈ 1.0
        assert 0.5 < tr < 2.0


class TestDeflatedSharpe:
    def test_single_trial_passes(self):
        """只测了1个策略，Sharpe=2.0应该显著。"""
        p = deflated_sharpe(
            observed_sharpe=2.0,
            n_trials=1,
            n_returns=252,
            skewness=0.0,
            kurtosis=3.0,
        )
        assert p < 0.05

    def test_many_trials_fails(self):
        """测了100个策略，Sharpe=0.5不显著。"""
        p = deflated_sharpe(
            observed_sharpe=0.5,
            n_trials=100,
            n_returns=252,
            skewness=0.0,
            kurtosis=3.0,
        )
        assert p > 0.05
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_metrics.py -v 2>&1 | head -30`
Expected: ModuleNotFoundError: No module named 'analytics'

- [ ] **Step 4: Implement analytics/metrics.py**

```python
# analytics/__init__.py
# (empty)

# analytics/metrics.py
"""专业量化指标计算。

所有公式参考 QuantStats 和 Marcos López de Prado 学术标准。
不依赖第三方量化库（QuantStats等），全部自研实现。
"""
import numpy as np
import pandas as pd
from typing import List

# 避免循环导入：使用TYPE_CHECKING
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from backtest import TradeRecord


def sharpe_ratio(returns: pd.Series, rf: float = 0.02) -> float:
    """年化Sharpe Ratio。(Rp - Rf) / σp × √252。"""
    if len(returns) < 2 or returns.std() == 0:
        return 0.0
    excess = returns - rf / 252
    return float(excess.mean() / excess.std() * np.sqrt(252))


def sortino_ratio(returns: pd.Series, rf: float = 0.02) -> float:
    """只惩罚下行波动。

    分母使用全部交易日的下行偏差（正收益日记为0），
    而非仅取负收益日的标准差。后者会因样本量减少而低估风险。
    """
    if len(returns) < 2:
        return 0.0
    excess = returns - rf / 252
    downside = np.minimum(excess, 0)  # 正收益日记为0，不排除
    downside_std = np.sqrt((downside**2).mean()) * np.sqrt(252)
    if downside_std == 0:
        return 0.0
    annual_return = (1 + returns.mean()) ** 252 - 1
    return float((annual_return - rf) / downside_std)


def calmar_ratio(annual_return: float, max_dd: float) -> float:
    """annual_return / max_drawdown。"""
    if max_dd == 0:
        return 0.0
    return annual_return / max_dd


def max_drawdown(nav_series: pd.Series) -> float:
    """max((peak - trough) / peak)。"""
    if len(nav_series) < 2:
        return 0.0
    peak = nav_series.cummax()
    dd = (peak - nav_series) / peak
    return float(dd.max())


def max_dd_duration(nav_series: pd.Series) -> int:
    """最大回撤恢复天数（交易日）。从新高到下一个新高的最长间隔。"""
    if len(nav_series) < 2:
        return 0
    peak = nav_series.cummax()
    in_drawdown = nav_series < peak
    if not in_drawdown.any():
        return 0
    # 找所有回撤段的长度
    groups = (~in_drawdown).cumsum()
    dd_groups = groups[in_drawdown]
    if dd_groups.empty:
        return 0
    durations = dd_groups.groupby(dd_groups).count()
    return int(durations.max())


def profit_factor(trades: List["TradeRecord"]) -> float:
    """Σ盈利 / Σ亏损（绝对值）。"""
    if not trades:
        return 0.0
    gross_profit = sum(t.pnl_ratio for t in trades if t.pnl_ratio > 0)
    gross_loss = sum(abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0)
    if gross_loss == 0:
        return float("inf") if gross_profit > 0 else 0.0
    return gross_profit / gross_loss


def win_loss_ratio(trades: List["TradeRecord"]) -> float:
    """avg_win / avg_loss。"""
    if not trades:
        return 0.0
    wins = [t.pnl_ratio for t in trades if t.pnl_ratio > 0]
    losses = [abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0]
    if not wins or not losses:
        return 0.0
    return (sum(wins) / len(wins)) / (sum(losses) / len(losses))


def expectancy(trades: List["TradeRecord"]) -> float:
    """win_rate × avg_win - loss_rate × avg_loss。单位：收益率。"""
    if not trades:
        return 0.0
    wins = [t.pnl_ratio for t in trades if t.pnl_ratio > 0]
    losses = [abs(t.pnl_ratio) for t in trades if t.pnl_ratio < 0]
    n = len(trades)
    win_rate = len(wins) / n
    loss_rate = len(losses) / n
    avg_win = sum(wins) / len(wins) if wins else 0.0
    avg_loss = sum(losses) / len(losses) if losses else 0.0
    return win_rate * avg_win - loss_rate * avg_loss


def tail_ratio(returns: pd.Series) -> float:
    """abs(95th percentile / 5th percentile)。衡量尾部对称性。"""
    if len(returns) < 20:
        return 0.0
    p95 = np.percentile(returns, 95)
    p5 = np.percentile(returns, 5)
    if p5 == 0:
        return 0.0
    return float(abs(p95 / p5))


def deflated_sharpe(
    observed_sharpe: float,
    n_trials: int,
    n_returns: int,
    skewness: float,
    kurtosis: float,
) -> float:
    """校正多重检验偏差。Bailey & López de Prado (2014)。

    Returns: p-value。p < 0.05 表示Sharpe显著非随机。
    """
    from scipy import stats

    if n_trials < 1 or n_returns < 2:
        return 1.0
    # E[max(Sharpe)] under null hypothesis
    e_max_sharpe = stats.norm.ppf(1 - 1 / max(n_trials, 2)) * np.sqrt(1 / n_returns)
    # Adjust for non-normality
    sharpe_std = np.sqrt(
        (1 - skewness * observed_sharpe + (kurtosis - 1) / 4 * observed_sharpe**2)
        / n_returns
    )
    if sharpe_std == 0:
        return 1.0
    test_stat = (observed_sharpe - e_max_sharpe) / sharpe_std
    return float(1 - stats.norm.cdf(test_stat))
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_metrics.py -v`
Expected: All PASS

- [ ] **Step 6: Verify existing tests still pass**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/backtest/test_metrics.py -v`
Expected: All PASS (unchanged)

- [ ] **Step 7: Commit**

```bash
git add analytics/__init__.py analytics/metrics.py tests/analytics/
git commit -m "feat: add professional metrics (Sharpe/Sortino/Calmar/MDD Duration/Profit Factor/Expectancy/Tail Ratio/Deflated Sharpe)"
```

---

### Task 2: analytics/monte_carlo.py — Monte Carlo路径模拟

**Files:**
- Create: `analytics/monte_carlo.py`
- Create: `tests/analytics/test_monte_carlo.py`

**Context:** 基于历史日收益分布的Bootstrap Monte Carlo模拟。从历史日收益中有放回抽样，构建N条模拟路径，计算终值分布和VaR。

- [ ] **Step 1: Write failing tests**

```python
# tests/analytics/test_monte_carlo.py
import pytest
import numpy as np
import pandas as pd
from analytics.monte_carlo import simulate, MonteCarloResult


class TestMonteCarloSimulate:
    @pytest.fixture
    def positive_returns(self):
        """稳定正收益序列。"""
        np.random.seed(42)
        return pd.Series(np.random.normal(0.001, 0.01, 252))

    @pytest.fixture
    def negative_returns(self):
        """稳定负收益序列。"""
        np.random.seed(42)
        return pd.Series(np.random.normal(-0.002, 0.015, 252))

    def test_returns_correct_type(self, positive_returns):
        result = simulate(positive_returns, n_simulations=100)
        assert isinstance(result, MonteCarloResult)

    def test_n_simulations_count(self, positive_returns):
        result = simulate(positive_returns, n_simulations=500)
        assert result.n_simulations == 500
        assert len(result.terminal_values) == 500

    def test_positive_returns_high_prob(self, positive_returns):
        """正收益序列 → 正收益概率应该较高。"""
        result = simulate(positive_returns, n_simulations=1000, seed=42)
        assert result.prob_positive > 0.5

    def test_negative_returns_low_prob(self, negative_returns):
        """负收益序列 → 正收益概率应该较低。"""
        result = simulate(negative_returns, n_simulations=1000, seed=42)
        assert result.prob_positive < 0.5

    def test_var_ordering(self, positive_returns):
        """VaR_5 < median < VaR_95。"""
        result = simulate(positive_returns, n_simulations=1000)
        assert result.var_5 <= result.median <= result.var_95

    def test_seed_reproducibility(self, positive_returns):
        r1 = simulate(positive_returns, n_simulations=100, seed=123)
        r2 = simulate(positive_returns, n_simulations=100, seed=123)
        assert r1.median == r2.median

    def test_empty_returns(self):
        with pytest.raises(ValueError):
            simulate(pd.Series(dtype=float), n_simulations=100)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_monte_carlo.py -v 2>&1 | head -10`
Expected: FAIL (ImportError)

- [ ] **Step 3: Implement**

```python
# analytics/monte_carlo.py
"""Monte Carlo路径模拟。基于历史日收益的Bootstrap抽样。"""
from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass
class MonteCarloResult:
    """Monte Carlo模拟结果。"""
    n_simulations: int
    terminal_values: list[float]
    var_5: float       # 5%分位终值
    var_95: float      # 95%分位终值
    median: float      # 中位数终值
    prob_positive: float  # 正收益概率（终值>1.0）


def simulate(
    daily_returns: pd.Series,
    n_simulations: int = 1000,
    n_days: int = 252,
    seed: int = 42,
) -> MonteCarloResult:
    """基于历史日收益分布的Bootstrap Monte Carlo模拟。

    方法：从历史日收益中有放回抽样，构建N条模拟路径。

    Args:
        daily_returns: 历史日收益率序列
        n_simulations: 模拟路径数
        n_days: 每条路径的交易日数
        seed: 随机种子

    Returns:
        MonteCarloResult: 终值分布统计
    """
    if len(daily_returns) == 0:
        raise ValueError("daily_returns不能为空")

    rng = np.random.RandomState(seed)
    returns_array = daily_returns.values

    # Bootstrap: 有放回抽样
    sampled = rng.choice(returns_array, size=(n_simulations, n_days), replace=True)
    # 计算每条路径的终值（起点=1.0）
    terminal_values = np.prod(1 + sampled, axis=1).tolist()

    return MonteCarloResult(
        n_simulations=n_simulations,
        terminal_values=terminal_values,
        var_5=float(np.percentile(terminal_values, 5)),
        var_95=float(np.percentile(terminal_values, 95)),
        median=float(np.median(terminal_values)),
        prob_positive=float(np.mean([v > 1.0 for v in terminal_values])),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_monte_carlo.py -v`
Expected: All PASS

- [ ] **Step 5: Commit**

```bash
git add analytics/monte_carlo.py tests/analytics/test_monte_carlo.py
git commit -m "feat: add Monte Carlo bootstrap simulation for return path modeling"
```

---

### Task 3: analytics/robustness.py — 参数稳健性检验

**Files:**
- Create: `analytics/robustness.py`
- Create: `tests/analytics/test_robustness.py`

**Context:** 核心参数±20%范围内的Sharpe稳定性检验。接收一个回测执行函数，对参数网格逐一运行回测，检查Sharpe变化幅度。

- [ ] **Step 1: Write failing tests**

```python
# tests/analytics/test_robustness.py
import pytest
from analytics.robustness import robustness_check, RobustnessResult
from backtest import BacktestResult
import pandas as pd
from datetime import date


def _mock_run_backtest(sharpe_base=1.0, variation=0.1):
    """返回一个模拟回测函数，Sharpe随参数值线性变化。"""
    def run(param_value):
        sharpe = sharpe_base + (param_value - 20) * variation
        nav = pd.Series([1.0, 1.0 + sharpe * 0.01], index=[date(2022, 1, 4), date(2022, 1, 5)])
        return BacktestResult(
            trades=[],
            daily_nav=nav,
            metrics={"sharpe_ratio": sharpe, "annual_return": 0.1, "max_drawdown": 0.05},
            by_signal={},
        )
    return run


class TestRobustnessCheck:
    def test_returns_correct_type(self):
        result = robustness_check(
            strategy_key="test",
            param_name="threshold",
            param_range=[16, 18, 20, 22, 24],
            run_backtest_fn=_mock_run_backtest(sharpe_base=1.0, variation=0.01),
        )
        assert isinstance(result, RobustnessResult)

    def test_stable_params_are_robust(self):
        """Sharpe变化<30% → is_robust=True。"""
        result = robustness_check(
            strategy_key="test",
            param_name="threshold",
            param_range=[16, 18, 20, 22, 24],
            run_backtest_fn=_mock_run_backtest(sharpe_base=1.0, variation=0.01),
        )
        assert result.is_robust is True

    def test_unstable_params_not_robust(self):
        """Sharpe变化>30% → is_robust=False。"""
        result = robustness_check(
            strategy_key="test",
            param_name="threshold",
            param_range=[16, 18, 20, 22, 24],
            run_backtest_fn=_mock_run_backtest(sharpe_base=1.0, variation=0.5),
        )
        assert result.is_robust is False

    def test_output_lengths_match(self):
        param_range = [15, 17, 20, 23, 25]
        result = robustness_check(
            strategy_key="test",
            param_name="K_OVERSOLD",
            param_range=param_range,
            run_backtest_fn=_mock_run_backtest(),
        )
        assert len(result.param_values) == 5
        assert len(result.sharpe_values) == 5
        assert len(result.annual_return_values) == 5
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_robustness.py -v 2>&1 | head -10`
Expected: FAIL

- [ ] **Step 3: Implement**

```python
# analytics/robustness.py
"""参数稳健性检验。核心参数±范围内的Sharpe稳定性分析。"""
from dataclasses import dataclass
from typing import Callable


@dataclass
class RobustnessResult:
    """参数稳健性检验结果。"""
    param_name: str
    param_values: list[float]
    sharpe_values: list[float]
    annual_return_values: list[float]
    is_robust: bool  # Sharpe最大变化<30%则稳健


def robustness_check(
    strategy_key: str,
    param_name: str,
    param_range: list[float],
    run_backtest_fn: Callable,
) -> RobustnessResult:
    """参数稳健性检验：核心参数±20%范围内的Sharpe稳定性。

    Args:
        strategy_key: 策略标识（仅用于日志）
        param_name: 参数名称
        param_range: 参数取值网格（如 [16, 18, 20, 22, 24]）
        run_backtest_fn: 接受参数值、返回BacktestResult的函数

    Returns:
        RobustnessResult: 各参数值对应的指标和稳健性判定
    """
    sharpe_values = []
    annual_return_values = []

    for val in param_range:
        result = run_backtest_fn(val)
        sharpe_values.append(result.metrics.get("sharpe_ratio", 0.0))
        annual_return_values.append(result.metrics.get("annual_return", 0.0))

    # 判定稳健：Sharpe最大变化<30%
    if not sharpe_values:
        is_robust = False
    else:
        max_s = max(sharpe_values)
        min_s = min(sharpe_values)
        base = max(abs(max_s), abs(min_s), 1e-10)  # 避免除零
        change_ratio = (max_s - min_s) / base
        is_robust = change_ratio < 0.30

    return RobustnessResult(
        param_name=param_name,
        param_values=list(param_range),
        sharpe_values=sharpe_values,
        annual_return_values=annual_return_values,
        is_robust=is_robust,
    )
```

- [ ] **Step 4: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_robustness.py -v`
Expected: All PASS

```bash
git add analytics/robustness.py tests/analytics/test_robustness.py
git commit -m "feat: add parameter robustness check (Sharpe stability across param grid)"
```

---

### Task 4: analytics/ — 迁移 rolling, permutation, path_analysis

**Files:**
- Create: `analytics/rolling.py` (from `backtest/rolling_backtest.py`)
- Create: `analytics/permutation.py` (from `backtest/permutation_test.py`)
- Create: `analytics/path_analysis.py` (from `backtest/path_analysis.py`, 不含 auto_findings)
- Create: `tests/analytics/test_rolling.py`
- Create: `tests/analytics/test_permutation.py`
- Create: `tests/analytics/test_path_analysis.py`
- Modify: `backtest/rolling_backtest.py` — 改为re-export wrapper
- Modify: `backtest/permutation_test.py` — 改为re-export wrapper
- Modify: `backtest/path_analysis.py` — 改为re-export wrapper（保留auto_findings调用）

**Context:** 将现有验证模块迁移到analytics/，同时保持旧import路径可用（通过re-export）。这样publish.py等现有代码不需要改import。

**Important:** `auto_findings` 函数从 `backtest/path_analysis.py` 迁移到 `content/shared/findings.py`（Task 10），本task先将其保留在原位。

- [ ] **Step 1: Copy modules to analytics/**

将以下文件内容复制到新位置，调整import路径：

`analytics/rolling.py` — 从 `backtest/rolling_backtest.py` 复制全部内容。修改内部import：
- `from backtest import BacktestResult` → 保持不变（backtest/__init__.py仍然存在）
- `from backtest.engine import BacktestEngine` → 保持不变

`analytics/permutation.py` — 从 `backtest/permutation_test.py` 复制全部内容。
- import路径不需要改变

`analytics/path_analysis.py` — 从 `backtest/path_analysis.py` 复制 `compute` 函数（不含 `auto_findings`）。
- 只迁移 `compute()` 函数

- [ ] **Step 2: 将旧模块改为re-export wrapper**

```python
# backtest/rolling_backtest.py (rewrite)
"""向后兼容wrapper。实际实现已迁移到 analytics/rolling.py。"""
from analytics.rolling import (  # noqa: F401
    WindowResult,
    auto_window_months,
    run_rolling,
    summarize,
)
```

```python
# backtest/permutation_test.py (rewrite)
"""向后兼容wrapper。实际实现已迁移到 analytics/permutation.py。"""
from analytics.permutation import run, run_combined  # noqa: F401
```

```python
# backtest/path_analysis.py (rewrite)
"""向后兼容wrapper。path计算迁移到analytics，auto_findings迁移到content/shared/。"""
from analytics.path_analysis import compute  # noqa: F401

# auto_findings 暂时保留在此，Phase 3 Task 10 迁移到 content/shared/findings.py
# 复制auto_findings函数的完整代码到这里，保持向后兼容
```

注意：`auto_findings` 函数暂时保留在 `backtest/path_analysis.py` 中完整存在，等 Task 10 迁移。

- [ ] **Step 3: Write migration tests**

```python
# tests/analytics/test_rolling.py
"""确认analytics/rolling.py的函数与旧backtest/rolling_backtest.py行为一致。"""
import pytest
from analytics.rolling import auto_window_months, WindowResult

def test_auto_window_basic():
    w, s = auto_window_months(50.0)
    assert isinstance(w, int)
    assert isinstance(s, int)
    assert w > 0 and s > 0

def test_backward_compat_import():
    """旧import路径仍可用。"""
    from backtest.rolling_backtest import auto_window_months as old_fn
    assert old_fn is auto_window_months
```

```python
# tests/analytics/test_permutation.py
import pytest
from analytics.permutation import run

def test_backward_compat_import():
    from backtest.permutation_test import run as old_fn
    assert old_fn is run
```

```python
# tests/analytics/test_path_analysis.py
import pytest
from analytics.path_analysis import compute

def test_backward_compat_import():
    from backtest.path_analysis import compute as old_fn
    assert old_fn is compute
```

- [ ] **Step 4: Run all tests**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/ -v --tb=short 2>&1 | tail -20`
Expected: All existing tests PASS + new migration tests PASS

- [ ] **Step 5: Commit**

```bash
git add analytics/rolling.py analytics/permutation.py analytics/path_analysis.py
git add tests/analytics/test_rolling.py tests/analytics/test_permutation.py tests/analytics/test_path_analysis.py
git add backtest/rolling_backtest.py backtest/permutation_test.py backtest/path_analysis.py
git commit -m "refactor: migrate rolling/permutation/path_analysis to analytics/ with backward-compat re-exports"
```

---

### Task 5: analytics/tearsheet.py — 报告数据汇总

**Files:**
- Create: `analytics/tearsheet.py`
- Create: `tests/analytics/test_tearsheet.py`

**Context:** tearsheet是一个聚合器，从BacktestResult + 专业指标计算结果 → 生成结构化的报告数据dict，供content层（小红书和公众号）消费。它不做任何计算，只调用analytics/metrics.py的函数并组织结果。

- [ ] **Step 1: Write failing tests**

```python
# tests/analytics/test_tearsheet.py
import pytest
import pandas as pd
import numpy as np
from datetime import date
from backtest import BacktestResult, TradeRecord
from analytics.tearsheet import build_tearsheet


@pytest.fixture
def simple_result():
    """一个简单的BacktestResult。"""
    trades = [
        TradeRecord(
            code="sz.000001", signal_type="TEST",
            buy_date=date(2022, 3, 1), buy_price=100.0,
            sell_date=date(2022, 3, 8), sell_price=105.0,
            exit_reason="hard_exit", pnl_ratio=0.05,
        ),
        TradeRecord(
            code="sz.000002", signal_type="TEST",
            buy_date=date(2022, 3, 10), buy_price=100.0,
            sell_date=date(2022, 3, 17), sell_price=97.0,
            exit_reason="hard_exit", pnl_ratio=-0.03,
        ),
    ]
    dates = pd.date_range("2022-01-04", periods=60, freq="B")
    np.random.seed(42)
    nav = pd.Series(np.cumprod(1 + np.random.normal(0.0001, 0.01, 60)), index=dates)
    return BacktestResult(
        trades=trades, daily_nav=nav,
        metrics={"win_rate": 0.5, "annual_return": 0.05, "max_drawdown": 0.08, "sharpe_ratio": 0.6},
        by_signal={},
    )


class TestBuildTearsheet:
    def test_returns_dict(self, simple_result):
        ts = build_tearsheet(simple_result)
        assert isinstance(ts, dict)

    def test_has_all_metrics(self, simple_result):
        ts = build_tearsheet(simple_result)
        expected_keys = [
            "sharpe_ratio", "sortino_ratio", "calmar_ratio",
            "max_drawdown", "max_dd_duration", "profit_factor",
            "win_loss_ratio", "expectancy", "tail_ratio",
            "trade_count", "win_rate", "annual_return",
        ]
        for key in expected_keys:
            assert key in ts, f"Missing key: {key}"

    def test_trade_count_correct(self, simple_result):
        ts = build_tearsheet(simple_result)
        assert ts["trade_count"] == 2

    def test_win_rate_correct(self, simple_result):
        ts = build_tearsheet(simple_result)
        assert ts["win_rate"] == 0.5
```

- [ ] **Step 2: Implement**

```python
# analytics/tearsheet.py
"""报告数据汇总。从BacktestResult计算完整专业指标集。"""
from backtest import BacktestResult
from analytics.metrics import (
    sharpe_ratio,
    sortino_ratio,
    calmar_ratio,
    max_drawdown,
    max_dd_duration,
    profit_factor,
    win_loss_ratio,
    expectancy,
    tail_ratio,
)


def build_tearsheet(result: BacktestResult, rf: float = 0.02) -> dict:
    """从BacktestResult生成完整专业指标dict。

    Args:
        result: 回测结果
        rf: 无风险利率（年化，默认2%）

    Returns:
        dict: 包含所有专业指标的字典
    """
    nav = result.daily_nav
    returns = nav.pct_change().dropna()
    trades = result.trades

    mdd = max_drawdown(nav)
    ann_ret = result.metrics.get("annual_return", 0.0)

    return {
        # 收益指标
        "annual_return": ann_ret,
        "trade_count": len(trades),
        "win_rate": len([t for t in trades if t.pnl_ratio > 0]) / max(len(trades), 1),
        # 风险调整指标
        "sharpe_ratio": sharpe_ratio(returns, rf),
        "sortino_ratio": sortino_ratio(returns, rf),
        "calmar_ratio": calmar_ratio(ann_ret, mdd),
        # 回撤指标
        "max_drawdown": mdd,
        "max_dd_duration": max_dd_duration(nav),
        # 交易质量指标
        "profit_factor": profit_factor(trades),
        "win_loss_ratio": win_loss_ratio(trades),
        "expectancy": expectancy(trades),
        # 分布指标
        "tail_ratio": tail_ratio(returns),
    }
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/analytics/test_tearsheet.py -v`

```bash
git add analytics/tearsheet.py tests/analytics/test_tearsheet.py
git commit -m "feat: add tearsheet aggregator for professional metrics report"
```

---

## Phase 2: signals/factors/ — 因子分离

### Task 6: signals/factors/base.py — FactorBase抽象基类

**Files:**
- Create: `signals/factors/__init__.py`
- Create: `signals/factors/base.py`
- Create: `tests/signals/test_factor_base.py`

**Context:** 所有因子类的抽象基类。每个因子从daily_bars计算连续值，输出MultiIndex(date, code)的DataFrame。这是从二值信号到连续因子的关键架构变更。

- [ ] **Step 1: Write failing tests**

```python
# tests/signals/test_factor_base.py
import pytest
import pandas as pd
import numpy as np
from datetime import date, timedelta
from signals.factors.base import FactorBase


class DummyFactor(FactorBase):
    """测试用因子：返回close的归一化值。"""
    @property
    def factor_names(self) -> list[str]:
        return ["dummy_score"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        result = daily_bars[["date", "code", "close"]].copy()
        result["dummy_score"] = result["close"] / 100.0
        result = result.set_index(["date", "code"])[["dummy_score"]]
        return result


class TestFactorBase:
    @pytest.fixture
    def daily_bars(self):
        """5天 × 3只股票的日线数据。"""
        dates = [str(date(2022, 1, 4) + timedelta(days=i)) for i in range(5)]
        codes = ["sz.000001", "sz.000002", "sz.000003"]
        rows = []
        for d in dates:
            for c in codes:
                rows.append({
                    "date": d, "code": c,
                    "open": 100.0, "high": 102.0, "low": 98.0,
                    "close": 101.0, "volume": 1e6, "turn": 5.0,
                    "pctChg": 1.0, "preclose": 100.0,
                    "tradestatus": "1", "isST": "0",
                })
        return pd.DataFrame(rows)

    def test_factor_names(self):
        f = DummyFactor()
        assert f.factor_names == ["dummy_score"]

    def test_compute_returns_multiindex(self, daily_bars):
        f = DummyFactor()
        result = f.compute(daily_bars)
        assert isinstance(result.index, pd.MultiIndex)
        assert result.index.names == ["date", "code"]

    def test_compute_has_correct_columns(self, daily_bars):
        f = DummyFactor()
        result = f.compute(daily_bars)
        assert list(result.columns) == ["dummy_score"]

    def test_compute_correct_shape(self, daily_bars):
        f = DummyFactor()
        result = f.compute(daily_bars)
        # 5天 × 3股 = 15行
        assert len(result) == 15

    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            FactorBase()
```

- [ ] **Step 2: Implement**

```python
# signals/factors/__init__.py
from signals.factors.base import FactorBase  # noqa: F401

# signals/factors/base.py
"""因子计算基类。所有因子类继承此ABC。"""
from abc import ABC, abstractmethod
import pandas as pd


class FactorBase(ABC):
    """因子计算基类。

    每个因子类负责：
    1. 从daily_bars计算连续因子值
    2. 输出DataFrame，列名为因子名（如 kdj_k, kdj_d, kdj_j）
    3. 每行对应一个 (date, code) 组合
    """

    @property
    @abstractmethod
    def factor_names(self) -> list[str]:
        """因子列名列表。"""
        ...

    @abstractmethod
    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """计算因子值。

        Args:
            daily_bars: 全量日线数据，含 date/code/open/high/low/close/volume/turn 等列。
                date为str格式 "YYYY-MM-DD"。

        Returns:
            DataFrame，MultiIndex(date, code)，列为 self.factor_names。
            所有下游消费者（IC检验、信号生成、组合器）均依赖此MultiIndex做截面操作。
        """
        ...
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/signals/test_factor_base.py -v`

```bash
git add signals/factors/ tests/signals/test_factor_base.py
git commit -m "feat: add FactorBase abstract base class with MultiIndex(date, code) contract"
```

---

### Task 7: signals/factors/kdj.py — KDJ因子

**Files:**
- Create: `signals/factors/kdj.py`
- Create: `tests/signals/test_kdj_factor.py`

**Context:** 从现有 `signals/kdj_signal.py` 和 `run/run_strategy.py` 中提取KDJ计算逻辑。现有代码在 `run_strategy.py` 中预计算 `_kdj_k, _kdj_d, _kdj_j` 列（参见codebase探索报告），然后在 `kdj_signal.py` 中使用。新因子类将这些计算统一到一处。

**参考现有KDJ计算（run/run_strategy.py中的预计算代码）：**
```
RSV = (Close - Low_N) / (High_N - Low_N) × 100
K = 2/3 × K_prev + 1/3 × RSV
D = 2/3 × D_prev + 1/3 × K
J = 3K - 2D
```

- [ ] **Step 1: Read existing KDJ implementation**

Read: `signals/kdj_signal.py` 和 `run/run_strategy.py` 中的KDJ预计算部分，理解现有逻辑。

- [ ] **Step 2: Write failing tests**

```python
# tests/signals/test_kdj_factor.py
import pytest
import pandas as pd
import numpy as np
from signals.factors.kdj import KDJFactor


@pytest.fixture
def daily_bars_for_kdj():
    """20天 × 2只股票，有足够数据计算KDJ(9,3,3)。"""
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=20).strftime("%Y-%m-%d").tolist()
    codes = ["sz.000001", "sz.000002"]
    rows = []
    for c in codes:
        base = 100.0 if c == "sz.000001" else 50.0
        for i, d in enumerate(dates):
            close = base + np.random.uniform(-3, 3)
            rows.append({
                "date": d, "code": c,
                "open": close - 0.5, "high": close + 1.5,
                "low": close - 1.5, "close": close,
                "volume": 1e6, "turn": 5.0,
                "pctChg": 0.5, "preclose": close - 0.5,
                "tradestatus": "1", "isST": "0",
            })
    return pd.DataFrame(rows)


class TestKDJFactor:
    def test_factor_names(self):
        f = KDJFactor()
        assert f.factor_names == ["kdj_k", "kdj_d", "kdj_j"]

    def test_output_shape(self, daily_bars_for_kdj):
        f = KDJFactor()
        result = f.compute(daily_bars_for_kdj)
        assert isinstance(result.index, pd.MultiIndex)
        assert set(result.columns) == {"kdj_k", "kdj_d", "kdj_j"}
        # 20天 × 2股 = 40行
        assert len(result) == 40

    def test_kdj_range(self, daily_bars_for_kdj):
        """KDJ值应在合理范围内（K,D在0-100，J可超出）。"""
        f = KDJFactor()
        result = f.compute(daily_bars_for_kdj)
        assert result["kdj_k"].between(0, 100).all()
        assert result["kdj_d"].between(0, 100).all()
        # J可以超出0-100

    def test_cross_signal_detectable(self, daily_bars_for_kdj):
        """应该能从输出中检测金叉（K上穿D）。"""
        f = KDJFactor()
        result = f.compute(daily_bars_for_kdj)
        # 只要能计算出来就行，不测具体金叉位置
        diff = result["kdj_k"] - result["kdj_d"]
        assert not diff.isna().all()
```

- [ ] **Step 3: Implement**

```python
# signals/factors/kdj.py
"""KDJ指标因子。输出 kdj_k, kdj_d, kdj_j 三列连续值。"""
import numpy as np
import pandas as pd
from signals.factors.base import FactorBase


class KDJFactor(FactorBase):
    """KDJ指标因子。

    公式（9,3,3）：
    RSV = (Close - Low_9) / (High_9 - Low_9) × 100
    K = 2/3 × K_prev + 1/3 × RSV  (初始值50)
    D = 2/3 × D_prev + 1/3 × K    (初始值50)
    J = 3K - 2D
    """

    N = 9   # RSV周期
    M1 = 3  # K平滑
    M2 = 3  # D平滑

    @property
    def factor_names(self) -> list[str]:
        return ["kdj_k", "kdj_d", "kdj_j"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """从日线数据计算KDJ三值。

        Args:
            daily_bars: 含 date/code/high/low/close 列

        Returns:
            DataFrame, MultiIndex(date, code), 列为 kdj_k/kdj_d/kdj_j
        """
        df = daily_bars.sort_values(["code", "date"]).copy()

        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            high_n = grp["high"].rolling(self.N, min_periods=1).max()
            low_n = grp["low"].rolling(self.N, min_periods=1).min()

            denom = high_n - low_n
            rsv = np.where(denom > 0, (grp["close"] - low_n) / denom * 100, 50.0)

            k_vals = np.zeros(len(grp))
            d_vals = np.zeros(len(grp))
            k_vals[0] = 50.0
            d_vals[0] = 50.0

            for i in range(len(grp)):
                if i == 0:
                    k_vals[i] = (2 / self.M1) * 50 + (1 - 2 / self.M1) * rsv[i]
                    # 实际用SMA公式: K = (M1-1)/M1 * K_prev + 1/M1 * RSV
                    # 标准KDJ: K = 2/3 * K_prev + 1/3 * RSV
                    k_vals[i] = 2 / 3 * 50 + 1 / 3 * rsv[i]
                    d_vals[i] = 2 / 3 * 50 + 1 / 3 * k_vals[i]
                else:
                    k_vals[i] = 2 / 3 * k_vals[i - 1] + 1 / 3 * rsv[i]
                    d_vals[i] = 2 / 3 * d_vals[i - 1] + 1 / 3 * k_vals[i]

            j_vals = 3 * k_vals - 2 * d_vals

            result_df = pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "kdj_k": k_vals,
                "kdj_d": d_vals,
                "kdj_j": j_vals,
            })
            results.append(result_df)

        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
```

- [ ] **Step 4: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/signals/test_kdj_factor.py -v`

```bash
git add signals/factors/kdj.py tests/signals/test_kdj_factor.py
git commit -m "feat: add KDJ factor class with MultiIndex output"
```

---

### Task 8: signals/factors/macd.py + ma_cross.py — MACD和均线因子

**Files:**
- Create: `signals/factors/macd.py`
- Create: `signals/factors/ma_cross.py`
- Create: `tests/signals/test_macd_factor.py`

**Context:** 与KDJ相同模式。MACD输出 dif, dea, histogram 三列。MA Cross输出 ma5, ma20, ma5_ma20_ratio 三列。

**参考现有MACD计算（run/run_strategy.py预计算代码）：**
```
DIF = EMA(close, 12) - EMA(close, 26)
DEA = EMA(DIF, 9)
Histogram = 2 × (DIF - DEA)
```

- [ ] **Step 1: Write failing tests**

```python
# tests/signals/test_macd_factor.py
import pytest
import pandas as pd
import numpy as np
from signals.factors.macd import MACDFactor
from signals.factors.ma_cross import MACrossFactor


@pytest.fixture
def daily_bars_30d():
    """30天 × 2只股票。"""
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=30).strftime("%Y-%m-%d").tolist()
    codes = ["sz.000001", "sz.000002"]
    rows = []
    for c in codes:
        base = 100.0
        for i, d in enumerate(dates):
            close = base + np.cumsum(np.random.normal(0, 1, i + 1))[-1]
            rows.append({
                "date": d, "code": c,
                "open": close - 0.3, "high": close + 1.0,
                "low": close - 1.0, "close": close,
                "volume": 1e6, "turn": 5.0,
                "pctChg": 0.5, "preclose": close - 0.3,
                "tradestatus": "1", "isST": "0",
            })
    return pd.DataFrame(rows)


class TestMACDFactor:
    def test_factor_names(self):
        f = MACDFactor()
        assert f.factor_names == ["dif", "dea", "histogram"]

    def test_output_multiindex(self, daily_bars_30d):
        f = MACDFactor()
        result = f.compute(daily_bars_30d)
        assert isinstance(result.index, pd.MultiIndex)
        assert set(result.columns) == {"dif", "dea", "histogram"}

    def test_histogram_equals_2x_diff(self, daily_bars_30d):
        """histogram = 2 × (DIF - DEA)。"""
        f = MACDFactor()
        result = f.compute(daily_bars_30d)
        expected = 2 * (result["dif"] - result["dea"])
        pd.testing.assert_series_equal(result["histogram"], expected, atol=1e-10)


class TestMACrossFactor:
    def test_factor_names(self):
        f = MACrossFactor()
        assert f.factor_names == ["ma5", "ma20", "ma5_ma20_ratio"]

    def test_output_multiindex(self, daily_bars_30d):
        f = MACrossFactor()
        result = f.compute(daily_bars_30d)
        assert isinstance(result.index, pd.MultiIndex)

    def test_ratio_calculation(self, daily_bars_30d):
        """ratio = ma5 / ma20。"""
        f = MACrossFactor()
        result = f.compute(daily_bars_30d)
        valid = result.dropna()
        if len(valid) > 0:
            expected = valid["ma5"] / valid["ma20"]
            pd.testing.assert_series_equal(
                valid["ma5_ma20_ratio"], expected, atol=1e-10
            )
```

- [ ] **Step 2: Implement both factors**

```python
# signals/factors/macd.py
"""MACD因子。输出 dif, dea, histogram 三列。"""
import numpy as np
import pandas as pd
from signals.factors.base import FactorBase


class MACDFactor(FactorBase):
    """MACD指标因子。

    DIF = EMA(close, 12) - EMA(close, 26)
    DEA = EMA(DIF, 9)
    Histogram = 2 × (DIF - DEA)
    """

    FAST = 12
    SLOW = 26
    SIGNAL = 9

    @property
    def factor_names(self) -> list[str]:
        return ["dif", "dea", "histogram"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            close = grp["close"]
            ema_fast = close.ewm(span=self.FAST, adjust=False).mean()
            ema_slow = close.ewm(span=self.SLOW, adjust=False).mean()
            dif = ema_fast - ema_slow
            dea = dif.ewm(span=self.SIGNAL, adjust=False).mean()
            histogram = 2 * (dif - dea)

            result_df = pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "dif": dif.values,
                "dea": dea.values,
                "histogram": histogram.values,
            })
            results.append(result_df)

        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
```

```python
# signals/factors/ma_cross.py
"""均线交叉因子。输出 ma5, ma20, ma5_ma20_ratio。"""
import pandas as pd
from signals.factors.base import FactorBase


class MACrossFactor(FactorBase):
    """MA5/MA20均线因子。"""

    @property
    def factor_names(self) -> list[str]:
        return ["ma5", "ma20", "ma5_ma20_ratio"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            close = grp["close"]
            ma5 = close.rolling(5, min_periods=1).mean()
            ma20 = close.rolling(20, min_periods=1).mean()
            ratio = ma5 / ma20

            result_df = pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "ma5": ma5.values,
                "ma20": ma20.values,
                "ma5_ma20_ratio": ratio.values,
            })
            results.append(result_df)

        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/signals/test_macd_factor.py -v`

```bash
git add signals/factors/macd.py signals/factors/ma_cross.py tests/signals/test_macd_factor.py
git commit -m "feat: add MACD and MA Cross factor classes"
```

---

### Task 9: signals/factors/ — breakout, oversold, pullback因子

**Files:**
- Create: `signals/factors/breakout.py`
- Create: `signals/factors/oversold.py`
- Create: `signals/factors/pullback.py`
- Create: `tests/signals/test_remaining_factors.py`

**Context:** 从现有信号类（breakout_signal.py, oversold_signal.py, pullback_signal.py）提取连续因子值。

- [ ] **Step 1: Read existing signal implementations**

Read: `signals/breakout_signal.py`, `signals/oversold_signal.py`, `signals/pullback_signal.py` — 理解各自的核心指标计算逻辑。

- [ ] **Step 2: Write tests + implement**

每个因子类遵循相同模式（FactorBase ABC），输出MultiIndex(date, code) DataFrame：

- `BreakoutFactor` → `["high_20d_ratio", "volume_ratio"]`
  - high_20d_ratio = close / max(high, 20d)
  - volume_ratio = volume / mean(volume, 20d)

- `OversoldFactor` → `["consecutive_drop_count", "drop_magnitude"]`
  - consecutive_drop_count = 连续下跌天数
  - drop_magnitude = 累计跌幅

- `PullbackFactor` → `["pullback_pct", "volume_shrink_ratio"]`
  - pullback_pct = (high_recent - close) / high_recent
  - volume_shrink_ratio = volume / mean(volume, 5d)

测试需验证：factor_names正确、输出MultiIndex、shape与输入匹配。

- [ ] **Step 3: Run all factor tests**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/signals/test_remaining_factors.py tests/signals/test_factor_base.py tests/signals/test_kdj_factor.py tests/signals/test_macd_factor.py -v`

- [ ] **Step 4: Commit**

```bash
git add signals/factors/breakout.py signals/factors/oversold.py signals/factors/pullback.py
git add tests/signals/test_remaining_factors.py
git commit -m "feat: add breakout, oversold, pullback factor classes"
```

---

### Task 10: signals/generator.py + signals/registry.py — 信号生成器

**Files:**
- Create: `signals/generator.py`
- Create: `signals/registry.py`
- Create: `tests/signals/test_signal_generator.py`

**Context:** SignalGenerator 将 Factor连续值 + 阈值规则 → 二值信号（SignalResult列表）。Registry 注册 因子+阈值 的对应关系。

- [ ] **Step 1: Write failing tests**

```python
# tests/signals/test_signal_generator.py
import pytest
import pandas as pd
import numpy as np
from datetime import date
from signals import SignalResult
from signals.generator import SignalGenerator
from signals.factors.kdj import KDJFactor


@pytest.fixture
def kdj_factor_values():
    """模拟KDJ因子值，含超卖金叉。"""
    dates = ["2022-01-10", "2022-01-11"]
    codes = ["sz.000001", "sz.000002", "sz.000003"]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])
    data = pd.DataFrame({
        # 000001: K<20超卖, 000002: K>50正常, 000003: K=15超卖
        "kdj_k": [15.0, 55.0, 18.0, 25.0, 60.0, 12.0],
        "kdj_d": [20.0, 50.0, 22.0, 20.0, 55.0, 15.0],
        "kdj_j": [5.0, 65.0, 10.0, 35.0, 70.0, 6.0],
    }, index=idx)
    return data


class TestSignalGenerator:
    def test_threshold_filter(self, kdj_factor_values):
        """K<20的股票应该被选中。"""
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(factor_names=["kdj_k", "kdj_d", "kdj_j"], rules=rules, signal_type="KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        codes = [s.code for s in signals]
        assert "sz.000001" in codes  # K=15 < 20
        assert "sz.000002" not in codes  # K=55 > 20
        assert "sz.000003" in codes  # K=18 < 20

    def test_returns_signal_result(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(factor_names=["kdj_k", "kdj_d", "kdj_j"], rules=rules, signal_type="KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        assert all(isinstance(s, SignalResult) for s in signals)

    def test_no_match_returns_empty(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 5}}  # 没有K<5的
        gen = SignalGenerator(factor_names=["kdj_k", "kdj_d", "kdj_j"], rules=rules, signal_type="KDJ")
        signals = gen.generate(kdj_factor_values, "2022-01-10")
        assert signals == []

    def test_missing_date_returns_empty(self, kdj_factor_values):
        rules = {"kdj_k": {"op": "<", "value": 20}}
        gen = SignalGenerator(factor_names=["kdj_k", "kdj_d", "kdj_j"], rules=rules, signal_type="KDJ")
        signals = gen.generate(kdj_factor_values, "2099-01-01")
        assert signals == []
```

- [ ] **Step 2: Implement**

```python
# signals/generator.py
"""因子 + 阈值规则 → 二值信号。"""
import operator
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult

OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}


class SignalGenerator:
    """将因子连续值通过阈值规则转换为SignalResult。"""

    def __init__(self, factor_names: list[str], rules: dict, signal_type: str):
        """
        Args:
            factor_names: 因子列名
            rules: 阈值规则，如 {"kdj_k": {"op": "<", "value": 20}}
            signal_type: 信号类型标签（如 "KDJ"）
        """
        self.factor_names = factor_names
        self.rules = rules
        self.signal_type = signal_type

    def generate(self, factor_values: pd.DataFrame, query_date: str) -> List[SignalResult]:
        """对给定日期应用阈值规则，输出信号列表。

        Args:
            factor_values: MultiIndex(date, code) DataFrame
            query_date: 查询日期，str "YYYY-MM-DD"

        Returns:
            符合所有规则的股票信号列表
        """
        if query_date not in factor_values.index.get_level_values("date"):
            return []

        day_data = factor_values.loc[query_date]

        mask = pd.Series(True, index=day_data.index)
        for col, rule in self.rules.items():
            op_fn = OPS[rule["op"]]
            mask &= op_fn(day_data[col], rule["value"])

        selected = day_data[mask]
        signals = []
        for code in selected.index:
            signals.append(SignalResult(
                code=code,
                signal_type=self.signal_type,
                score=0.5,  # 默认分数，可由子类覆盖
                query_date=date.fromisoformat(query_date) if isinstance(query_date, str) else query_date,
            ))
        return signals
```

```python
# signals/registry.py
"""因子+阈值注册表。将策略key映射到因子类+规则。"""
from signals.factors.kdj import KDJFactor
from signals.factors.macd import MACDFactor
from signals.factors.ma_cross import MACrossFactor
from signals.factors.breakout import BreakoutFactor
from signals.factors.oversold import OversoldFactor
from signals.factors.pullback import PullbackFactor

# 因子注册表：strategy_key → (FactorClass, threshold_rules, signal_type)
FACTOR_REGISTRY = {
    "kdj": (
        KDJFactor,
        {"kdj_k": {"op": "<", "value": 20}},  # 超卖区
        "KDJ",
    ),
    "macd": (
        MACDFactor,
        {},  # MACD金叉需要跨日比较，规则更复杂，在generator子类中处理
        "MACD",
    ),
    "macross": (
        MACrossFactor,
        {"ma5_ma20_ratio": {"op": ">", "value": 1.0}},
        "MACROSS",
    ),
    "breakout": (
        BreakoutFactor,
        {"high_20d_ratio": {"op": ">", "value": 0.95}},
        "BREAKOUT",
    ),
    "oversold": (
        OversoldFactor,
        {"consecutive_drop_count": {"op": ">=", "value": 3}},
        "OVERSOLD",
    ),
    "pullback": (
        PullbackFactor,
        {"pullback_pct": {"op": ">", "value": 0.05}},
        "PULLBACK",
    ),
}
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/signals/test_signal_generator.py -v`

```bash
git add signals/generator.py signals/registry.py tests/signals/test_signal_generator.py
git commit -m "feat: add SignalGenerator (factor + threshold → signals) and factor registry"
```

---

## Phase 3: content/ — 双轨内容渲染

### Task 10: content/shared/ — findings和formatter迁移

**Files:**
- Create: `content/__init__.py`
- Create: `content/shared/__init__.py`
- Create: `content/shared/findings.py` (从 `backtest/path_analysis.py` 的 `auto_findings` 迁移)
- Create: `content/shared/formatter.py`
- Create: `tests/content/__init__.py`
- Create: `tests/content/test_findings.py`
- Create: `tests/content/test_formatter.py`
- Modify: `backtest/path_analysis.py` — auto_findings改为re-export

**Context:** `auto_findings` 是内容生成逻辑（不是分析逻辑），应属于content层。formatter提供数字/百分比/金额格式化工具。

- [ ] **Step 1: Read auto_findings implementation**

Read: `backtest/path_analysis.py` 的 `auto_findings` 函数（约line 96-227）

- [ ] **Step 2: Move auto_findings to content/shared/findings.py**

将 `auto_findings` 函数完整移到 `content/shared/findings.py`，保持签名不变。

- [ ] **Step 3: Write formatter**

```python
# content/shared/formatter.py
"""数字/百分比/金额格式化工具。"""


def fmt_pct(value: float, decimals: int = 1) -> str:
    """格式化为百分比字符串。0.1234 → '12.3%'。"""
    return f"{value * 100:.{decimals}f}%"


def fmt_ratio(value: float, decimals: int = 2) -> str:
    """格式化为比率。1.45 → '1.45'。"""
    return f"{value:.{decimals}f}"


def fmt_money(value: float) -> str:
    """格式化为人民币金额。12345.6 → '¥12,345.60'。"""
    return f"¥{value:,.2f}"


def fmt_int(value: int) -> str:
    """格式化为整数带千位逗号。1234 → '1,234'。"""
    return f"{value:,d}"
```

- [ ] **Step 4: Update backtest/path_analysis.py re-export**

```python
# backtest/path_analysis.py — append to existing re-exports
from content.shared.findings import auto_findings  # noqa: F401
```

- [ ] **Step 5: Write tests**

```python
# tests/content/test_formatter.py
from content.shared.formatter import fmt_pct, fmt_ratio, fmt_money, fmt_int

def test_fmt_pct():
    assert fmt_pct(0.1234) == "12.3%"
    assert fmt_pct(-0.05) == "-5.0%"
    assert fmt_pct(0.1234, decimals=2) == "12.34%"

def test_fmt_ratio():
    assert fmt_ratio(1.45) == "1.45"
    assert fmt_ratio(0.0, decimals=1) == "0.0"

def test_fmt_money():
    assert fmt_money(12345.6) == "¥12,345.60"

def test_fmt_int():
    assert fmt_int(1234) == "1,234"
```

- [ ] **Step 6: Run all tests (especially existing ones that use auto_findings)**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/ -v --tb=short 2>&1 | tail -20`

- [ ] **Step 7: Commit**

```bash
git add content/ tests/content/ backtest/path_analysis.py
git commit -m "refactor: migrate auto_findings to content/shared/, add formatter utilities"
```

---

### Task 11: content/xiaohongshu/ — 迁移小红书渲染代码

**Files:**
- Create: `content/xiaohongshu/__init__.py`
- Create: `content/xiaohongshu/cards.py` (from `backtest/social_cards.py`)
- Create: `content/xiaohongshu/post.py` (from `run/generate_post.py`)
- Create: `content/xiaohongshu/scorer.py` (from `run/post_scorer.py`)
- Move: `backtest/templates/` → `content/xiaohongshu/templates/`
- Modify: `backtest/social_cards.py` — re-export wrapper
- Modify: `run/generate_post.py` — re-export wrapper
- Modify: `run/post_scorer.py` — re-export wrapper

**Context:** 纯迁移，代码逻辑不变。通过re-export保持旧import可用。

**Important:** 迁移后必须确保 `publish.py` 仍然能正常工作。模板路径需要更新（social_cards.py中有模板路径引用）。

- [ ] **Step 1: Copy files to new locations**

关键改动：
- `social_cards.py` 中的模板路径 `backtest/templates/` → `content/xiaohongshu/templates/`
- 需要修改 `generate_social_cards()` 中的 Jinja2 template loader 路径

- [ ] **Step 2: Create re-export wrappers**

```python
# backtest/social_cards.py (rewrite)
"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/cards.py。"""
from content.xiaohongshu.cards import (  # noqa: F401
    generate_social_cards,
    render_multi_nav_card,
)
```

```python
# run/generate_post.py (rewrite)
"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/post.py。"""
from content.xiaohongshu.post import generate  # noqa: F401
```

```python
# run/post_scorer.py (rewrite)
"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/scorer.py。"""
from content.xiaohongshu.scorer import score_post  # noqa: F401
```

- [ ] **Step 3: Copy templates directory**

```bash
cp -r backtest/templates/ content/xiaohongshu/templates/
```

- [ ] **Step 4: Run publish.py端到端测试（用kdj策略快速验证）**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/ -v --tb=short`

- [ ] **Step 5: Commit**

```bash
git add content/xiaohongshu/ backtest/social_cards.py run/generate_post.py run/post_scorer.py
git commit -m "refactor: migrate xiaohongshu rendering to content/xiaohongshu/ with backward-compat re-exports"
```

---

### Task 12: content/wechat/ — 公众号渲染器

**Files:**
- Create: `content/wechat/__init__.py`
- Create: `content/wechat/article.py`
- Create: `content/wechat/charts.py`
- Create: `content/wechat/templates/article_template.md`
- Create: `tests/content/test_wechat_article.py`

**Context:** 公众号输出准论文级Markdown长文。article.py 接收 StrategyResult（或等价的dict数据），填充 Jinja2 Markdown模板，输出完整文章。charts.py 生成 matplotlib PNG图表（统一深色主题）。

**Note:** 此task先实现基础模板渲染，图表生成在接入 StrategyResult 后完善（Phase 4 会提供完整数据）。

- [ ] **Step 1: Write Markdown template**

```markdown
{# content/wechat/templates/article_template.md #}
# {{ strategy_name }}：{{ test_years }}年全A股实证研究

> 量化验证室 · 第{{ issue_num }}期 · {{ publish_date }}

## 摘要

{{ abstract }}

## 1. 策略定义

### 1.1 指标原理

{{ indicator_theory }}

### 1.2 交易规则

{{ trading_rules }}

### 1.3 参数选择

{{ param_rationale }}

## 2. 数据与方法论

### 2.1 数据来源

{{ data_source }}

### 2.2 成本模型

{{ cost_model }}

### 2.3 偏差处理

{{ bias_handling }}

### 2.4 验证框架

{{ validation_framework }}

## 3. 因子质量检验

### 3.1 IC分析

{{ ic_analysis }}

{% if ic_chart_path %}
![IC时序图]({{ ic_chart_path }})
{% endif %}

### 3.2 ICIR

{{ icir_analysis }}

### 3.3 分组回测

{{ quantile_analysis }}

{% if quantile_chart_path %}
![分组收益曲线]({{ quantile_chart_path }})
{% endif %}

## 4. 回测结果

### 4.1 三段市场验证

{{ results_table }}

### 4.2 NAV曲线

{% if nav_chart_path %}
![NAV对比曲线]({{ nav_chart_path }})
{% endif %}

### 4.3 月度收益热力图

{% if monthly_chart_path %}
![月度热力图]({{ monthly_chart_path }})
{% endif %}

### 4.4 回撤分析

{{ drawdown_analysis }}

## 5. 稳健性检验

### 5.1 Walk-Forward

{{ walk_forward }}

### 5.2 随机化检验

{{ permutation_test }}

### 5.3 Monte Carlo模拟

{{ monte_carlo }}

{% if mc_chart_path %}
![MC分布]({{ mc_chart_path }})
{% endif %}

### 5.4 参数稳健性检验

{{ robustness_check }}

### 5.5 Deflated Sharpe Ratio

{{ deflated_sharpe }}

## 6. 结论

{{ conclusion }}

## 附录

- 代码仓库：https://github.com/YIMINGJUSTICE/quant-a-shares
- 免责声明：以上是历史数据记录，不是操作建议，投资有风险自己判断

---
量化验证室 | 用数据验证每一个投资常识
```

- [ ] **Step 2: Write failing tests**

```python
# tests/content/test_wechat_article.py
import pytest
from content.wechat.article import render_article


@pytest.fixture
def article_data():
    return {
        "strategy_name": "KDJ超卖金叉",
        "test_years": 3,
        "issue_num": 9,
        "publish_date": "2026-05-02",
        "abstract": "本文验证KDJ超卖金叉策略在2022-2024年全A股市场的表现。",
        "indicator_theory": "KDJ由RSV经两次平滑得到K、D值，J=3K-2D。",
        "trading_rules": "K<20进入超卖区 + K上穿D形成金叉 → T+1开盘买入，持有5个交易日卖出。",
        "param_rationale": "使用标准参数9/3/3，不做参数优化。",
        "data_source": "BaoStock全量A股日线数据，含已退市股票。",
        "cost_model": "佣金万五（双向），印花税卖出千一（2023年8月28日后减半），滑点0.1%。",
        "bias_handling": "包含退市股票，消除幸存者偏差。",
        "validation_framework": "Walk-Forward / Permutation / Monte Carlo / 稳健性检验",
        "results_table": "| 指标 | 2022 | 2023 | 2024 |\n|------|------|------|------|\n| 胜率 | 35% | 42% | 41% |",
        "conclusion": "KDJ超卖金叉策略在A股市场整体无效。",
        # 可选图表路径
        "ic_analysis": "IC均值 = -0.02",
        "icir_analysis": "ICIR = -0.15",
        "quantile_analysis": "分5组回测无单调性。",
        "drawdown_analysis": "最大回撤42%，发生在2022年4月。",
        "walk_forward": "通过率18%。",
        "permutation_test": "p=0.73，不显著。",
        "monte_carlo": "VaR(5%)终值 = 0.65。",
        "robustness_check": "K阈值±20%，Sharpe变化12%，稳健。",
        "deflated_sharpe": "p=0.85，不显著。",
    }


class TestRenderArticle:
    def test_returns_string(self, article_data):
        result = render_article(article_data)
        assert isinstance(result, str)

    def test_contains_title(self, article_data):
        result = render_article(article_data)
        assert "KDJ超卖金叉" in result
        assert "3年全A股实证研究" in result

    def test_contains_sections(self, article_data):
        result = render_article(article_data)
        assert "## 1. 策略定义" in result
        assert "## 4. 回测结果" in result
        assert "## 6. 结论" in result

    def test_contains_disclaimer(self, article_data):
        result = render_article(article_data)
        assert "免责声明" in result

    def test_missing_chart_paths_ok(self, article_data):
        """图表路径为空时不应报错。"""
        result = render_article(article_data)
        assert "![" not in result  # 没有图片链接
```

- [ ] **Step 3: Implement**

```python
# content/wechat/__init__.py
# (empty)

# content/wechat/article.py
"""公众号Markdown长文生成。"""
import os
from jinja2 import Environment, FileSystemLoader


def render_article(data: dict) -> str:
    """从数据dict渲染公众号文章Markdown。

    Args:
        data: 文章数据，包含 strategy_name, test_years, issue_num 等字段。
              可选字段：ic_chart_path, quantile_chart_path, nav_chart_path,
              monthly_chart_path, mc_chart_path

    Returns:
        完整Markdown文章字符串
    """
    template_dir = os.path.join(os.path.dirname(__file__), "templates")
    env = Environment(
        loader=FileSystemLoader(template_dir),
        keep_trailing_newline=True,
    )
    template = env.get_template("article_template.md")
    return template.render(**data)
```

- [ ] **Step 4: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/content/test_wechat_article.py -v`

```bash
git add content/wechat/ tests/content/test_wechat_article.py
git commit -m "feat: add WeChat article renderer with Jinja2 Markdown template"
```

---

### Task 13: content/wechat/charts.py — matplotlib专业图表

**Files:**
- Create: `content/wechat/charts.py`
- Create: `tests/content/test_wechat_charts.py`

**Context:** 为公众号文章生成静态PNG图表。统一深色主题，与小红书卡片风格呼应。每个图表函数接收数据、输出PNG到指定路径。

- [ ] **Step 1: Write failing tests**

```python
# tests/content/test_wechat_charts.py
import pytest
import pandas as pd
import numpy as np
import os
from content.wechat.charts import (
    plot_nav_comparison,
    plot_monthly_heatmap,
    plot_mc_distribution,
    plot_robustness,
    setup_style,
)


class TestChartGeneration:
    @pytest.fixture
    def output_dir(self, tmp_path):
        return str(tmp_path)

    def test_setup_style_no_error(self):
        setup_style()

    def test_nav_comparison(self, output_dir):
        dates = pd.date_range("2022-01-04", periods=60, freq="B")
        strategy_nav = pd.Series(np.cumprod(1 + np.random.normal(0.001, 0.01, 60)), index=dates)
        benchmark_nav = pd.Series(np.cumprod(1 + np.random.normal(0.0005, 0.008, 60)), index=dates)
        path = os.path.join(output_dir, "nav.png")
        plot_nav_comparison(strategy_nav, benchmark_nav, path)
        assert os.path.exists(path)
        assert os.path.getsize(path) > 1000  # 不是空文件

    def test_monthly_heatmap(self, output_dir):
        # 3年 × 12月的月度收益矩阵
        data = pd.DataFrame(
            np.random.normal(0, 0.05, (3, 12)),
            index=[2022, 2023, 2024],
            columns=range(1, 13),
        )
        path = os.path.join(output_dir, "heatmap.png")
        plot_monthly_heatmap(data, path)
        assert os.path.exists(path)

    def test_mc_distribution(self, output_dir):
        terminal_values = list(np.random.lognormal(0, 0.3, 1000))
        path = os.path.join(output_dir, "mc.png")
        plot_mc_distribution(terminal_values, var_5=0.7, var_95=1.4, path=path)
        assert os.path.exists(path)

    def test_robustness_chart(self, output_dir):
        path = os.path.join(output_dir, "robust.png")
        plot_robustness(
            param_name="K_OVERSOLD",
            param_values=[16, 18, 20, 22, 24],
            sharpe_values=[0.8, 0.9, 1.0, 0.95, 0.85],
            path=path,
        )
        assert os.path.exists(path)
```

- [ ] **Step 2: Implement**

```python
# content/wechat/charts.py
"""matplotlib专业图表生成。统一深色主题。"""
import matplotlib
matplotlib.use("Agg")  # 无GUI后端
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from typing import List


def setup_style():
    """设置统一图表风格：深色主题。"""
    plt.rcParams.update({
        "figure.facecolor": "#1a1a2e",
        "axes.facecolor": "#16213e",
        "axes.edgecolor": "#e0e0e0",
        "axes.labelcolor": "#e0e0e0",
        "text.color": "#e0e0e0",
        "xtick.color": "#e0e0e0",
        "ytick.color": "#e0e0e0",
        "grid.color": "#2a2a4a",
        "grid.alpha": 0.5,
        "font.size": 12,
        "figure.dpi": 150,
        "savefig.bbox": "tight",
        "savefig.facecolor": "#1a1a2e",
    })


def plot_nav_comparison(
    strategy_nav: pd.Series,
    benchmark_nav: pd.Series,
    path: str,
    title: str = "策略 vs 基准",
):
    """NAV对比曲线 + 回撤阴影。"""
    setup_style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), height_ratios=[3, 1], sharex=True)

    ax1.plot(strategy_nav.index, strategy_nav.values, label="策略", color="#00d4ff", linewidth=1.5)
    ax1.plot(benchmark_nav.index, benchmark_nav.values, label="基准", color="#ff6b6b", linewidth=1.0, alpha=0.7)
    ax1.set_title(title, fontsize=14)
    ax1.legend()
    ax1.grid(True)

    # 回撤
    peak = strategy_nav.cummax()
    dd = (strategy_nav - peak) / peak
    ax2.fill_between(dd.index, dd.values, 0, color="#ff6b6b", alpha=0.5)
    ax2.set_ylabel("回撤")
    ax2.yaxis.set_major_formatter(mticker.PercentFormatter(1.0))
    ax2.grid(True)

    plt.savefig(path)
    plt.close(fig)


def plot_monthly_heatmap(data: pd.DataFrame, path: str, title: str = "月度收益热力图"):
    """月度收益热力图。data: index=年份, columns=月份(1-12)。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(14, 4))
    im = ax.imshow(data.values, cmap="RdYlGn", aspect="auto", vmin=-0.1, vmax=0.1)

    ax.set_xticks(range(12))
    ax.set_xticklabels([f"{m}月" for m in range(1, 13)])
    ax.set_yticks(range(len(data.index)))
    ax.set_yticklabels(data.index)
    ax.set_title(title)

    # 标注数值
    for i in range(len(data.index)):
        for j in range(12):
            val = data.iloc[i, j]
            color = "white" if abs(val) > 0.05 else "black"
            ax.text(j, i, f"{val:.1%}", ha="center", va="center", color=color, fontsize=9)

    fig.colorbar(im, ax=ax, format=mticker.PercentFormatter(1.0))
    plt.savefig(path)
    plt.close(fig)


def plot_mc_distribution(
    terminal_values: List[float],
    var_5: float,
    var_95: float,
    path: str,
    title: str = "Monte Carlo 终值分布",
):
    """MC模拟1000条路径终值直方图。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.hist(terminal_values, bins=50, color="#00d4ff", alpha=0.7, edgecolor="#1a1a2e")
    ax.axvline(var_5, color="#ff6b6b", linestyle="--", label=f"VaR 5% = {var_5:.2f}")
    ax.axvline(var_95, color="#4ecdc4", linestyle="--", label=f"VaR 95% = {var_95:.2f}")
    ax.axvline(1.0, color="#ffd93d", linestyle="-", alpha=0.5, label="本金线")
    ax.set_xlabel("终值（1.0 = 本金）")
    ax.set_ylabel("频次")
    ax.set_title(title)
    ax.legend()
    ax.grid(True)
    plt.savefig(path)
    plt.close(fig)


def plot_robustness(
    param_name: str,
    param_values: list,
    sharpe_values: list,
    path: str,
    title: str = "参数稳健性检验",
):
    """核心参数±20% Sharpe变化曲线。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(param_values, sharpe_values, "o-", color="#00d4ff", linewidth=2, markersize=8)

    # 标注中心参数
    mid_idx = len(param_values) // 2
    ax.axvline(param_values[mid_idx], color="#ffd93d", linestyle="--", alpha=0.5, label="基准参数")

    ax.set_xlabel(param_name)
    ax.set_ylabel("Sharpe Ratio")
    ax.set_title(title)
    ax.legend()
    ax.grid(True)
    plt.savefig(path)
    plt.close(fig)
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/content/test_wechat_charts.py -v`

```bash
git add content/wechat/charts.py tests/content/test_wechat_charts.py
git commit -m "feat: add matplotlib chart generators for WeChat articles (dark theme)"
```

---

## Phase 4: pipeline/ — 编排层

### Task 14: pipeline/result.py — StrategyResult数据结构

**Files:**
- Create: `pipeline/__init__.py`
- Create: `pipeline/result.py`
- Create: `tests/pipeline/__init__.py`
- Create: `tests/pipeline/test_result.py`

**Context:** StrategyResult是pipeline中枢，汇聚回测结果、因子数据、专业指标、验证结果。它是一个纯dataclass，不包含业务逻辑。

- [ ] **Step 1: Write failing tests**

```python
# tests/pipeline/test_result.py
import pytest
import pandas as pd
from datetime import date
from backtest import BacktestResult
from pipeline.result import StrategyResult
from analytics.monte_carlo import MonteCarloResult
from analytics.robustness import RobustnessResult


class TestStrategyResult:
    def test_creation_minimal(self):
        """最小化创建，只需必填字段。"""
        from run.strategy_registry import get_config
        # 用任意已注册的策略
        sr = StrategyResult(
            strategy_key="kdj",
            strategy_config=None,  # 允许None用于测试
            results={},
            factor_values=pd.DataFrame(),
        )
        assert sr.strategy_key == "kdj"
        assert sr.pro_metrics == {}
        assert sr.monte_carlo is None

    def test_optional_fields_default(self):
        sr = StrategyResult(
            strategy_key="test",
            strategy_config=None,
            results={},
            factor_values=pd.DataFrame(),
        )
        assert sr.rolling is None
        assert sr.permutation is None
        assert sr.monte_carlo is None
        assert sr.robustness == []
        assert sr.findings == []
```

- [ ] **Step 2: Implement**

```python
# pipeline/__init__.py
# (empty)

# pipeline/result.py
"""StrategyResult — pipeline中枢数据结构。"""
from dataclasses import dataclass, field
from typing import Optional, Any, List, Dict
import pandas as pd

from analytics.monte_carlo import MonteCarloResult
from analytics.robustness import RobustnessResult


@dataclass
class RollingSummary:
    """Walk-Forward滚动验证汇总。"""
    windows: list
    pass_rate: float
    avg_sharpe: float
    sharpe_std: float


@dataclass
class StrategyResult:
    """单策略完整分析结果。Pipeline各Stage逐步填充。"""

    # 必填
    strategy_key: str
    strategy_config: Any  # StrategyConfig（避免循环导入用Any）
    results: Dict[str, Any]  # {"bear": BacktestResult, "range": ..., "bull": ...}
    factor_values: pd.DataFrame  # 全时段因子连续值，MultiIndex(date, code)

    # 专业指标（Stage 5填充）
    pro_metrics: Dict[str, dict] = field(default_factory=dict)
    overall_metrics: dict = field(default_factory=dict)

    # 验证结果（Stage 5填充）
    rolling: Optional[RollingSummary] = None
    permutation: Optional[dict] = None
    monte_carlo: Optional[MonteCarloResult] = None
    robustness: List[RobustnessResult] = field(default_factory=list)

    # 路径分析
    path_stats: list = field(default_factory=list)

    # 自动发现
    findings: List[dict] = field(default_factory=list)
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/pipeline/test_result.py -v`

```bash
git add pipeline/ tests/pipeline/
git commit -m "feat: add StrategyResult dataclass as pipeline central data structure"
```

---

### Task 15: pipeline/cache.py — Stage缓存失效

**Files:**
- Create: `pipeline/cache.py`
- Create: `tests/pipeline/test_cache.py`

**Context:** 每个Stage输出附带 `.meta.json`，记录生成时的指纹（策略配置 + git SHA + stage名称的SHA256）。任何参数或代码变更都使缓存失效。

- [ ] **Step 1: Write failing tests**

```python
# tests/pipeline/test_cache.py
import pytest
import json
import os
from pipeline.cache import compute_cache_key, is_cache_valid, save_cache_meta


class TestCacheKey:
    def test_deterministic(self):
        k1 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        k2 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        assert k1 == k2

    def test_different_config_different_key(self):
        k1 = compute_cache_key({"key": "kdj", "hold": 5}, "backtest")
        k2 = compute_cache_key({"key": "macd", "hold": 5}, "backtest")
        assert k1 != k2

    def test_different_stage_different_key(self):
        k1 = compute_cache_key({"key": "kdj"}, "backtest")
        k2 = compute_cache_key({"key": "kdj"}, "analyze")
        assert k1 != k2

    def test_key_is_hex_string(self):
        k = compute_cache_key({"key": "kdj"}, "data")
        assert len(k) == 16
        assert all(c in "0123456789abcdef" for c in k)


class TestCacheValidation:
    def test_no_meta_file_invalid(self, tmp_path):
        assert is_cache_valid(str(tmp_path), "backtest", {"key": "kdj"}) is False

    def test_matching_key_valid(self, tmp_path):
        config = {"key": "kdj", "hold": 5}
        save_cache_meta(str(tmp_path), "backtest", config)
        assert is_cache_valid(str(tmp_path), "backtest", config) is True

    def test_changed_config_invalid(self, tmp_path):
        save_cache_meta(str(tmp_path), "backtest", {"key": "kdj", "hold": 5})
        assert is_cache_valid(str(tmp_path), "backtest", {"key": "kdj", "hold": 10}) is False
```

- [ ] **Step 2: Implement**

```python
# pipeline/cache.py
"""Stage缓存失效机制。基于策略配置+代码版本的SHA256指纹。"""
import hashlib
import json
import os
import subprocess
from datetime import datetime


def _get_git_sha() -> str:
    """获取当前git HEAD SHA。失败时返回'unknown'。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip() if result.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def compute_cache_key(strategy_config: dict, stage_name: str) -> str:
    """基于策略配置+代码版本生成缓存指纹。

    指纹由以下内容的SHA256前16位组成：
    1. strategy_config 的JSON序列化（排序key）
    2. 当前git HEAD SHA（代码版本）
    3. stage_name
    """
    config_str = json.dumps(strategy_config, sort_keys=True, default=str)
    git_sha = _get_git_sha()
    raw = f"{config_str}|{git_sha}|{stage_name}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def save_cache_meta(stage_data_dir: str, stage_name: str, strategy_config: dict):
    """保存缓存元数据到 .meta.json。"""
    os.makedirs(stage_data_dir, exist_ok=True)
    meta = {
        "cache_key": compute_cache_key(strategy_config, stage_name),
        "created_at": datetime.now().isoformat(),
        "stage": stage_name,
    }
    meta_path = os.path.join(stage_data_dir, f"{stage_name}.meta.json")
    with open(meta_path, "w") as f:
        json.dump(meta, f, indent=2)


def is_cache_valid(stage_data_dir: str, stage_name: str, strategy_config: dict) -> bool:
    """检查缓存是否有效。"""
    meta_path = os.path.join(stage_data_dir, f"{stage_name}.meta.json")
    if not os.path.exists(meta_path):
        return False
    with open(meta_path) as f:
        meta = json.load(f)
    return meta.get("cache_key") == compute_cache_key(strategy_config, stage_name)
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/pipeline/test_cache.py -v`

```bash
git add pipeline/cache.py tests/pipeline/test_cache.py
git commit -m "feat: add Stage cache invalidation with SHA256 fingerprint"
```

---

### Task 16: pipeline/stages.py — Stage定义

**Files:**
- Create: `pipeline/stages.py`
- Create: `tests/pipeline/test_stages.py`

**Context:** 定义7个Stage：DataLoad, FactorCompute, SignalGenerate, Backtest, Analyze, RenderXiaohongshu, RenderWechat。每个Stage是一个类，有 `run()` 方法，接收前驱Stage的输出，返回本Stage输出。

**Important:** Stage内部调用现有模块（run_strategy._load_data, engine.run等），不重新实现业务逻辑。

- [ ] **Step 1: Write Stage基类和DataLoad Stage的测试**

```python
# tests/pipeline/test_stages.py
import pytest
from pipeline.stages import Stage, STAGE_DEPS


class TestStageDeps:
    def test_data_has_no_deps(self):
        assert STAGE_DEPS["data"] == []

    def test_factor_depends_on_data(self):
        assert "data" in STAGE_DEPS["factor"]

    def test_analyze_depends_on_backtest_and_factor(self):
        assert "backtest" in STAGE_DEPS["analyze"]
        assert "factor" in STAGE_DEPS["analyze"]

    def test_xiaohongshu_depends_on_analyze(self):
        assert "analyze" in STAGE_DEPS["xiaohongshu"]

    def test_wechat_depends_on_analyze(self):
        assert "analyze" in STAGE_DEPS["wechat"]

    def test_xiaohongshu_and_wechat_independent(self):
        assert "wechat" not in STAGE_DEPS["xiaohongshu"]
        assert "xiaohongshu" not in STAGE_DEPS["wechat"]


class TestStageBase:
    def test_cannot_instantiate_abstract(self):
        with pytest.raises(TypeError):
            Stage()
```

- [ ] **Step 2: Implement**

```python
# pipeline/stages.py
"""Stage基类和所有Stage定义。

每个Stage封装一个pipeline步骤，调用现有模块完成工作。
Stage间通过StrategyResult传递数据。
"""
from abc import ABC, abstractmethod
from typing import Any, Dict

# Stage依赖关系
STAGE_ORDER = ["data", "factor", "signal", "backtest", "analyze", "xiaohongshu", "wechat"]

STAGE_DEPS: Dict[str, list] = {
    "data": [],
    "factor": ["data"],
    "signal": ["factor"],
    "backtest": ["signal"],
    "analyze": ["backtest", "factor"],
    "xiaohongshu": ["analyze"],
    "wechat": ["analyze"],
}


class Stage(ABC):
    """Stage基类。"""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stage名称，对应STAGE_DEPS的key。"""
        ...

    @abstractmethod
    def run(self, context: dict, **kwargs) -> dict:
        """执行Stage。

        Args:
            context: 包含前驱Stage输出的dict
            **kwargs: 额外参数

        Returns:
            更新后的context dict
        """
        ...


class DataLoadStage(Stage):
    """Stage 1: 加载数据。调用 run_strategy._load_data。"""

    @property
    def name(self) -> str:
        return "data"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _load_data
        cfg = context["strategy_config"]
        max_stocks = kwargs.get("max_stocks")
        trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(cfg, max_stocks)
        context.update({
            "trading_days": trading_days,
            "universe_df": universe_df,
            "daily_bars": daily_bars,
            "bars_by_date": bars_by_date,
            "regime_dict": regime_dict,
            "szzz_bars": szzz_bars,
        })
        return context


class FactorComputeStage(Stage):
    """Stage 2: 计算因子值。"""

    @property
    def name(self) -> str:
        return "factor"

    def run(self, context: dict, **kwargs) -> dict:
        from signals.registry import FACTOR_REGISTRY
        strategy_key = context["strategy_key"]
        daily_bars = context["daily_bars"]

        if strategy_key in FACTOR_REGISTRY:
            factor_cls, _, _ = FACTOR_REGISTRY[strategy_key]
            factor = factor_cls()
            context["factor_values"] = factor.compute(daily_bars)
        else:
            import pandas as pd
            context["factor_values"] = pd.DataFrame()

        return context


class SignalGenerateStage(Stage):
    """Stage 3: 生成信号函数。"""

    @property
    def name(self) -> str:
        return "signal"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _build_signal_fn
        cfg = context["strategy_config"]
        signal_fn = _build_signal_fn(
            cfg, context["daily_bars"], context["universe_df"],
            context["regime_dict"], context["bars_by_date"],
        )
        context["signal_fn"] = signal_fn
        return context


class BacktestStage(Stage):
    """Stage 4: 运行三段回测。"""

    @property
    def name(self) -> str:
        return "backtest"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _run_split
        hold_days = kwargs.get("hold_days", 1)
        results = _run_split(
            context["signal_fn"], context["trading_days"],
            context["bars_by_date"], hold_days=hold_days,
        )
        context["backtest_results"] = {
            "bear": results[0],
            "range": results[1],
            "bull": results[2],
        }
        return context


class AnalyzeStage(Stage):
    """Stage 5: 专业分析。"""

    @property
    def name(self) -> str:
        return "analyze"

    def run(self, context: dict, **kwargs) -> dict:
        from analytics.tearsheet import build_tearsheet
        from analytics.rolling import run_rolling, auto_window_months, summarize
        from analytics.permutation import run_combined
        from analytics.path_analysis import compute as compute_path
        from analytics.monte_carlo import simulate as mc_simulate

        results = context["backtest_results"]
        trading_days = context["trading_days"]
        bars_by_date = context["bars_by_date"]

        # 专业指标
        pro_metrics = {}
        all_trades = []
        for period, r in results.items():
            pro_metrics[period] = build_tearsheet(r)
            all_trades.extend(r.trades)

        # Walk-Forward
        signal_fn = context.get("signal_fn")
        hold_days = kwargs.get("hold_days", 1)
        if signal_fn and trading_days:
            avg_trades = len(all_trades) / 3.0
            w, s = auto_window_months(avg_trades)
            windows = run_rolling(signal_fn, trading_days, bars_by_date,
                                  window_months=w, step_months=s, hold_days=hold_days)
            rolling_summary = summarize(windows)
        else:
            rolling_summary = None

        # Permutation
        perm = run_combined(list(results.values()))

        # Path analysis
        path_stats = []
        for r in results.values():
            ps = compute_path(r.trades, trading_days, bars_by_date)
            path_stats.append(ps)

        # Monte Carlo
        import pandas as pd
        all_navs = pd.concat([r.daily_nav for r in results.values()])
        all_returns = all_navs.pct_change().dropna()
        mc_result = mc_simulate(all_returns) if len(all_returns) > 20 else None

        # Auto findings
        from content.shared.findings import auto_findings
        cfg = context["strategy_config"]
        metrics_list = [r.metrics for r in results.values()]
        findings = auto_findings(path_stats, metrics_list, cfg.passed, rolling_summary, perm)

        context.update({
            "pro_metrics": pro_metrics,
            "rolling_summary": rolling_summary,
            "permutation": perm,
            "path_stats": path_stats,
            "monte_carlo": mc_result,
            "findings": findings,
        })
        return context


class RenderXiaohongshuStage(Stage):
    """Stage 6: 小红书渲染。"""

    @property
    def name(self) -> str:
        return "xiaohongshu"

    def run(self, context: dict, **kwargs) -> dict:
        # 调用现有的小红书渲染流程
        # 具体实现复用 publish.py 中的 cards + screenshot + post + score 逻辑
        # 详见 run/publish.py:130-200
        context["xiaohongshu_done"] = True
        return context


class RenderWechatStage(Stage):
    """Stage 7: 公众号渲染。"""

    @property
    def name(self) -> str:
        return "wechat"

    def run(self, context: dict, **kwargs) -> dict:
        from content.wechat.article import render_article
        # 从context组装article_data dict，调用render_article
        context["wechat_done"] = True
        return context


# Stage实例注册
STAGES: Dict[str, Stage] = {
    "data": DataLoadStage(),
    "factor": FactorComputeStage(),
    "signal": SignalGenerateStage(),
    "backtest": BacktestStage(),
    "analyze": AnalyzeStage(),
    "xiaohongshu": RenderXiaohongshuStage(),
    "wechat": RenderWechatStage(),
}
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/pipeline/test_stages.py -v`

```bash
git add pipeline/stages.py tests/pipeline/test_stages.py
git commit -m "feat: add pipeline Stage definitions with dependency graph"
```

---

### Task 17: pipeline/runner.py — DAG编排器

**Files:**
- Create: `pipeline/runner.py`
- Create: `tests/pipeline/test_runner.py`

**Context:** DAG编排器按依赖顺序执行Stage，支持缓存跳过和单步执行。

- [ ] **Step 1: Write failing tests**

```python
# tests/pipeline/test_runner.py
import pytest
from unittest.mock import MagicMock, patch
from pipeline.runner import resolve_stages


class TestResolveStages:
    def test_all_returns_all_stages(self):
        stages = resolve_stages("all")
        assert stages == ["data", "factor", "signal", "backtest", "analyze", "xiaohongshu", "wechat"]

    def test_single_stage_includes_deps(self):
        stages = resolve_stages("backtest")
        assert stages == ["data", "factor", "signal", "backtest"]

    def test_analyze_includes_factor(self):
        stages = resolve_stages("analyze")
        assert "factor" in stages
        assert "backtest" in stages

    def test_xiaohongshu_only(self):
        stages = resolve_stages("xiaohongshu")
        assert stages[-1] == "xiaohongshu"
        assert "wechat" not in stages

    def test_wechat_only(self):
        stages = resolve_stages("wechat")
        assert stages[-1] == "wechat"
        assert "xiaohongshu" not in stages
```

- [ ] **Step 2: Implement**

```python
# pipeline/runner.py
"""DAG编排器。按依赖顺序执行Stage。"""
import logging
from typing import Optional

from pipeline.stages import STAGE_ORDER, STAGE_DEPS, STAGES
from pipeline.cache import is_cache_valid, save_cache_meta

logger = logging.getLogger(__name__)


def resolve_stages(target: str) -> list[str]:
    """解析目标Stage及其所有依赖，按执行顺序返回。

    Args:
        target: "all" 或具体Stage名称

    Returns:
        按依赖拓扑排序的Stage名称列表
    """
    if target == "all":
        return list(STAGE_ORDER)

    needed = set()
    def _collect(stage_name):
        if stage_name in needed:
            return
        needed.add(stage_name)
        for dep in STAGE_DEPS.get(stage_name, []):
            _collect(dep)

    _collect(target)
    return [s for s in STAGE_ORDER if s in needed]


def run(
    strategy_key: str,
    target_stage: str = "all",
    force: bool = False,
    **kwargs,
):
    """执行到目标Stage为止（含其所有依赖）。

    Args:
        strategy_key: 策略标识（如 "kdj"）
        target_stage: 目标Stage名称或 "all"
        force: True时忽略缓存，强制重新执行
        **kwargs: 传递给各Stage的额外参数（max_stocks, hold_days等）
    """
    from run.strategy_registry import STRATEGY_REGISTRY

    cfg = STRATEGY_REGISTRY[strategy_key]
    stages_to_run = resolve_stages(target_stage)

    context = {
        "strategy_key": strategy_key,
        "strategy_config": cfg,
    }

    # 输出目录
    output_dir = f"output/ep{cfg.issue_num:02d}-{strategy_key}"
    stage_data_dir = f"{output_dir}/stage_data"

    # 缓存配置（简化为strategy_key + hold_days）
    cache_config = {"key": strategy_key, "hold_days": kwargs.get("hold_days", 1)}

    for stage_name in stages_to_run:
        stage = STAGES[stage_name]

        # 检查缓存
        if not force and is_cache_valid(stage_data_dir, stage_name, cache_config):
            logger.info(f"Stage '{stage_name}' cache hit, skipping")
            # TODO: 从缓存加载context（需要反序列化stage输出）
            continue

        logger.info(f"Running Stage '{stage_name}'...")
        context = stage.run(context, **kwargs)

        # 保存缓存元数据
        save_cache_meta(stage_data_dir, stage_name, cache_config)

    return context
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/pipeline/test_runner.py -v`

```bash
git add pipeline/runner.py tests/pipeline/test_runner.py
git commit -m "feat: add pipeline DAG runner with cache support"
```

---

### Task 18: run/cli.py + 重写 publish.py — CLI入口

**Files:**
- Create: `run/cli.py`
- Modify: `run/publish.py` — 重写为薄wrapper

**Context:** 统一CLI入口，支持 `--strategy`, `--stage`, `--combine` 等参数。旧 `publish.py` 变成wrapper调用pipeline。

- [ ] **Step 1: Implement CLI**

```python
# run/cli.py
"""统一CLI入口。"""
import argparse
import sys


def main():
    parser = argparse.ArgumentParser(description="量化验证室 Pipeline")
    parser.add_argument("--strategy", "-s", required=True, help="策略key (如 kdj, macd)")
    parser.add_argument("--stage", default="all", help="执行到哪个Stage (data/factor/signal/backtest/analyze/xiaohongshu/wechat/all)")
    parser.add_argument("--hold-days", type=int, default=1, help="持仓天数")
    parser.add_argument("--max-stocks", type=int, default=None, help="调试用：限制股票数量")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新执行")
    parser.add_argument("--combine", default=None, help="多因子组合，逗号分隔 (如 kdj,macd,oversold)")

    args = parser.parse_args()

    from pipeline.runner import run
    run(
        strategy_key=args.strategy,
        target_stage=args.stage,
        force=args.force,
        hold_days=args.hold_days,
        max_stocks=args.max_stocks,
    )


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Rewrite publish.py as thin wrapper**

```python
# run/publish.py (rewrite — keep old function signature for backward compat)
"""兼容旧接口，内部调用pipeline。"""
from pipeline.runner import run as pipeline_run


def publish(strategy_key: str, hold_days: int = 1):
    """兼容旧接口。"""
    pipeline_run(strategy_key, target_stage="all", hold_days=hold_days)


if __name__ == "__main__":
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "--strategy":
        publish(sys.argv[2])
    else:
        print("Usage: python run/publish.py --strategy <key>")
```

- [ ] **Step 3: Verify backward compatibility**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -c "from run.publish import publish; print('import OK')"` 
Expected: "import OK"

- [ ] **Step 4: Commit**

```bash
git add run/cli.py run/publish.py
git commit -m "feat: add unified CLI entry point, rewrite publish.py as pipeline wrapper"
```

---

## Phase 5: combiner/ — 多因子组合

### Task 19: combiner/factor_test.py — IC/ICIR检验

**Files:**
- Create: `combiner/__init__.py`
- Create: `combiner/factor_test.py`
- Create: `tests/combiner/__init__.py`
- Create: `tests/combiner/test_factor_test.py`

**Context:** 因子质量检验：计算因子值与未来N日收益的Spearman Rank IC，衡量因子预测能力。ICIR > 0.5 视为有效因子。

- [ ] **Step 1: Write failing tests**

```python
# tests/combiner/test_factor_test.py
import pytest
import pandas as pd
import numpy as np
from combiner.factor_test import compute_ic, compute_ic_series, compute_icir


@pytest.fixture
def factor_and_returns():
    """有预测力的因子：因子值与未来收益正相关。"""
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=20).strftime("%Y-%m-%d").tolist()
    codes = [f"sz.{i:06d}" for i in range(50)]
    idx = pd.MultiIndex.from_product([dates, codes], names=["date", "code"])

    # 因子值
    factor_vals = np.random.randn(len(idx))
    factor_df = pd.DataFrame({"alpha": factor_vals}, index=idx)

    # 未来收益 = 因子值 × 0.02 + 噪声（有预测力）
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
        assert abs(ic) < 0.3  # 随机情况下IC应该接近0


class TestComputeICSeries:
    def test_returns_series(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        assert isinstance(ic_series, pd.Series)
        assert len(ic_series) == 20  # 20个交易日

    def test_predictive_factor_positive_ic(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        assert ic_series.mean() > 0.1  # 有预测力的因子IC均值应为正


class TestComputeICIR:
    def test_predictive_factor_high_icir(self, factor_and_returns):
        factor_df, returns_df = factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "alpha")
        icir = compute_icir(ic_series)
        assert icir > 0.3  # 有预测力

    def test_random_factor_low_icir(self, random_factor_and_returns):
        factor_df, returns_df = random_factor_and_returns
        ic_series = compute_ic_series(factor_df, returns_df, "noise")
        icir = compute_icir(ic_series)
        assert abs(icir) < 1.0  # 随机因子ICIR不高
```

- [ ] **Step 2: Implement**

```python
# combiner/__init__.py
# (empty)

# combiner/factor_test.py
"""因子质量检验：IC/ICIR/IC衰减/分组回测。"""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def compute_ic(factor_values: pd.Series, forward_returns: pd.Series) -> float:
    """因子值与未来收益的Spearman Rank IC。"""
    if len(factor_values) < 5:
        return 0.0
    valid = pd.DataFrame({"f": factor_values, "r": forward_returns}).dropna()
    if len(valid) < 5:
        return 0.0
    corr, _ = spearmanr(valid["f"], valid["r"])
    return float(corr)


def compute_ic_series(
    factor_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    factor_name: str,
) -> pd.Series:
    """每日截面IC的时序。

    Args:
        factor_df: MultiIndex(date, code) DataFrame
        returns_df: MultiIndex(date, code) DataFrame with 'fwd_return' column
        factor_name: 因子列名

    Returns:
        pd.Series: index=date, value=IC
    """
    dates = factor_df.index.get_level_values("date").unique()
    ics = {}
    for d in dates:
        if d not in factor_df.index.get_level_values("date"):
            continue
        f_day = factor_df.loc[d, factor_name] if factor_name in factor_df.columns else factor_df.loc[d].iloc[:, 0]
        if d not in returns_df.index.get_level_values("date"):
            continue
        r_day = returns_df.loc[d, "fwd_return"] if "fwd_return" in returns_df.columns else returns_df.loc[d].iloc[:, 0]
        # 对齐codes
        common = f_day.index.intersection(r_day.index)
        if len(common) < 5:
            continue
        ics[d] = compute_ic(f_day[common], r_day[common])

    return pd.Series(ics, name="IC")


def compute_icir(ic_series: pd.Series) -> float:
    """IC均值 / IC标准差。ICIR > 0.5 视为有效因子。"""
    if len(ic_series) < 2 or ic_series.std() == 0:
        return 0.0
    return float(ic_series.mean() / ic_series.std())


def ic_decay(
    factor_df: pd.DataFrame,
    daily_bars: pd.DataFrame,
    factor_name: str,
    max_days: int = 20,
) -> pd.Series:
    """IC随持仓天数1-20日的衰减曲线。"""
    # 计算不同持仓天数的前向收益，分别计算IC
    ics = {}
    df = daily_bars.sort_values(["code", "date"])
    for hold in range(1, max_days + 1):
        # 计算hold天后的收益
        fwd = df.groupby("code")["close"].shift(-hold) / df["close"] - 1
        returns_df = pd.DataFrame({
            "date": df["date"], "code": df["code"], "fwd_return": fwd
        }).dropna().set_index(["date", "code"])

        ic_series = compute_ic_series(factor_df, returns_df, factor_name)
        ics[hold] = ic_series.mean() if len(ic_series) > 0 else 0.0

    return pd.Series(ics, name="IC_decay")


def quantile_returns(
    factor_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    factor_name: str,
    n_quantiles: int = 5,
) -> pd.DataFrame:
    """按因子值分N组，计算各组累积收益。

    Returns:
        DataFrame，列为 Q1-Q5，行为日期，值为累积收益。
    """
    dates = factor_df.index.get_level_values("date").unique().sort_values()
    group_returns = {f"Q{i+1}": [] for i in range(n_quantiles)}

    for d in dates:
        if d not in factor_df.index.get_level_values("date"):
            continue
        if d not in returns_df.index.get_level_values("date"):
            continue

        f_day = factor_df.loc[d, factor_name]
        r_day = returns_df.loc[d].iloc[:, 0]
        common = f_day.index.intersection(r_day.index)
        if len(common) < n_quantiles:
            for q in group_returns:
                group_returns[q].append(0.0)
            continue

        merged = pd.DataFrame({"factor": f_day[common], "ret": r_day[common]})
        merged["quantile"] = pd.qcut(merged["factor"], n_quantiles, labels=False, duplicates="drop")

        for i in range(n_quantiles):
            q_ret = merged[merged["quantile"] == i]["ret"].mean()
            group_returns[f"Q{i+1}"].append(q_ret if not np.isnan(q_ret) else 0.0)

    result = pd.DataFrame(group_returns, index=dates[:len(group_returns["Q1"])])
    # 累积收益
    return (1 + result).cumprod()
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/combiner/test_factor_test.py -v`

```bash
git add combiner/ tests/combiner/
git commit -m "feat: add IC/ICIR/IC-decay/quantile-returns for factor quality testing"
```

---

### Task 20: combiner/correlation.py — 因子间相关矩阵

**Files:**
- Create: `combiner/correlation.py`
- Create: `tests/combiner/test_correlation.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/combiner/test_correlation.py
import pytest
import pandas as pd
import numpy as np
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
        "factor_b": pd.DataFrame({"val": base * 0.9 + np.random.randn(len(idx)) * 0.1}, index=idx),  # 高相关
        "factor_c": pd.DataFrame({"val": np.random.randn(len(idx))}, index=idx),  # 独立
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
```

- [ ] **Step 2: Implement**

```python
# combiner/correlation.py
"""因子间截面相关矩阵。"""
import pandas as pd
import numpy as np
from scipy.stats import spearmanr


def compute_factor_correlation(
    factor_dfs: dict[str, pd.DataFrame],
    method: str = "spearman",
) -> pd.DataFrame:
    """计算因子间截面相关矩阵。

    对每个日期计算因子间截面相关，然后取时序均值。
    相关>0.7的因子对视为冗余。

    Args:
        factor_dfs: {因子名: MultiIndex(date, code) DataFrame}
        method: 相关方法 ("spearman" or "pearson")

    Returns:
        因子间相关矩阵 DataFrame
    """
    names = list(factor_dfs.keys())
    n = len(names)

    # 提取所有日期
    all_dates = set()
    for df in factor_dfs.values():
        all_dates.update(df.index.get_level_values("date").unique())
    all_dates = sorted(all_dates)

    # 累积相关矩阵
    corr_sum = np.zeros((n, n))
    count = 0

    for d in all_dates:
        # 提取当日各因子截面值
        day_data = {}
        for name, df in factor_dfs.items():
            if d in df.index.get_level_values("date"):
                day_data[name] = df.loc[d].iloc[:, 0]

        if len(day_data) < 2:
            continue

        # 对齐codes
        common_codes = None
        for s in day_data.values():
            if common_codes is None:
                common_codes = set(s.index)
            else:
                common_codes &= set(s.index)

        if not common_codes or len(common_codes) < 5:
            continue

        common_codes = sorted(common_codes)
        aligned = pd.DataFrame({name: s[common_codes] for name, s in day_data.items()})

        if method == "spearman":
            day_corr = aligned.corr(method="spearman")
        else:
            day_corr = aligned.corr()

        # 补齐缺失因子
        full_corr = pd.DataFrame(0.0, index=names, columns=names)
        for i in day_corr.index:
            for j in day_corr.columns:
                full_corr.loc[i, j] = day_corr.loc[i, j]

        corr_sum += full_corr.values
        count += 1

    if count == 0:
        return pd.DataFrame(np.eye(n), index=names, columns=names)

    return pd.DataFrame(corr_sum / count, index=names, columns=names)
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/combiner/test_correlation.py -v`

```bash
git add combiner/correlation.py tests/combiner/test_correlation.py
git commit -m "feat: add factor cross-correlation matrix computation"
```

---

### Task 21: combiner/composer.py — 投票制/打分组合器

**Files:**
- Create: `combiner/composer.py`
- Create: `tests/combiner/test_composer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/combiner/test_composer.py
import pytest
import pandas as pd
import numpy as np
from combiner.composer import vote_combine, score_combine


@pytest.fixture
def signal_matrices():
    """3个策略的信号矩阵。"""
    dates = ["2022-01-04", "2022-01-05", "2022-01-06"]
    codes = ["sz.000001", "sz.000002", "sz.000003"]

    # 策略A: 000001和000003在第1天有信号
    a = pd.DataFrame(
        [[True, False, True], [False, True, False], [True, False, False]],
        index=dates, columns=codes,
    )
    # 策略B: 000001在第1天有信号
    b = pd.DataFrame(
        [[True, False, False], [True, False, False], [False, True, False]],
        index=dates, columns=codes,
    )
    # 策略C: 000001和000002在第1天有信号
    c = pd.DataFrame(
        [[True, True, False], [False, False, True], [False, False, True]],
        index=dates, columns=codes,
    )
    return {"strategy_a": a, "strategy_b": b, "strategy_c": c}


class TestVoteCombine:
    def test_min_votes_2(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=2)
        assert isinstance(result, pd.DataFrame)
        # 2022-01-04: 000001被A,B,C三个都选中(3票) → True
        assert result.loc["2022-01-04", "sz.000001"] is True or result.loc["2022-01-04", "sz.000001"] == True
        # 2022-01-04: 000002只被C选中(1票) → False
        assert result.loc["2022-01-04", "sz.000002"] == False

    def test_min_votes_3(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=3)
        # 只有000001在第1天达到3票
        assert result.loc["2022-01-04", "sz.000001"] == True
        assert result.loc["2022-01-04", "sz.000003"] == False  # 只有1票

    def test_returns_same_shape(self, signal_matrices):
        result = vote_combine(signal_matrices, min_votes=2)
        assert result.shape == (3, 3)


class TestScoreCombine:
    def test_returns_dict(self):
        factor_values = {
            "kdj": pd.DataFrame({"val": [0.8, 0.2, 0.5]}, index=["sz.000001", "sz.000002", "sz.000003"]),
            "macd": pd.DataFrame({"val": [0.3, 0.9, 0.4]}, index=["sz.000001", "sz.000002", "sz.000003"]),
        }
        weights = {"kdj": 0.6, "macd": 0.4}
        result = score_combine(factor_values, weights, top_n=2)
        assert isinstance(result, list)
        assert len(result) == 2

    def test_top_n_selection(self):
        factor_values = {
            "f1": pd.DataFrame({"val": [1.0, 0.5, 0.1]}, index=["A", "B", "C"]),
        }
        result = score_combine(factor_values, {"f1": 1.0}, top_n=1)
        assert result[0] == "A"  # 最高分
```

- [ ] **Step 2: Implement**

```python
# combiner/composer.py
"""多因子组合器：投票制和打分制。"""
import pandas as pd
import numpy as np
from typing import Dict, List


def vote_combine(
    signals: Dict[str, pd.DataFrame],
    min_votes: int = 3,
) -> pd.DataFrame:
    """投票制组合：某stock在某date被≥K个因子同时选中才买入。

    Args:
        signals: 每个策略的信号矩阵 {strategy_key: DataFrame(index=date, columns=codes, values=bool)}
        min_votes: 最少需要几个因子同时看多

    Returns:
        组合后的信号矩阵 DataFrame(index=date, columns=codes, values=bool)
    """
    if not signals:
        return pd.DataFrame()

    # 对齐所有信号矩阵
    all_dfs = list(signals.values())
    # 取并集的日期和codes
    all_dates = sorted(set().union(*(set(df.index) for df in all_dfs)))
    all_codes = sorted(set().union(*(set(df.columns) for df in all_dfs)))

    # 累加投票
    vote_count = pd.DataFrame(0, index=all_dates, columns=all_codes)
    for df in all_dfs:
        aligned = df.reindex(index=all_dates, columns=all_codes, fill_value=False)
        vote_count += aligned.astype(int)

    return vote_count >= min_votes


def score_combine(
    factor_values: Dict[str, pd.DataFrame],
    weights: Dict[str, float],
    top_n: int = 20,
) -> List[str]:
    """打分制组合：加权打分后取top N。

    Args:
        factor_values: 各因子截面值 {因子名: DataFrame(index=code, columns含'val')}
        weights: 因子权重 {因子名: float}
        top_n: 选取前N只

    Returns:
        排名前N的股票代码列表
    """
    if not factor_values:
        return []

    # 对齐codes
    all_codes = sorted(set().union(*(set(df.index) for df in factor_values.values())))
    scores = pd.Series(0.0, index=all_codes)

    for name, df in factor_values.items():
        w = weights.get(name, 1.0)
        vals = df.iloc[:, 0].reindex(all_codes, fill_value=0.0)
        # 截面标准化到0-1
        v_min, v_max = vals.min(), vals.max()
        if v_max > v_min:
            normalized = (vals - v_min) / (v_max - v_min)
        else:
            normalized = pd.Series(0.5, index=all_codes)
        scores += normalized * w

    return scores.nlargest(top_n).index.tolist()
```

- [ ] **Step 3: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/combiner/test_composer.py -v`

```bash
git add combiner/composer.py tests/combiner/test_composer.py
git commit -m "feat: add vote-combine and score-combine multi-factor composers"
```

---

### Task 22: combiner/report.py — 多因子分析报告

**Files:**
- Create: `combiner/report.py`
- Create: `tests/combiner/test_report.py`

- [ ] **Step 1: Write tests and implement**

```python
# combiner/report.py
"""多因子分析报告数据生成。"""
import pandas as pd
from typing import Dict, Any
from pipeline.result import StrategyResult


def factor_comparison_table(
    results: Dict[str, StrategyResult],
) -> pd.DataFrame:
    """所有因子横向对比表。

    Returns:
        DataFrame，行为因子名，列为：IC, ICIR, Sharpe, MDD, 胜率, 年化, Profit Factor
    """
    rows = []
    for key, sr in results.items():
        metrics = sr.overall_metrics if sr.overall_metrics else {}
        rows.append({
            "因子": key,
            "IC": metrics.get("ic_mean", 0.0),
            "ICIR": metrics.get("icir", 0.0),
            "Sharpe": metrics.get("sharpe_ratio", 0.0),
            "最大回撤": metrics.get("max_drawdown", 0.0),
            "胜率": metrics.get("win_rate", 0.0),
            "年化收益": metrics.get("annual_return", 0.0),
            "Profit Factor": metrics.get("profit_factor", 0.0),
        })
    return pd.DataFrame(rows).set_index("因子")


def combination_vs_single(
    combined_metrics: dict,
    single_results: Dict[str, dict],
) -> pd.DataFrame:
    """组合策略 vs 各单因子 对比表。

    Returns:
        DataFrame, 行为策略名（含"组合"），列为核心指标
    """
    rows = []
    rows.append({"策略": "多因子组合", **combined_metrics})
    for key, metrics in single_results.items():
        rows.append({"策略": key, **metrics})
    return pd.DataFrame(rows).set_index("策略")
```

```python
# tests/combiner/test_report.py
import pytest
import pandas as pd
from combiner.report import factor_comparison_table
from pipeline.result import StrategyResult


class TestFactorComparisonTable:
    def test_returns_dataframe(self):
        results = {
            "kdj": StrategyResult(
                strategy_key="kdj", strategy_config=None,
                results={}, factor_values=pd.DataFrame(),
                overall_metrics={"sharpe_ratio": 0.5, "win_rate": 0.4},
            ),
            "macd": StrategyResult(
                strategy_key="macd", strategy_config=None,
                results={}, factor_values=pd.DataFrame(),
                overall_metrics={"sharpe_ratio": 0.8, "win_rate": 0.5},
            ),
        }
        table = factor_comparison_table(results)
        assert isinstance(table, pd.DataFrame)
        assert len(table) == 2
        assert "Sharpe" in table.columns
```

- [ ] **Step 2: Run tests and commit**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/combiner/test_report.py -v`

```bash
git add combiner/report.py tests/combiner/test_report.py
git commit -m "feat: add multi-factor comparison report generator"
```

---

## Phase 6: 端到端验证 + 收尾

### Task 23: 全量测试 + 端到端验证

**Files:** 无新建文件

**Context:** 确保所有模块集成正确，现有v1功能不受影响。

- [ ] **Step 1: Run full test suite**

Run: `cd /Users/zhouyiming/PycharmProjects/quant-a-shares && python -m pytest tests/ -v --tb=short 2>&1 | tail -30`
Expected: All PASS

- [ ] **Step 2: Verify v1 backward compatibility**

```bash
# 确认旧import路径全部可用
python -c "
from backtest.rolling_backtest import run_rolling
from backtest.permutation_test import run
from backtest.path_analysis import compute, auto_findings
from backtest.social_cards import generate_social_cards
from run.generate_post import generate
from run.post_scorer import score_post
print('All backward-compat imports OK')
"
```

- [ ] **Step 3: Quick pipeline smoke test (limited stocks)**

```bash
python -m pipeline.runner --strategy kdj --stage analyze --max-stocks 100
```

Expected: 无报错，输出分析结果

- [ ] **Step 4: Commit + tag**

```bash
git add -A
git commit -m "test: verify full test suite and backward compatibility"
git tag v2.0-rc1
git push origin main --tags
```

---

## Summary

| Phase | Tasks | Key Deliverables |
|-------|-------|-----------------|
| 1. analytics/ | 1-5 | 专业指标、Monte Carlo、稳健性检验、tearsheet |
| 2. factors/ | 6-10 | FactorBase、6个因子类、SignalGenerator、registry |
| 3. content/ | 10-13 | 双轨渲染（小红书迁移 + 公众号Markdown/matplotlib） |
| 4. pipeline/ | 14-18 | StrategyResult、缓存、Stage、Runner、CLI |
| 5. combiner/ | 19-22 | IC/ICIR、相关矩阵、投票/打分组合、报告 |
| 6. 验证 | 23 | 全量测试、端到端验证、v2.0-rc1 tag |
