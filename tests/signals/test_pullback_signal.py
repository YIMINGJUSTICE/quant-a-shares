# tests/signals/test_pullback_signal.py
"""
PullbackSignal 单元测试。

测试策略：构造最小满足/最小违反数据集，逐条验证每个条件。
"""
import pytest
from datetime import date
import pandas as pd
import numpy as np

from signals.pullback_signal import PullbackSignal


def _make_bars(n_days: int = 30, code: str = "sh.600000") -> pd.DataFrame:
    """
    生成 n_days 天合规日线数据（默认满足除量比外的所有条件）。

    基准参数：
    - 价格稳定上升 → MA5 > MA10 > MA20（C9）且 close > MA20（C8）
    - pctChg = -2.0%（在 -4% ~ -0.5% 范围内，C5）
    - turn = 2.0%（在 0.5% ~ 5% 范围内，C7）
    - 振幅约 2.4%（< 6%，C10）
    - volume 均匀 → 量比 = 1.0（> 0.8，不满足C6；调用方按需修改）
    - 市值约 = price * 1e6 * 100 / 2 / 1e8 = price * 5亿（约 375亿，满足C1）
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)
    prices = np.linspace(10.0, 15.0, n_days)  # 稳定上升，MA 多头排列

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        rows.append({
            "date": ts.strftime("%Y-%m-%d"),
            "code": code,
            "open": price * 1.010,
            "high": price * 1.012,
            "low":  price * 0.988,
            "close": price,
            "preclose": prices[i - 1] if i > 0 else price * 1.021,
            "volume": 1_000_000.0,
            "amount": 400_000_000.0,   # 固定值：市值 = 4e8*100/2/1e8 = 200亿，在 100-500亿范围内
            "turn": 2.0,
            "pctChg": -2.0,   # 回调
            "tradestatus": "1",
            "isST": "0",
        })
    return pd.DataFrame(rows)


@pytest.fixture
def signal():
    return PullbackSignal()


def test_base_case_passes(signal):
    """默认合规数据 + 量比 < 0.8 → 信号触发。"""
    bars = _make_bars(30)
    # 最后一天量比改为 0.5（缩量）
    bars.loc[bars.index[-1], "volume"] = 500_000.0   # 5e5 < 1e6 * 0.8
    query_date = date(2022, 2, 14)   # 周一
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "PULLBACK"


def test_friday_excluded(signal):
    """周五不产生信号（条件4）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    query_date = date(2022, 2, 18)   # 周五
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_st_excluded(signal):
    """ST 股票不产生信号（条件3）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "isST"] = "1"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_paused_excluded(signal):
    """停牌股票不产生信号（条件2）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "tradestatus"] = "0"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_small(signal):
    """涨幅 > -0.5%（未充分回调）不产生信号（条件5上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "pctChg"] = -0.2   # 几乎没跌
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_large(signal):
    """跌幅 < -4%（跌太多）不产生信号（条件5下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "pctChg"] = -5.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_volume_ratio_too_high(signal):
    """量比 >= 0.8（放量）不产生信号（条件6）。"""
    bars = _make_bars(30)
    # 所有 volume 相同 → 量比 = 1.0 > 0.8
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_low(signal):
    """换手率 < 0.5% 不产生信号（条件7下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars["turn"] = 0.3
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_high(signal):
    """换手率 > 5% 不产生信号（条件7上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars["turn"] = 6.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_amplitude_too_high(signal):
    """振幅 >= 6% 不产生信号（条件10）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    preclose = float(bars.iloc[-1]["preclose"])
    bars.loc[bars.index[-1], "high"] = preclose * 1.07
    bars.loc[bars.index[-1], "low"] = preclose * 0.99   # 振幅 = 8% > 6%
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_ma_not_aligned(signal):
    """MA 非多头排列时不产生信号（条件9）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    # 最近5天价格大幅下降，MA5 << MA10
    prices = list(bars["close"])
    base = prices[-10]
    for i in range(-5, 0):
        prices[i] = base * (0.9 + 0.04 * i)
    bars["close"] = prices
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_close_below_ma20(signal):
    """close < MA20 时不产生信号（条件8）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    # 最后一天 close 大幅低于 MA20
    prices = list(bars["close"])
    ma20 = np.mean(prices[-20:])
    bars.loc[bars.index[-1], "close"] = ma20 * 0.90
    bars.loc[bars.index[-1], "pctChg"] = -2.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_small(signal):
    """市值 < 100亿 不产生信号（条件1）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "amount"] = 1_000_000.0   # 极小成交额 → 市值极小
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_large(signal):
    """市值 > 500亿 不产生信号（条件1上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "amount"] = 3_000_000_000_000.0   # → 市值 6000亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_b_recorded(signal):
    """market_cap_b 应正确计算并记录。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 500_000.0
    bars.loc[bars.index[-1], "amount"] = 500_000_000.0   # 5e8 元
    bars.loc[bars.index[-1], "turn"] = 2.0
    # market_cap_b = 5e8 * 100 / 2 / 1e8 = 250亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert abs(results[0].market_cap_b - 250.0) < 1.0
