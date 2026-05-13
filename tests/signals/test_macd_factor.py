"""测试 MACDFactor 和 MACrossFactor 因子计算。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.macd import MACDFactor
from signals.factors.ma_cross import MACrossFactor


# --- Fixture ---

@pytest.fixture
def daily_bars_30d() -> pd.DataFrame:
    """30天 × 2只股票，随机种子=42。"""
    n_days = 30
    codes = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2024-01-02", periods=n_days, freq="B")
    rng = np.random.default_rng(42)

    rows = []
    for d in dates:
        for code in codes:
            close = float(rng.uniform(10, 100))
            high = close * float(rng.uniform(1.001, 1.02))
            low = close * float(rng.uniform(0.98, 0.999))
            rows.append({
                "date": d.strftime("%Y-%m-%d"),
                "code": code,
                "open": close * 0.995,
                "high": high,
                "low": low,
                "close": close,
                "volume": 1_000_000,
                "turn": 0.5,
                "pctChg": 0.0,
                "preclose": close * 0.99,
                "tradestatus": 1,
                "isST": 0,
            })
    return pd.DataFrame(rows)


# --- MACDFactor 测试 ---

def test_macd_factor_names():
    factor = MACDFactor()
    assert factor.factor_names == ["dif", "dea", "histogram"]


def test_macd_output_multiindex(daily_bars_30d):
    """30天 × 2只股票 = 60行，3列。"""
    factor = MACDFactor()
    result = factor.compute(daily_bars_30d)
    assert isinstance(result.index, pd.MultiIndex)
    assert result.index.names == ["date", "code"]
    assert result.shape == (60, 3), f"期望 (60, 3)，实际 {result.shape}"


def test_macd_histogram_formula(daily_bars_30d):
    """histogram 应严格等于 2 * (dif - dea)。"""
    factor = MACDFactor()
    result = factor.compute(daily_bars_30d)
    expected = 2 * (result["dif"] - result["dea"])
    pd.testing.assert_series_equal(
        result["histogram"], expected, check_names=False, rtol=1e-10
    )


def test_macd_columns_present(daily_bars_30d):
    factor = MACDFactor()
    result = factor.compute(daily_bars_30d)
    for col in ["dif", "dea", "histogram"]:
        assert col in result.columns, f"缺少列: {col}"


# --- MACrossFactor 测试 ---

def test_ma_cross_factor_names():
    factor = MACrossFactor()
    assert factor.factor_names == ["ma5", "ma20", "ma5_ma20_ratio"]


def test_ma_cross_output_multiindex(daily_bars_30d):
    """30天 × 2只股票 = 60行，3列。"""
    factor = MACrossFactor()
    result = factor.compute(daily_bars_30d)
    assert isinstance(result.index, pd.MultiIndex)
    assert result.index.names == ["date", "code"]
    assert result.shape == (60, 3), f"期望 (60, 3)，实际 {result.shape}"


def test_ma_cross_ratio_formula(daily_bars_30d):
    """ma5_ma20_ratio 应严格等于 ma5 / ma20。"""
    factor = MACrossFactor()
    result = factor.compute(daily_bars_30d)
    expected = result["ma5"] / result["ma20"]
    pd.testing.assert_series_equal(
        result["ma5_ma20_ratio"], expected, check_names=False, rtol=1e-10
    )


def test_ma_cross_columns_present(daily_bars_30d):
    factor = MACrossFactor()
    result = factor.compute(daily_bars_30d)
    for col in ["ma5", "ma20", "ma5_ma20_ratio"]:
        assert col in result.columns, f"缺少列: {col}"
