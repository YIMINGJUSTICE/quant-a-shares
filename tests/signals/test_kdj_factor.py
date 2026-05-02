"""测试 KDJFactor 因子计算。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.kdj import KDJFactor


# --- Fixture ---

@pytest.fixture
def daily_bars_20d() -> pd.DataFrame:
    """20天 × 2只股票，随机种子=42。"""
    n_days = 20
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


# --- 测试 ---

def test_factor_names():
    factor = KDJFactor()
    assert factor.factor_names == ["kdj_k", "kdj_d", "kdj_j"]


def test_output_multiindex_shape(daily_bars_20d):
    """20天 × 2只股票 = 40行。"""
    factor = KDJFactor()
    result = factor.compute(daily_bars_20d)
    assert isinstance(result.index, pd.MultiIndex)
    assert result.index.names == ["date", "code"]
    assert result.shape == (40, 3), f"期望 (40, 3)，实际 {result.shape}"


def test_k_d_in_range(daily_bars_20d):
    """K 和 D 值应在 [0, 100] 范围内。"""
    factor = KDJFactor()
    result = factor.compute(daily_bars_20d)
    assert result["kdj_k"].between(0, 100).all(), "K值超出 [0, 100]"
    assert result["kdj_d"].between(0, 100).all(), "D值超出 [0, 100]"
