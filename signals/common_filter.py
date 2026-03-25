# signals/common_filter.py
from datetime import date
from typing import List
import pandas as pd


class CommonFilter:
    """公共前置过滤器（存根，Task 2 实现）。"""

    def apply(self, query_date: date, daily_bars: pd.DataFrame, market_regime: str) -> List[str]:
        raise NotImplementedError
