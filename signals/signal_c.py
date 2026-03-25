# signals/signal_c.py
from datetime import date
from typing import List
import pandas as pd

from signals import SignalResult


class SignalC:
    """Signal C：强势股短期回调（存根，Task 5 实现）。"""

    def compute(self, query_date: date, daily_bars: pd.DataFrame, market_regime: str) -> List[SignalResult]:
        raise NotImplementedError
