# tests/signals/test_eod_signal.py
"""
EODSignal 单元测试。

测试策略：构造最小满足/最小违反数据集，逐条验证每个条件。
daily_bars 格式：date(str), code(str), open, high, low, close, preclose,
                 pctChg(%), turn(%), volume, amount(元), tradestatus(str), isST(str)
"""
import pytest
from datetime import date
import pandas as pd
import numpy as np

from signals.eod_signal import EODSignal


def _make_bars(n_days: int = 30, code: str = "sh.600000") -> pd.DataFrame:
    """
    生成 n_days 天的合规日线数据（默认满足所有条件）。

    基准参数：
    - pctChg = 3.5%（满足条件5）
    - turn = 5.0%（满足条件6）
    - volume 均匀分布（量比 = 1.0，不满足条件7；调用方按需修改）
    - 振幅 = 3%（满足条件8）
    - MA5 > MA10 > MA20（价格稳定上升）
    - 第15日 pctChg = 10.0（满足条件11）
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)
    prices = np.linspace(10.0, 15.0, n_days)  # 稳定上升，MA 多头排列

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        pct_chg = 3.5
        if i == 14:  # 第15日涨停（条件11）
            pct_chg = 10.0

        rows.append({
            "date": ts.strftime("%Y-%m-%d"),
            "code": code,
            "open": price * 0.99,
            "high": price * 1.015,
            "low": price * 0.985,
            "close": price,
            "preclose": prices[i - 1] if i > 0 else price * 0.965,
            "volume": 1_000_000.0,
            "amount": price * 1_000_000 * 100,  # market_cap ≈ amount*100/turn/1e8 = price*1e6*100*100/(5*1e8)
            "turn": 5.0,
            "pctChg": pct_chg,
            "tradestatus": "1",
            "isST": "0",
        })
    return pd.DataFrame(rows)


@pytest.fixture
def signal():
    return EODSignal()


def test_base_case_passes(signal):
    """默认合规数据 + 量比 > 1.5 → 信号触发。"""
    bars = _make_bars(30)
    # 最后一天（query_date）将量比改为 2.0
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0  # 前5日均量=1e6，今日=2e6 → 量比=2.0
    # 将 pctChg 最后一天改为 4.0
    bars.loc[bars.index[-1], "pctChg"] = 4.0

    query_date = date(2022, 2, 14)  # 周一（非周五）
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "EOD"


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
    """涨幅 < 2% 不产生信号（条件5下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 1.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_pctchg_too_high(signal):
    """涨幅 > 7% 不产生信号（条件5上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "pctChg"] = 7.5
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_low(signal):
    """换手率 < 3% 不产生信号（条件6下限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 2.0  # 全部改低
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_turn_too_high(signal):
    """换手率 > 12% 不产生信号（条件6上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars["turn"] = 13.0  # 超过12%上限
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_ma_not_aligned(signal):
    """MA 非多头排列时不产生信号（条件10）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 将最后5天价格大幅下降，使 MA5 明显低于 MA10（均线空头排列）
    prices = list(bars["close"])
    base = prices[-10]
    for i in range(-5, 0):
        # 最近5天从 base*0.9 线性下降到 base*0.7，确保 MA5 << MA10
        prices[i] = base * (0.9 + 0.04 * i)  # i=-5→0.7, i=-4→0.74, ..., i=-1→0.86
    bars["close"] = prices
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_volume_ratio_too_low(signal):
    """量比 <= 1.5 不产生信号（条件7）。"""
    bars = _make_bars(30)
    # 所有行 volume 相同 → 量比 = 1.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


# 注意：条件9（当日未涨停，pctChg < 9.5）在当前参数下是条件5（pctChg ≤ 7.0）的子集，
# 无法用合法数据单独触发条件9而绕过条件5。此条件保留是为了语义清晰，无法被单独测试。


def test_amplitude_too_high(signal):
    """振幅 >= 7% 不产生信号（条件8）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 振幅 = (high - low) / preclose > 0.07
    bars.loc[bars.index[-1], "high"] = bars.iloc[-1]["preclose"] * 1.08
    bars.loc[bars.index[-1], "low"] = bars.iloc[-1]["preclose"] * 0.99
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_no_recent_limit_up(signal):
    """近20日无涨停记录 → 不产生信号（条件11）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # 将第15日的涨停改回正常涨幅
    bars.loc[bars.index[14], "pctChg"] = 3.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_small(signal):
    """市值 < 50亿 不产生信号（条件1）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # market_cap_b = amount * 100 / turn / 1e8
    # 要让 market_cap_b < 50，令 amount 非常小
    bars.loc[bars.index[-1], "amount"] = 1_000_000.0  # 1e6 元 → cap ≈ 0.02亿
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_too_large(signal):
    """市值 > 500亿 不产生信号（条件1上限）。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    # market_cap_b = amount * 100 / turn / 1e8 > 500
    # amount = 3e12 → cap = 3e12 * 100 / 5 / 1e8 = 6000亿
    bars.loc[bars.index[-1], "amount"] = 3_000_000_000_000.0
    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 0


def test_market_cap_b_recorded(signal):
    """market_cap_b 应正确计算并记录在 SignalResult.market_cap_b 中。"""
    bars = _make_bars(30)
    bars.loc[bars.index[-1], "volume"] = 2_000_000.0
    bars.loc[bars.index[-1], "amount"] = 500_000_000.0  # 5e8 元
    bars.loc[bars.index[-1], "turn"] = 5.0              # 5%
    # market_cap_b = 5e8 * 100 / 5 / 1e8 = 100亿

    query_date = date(2022, 2, 14)
    results = signal.compute(query_date, bars)
    assert len(results) == 1
    assert abs(results[0].market_cap_b - 100.0) < 0.1
