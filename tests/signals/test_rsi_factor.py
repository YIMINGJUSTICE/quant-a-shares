"""测试 RSIFactor 因子计算。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.rsi import RSIFactor


@pytest.fixture
def daily_bars_30d() -> pd.DataFrame:
    """30天 × 2只股票，随机种子=7。"""
    n_days = 30
    codes = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2024-01-02", periods=n_days, freq="B")
    rng = np.random.default_rng(7)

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
                "high": high, "low": low, "close": close,
                "volume": 1_000_000, "turn": 0.5,
                "pctChg": 0.0, "preclose": close * 0.99,
                "tradestatus": 1, "isST": 0,
            })
    return pd.DataFrame(rows)


def test_factor_names():
    assert RSIFactor().factor_names == ["rsi_14"]


def test_output_multiindex_shape(daily_bars_30d):
    result = RSIFactor().compute(daily_bars_30d)
    assert isinstance(result.index, pd.MultiIndex)
    assert result.index.names == ["date", "code"]
    assert result.shape == (60, 1), f"期望 (60, 1)，实际 {result.shape}"


def test_rsi_in_range(daily_bars_30d):
    """有效 RSI 值应在 [0, 100]。"""
    result = RSIFactor().compute(daily_bars_30d)
    valid = result["rsi_14"].dropna()
    assert (valid >= 0).all() and (valid <= 100).all(), "RSI超出[0,100]"


def test_first_n_minus_1_nan(daily_bars_30d):
    """前13行（每只股票）应为 NaN（数据不足一个完整 RSI 周期）。"""
    result = RSIFactor().compute(daily_bars_30d)
    for code in ["000001.SZ", "000002.SZ"]:
        stock_rsi = result.xs(code, level="code")["rsi_14"]
        assert stock_rsi.iloc[:13].isna().all(), f"{code} 前13期应为NaN"
        assert stock_rsi.iloc[13:].notna().all(), f"{code} 第14期起应有值"


def test_pure_up_trend_rsi_high():
    """纯上涨序列，RSI 应接近 100。"""
    n = 40
    dates = pd.date_range("2024-01-02", periods=n, freq="B")
    closes = [10.0 + i * 0.5 for i in range(n)]
    df = pd.DataFrame([{
        "date": d.strftime("%Y-%m-%d"), "code": "test.SZ",
        "open": c * 0.995, "high": c * 1.01, "low": c * 0.99,
        "close": c, "volume": 1e6, "turn": 0.5,
        "pctChg": 0.5, "preclose": c * 0.995,
        "tradestatus": 1, "isST": 0,
    } for d, c in zip(dates, closes)])
    result = RSIFactor().compute(df)
    last_rsi = result["rsi_14"].dropna().iloc[-1]
    assert last_rsi > 80, f"纯上涨 RSI 应 >80，实际 {last_rsi}"


def test_pure_down_trend_rsi_low():
    """纯下跌序列，RSI 应接近 0。"""
    n = 40
    dates = pd.date_range("2024-01-02", periods=n, freq="B")
    closes = [30.0 - i * 0.5 for i in range(n)]
    closes = [max(c, 1.0) for c in closes]
    df = pd.DataFrame([{
        "date": d.strftime("%Y-%m-%d"), "code": "test.SZ",
        "open": c * 1.005, "high": c * 1.01, "low": c * 0.99,
        "close": c, "volume": 1e6, "turn": 0.5,
        "pctChg": -0.5, "preclose": c * 1.005,
        "tradestatus": 1, "isST": 0,
    } for d, c in zip(dates, closes)])
    result = RSIFactor().compute(df)
    last_rsi = result["rsi_14"].dropna().iloc[-1]
    assert last_rsi < 20, f"纯下跌 RSI 应 <20，实际 {last_rsi}"
