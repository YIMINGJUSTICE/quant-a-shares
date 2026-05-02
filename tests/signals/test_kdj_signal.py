# tests/signals/test_kdj_signal.py
"""
KDJSignal 单元测试。

策略：KDJ超卖金叉（K<20时K上穿D），标准参数9/3/3。
慢速路径（无预计算列），逐条验证核心条件。
"""
import pytest
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from signals.kdj_signal import KDJSignal


def _make_bars(
    n_days: int = 40,
    code: str = "sh.600000",
    price_fn=None,
) -> pd.DataFrame:
    """
    生成 n_days 天合规日线数据。

    默认价格序列：先大幅下跌再小幅上涨，使 K 进入超卖区后出现金叉。
    market cap ≈ 100亿（满足 50-500亿）。
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)

    if price_fn is None:
        # 设计价格使 KDJ 进入超卖区后金叉：
        # 先持续下跌（K 降到 <20），然后小幅反弹（K 上穿 D）
        half = int(n_days * 0.75)
        down = np.linspace(20.0, 8.0, half)  # 大幅下跌
        up = np.linspace(8.0, 9.5, n_days - half)  # 小幅反弹
        prices = np.concatenate([down, up])
    else:
        prices = price_fn(n_days)

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        prev = prices[i - 1] if i > 0 else price * 1.02
        pct = (price - prev) / prev * 100
        rows.append({
            "date":        ts.strftime("%Y-%m-%d"),
            "code":        code,
            "open":        price * 0.998,
            "high":        price * 1.003,
            "low":         price * 0.995,
            "close":       price,
            "preclose":    prev,
            "volume":      1_000_000.0,
            "amount":      400_000_000.0,  # turn=4% → 市值≈100亿
            "turn":        4.0,
            "pctChg":      round(pct, 4),
            "tradestatus": "1",
            "isST":        "0",
        })
    return pd.DataFrame(rows)


def _find_kdj_cross_date(bars: pd.DataFrame, code: str) -> Optional[date]:
    """从 bars 找出第一个 KDJ 超卖金叉日期（K<20 且 K上穿D）。"""
    stock = bars[bars["code"] == code].sort_values("date")
    if len(stock) < 14:
        return None

    low_9 = stock["low"].rolling(9, min_periods=9).min()
    high_9 = stock["high"].rolling(9, min_periods=9).max()
    denom = high_9 - low_9
    denom = denom.replace(0, float('nan'))
    rsv = (stock["close"] - low_9) / denom * 100

    k_prev, d_prev = 50.0, 50.0
    k_list, d_list = [], []
    for val in rsv:
        if pd.isna(val):
            k_list.append(float('nan'))
            d_list.append(float('nan'))
        else:
            k = 2 / 3 * k_prev + 1 / 3 * val
            d = 2 / 3 * d_prev + 1 / 3 * k
            k_list.append(k)
            d_list.append(d)
            k_prev, d_prev = k, d

    for i in range(1, len(k_list)):
        if (pd.notna(k_list[i]) and pd.notna(k_list[i - 1]) and
                k_list[i - 1] <= d_list[i - 1] and
                k_list[i] > d_list[i] and
                k_list[i] < 20):
            return date.fromisoformat(stock["date"].iloc[i])
    return None


@pytest.fixture
def signal():
    return KDJSignal()


@pytest.fixture
def bars():
    return _make_bars(40)


# ── 基础金叉触发 ────────────────────────────────────────────────────────────────

def test_oversold_cross_triggers(signal, bars):
    """价格先跌后涨，K 进入超卖区后金叉，signal.compute 在金叉当日返回结果。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")

    results = signal.compute(cross_date, bars)
    assert len(results) >= 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "KDJ"
    assert results[0].k_value < 20.0  # 确认在超卖区


def test_no_signal_before_cross(signal, bars):
    """金叉前一天不应有信号。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")

    prev_idx = bars[bars["date"] == cross_date.isoformat()].index[0] - 1
    if prev_idx < 0:
        pytest.skip("金叉在第一天，无前一天可测")
    prev_date = date.fromisoformat(bars.loc[prev_idx, "date"])

    results = signal.compute(prev_date, bars)
    assert len(results) == 0


# ── 基础过滤条件 ────────────────────────────────────────────────────────────────

def test_st_excluded(signal, bars):
    """ST 股票不触发信号。"""
    bars_st = bars.copy()
    bars_st["isST"] = "1"
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")
    results = signal.compute(cross_date, bars_st)
    assert len(results) == 0


def test_halted_excluded(signal, bars):
    """停牌股票不触发信号。"""
    bars_h = bars.copy()
    bars_h["tradestatus"] = "0"
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")
    results = signal.compute(cross_date, bars_h)
    assert len(results) == 0


def test_limit_up_excluded(signal, bars):
    """当日涨停不触发信号。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")
    bars_lu = bars.copy()
    mask = bars_lu["date"] == cross_date.isoformat()
    bars_lu.loc[mask, "pctChg"] = 9.8
    results = signal.compute(cross_date, bars_lu)
    assert len(results) == 0


