# tests/signals/test_signal_c.py
import numpy as np
import pandas as pd
import pytest
from datetime import date

from signals.signal_c import SignalC
from tests.signals.conftest import make_daily_bars


@pytest.fixture
def sc():
    return SignalC()


def _last_date(bars: pd.DataFrame) -> date:
    return bars.index[-1].date()


def _make_trigger_bars_c() -> pd.DataFrame:
    """构造 Signal C 必然触发的数据集。

    - 2只股票：000001（强势股，近20日涨约16%）、000002（弱势股，近乎不动）
    - 000001 最后3日回调约4%（在 -2%~-6% 内）
    - 000001 回调日成交量 < 上涨日成交量
    - 000001 收盘 > MA60，近20日最大回撤 < 15%
    """
    n_days = 85
    codes = ["000001.XSHE", "000002.XSHE"]

    returns = np.zeros((n_days, 2))
    # 000001：
    #   days 1..64: +0.2%/天（积累MA60基线）
    #   days 65..81: +0.5%/天（近20日中的上涨段，使净20日涨幅约+4.5%）
    #   days 82..84: -1.35%/天（回调约-4%，在 -2%~-6% 内）
    returns[1:65, 0] = 0.002
    returns[65:82, 0] = 0.005
    returns[82, 0] = -0.0135
    returns[83, 0] = -0.0135
    returns[84, 0] = -0.0135
    # 000002：全程涨0.005%/天（弱势）
    returns[1:, 1] = 0.00005

    bars = make_daily_bars(n_days, codes, base_volume=2e7, daily_returns=returns)

    # 000001 回调日缩量：最后3天成交量设为500万（< 上涨日均量2000万）
    code1_mask = bars["code"] == "000001.XSHE"
    last3_dates = bars[code1_mask].index[-3:]
    bars.loc[bars.index.isin(last3_dates) & code1_mask, "volume"] = 5e6
    bars.loc[bars.index.isin(last3_dates) & code1_mask, "money"] = (
        5e6 * bars.loc[bars.index.isin(last3_dates) & code1_mask, "close"]
    )

    return bars


def test_signal_c_triggers(sc):
    """全部条件满足时 Signal C 触发。"""
    bars = _make_trigger_bars_c()
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    codes = [r.code for r in result]
    assert "000001.XSHE" in codes
    triggered = [r for r in result if r.code == "000001.XSHE"]
    assert triggered[0].signal_type == "C"
    assert 0.0 < triggered[0].score <= 1.0


def test_signal_c_paused_returns_empty(sc):
    bars = _make_trigger_bars_c()
    assert sc.compute(_last_date(bars), bars, "PAUSED") == []


def test_signal_c_weak_stock_not_triggered(sc):
    """弱势股（不在前20%）不触发。"""
    bars = _make_trigger_bars_c()
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    codes = [r.code for r in result]
    assert "000002.XSHE" not in codes


def test_signal_c_no_trigger_pullback_too_small(sc):
    """近3日回调 > -2%（太小）→ 不触发（条件2不满足）。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    returns[1:83, 0] = 0.002
    returns[82, 0] = -0.005
    returns[83, 0] = -0.005
    returns[84, 0] = -0.005   # 总计约-1.5%，小于-2%
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_c_no_trigger_pullback_too_large(sc):
    """近3日回调 < -6%（太大）→ 不触发（条件2不满足）。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    returns[1:83, 0] = 0.002
    returns[82, 0] = -0.025
    returns[83, 0] = -0.025
    returns[84, 0] = -0.025   # 总计约-7.3%，超过-6%
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_c_no_trigger_below_ma60(sc):
    """close < MA60 → 不触发（条件4不满足）。"""
    bars = _make_trigger_bars_c()
    last_date = bars.index[-1]
    bars.loc[(bars.index == last_date) & (bars["code"] == "000001.XSHE"), "close"] = 50.0
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    codes = [r.code for r in result]
    assert "000001.XSHE" not in codes


def test_signal_c_no_trigger_max_drawdown_too_high(sc):
    """近20日最大回撤 >= 15% → 不触发（条件5不满足）。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    returns[1:66, 0] = 0.002
    returns[66, 0] = -0.20    # 第66天暴跌20%
    returns[67:83, 0] = 0.01  # 快速回升
    returns[82, 0] = -0.0135
    returns[83, 0] = -0.0135
    returns[84, 0] = -0.0135
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_c_no_trigger_pullback_volume_too_high(sc):
    """回调日均量 >= 上涨日均量 → 不触发（条件3不满足）。"""
    bars = _make_trigger_bars_c()
    code1_mask = bars["code"] == "000001.XSHE"
    last3_dates = bars[code1_mask].index[-3:]
    # 恢复并放大回调日成交量（远超上涨日）
    bars.loc[bars.index.isin(last3_dates) & code1_mask, "volume"] = 3e7
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    codes = [r.code for r in result]
    assert "000001.XSHE" not in codes


def test_signal_c_score_in_valid_range(sc):
    bars = _make_trigger_bars_c()
    result = sc.compute(_last_date(bars), bars, "NORMAL")
    triggered = [r for r in result if r.code == "000001.XSHE"]
    assert len(triggered) == 1
    assert 0.0 < triggered[0].score <= 1.0
