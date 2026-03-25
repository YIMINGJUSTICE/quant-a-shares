# tests/signals/test_signal_b.py
import numpy as np
import pandas as pd
import pytest
from datetime import date

from signals.signal_b import SignalB
from tests.signals.conftest import make_daily_bars


@pytest.fixture
def sb():
    return SignalB()


def _last_date(bars: pd.DataFrame) -> date:
    return bars.index[-1].date()


def _make_trigger_bars_b() -> pd.DataFrame:
    """构造 Signal B 必然触发的数据集（85天，全程上涨）。"""
    n_days = 85
    code = "000001.XSHE"
    returns = np.zeros((n_days, 1))
    returns[1:, 0] = 0.001  # 每天涨0.1%（returns[0]无效）
    bars = make_daily_bars(n_days, [code], base_price=100.0,
                           daily_returns=returns, base_volume=2e6)

    last_date = bars.index[-1]
    code_hist = bars[bars["code"] == code].sort_index()
    ma20_today = float(code_hist["close"].rolling(20).mean().iloc[-1])

    # low = MA20（恰好触及），close 仍在 MA20 上方，缩量50%
    bars.loc[last_date, "low"] = ma20_today
    bars.loc[last_date, "volume"] *= 0.5
    bars.loc[last_date, "money"] *= 0.5

    return bars


def test_signal_b_triggers(sb):
    bars = _make_trigger_bars_b()
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert len(result) == 1
    assert result[0].signal_type == "B"
    assert 0.0 < result[0].score <= 1.0


def test_signal_b_paused_returns_empty(sb):
    bars = _make_trigger_bars_b()
    assert sb.compute(_last_date(bars), bars, "PAUSED") == []


def test_signal_b_no_trigger_not_in_uptrend(sb):
    """近60日有一天 close < MA20 → 不触发。"""
    bars = _make_trigger_bars_b()
    code = "000001.XSHE"
    code_bars = bars[bars["code"] == code].sort_index()
    day_idx = code_bars.index[-45]
    ma20_that_day = float(code_bars["close"].rolling(20).mean().loc[day_idx])
    bars.loc[day_idx, "close"] = ma20_that_day * 0.99
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_no_trigger_low_above_ma20(sb):
    """当日 low > MA20 → 不触发。"""
    bars = _make_trigger_bars_b()
    last_date = bars.index[-1]
    last_close = float(bars.loc[last_date, "close"])
    bars.loc[last_date, "low"] = last_close * 0.998  # 高于MA20
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_no_trigger_close_below_ma20(sb):
    """当日 close <= MA20 → 不触发。"""
    bars = _make_trigger_bars_b()
    last_date = bars.index[-1]
    code = "000001.XSHE"
    code_bars = bars[bars["code"] == code].sort_index()
    ma20_today = float(code_bars["close"].rolling(20).mean().iloc[-1])
    bars.loc[last_date, "close"] = ma20_today * 0.99
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_no_trigger_volume_too_high(sb):
    """volume >= mean_vol_10 * 1.2 → 不触发。"""
    bars = _make_trigger_bars_b()
    last_date = bars.index[-1]
    bars.loc[last_date, "volume"] = 3e6
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_no_trigger_last_touch_too_recent(sb):
    """5天前也触及MA20 → 不触发。"""
    bars = _make_trigger_bars_b()
    code = "000001.XSHE"
    code_bars = bars[bars["code"] == code].sort_index()
    recent_touch_date = code_bars.index[-6]
    ma20_5d_ago = float(code_bars["close"].rolling(20).mean().loc[recent_touch_date])
    bars.loc[recent_touch_date, "low"] = ma20_5d_ago * 0.999
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_no_trigger_last_touch_exactly_10_days(sb):
    """距上次触及 MA20 恰好10个交易日 → 不触发（需严格 > 10天）。"""
    bars = _make_trigger_bars_b()
    code = "000001.XSHE"
    code_bars = bars[bars["code"] == code].sort_index()
    # 10天前触及 MA20（今天是第11天，但 today_pos - last_touch_pos == 10，恰好不满足 > 10）
    touch_date = code_bars.index[-11]
    ma20_that_day = float(code_bars["close"].rolling(20).mean().loc[touch_date])
    bars.loc[touch_date, "low"] = ma20_that_day * 0.999
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_b_score_in_valid_range(sb):
    bars = _make_trigger_bars_b()
    result = sb.compute(_last_date(bars), bars, "NORMAL")
    assert len(result) == 1
    assert 0.0 < result[0].score <= 1.0