def test_cap_too_small_excluded(signal, bars):
    """市值低于 50亿 不触发信号。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")
    bars_sm = bars.copy()
    # amount=4e8, turn=80% → 市值=4e8*100/80/1e8=5亿 < 50亿
    bars_sm["turn"] = 80.0
    results = signal.compute(cross_date, bars_sm)
    assert len(results) == 0


# ── K 非超卖区不触发 ────────────────────────────────────────────────────────────

def test_non_oversold_cross_excluded(signal):
    """K > 20 时的金叉不算超卖金叉，不触发。"""
    # 构造一个 K > 20 的金叉场景：温和下跌后温和上涨
    def mild_price(n):
        half = n // 2
        down = np.linspace(20.0, 16.0, half)  # 温和下跌
        up = np.linspace(16.0, 19.0, n - half)  # 温和上涨
        return np.concatenate([down, up])

    bars = _make_bars(40, price_fn=mild_price)

    # 在所有日期上运行，确认没有超卖金叉
    for _, row in bars.iterrows():
        d = date.fromisoformat(row["date"])
        results = signal.compute(d, bars)
        # 如果产生信号，K 必须 < 20
        for r in results:
            assert r.k_value < 20.0, f"K={r.k_value} >= 20，不应触发超卖金叉"


# ── 快速路径 ────────────────────────────────────────────────────────────────────

def test_fast_path_matches_slow_path(signal, bars):
    """快速路径（预计算列）与慢速路径结果一致。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")

    # 慢速路径结果
    slow_results = signal.compute(cross_date, bars)

    # 注入预计算列
    bars_fast = bars.copy().sort_values(["code", "date"]).reset_index(drop=True)
    for code, grp in bars_fast.groupby("code"):
        stock = grp.sort_values("date")
        low_9 = stock["low"].rolling(9, min_periods=9).min()
        high_9 = stock["high"].rolling(9, min_periods=9).max()
        denom = high_9 - low_9
        denom = denom.replace(0, float('nan'))
        rsv = (stock["close"] - low_9) / denom * 100

        k_prev, d_prev = 50.0, 50.0
        k_vals, d_vals = [], []
        for val in rsv:
            if pd.isna(val):
                k_vals.append(float('nan'))
                d_vals.append(float('nan'))
            else:
                k = 2 / 3 * k_prev + 1 / 3 * val
                d = 2 / 3 * d_prev + 1 / 3 * k
                k_vals.append(k)
                d_vals.append(d)
                k_prev, d_prev = k, d

        idx = stock.index
        bars_fast.loc[idx, "_kdj_k"] = k_vals
        bars_fast.loc[idx, "_kdj_d"] = d_vals
        bars_fast.loc[idx, "_kdj_j"] = [3 * k - 2 * d for k, d in zip(k_vals, d_vals)]
        bars_fast.loc[idx, "_kdj_k_prev"] = pd.Series(k_vals, index=idx).shift(1)
        bars_fast.loc[idx, "_kdj_d_prev"] = pd.Series(d_vals, index=idx).shift(1)

    fast_results = signal.compute(cross_date, bars_fast)

    assert len(slow_results) == len(fast_results)
    if slow_results:
        assert {r.code for r in slow_results} == {r.code for r in fast_results}


# ── 返回值结构 ──────────────────────────────────────────────────────────────────

def test_result_fields(signal, bars):
    """结果包含必要字段且类型正确。"""
    cross_date = _find_kdj_cross_date(bars, "sh.600000")
    if cross_date is None:
        pytest.skip("测试数据未生成 KDJ 超卖金叉")
    results = signal.compute(cross_date, bars)
    assert len(results) >= 1
    r = results[0]
    assert isinstance(r.market_cap_b, float) and r.market_cap_b > 0
    assert isinstance(r.k_value, float)
    assert isinstance(r.d_value, float)
    assert isinstance(r.j_value, float)
    assert r.query_date == cross_date
    assert r.k_value < 20.0
