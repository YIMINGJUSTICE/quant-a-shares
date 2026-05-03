"""Breakout, Oversold, Pullback因子测试。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.breakout import BreakoutFactor
from signals.factors.oversold import OversoldFactor
from signals.factors.pullback import PullbackFactor


@pytest.fixture
def daily_bars_20d():
    np.random.seed(42)
    dates = pd.bdate_range("2022-01-04", periods=20).strftime("%Y-%m-%d").tolist()
    codes = ["sz.000001", "sz.000002"]
    rows = []
    for c in codes:
        price = 100.0
        for i, d in enumerate(dates):
            chg = np.random.normal(0, 2)
            price += chg
            rows.append({
                "date": d, "code": c,
                "open": price - 0.5, "high": price + 1.5,
                "low": price - 1.5, "close": price,
                "volume": 1e6 + np.random.uniform(-2e5, 2e5),
                "turn": 5.0, "pctChg": chg,
                "preclose": price - chg, "tradestatus": "1", "isST": "0",
            })
    return pd.DataFrame(rows)


class TestBreakoutFactor:
    def test_factor_names(self):
        assert BreakoutFactor().factor_names == ["high_20d_ratio", "volume_ratio"]

    def test_output_shape(self, daily_bars_20d):
        result = BreakoutFactor().compute(daily_bars_20d)
        assert isinstance(result.index, pd.MultiIndex)
        assert len(result) == 40

    def test_high_ratio_le_1(self, daily_bars_20d):
        result = BreakoutFactor().compute(daily_bars_20d)
        assert (result["high_20d_ratio"].dropna() <= 1.0 + 1e-10).all()


class TestOversoldFactor:
    def test_factor_names(self):
        assert OversoldFactor().factor_names == ["consecutive_drop_count", "drop_magnitude"]

    def test_output_shape(self, daily_bars_20d):
        result = OversoldFactor().compute(daily_bars_20d)
        assert isinstance(result.index, pd.MultiIndex)
        assert len(result) == 40

    def test_count_non_negative(self, daily_bars_20d):
        result = OversoldFactor().compute(daily_bars_20d)
        assert (result["consecutive_drop_count"] >= 0).all()


class TestPullbackFactor:
    def test_factor_names(self):
        assert PullbackFactor().factor_names == ["pullback_pct", "volume_shrink_ratio"]

    def test_output_shape(self, daily_bars_20d):
        result = PullbackFactor().compute(daily_bars_20d)
        assert isinstance(result.index, pd.MultiIndex)
        assert len(result) == 40

    def test_pullback_non_negative(self, daily_bars_20d):
        result = PullbackFactor().compute(daily_bars_20d)
        assert (result["pullback_pct"].dropna() >= -1e-10).all()
