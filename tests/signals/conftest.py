# tests/signals/conftest.py
import datetime as dt
from datetime import date as date_type
from typing import List, Optional

import numpy as np
import pandas as pd


def make_daily_bars(
    n_days: int,
    codes: List[str],
    base_price: float = 100.0,
    daily_returns: Optional[np.ndarray] = None,  # shape (n_days, n_codes)
    base_volume: float = 1e6,
) -> pd.DataFrame:
    """
    构造标准长格式 daily_bars，用于信号测试。

    每行是一只股票在某日的数据。index 为 pd.Timestamp（日期），
    code 列为股票代码，其余列为当日行情。

    daily_returns[i] 作用于第 i 天的价格（i≥1），daily_returns[0] 不使用。

    默认：
      - high = close * 1.005，low = close * 0.995（小振幅）
      - high_limit = prev_close * 1.10，low_limit = prev_close * 0.90
      - 所有 bool 标志默认 False
    """
    dates = pd.date_range("2024-01-02", periods=n_days, freq="B")
    n_codes = len(codes)

    if daily_returns is None:
        daily_returns = np.zeros((n_days, n_codes))

    # 构建价格矩阵 (n_days, n_codes)
    prices = np.empty((n_days, n_codes))
    prices[0] = base_price
    for i in range(1, n_days):
        prices[i] = prices[i - 1] * (1 + daily_returns[i])

    # prev_close（用于涨跌停价）
    prev_prices = np.empty_like(prices)
    prev_prices[0] = base_price
    prev_prices[1:] = prices[:-1]

    rows = []
    for i, dt in enumerate(dates):
        for j, code in enumerate(codes):
            p = float(prices[i, j])
            pp = float(prev_prices[i, j])
            vol = base_volume
            rows.append({
                "code": code,
                "open": p,
                "close": p,
                "high": p * 1.005,
                "low": p * 0.995,
                "volume": vol,
                "money": vol * p,
                "high_limit": pp * 1.10,
                "low_limit": pp * 0.90,
                "is_paused": False,
                "is_st": False,
                "is_limit_up": False,
                "is_limit_down": False,
            })

    idx = pd.DatetimeIndex(np.repeat(dates, n_codes))
    return pd.DataFrame(rows, index=idx)


# --- 以下为 M3b IntradayFilter 测试辅助函数 ---


def _make_min1_timestamps(d: date_type) -> List[pd.Timestamp]:
    """生成单日所有1分钟bar开始时间戳：上午09:30-11:29，下午13:00-14:44。"""
    result = []
    t = dt.datetime.combine(d, dt.time(9, 30))
    end_am = dt.datetime.combine(d, dt.time(11, 30))
    while t < end_am:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=1)
    t = dt.datetime.combine(d, dt.time(13, 0))
    end_pm = dt.datetime.combine(d, dt.time(14, 45))
    while t < end_pm:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=1)
    return result  # 225 根


def _make_min5_timestamps(d: date_type) -> List[pd.Timestamp]:
    """生成单日所有5分钟bar开始时间戳：上午09:30-11:25，下午13:00-14:40。"""
    result = []
    t = dt.datetime.combine(d, dt.time(9, 30))
    end_am = dt.datetime.combine(d, dt.time(11, 30))
    while t < end_am:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=5)
    t = dt.datetime.combine(d, dt.time(13, 0))
    end_pm = dt.datetime.combine(d, dt.time(14, 45))
    while t < end_pm:
        result.append(pd.Timestamp(t))
        t += dt.timedelta(minutes=5)
    return result  # 45 根


