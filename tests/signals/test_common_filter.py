# tests/signals/test_common_filter.py
import pytest
import pandas as pd
from datetime import date

from signals.common_filter import CommonFilter
from tests.signals.conftest import make_daily_bars


@pytest.fixture
def cf():
    return CommonFilter()


@pytest.fixture
def normal_bars():
    """85天，1只股票，全部正常（无停牌/ST/涨停，成交额充足）。"""
    bars = make_daily_bars(85, ["000001.XSHE"], base_volume=2e7)  # 2千万股 × 100元 = 20亿/日 >> 1亿
    return bars


def _query_date(bars: pd.DataFrame) -> date:
    return bars.index[-1].date()


def test_paused_returns_empty(cf, normal_bars):
    """market_regime=PAUSED 时直接返回空列表。"""
    result = cf.apply(_query_date(normal_bars), normal_bars, "PAUSED")
    assert result == []


def test_suspended_filtered(cf, normal_bars):
    """当日停牌的股票被过滤。"""
    bars = normal_bars.copy()
    last_date = bars.index[-1]
    bars.loc[last_date, "is_paused"] = True
    result = cf.apply(_query_date(bars), bars, "NORMAL")
    assert "000001.XSHE" not in result


def test_st_filtered(cf, normal_bars):
    """ST 股被过滤。"""
    bars = normal_bars.copy()
    last_date = bars.index[-1]
    bars.loc[last_date, "is_st"] = True
    result = cf.apply(_query_date(bars), bars, "NORMAL")
    assert "000001.XSHE" not in result


def test_limit_up_touched_filtered(cf, normal_bars):
    """盘中触及涨停（high >= high_limit）的股票被过滤。"""
    bars = normal_bars.copy()
    last_date = bars.index[-1]
    hl = float(bars.loc[last_date, "high_limit"])
    bars.loc[last_date, "high"] = hl  # high == high_limit → 触板
    result = cf.apply(_query_date(bars), bars, "NORMAL")
    assert "000001.XSHE" not in result


def test_low_turnover_filtered(cf):
    """近20日均成交额 < 1亿 → 被过滤。"""
    # base_volume=100（股）× price≈100 = 1万元/日，远低于1亿
    bars = make_daily_bars(85, ["000001.XSHE"], base_volume=100)
    result = cf.apply(_query_date(bars), bars, "NORMAL")
    assert "000001.XSHE" not in result


def test_all_conditions_pass(cf, normal_bars):
    """全部条件通过时，返回该股票代码。"""
    result = cf.apply(_query_date(normal_bars), normal_bars, "NORMAL")
    assert "000001.XSHE" in result


def test_reduced_regime_passes(cf, normal_bars):
    """market_regime=REDUCED 时过滤器正常运行（非 PAUSED）。"""
    result = cf.apply(_query_date(normal_bars), normal_bars, "REDUCED")
    assert "000001.XSHE" in result
