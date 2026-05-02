"""
tests/analytics/conftest.py — 专业指标测试 fixtures
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from backtest import TradeRecord


@pytest.fixture
def flat_nav() -> pd.Series:
    """恒定净值 1.0，共 252 个交易日。"""
    return pd.Series([1.0] * 252)


@pytest.fixture
def steady_up_nav() -> pd.Series:
    """每日上涨 0.1%，共 252 个交易日。"""
    values = [1.0 * (1.001 ** i) for i in range(252)]
    return pd.Series(values)


@pytest.fixture
def volatile_nav() -> pd.Series:
    """
    随机游走净值（seed=42），日收益服从 N(0.0002, 0.015)，共 252 个交易日。
    """
    rng = np.random.default_rng(42)
    daily_returns = rng.normal(0.0002, 0.015, 252)
    nav = np.cumprod(1 + daily_returns)
    nav = np.insert(nav, 0, 1.0)[:252]  # 确保长度为 252
    return pd.Series(nav)


@pytest.fixture
def drawdown_nav() -> pd.Series:
    """
    先上涨至 1.2，再下跌至 0.9，最后恢复至 1.1。
    最大回撤 ≈ (1.2 - 0.9) / 1.2 = 0.25。
    回撤持续天数 > 100。
    """
    # 上涨段：从 1.0 到 1.2，共 84 天
    rise = np.linspace(1.0, 1.2, 84)
    # 下跌段：从 1.2 到 0.9，共 84 天
    fall = np.linspace(1.2, 0.9, 84)
    # 恢复段：从 0.9 到 1.1，共 84 天
    recover = np.linspace(0.9, 1.1, 84)
    values = np.concatenate([rise, fall[1:], recover[1:]])
    return pd.Series(values)


@pytest.fixture
def sample_trades() -> list[TradeRecord]:
    """
    10 笔交易：6 盈利 (+5%,+3%,+8%,+2%,+10%,+1%)，4 亏损 (-4%,-6%,-3%,-7%)。
    盈利因子 ≈ (5+3+8+2+10+1) / (4+6+3+7) = 29 / 20 = 1.45
    盈亏比 ≈ (29/6) / (20/4) = 4.833 / 5.0 ≈ 0.967
    期望值 = 0.6 × (29/6)/100 - 0.4 × (20/4)/100
           = 0.6 × 0.04833 - 0.4 × 0.05 = 0.029 - 0.02 = 0.009
    """
    def make_trade(pnl: float) -> TradeRecord:
        return TradeRecord(
            code="000001.XSHE",
            signal_type="A",
            buy_date=date(2024, 1, 1),
            buy_price=10.0,
            sell_date=date(2024, 1, 10),
            sell_price=10.0 * (1 + pnl),
            exit_reason="trailing",
            pnl_ratio=pnl,
        )

    pnls = [0.05, 0.03, 0.08, 0.02, 0.10, 0.01, -0.04, -0.06, -0.03, -0.07]
    return [make_trade(p) for p in pnls]
