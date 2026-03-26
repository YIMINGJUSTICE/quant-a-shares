# tests/signals/test_intraday_filter.py
import datetime as dt
from datetime import date
from typing import List

import pandas as pd
import pytest

from tests.signals.conftest import (
    make_min1_bars,
    make_min5_bars,
    _make_min5_timestamps,
)

QUERY_DATE = date(2024, 3, 15)
CODE = "000001.XSHE"


class TestHelpers:
    def test_make_min1_bars_row_count(self):
        """当日225根 + 历史5日各225根 = 1350行"""
        df = make_min1_bars(CODE, QUERY_DATE)
        assert len(df) == 225 * 6

    def test_make_min1_bars_columns(self):
        df = make_min1_bars(CODE, QUERY_DATE)
        for col in ("code", "open", "high", "low", "close", "volume", "money"):
            assert col in df.columns

    def test_make_min1_bars_zero_hist(self):
        """n_hist_days=0 时只有当日225行"""
        df = make_min1_bars(CODE, QUERY_DATE, n_hist_days=0)
        assert len(df) == 225

    def test_make_min5_bars_row_count(self):
        """45根5分钟bar"""
        df = make_min5_bars(CODE, QUERY_DATE)
        assert len(df) == 45

    def test_make_min5_bars_day_low_injected(self):
        """day_low 注入到索引0 bar的low"""
        df = make_min5_bars(CODE, QUERY_DATE, day_low=95.0)
        assert df.iloc[0]["low"] == 95.0
        assert df["low"].min() == 95.0

    def test_min5_index_36_is_1400(self):
        """5分钟bar索引36对应14:00"""
        ts_list = _make_min5_timestamps(QUERY_DATE)
        assert ts_list[36].time() == dt.time(14, 0)
        assert ts_list[44].time() == dt.time(14, 40)
