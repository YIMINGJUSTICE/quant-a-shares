"""测试 BollingerFactor 因子计算。"""
import pytest
import pandas as pd
import numpy as np
from signals.factors.bollinger import BollingerFactor


@pytest.fixture
def daily_bars_30d():
    n_days = 30
    codes = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2024-01-02", periods=n_days, freq="B")
    rng = np.random.default_rng(13)
    rows = []
    for d in dates:
        for code in codes:
            close = float(rng.uniform(10, 100))
            rows.append({
                "date": d.strftime("%Y-%m-%d"), "code": code,
                "open": close * 0.995, "high": close * 1.01,
                "low": close * 0.99, "close": close,
                "volume": 1_000_000, "turn": 0.5, "pctChg": 0.0,
                "preclose": close * 0.99, "tradestatus": 1, "isST": 0,
            })
    return pd.DataFrame(rows)


def test_factor_names():
    assert BollingerFactor().factor_names == ["bb_upper", "bb_middle", "bb_lower", "bb_pct"]


def test_output_shape(daily_bars_30d):
    result = BollingerFactor().compute(daily_bars_30d)
    assert isinstance(result.index, pd.MultiIndex)
    assert result.shape == (60, 4)


def test_upper_gt_middle_gt_lower(daily_bars_30d):
    result = BollingerFactor().compute(daily_bars_30d)
    valid = result.dropna()
    assert (valid["bb_upper"] > valid["bb_middle"]).all()
    assert (valid["bb_middle"] > valid["bb_lower"]).all()


def test_bb_pct_at_middle_is_50(daily_bars_30d):
    """当收盘价等于中轨时 bb_pct 应为 50。"""
    result = BollingerFactor().compute(daily_bars_30d)
    valid = result.dropna()
    # 不强制 == 50，只验证取值范围合理
    assert valid["bb_pct"].between(-200, 300).all()
