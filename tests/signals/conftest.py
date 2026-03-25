# tests/signals/conftest.py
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

    daily_returns[i] 作用于第 i+1 天的价格（returns[0] → prices[1]）。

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
        prices[i] = prices[i - 1] * (1 + daily_returns[i - 1])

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
