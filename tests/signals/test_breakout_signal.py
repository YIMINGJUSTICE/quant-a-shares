# tests/signals/test_breakout_signal.py
"""
BreakoutSignal 单元测试。

测试策略：构造最小满足/最小违反数据集，逐条验证每个条件。
daily_bars 格式：date(str), code(str), open, high, low, close, preclose,
                 pctChg(%), turn(%), volume, amount(元), tradestatus(str), isST(str)
"""
import pytest
from datetime import date
import pandas as pd
import numpy as np

from signals.breakout_signal import BreakoutSignal


def _make_bars(n_days: int = 30, code: str = "sh.600000") -> pd.DataFrame:
    """
    生成 n_days 天合规日线数据（默认满足除量比外的所有条件）。

    基准参数：
    - 价格稳定上升 → MA5 > MA10（满足 C10）
    - 价格前高：prices[-21:-1] 区间，最后一天突破前20日最高收盘价（C7）
    - pctChg = 2.0%（满足 C5：1~5%）
    - turn = 4.0%（满足 C8：2~8%）
    - volume 均匀 → 量比 = 1.0（< 1.5，不满足 C6；调用方按需修改）
    - 振幅约 1.5%（< 7%，满足 C9）
    - amount 固定 → 市值约 200亿（满足 C1：50~500亿）
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)
    # 价格稳定上升：确保最后一天 close > 前20日最高 close
    prices = np.linspace(10.0, 15.0, n_days)

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        rows.append({
            "date": ts.strftime("%Y-%m-%d"),
            "code": code,
            "open": price * 0.992,
            "high": price * 1.005,
            "low":  price * 0.990,
            "close": price,
            "preclose": prices[i - 1] if i > 0 else price * 0.980,
            "volume": 1_000_000.0,
            "amount": 400_000_000.0,   # 4e8 元，turn=4% → 市值 = 4e8*100/4/1e8 = 100亿
            "turn": 4.0,
            "pctChg": 2.0,
            "tradestatus": "1",
            "isST": "0",
        })
    return pd.DataFrame(rows)


@pytest.fixture
def signal():
    return BreakoutSignal()


def test_base_case_passes(signal):
    """默认合规数据 + 量比 > 1.5 → 信号触发。"""
    bars = _make_bars(30)
    # 量比改为 2.0（放量突破）
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    query_date = date(2022, 2, 14)  # 周一
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "BREAKOUT"


def test_friday_excluded(signal):
    """周五不产生信号（条件4）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    query_date = date(2022, 2, 18)  # 周五
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_st_excluded(signal):
    """ST 股票不产生信号（条件3）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "isST"] = "1"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_paused_excluded(signal):
    """停牌股票不产生信号（条件2）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "tradestatus"] = "0"
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_low(signal):
    """涨幅 < 1% 不产生信号（条件5下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 0.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_high(signal):
    """涨幅 >= 5% 不产生信号（条件5上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 5.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_volume_ratio_too_low(signal):
    """量比 <= 1.5 不产生信号（条件6）。"""
    bars = _make_bars(30)
    # 所有行 volume 相同 → 量比 = 1.0 < 1.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_low(signal):
    """换手率 < 2% 不产生信号（条件8下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 1.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_high(signal):
    """换手率 > 8% 不产生信号（条件8上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 9.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_amplitude_too_high(signal):
    """振幅 >= 7% 不产生信号（条件9）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    preclose = float(bars.iloc[-1]["preclose"])
    bars.loc[bars.index[-1], "high"] = preclose * 1.08
    bars.loc[bars.index[-1], "low"] = preclose * 0.99
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_no_breakout_excluded(signal):
    """收盘价未突破前20日最高值时不产生信号（条件7）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 将最后一天 close 设为低于历史高点
    max_prev = float(bars.iloc[:-1]["close"].max())
    bars.loc[bars.index[-1], "close"] = max_prev * 0.98
    bars.loc[bars.index[-1], "pctChg"] = 2.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_ma_not_uptrend(signal):
    """MA5 <= MA10 时不产生信号（条件10）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 最近5天价格大幅下降，MA5 < MA10
    prices = list(bars["close"])
    base = prices[-10]
    for i in range(-5, 0):
        prices[i] = base * (0.9 + 0.04 * i)  # 快速下降
    bars["close"] = prices
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_small(signal):
    """市值 < 50亿 不产生信号（条件1）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "amount"] = 100_000.0  # 极小 → 市值极小
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_large(signal):
    """市值 > 500亿 不产生信号（条件1上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "amount"] = 3_000_000_000_000.0  # → 市值 7500亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_b_recorded(signal):
    """market_cap_b 应正确计算并记录。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "amount"] = 800_000_000.0  # 8e8 元
    bars.loc[bars.index[-1], "turn"] = 4.0
    # market_cap_b = 8e8 * 100 / 4 / 1e8 = 200亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert abs(results[0].market_cap_b - 200.0) < 1.0
