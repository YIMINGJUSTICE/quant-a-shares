import pytest
import pandas as pd
import numpy as np
from data.vwap import VWAPCalculator


@pytest.fixture
def calculator():
    return VWAPCalculator()


def test_vwap_basic_calculation(calculator, sample_minute_bars):
    """VWAP = 累计成交额 ÷ 累计成交量，验证数学正确性。"""
    result = calculator.compute(sample_minute_bars)
    assert "vwap" in result.columns
    expected_first_vwap = sample_minute_bars.iloc[0]["money"] / sample_minute_bars.iloc[0]["volume"]
    assert abs(result.iloc[0]["vwap"] - expected_first_vwap) < 0.001


def test_vwap_is_cumulative(calculator, sample_minute_bars):
    """VWAP应该是从开盘开始的累计值，不是滚动窗口。"""
    result = calculator.compute(sample_minute_bars)
    total_money = sample_minute_bars["money"].sum()
    total_volume = sample_minute_bars["volume"].sum()
    expected_final_vwap = total_money / total_volume
    assert abs(result.iloc[-1]["vwap"] - expected_final_vwap) < 0.001


def test_vwap_monotonically_updates(calculator, sample_minute_bars):
    """VWAP列不应有NaN（除非成交量为0）。"""
    result = calculator.compute(sample_minute_bars)
    assert result["vwap"].notna().all()


def test_price_vs_vwap(calculator, sample_minute_bars):
    """辅助方法：返回当前价格相对VWAP的偏离百分比。"""
    result = calculator.compute(sample_minute_bars)
    deviation = calculator.price_vs_vwap(result)
    assert "vwap_deviation" in deviation.columns
    assert deviation["vwap_deviation"].abs().max() < 0.10


def test_volume_rhythm_morning_ratio(calculator, sample_minute_bars):
    """
    计算截至14:00的成交量占近N日同时段均量的比例。
    使用单日数据时，near_days_avg=当日本身，ratio应≈1.0。
    """
    cutoff = sample_minute_bars.index[sample_minute_bars.index.time
                                      <= pd.Timestamp("14:00").time()]
    morning_bars = sample_minute_bars.loc[cutoff]
    ratio = calculator.volume_rhythm_ratio(
        current_bars=morning_bars,
        reference_bars=morning_bars,
    )
    assert 0.9 < ratio < 1.1


def test_price_vs_vwap_raises_without_vwap_column(calculator, sample_minute_bars):
    """未经 compute() 处理的数据应抛出 ValueError。"""
    with pytest.raises(ValueError, match="vwap 列"):
        calculator.price_vs_vwap(sample_minute_bars)
