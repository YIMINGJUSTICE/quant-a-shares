# tests/signals/test_macd_signal.py
"""
MACDSignal 单元测试。

策略：MACD金叉（DIF上穿DEA），标准参数12/26/9。
慢速路径（无预计算列），逐条验证核心条件。
"""
import pytest
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from signals.macd_signal import MACDSignal


def _make_bars(
    n_days: int = 80,
    code: str = "sh.600000",
    price_fn=None,
) -> pd.DataFrame:
    """
    生成 n_days 天合规日线数据。

    默认价格序列：先下降后上升，使最后一天出现 MACD 金叉。
    market cap ≈ 200亿（满足 50-500亿）。
    """
    start = pd.Timestamp("2022-01-04")
    dates = pd.bdate_range(start, periods=n_days)

    if price_fn is None:
        # 先跌后涨：确保 EMA12 在末尾上穿 EMA26
        half = n_days // 2
        down = np.linspace(20.0, 10.0, half)
        up   = np.linspace(10.0, 18.0, n_days - half)
        prices = np.concatenate([down, up])
    else:
        prices = price_fn(n_days)

    rows = []
    for i, (ts, price) in enumerate(zip(dates, prices)):
        prev = prices[i - 1] if i > 0 else price * 0.98
        pct  = (price - prev) / prev * 100
        rows.append({
            "date":        ts.strftime("%Y-%m-%d"),
            "code":        code,
            "open":        price * 0.995,
            "high":        price * 1.005,
            "low":         price * 0.990,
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


def _find_cross_date(bars: pd.DataFrame, code: str) -> Optional[date]:
    """从 bars 找出第一个 MACD 金叉日期（慢速计算）。"""
    stock = bars[bars["code"] == code].sort_values("date")
    dif = (
        stock["close"].ewm(span=12, adjust=False).mean()
        - stock["close"].ewm(span=26, adjust=False).mean()
    )
    dea = dif.ewm(span=9, adjust=False).mean()
    for i in range(1, len(dif)):
        if dif.iloc[i - 1] <= dea.iloc[i - 1] and dif.iloc[i] > dea.iloc[i]:
            ts = stock["date"].iloc[i]
            return date.fromisoformat(ts)
    return None


@pytest.fixture
def signal():
    return MACDSignal()


@pytest.fixture
def bars():
    return _make_bars(80)


# ── 基础金叉触发 ────────────────────────────────────────────────────────────────

def test_golden_cross_triggers(signal, bars):
    """价格先跌后涨必然出现金叉，signal.compute 在金叉当日返回结果。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None, "测试数据未生成金叉，请检查价格序列"

    # 跳过周五
    while cross_date.weekday() == 4:
        idx = bars[bars["date"] == cross_date.isoformat()].index[0]
        if idx + 1 < len(bars):
            cross_date = date.fromisoformat(bars.loc[idx + 1, "date"])
        else:
            pytest.skip("找不到非周五金叉日")

    results = signal.compute(cross_date, bars)
    assert len(results) == 1
    assert results[0].code == "sh.600000"
    assert results[0].signal_type == "MACD"


def test_no_signal_before_cross(signal, bars):
    """金叉前一天不应有信号。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None

    prev_idx = bars[bars["date"] == cross_date.isoformat()].index[0] - 1
    if prev_idx < 0:
        pytest.skip("金叉在第一天，无前一天可测")
    prev_date = date.fromisoformat(bars.loc[prev_idx, "date"])

    results = signal.compute(prev_date, bars)
    assert len(results) == 0


# ── 基础过滤条件 ────────────────────────────────────────────────────────────────

def test_friday_excluded(signal, bars):
    """周五不产生信号。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None

    # 找金叉附近的周五
    idx = bars[bars["date"] == cross_date.isoformat()].index[0]
    friday = None
    for offset in range(-3, 4):
        d = date.fromisoformat(bars.loc[max(0, idx + offset), "date"])
        if d.weekday() == 4:
            friday = d
            break
    if friday is None:
        pytest.skip("附近没有周五")

    results = signal.compute(friday, bars)
    assert len(results) == 0


def test_st_excluded(signal, bars):
    """ST 股票不触发信号。"""
    bars_st = bars.copy()
    bars_st["isST"] = "1"
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")
    results = signal.compute(cross_date, bars_st)
    assert len(results) == 0


def test_halted_excluded(signal, bars):
    """停牌股票不触发信号。"""
    bars_h = bars.copy()
    bars_h["tradestatus"] = "0"
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")
    results = signal.compute(cross_date, bars_h)
    assert len(results) == 0


def test_limit_up_excluded(signal, bars):
    """当日涨停（pctChg >= 9.5）不触发信号。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")
    bars_lu = bars.copy()
    mask = bars_lu["date"] == cross_date.isoformat()
    bars_lu.loc[mask, "pctChg"] = 9.8
    results = signal.compute(cross_date, bars_lu)
    assert len(results) == 0


def test_cap_too_small_excluded(signal, bars):
    """市值低于 50亿 不触发信号（turn 调大 → 市值缩小）。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")
    bars_sm = bars.copy()
    # amount=4e8, turn=80% → 市值=4e8*100/80/1e8=5亿 < 50亿
    bars_sm["turn"] = 80.0
    results = signal.compute(cross_date, bars_sm)
    assert len(results) == 0


# ── 快速路径（预计算列）────────────────────────────────────────────────────────

def test_fast_path_matches_slow_path(signal, bars):
    """快速路径（预计算列）与慢速路径结果一致。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")

    # 慢速路径结果
    slow_results = signal.compute(cross_date, bars)

    # 注入预计算列
    bars_fast = bars.copy().sort_values(["code", "date"]).reset_index(drop=True)
    grp = bars_fast.groupby("code")
    ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    bars_fast["_dif"] = ema12 - ema26
    bars_fast["_dea"] = grp["_dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    bars_fast["_dif_prev"] = grp["_dif"].transform(lambda s: s.shift(1))
    bars_fast["_dea_prev"] = grp["_dea"].transform(lambda s: s.shift(1))

    fast_results = signal.compute(cross_date, bars_fast)

    assert len(slow_results) == len(fast_results)
    if slow_results:
        assert {r.code for r in slow_results} == {r.code for r in fast_results}


# ── 返回值结构 ──────────────────────────────────────────────────────────────────

def test_result_fields(signal, bars):
    """结果包含必要字段且类型正确。"""
    cross_date = _find_cross_date(bars, "sh.600000")
    assert cross_date is not None
    if cross_date.weekday() == 4:
        pytest.skip("金叉在周五，跳过")
    results = signal.compute(cross_date, bars)
    assert len(results) == 1
    r = results[0]
    assert isinstance(r.market_cap_b, float) and r.market_cap_b > 0
    assert isinstance(r.dif, float)
    assert r.query_date == cross_date
