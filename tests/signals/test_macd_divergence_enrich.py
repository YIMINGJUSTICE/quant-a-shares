"""测试 enrich_macd_divergence 函数的 5 个不变量 + 完整链路."""
import numpy as np
import pandas as pd
import pytest

from pipeline.enrich_macd_divergence import enrich_macd_divergence


def _make_bars(code: str, close_arr: list, dif_arr: list = None) -> pd.DataFrame:
    """构造单股 daily_bars,日期从 2024-01-01 起递增。"""
    n = len(close_arr)
    dates = pd.date_range("2024-01-01", periods=n, freq="D").strftime("%Y-%m-%d")
    if dif_arr is None:
        dif_arr = [0.0] * n
    return pd.DataFrame({
        "code": [code] * n,
        "date": list(dates),
        "close": close_arr,
        "_dif": dif_arr,
    })


def test_pivot_confirmation_delay():
    """不变量 1: pivot_low 在 t+5 才被确认,t 当天不算."""
    close = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    assert out["_is_pivot_low_confirmed"].iloc[6] == False, "pivot 本日不应被确认"
    assert out["_is_pivot_low_confirmed"].iloc[11] == True, "pivot t+5 应被确认"


def test_strict_uniqueness_excludes_plateau():
    """不变量 5: 重复值(平台型低点)不算 pivot."""
    close = [100, 99, 98, 97, 96, 90, 90, 95, 96, 97, 98, 99, 100]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    assert out["_is_pivot_low_confirmed"].sum() == 0


def test_dif_threshold_filter():
    """阈值: DIF 抬升 0.04 不算,0.06 算."""
    close = [
        100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98,
        99, 98, 97, 96, 95, 89, 95, 96, 97, 98, 99,
    ]
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = -1.0
    dif_arr[16] = -0.96   # 抬升 0.04
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bullish_divergence"].iloc[21] == False, "DIF 抬升 0.04 应被阈值过滤"

    dif_arr[16] = -0.94   # 抬升 0.06
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bullish_divergence"].iloc[21] == True, "DIF 抬升 0.06 应触发 divergence"


def test_first_pivot_no_prev():
    """第一个 pivot_low 的确认日 prev_* 列为 NaN,divergence False."""
    close = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99, 100]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    assert pd.isna(out["_prev_pivot_low_close"].iloc[11]), "第一个 pivot 的 prev_close 应为 NaN"
    assert out["_is_bullish_divergence"].iloc[11] == False


def test_bullish_divergence_full_chain():
    """完整链路: 两个 pivot_low 满足 price 新低 + DIF 抬升 → bullish_divergence True."""
    close = [
        100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98,
        99, 98, 97, 96, 95, 89, 95, 96, 97, 98, 99,
    ]
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = -1.0
    dif_arr[16] = -0.5
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bullish_divergence"].iloc[21] == True


def test_bearish_divergence_symmetric():
    """对称测试: 顶背离 (价格新高 + DIF 下降)."""
    close = [
        100, 101, 102, 103, 104, 105, 110, 105, 104, 103, 102,
        101, 102, 103, 104, 105, 111, 105, 104, 103, 102, 101,
    ]
    dif_arr = [0.0] * len(close)
    dif_arr[6]  = 1.0
    dif_arr[16] = 0.5
    bars = _make_bars("A", close, dif_arr)
    out = enrich_macd_divergence(bars)
    assert out["_is_bearish_divergence"].iloc[21] == True


def test_multi_stock_isolation():
    """多股票 groupby 隔离: 股 A 的 pivot 不污染股 B."""
    close_a = [100, 99, 98, 97, 96, 95, 90, 95, 96, 97, 98, 99]
    close_b = [50,  51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61]
    bars_a = _make_bars("A", close_a)
    bars_b = _make_bars("B", close_b)
    bars = pd.concat([bars_a, bars_b], ignore_index=True)
    out = enrich_macd_divergence(bars)
    out_a = out[out["code"] == "A"].reset_index(drop=True)
    out_b = out[out["code"] == "B"].reset_index(drop=True)
    assert out_a["_is_pivot_low_confirmed"].sum() >= 1
    assert out_b["_is_pivot_low_confirmed"].sum() == 0


def test_short_series_no_pivot():
    """数据长度 < left+right+1 时,无 pivot."""
    close = [100, 99, 98]
    bars = _make_bars("A", close)
    out = enrich_macd_divergence(bars)
    assert out["_is_pivot_low_confirmed"].sum() == 0
    assert out["_is_bullish_divergence"].sum() == 0


def test_empty_dataframe():
    """空 DataFrame 不应崩, 返回带 8 个新列的空副本."""
    bars = pd.DataFrame({"code": [], "date": [], "close": [], "_dif": []})
    out = enrich_macd_divergence(bars)
    assert len(out) == 0
    for col in (
        "_is_pivot_low_confirmed", "_is_pivot_high_confirmed",
        "_prev_pivot_low_close", "_prev_pivot_low_dif",
        "_prev_pivot_high_close", "_prev_pivot_high_dif",
        "_is_bullish_divergence", "_is_bearish_divergence",
    ):
        assert col in out.columns
    # dtype 显式校验: float 列与 bool 列各自的类型正确
    for col in (
        "_prev_pivot_low_close", "_prev_pivot_low_dif",
        "_prev_pivot_high_close", "_prev_pivot_high_dif",
    ):
        assert out[col].dtype == float, f"{col} 应为 float dtype"
    for col in (
        "_is_pivot_low_confirmed", "_is_pivot_high_confirmed",
        "_is_bullish_divergence", "_is_bearish_divergence",
    ):
        assert out[col].dtype == bool, f"{col} 应为 bool dtype"


def test_missing_required_column_raises():
    """缺少必需列时,快速失败 ValueError."""
    bars = pd.DataFrame({"code": ["A"], "date": ["2024-01-01"], "close": [100.0]})
    with pytest.raises(ValueError, match="缺少列"):
        enrich_macd_divergence(bars)
