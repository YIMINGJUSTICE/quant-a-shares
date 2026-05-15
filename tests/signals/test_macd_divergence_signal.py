"""测试 MACDDivergenceSignal.compute() 行为."""
from datetime import date
import pandas as pd
import pytest

from signals.macd_divergence_signal import MACDDivergenceSignal


def _bar_row(code, date_str, close=100.0, is_div=True, market_cap_b=100.0, pct_chg=2.0, status="1", st="0"):
    """构造单只票当日 daily_bars 行."""
    return {
        "code": code,
        "date": date_str,
        "close": close,
        "open": close,
        "amount": 1e8 * (market_cap_b / 100.0) * 0.05,
        "turn": 0.05,
        "tradestatus": status,
        "isST": st,
        "pctChg": pct_chg,
        "_dif": -0.5,
        "_is_bullish_divergence": is_div,
    }


def test_returns_results_on_divergence_day():
    """信号日有 bullish_divergence == True → 返回 SignalResult."""
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", is_div=True),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 15), bars)
    assert len(results) == 1
    assert results[0].code == "000001"
    assert results[0].signal_type == "MACD_DIV"


def test_empty_when_no_divergence():
    """当日无背离 → 返回空."""
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", is_div=False),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 15), bars)
    assert results == []


def test_filter_st():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", st="1"),
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_paused():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", status="0"),
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_limit():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", pct_chg=9.6),
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_market_cap_too_small():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", market_cap_b=30.0),
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_filter_market_cap_too_large():
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-15", market_cap_b=600.0),
    ])
    assert MACDDivergenceSignal().compute(date(2024, 6, 15), bars) == []


def test_friday_skipped():
    """周五不开仓(同 MACDSignal 规则).2024-06-14 是周五."""
    bars = pd.DataFrame([
        _bar_row("000001", "2024-06-14", is_div=True),
    ])
    sig = MACDDivergenceSignal()
    results = sig.compute(date(2024, 6, 14), bars)
    assert results == []
