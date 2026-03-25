# signals/signal_a.py
from datetime import date
from typing import List
import pandas as pd

from signals import SignalResult


class SignalA:
    """Signal A：日内超跌反弹（存根，Task 3 实现）。"""

    def compute(self, query_date: date, daily_bars: pd.DataFrame, market_regime: str) -> List[SignalResult]:
        raise NotImplementedError
