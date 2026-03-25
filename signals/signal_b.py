# signals/signal_b.py
from datetime import date
from typing import List
import pandas as pd

from signals import SignalResult


class SignalB:
    """Signal B：均线支撑回踩（存根，Task 4 实现）。"""

    def compute(self, query_date: date, daily_bars: pd.DataFrame, market_regime: str) -> List[SignalResult]:
        raise NotImplementedError
