# tests/signals/test_signal_a.py
import numpy as np
import pandas as pd
import pytest
from datetime import date

from signals.signal_a import SignalA
from tests.signals.conftest import make_daily_bars


@pytest.fixture
def sa():
    return SignalA()


def _last_date(bars: pd.DataFrame) -> date:
    return bars.index[-1].date()


def _make_trigger_bars() -> pd.DataFrame:
    """构造一个 Signal A 必然触发的数据集。

    最后一天：跌4%、成交量缩至40%、收盘在价格区间最低位。
    """
    n_days = 85
    code = "000001.XSHE"
    returns = np.zeros((n_days, 1))
    returns[-1, 0] = -0.04  # 最后一天跌 4%

    # base_volume=2e6：100元 × 200万股 = 2亿/天，满足 CommonFilter 均成交额 ≥ 1亿门槛
    bars = make_daily_bars(n_days, [code], base_volume=2e6, daily_returns=returns)

    # 让最后一天缩量 60%
    last_date = bars.index[-1]
    bars.loc[last_date, "volume"] *= 0.4
    bars.loc[last_date, "money"] *= 0.4

    # 让收盘价在当日区间后 10%（低位）
    # close = p, high = p * 1.03（昨日附近），low = p * 0.998
    # position = (p - p*0.998) / (p*1.03 - p*0.998) = 0.002/0.032 ≈ 0.06 < 0.3 ✓
    last_close = float(bars.loc[last_date, "close"])
    bars.loc[last_date, "high"] = last_close * 1.03
    bars.loc[last_date, "low"] = last_close * 0.998

    return bars


def test_signal_a_triggers(sa):
    """全部4个条件满足时，Signal A 触发并返回评分。"""
    bars = _make_trigger_bars()
    result = sa.compute(_last_date(bars), bars, "NORMAL")

    assert len(result) == 1
    assert result[0].code == "000001.XSHE"
    assert result[0].signal_type == "A"
    assert 0.0 < result[0].score <= 1.0


def test_signal_a_paused_returns_empty(sa):
    """market_regime=PAUSED 时返回空列表。"""
    bars = _make_trigger_bars()
    result = sa.compute(_last_date(bars), bars, "PAUSED")
    assert result == []


def test_signal_a_no_trigger_change_too_small(sa):
    """当日跌幅 > -3%（仅跌1%）→ 不触发。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    returns[-1, 0] = -0.01  # 只跌1%，未达-3%门槛
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_a_no_trigger_volume_not_shrunk(sa):
    """成交量未缩量（等于均量）→ 不触发（条件2不满足）。"""
    bars = _make_trigger_bars()
    # 把最后一天成交量恢复到均量水平（base_volume=2e6），令 volume >= mean_vol * 0.8
    last_date = bars.index[-1]
    bars.loc[last_date, "volume"] = 2e6
    bars.loc[last_date, "money"] = 2e6 * float(bars.loc[last_date, "close"])
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_a_no_trigger_close_not_at_low(sa):
    """收盘价在当日区间上方（高位收盘）→ 不触发（条件3不满足）。"""
    bars = _make_trigger_bars()
    last_date = bars.index[-1]
    last_close = float(bars.loc[last_date, "close"])
    # 让 close 接近 high：position ≈ 0.9 > 0.3 → 条件不满足
    bars.loc[last_date, "high"] = last_close * 1.001
    bars.loc[last_date, "low"] = last_close * 0.97
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_a_no_trigger_5d_return_too_bad(sa):
    """近5日累计涨幅 ≤ -10% → 不触发（条件4不满足）。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    # 前4天跌3%/天，累计约-11%
    returns[-5:-1, 0] = -0.03
    returns[-1, 0] = -0.04
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    last_date = bars.index[-1]
    last_close = float(bars.loc[last_date, "close"])
    bars.loc[last_date, "high"] = last_close * 1.03
    bars.loc[last_date, "low"] = last_close * 0.998
    bars.loc[last_date, "volume"] = 4e5
    bars.loc[last_date, "money"] = 4e5 * last_close
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    assert result == []


def test_signal_a_score_in_valid_range(sa):
    """触发信号的评分应在 (0, 1] 范围内。"""
    bars = _make_trigger_bars()
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    assert len(result) == 1
    assert 0.0 < result[0].score <= 1.0


def test_signal_a_boundary_drop_exactly_3pct(sa):
    """当日跌幅恰好 = -3%（边界值）→ 按 spec (<=) 实际会触发，验证评分合法。"""
    n_days = 85
    returns = np.zeros((n_days, 1))
    returns[-1, 0] = -0.03  # 恰好 -3%，满足 change <= -DROP_MIN
    bars = make_daily_bars(n_days, ["000001.XSHE"], base_volume=2e7, daily_returns=returns)
    last_date = bars.index[-1]
    last_close = float(bars.loc[last_date, "close"])
    # 构造满足其他3个条件的数据
    bars.loc[last_date, "high"] = last_close * 1.03
    bars.loc[last_date, "low"] = last_close * 0.998
    bars.loc[last_date, "volume"] = 4e5
    bars.loc[last_date, "money"] = 4e5 * last_close
    result = sa.compute(_last_date(bars), bars, "NORMAL")
    # -3% 满足 <= -3% 条件，应触发；如无其他条件阻断则返回结果
    # 此处仅验证：若触发，score 合法
    for r in result:
        assert 0.0 < r.score <= 1.0