def make_min1_bars(
    code: str,
    query_date: "date_type",
    n_hist_days: int = 5,
    today_morning_vol: float = 1000,
    today_afternoon_vol: float = 500,
    today_tail_vol: float = 200,
    hist_morning_vol: float = 1000,
    hist_afternoon_vol: float = 600,
    uniform_price: float = 100.0,
    open_price: Optional[float] = None,
    close_1444: Optional[float] = None,
) -> pd.DataFrame:
    """
    构造1分钟K线 DataFrame，用于 IntradayFilter 测试。

    index 为 pd.Timestamp（bar开始时间）。
    包含 query_date 当日 + 前 n_hist_days 个工作日，共 (n_hist_days+1)×225 行。

    量分配规则（每区间均匀分配到各bar）：
      A1 [09:30, 14:00) 共180根：today=today_morning_vol，hist=hist_morning_vol/日
      A2 [14:00, 14:30) 共30根：today=today_afternoon_vol，hist=hist_afternoon_vol/日
      尾部 [14:30, 14:44] 共15根：today=today_tail_vol，hist固定50股/根

    VWAP ≈ uniform_price（所有bar统一定价，14:44 bar的money也用uniform_price计算）。
    open_price：09:30 bar的open，默认=uniform_price。
    close_1444：14:44 bar的close，默认=uniform_price。
    """
    _open_price = open_price if open_price is not None else uniform_price
    _close_1444 = close_1444 if close_1444 is not None else uniform_price

    rows = []
    timestamps = []

    # 计算历史日期（query_date 前 n_hist_days 个工作日）
    if n_hist_days > 0:
        bdays = pd.bdate_range(end=query_date, periods=n_hist_days + 1, freq="B")
        hist_dates = [d.date() for d in bdays[:-1]]
    else:
        hist_dates = []

    for d in hist_dates:
        for ts in _make_min1_timestamps(d):
            t = ts.time()
            if dt.time(9, 30) <= t < dt.time(14, 0):
                vol = hist_morning_vol / 180
            elif dt.time(14, 0) <= t < dt.time(14, 30):
                vol = hist_afternoon_vol / 30
            else:
                vol = 50.0
            p = uniform_price
            rows.append({
                "code": code,
                "open": p, "high": p * 1.001, "low": p * 0.999,
                "close": p, "volume": vol, "money": vol * p,
            })
            timestamps.append(ts)

    # 当日
    for ts in _make_min1_timestamps(query_date):
        t = ts.time()
        if dt.time(9, 30) <= t < dt.time(14, 0):
            vol = today_morning_vol / 180
        elif dt.time(14, 0) <= t < dt.time(14, 30):
            vol = today_afternoon_vol / 30
        else:
            vol = today_tail_vol / 15

        p = uniform_price
        o = _open_price if t == dt.time(9, 30) else p
        c = _close_1444 if t == dt.time(14, 44) else p
        rows.append({
            "code": code,
            "open": o, "high": p * 1.001, "low": p * 0.999,
            "close": c, "volume": vol, "money": vol * p,
        })
        timestamps.append(ts)

    return pd.DataFrame(rows, index=pd.DatetimeIndex(timestamps))


def make_min5_bars(
    code: str,
    query_date: "date_type",
    closes: Optional[List[float]] = None,
    opens: Optional[List[float]] = None,
    day_low: Optional[float] = None,
    default_price: float = 100.0,
    volume_per_bar: float = 10_000,
) -> pd.DataFrame:
    """
    构造5分钟K线 DataFrame，用于 IntradayFilter 测试。

    closes: 45个bar的收盘价（索引0=09:30, 索引36=14:00, 索引44=14:40）。
    opens:  45个bar的开盘价，默认与closes相同（平盘bar，非阳线）。
    day_low: 若指定，将索引0（09:30 bar）的low设为此值。
             仅当 day_low < min(closes) * 0.995 时，该值才是当日真正的最低点。
    """
    ts_list = _make_min5_timestamps(query_date)
    n = len(ts_list)  # 45

    if closes is not None and len(closes) != n:
        raise ValueError(f"closes 长度须为 {n}，实际传入 {len(closes)}")
    if opens is not None and len(opens) != n:
        raise ValueError(f"opens 长度须为 {n}，实际传入 {len(opens)}")

    _closes = closes if closes is not None else [default_price] * n
    _opens = opens if opens is not None else list(_closes)

    rows = []
    for i, ts in enumerate(ts_list):
        c = _closes[i]
        o = _opens[i]
        lo = c * 0.995
        hi = c * 1.005
        if day_low is not None and i == 0:
            lo = day_low  # 在第一根bar注入最低点
        rows.append({
            "code": code,
            "open": o, "high": hi, "low": lo,
            "close": c, "volume": volume_per_bar,
            "money": volume_per_bar * c,
        })

    return pd.DataFrame(rows, index=pd.DatetimeIndex(ts_list))
