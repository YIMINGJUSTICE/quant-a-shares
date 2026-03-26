# tests/signals/test_intraday_filter.py
import datetime as dt
from datetime import date

import pandas as pd
import pytest

from tests.signals.conftest import (
    make_min1_bars,
    make_min5_bars,
)
from signals.intraday_filter import IntradayFilter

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
        """5分钟bar索引36对应14:00，索引44对应14:40"""
        df = make_min5_bars(CODE, QUERY_DATE)
        assert df.index[36].time() == dt.time(14, 0)
        assert df.index[44].time() == dt.time(14, 40)


class TestCheckVolumeVwap:
    """A 组：分时量价三个条件（A1/A2/A3）单元测试"""

    def _build(
        self,
        today_morning_vol=500,
        today_afternoon_vol=300,
        hist_morning_vol=1000,
        hist_afternoon_vol=600,
        uniform_price=100.0,
        close_1444=None,
        n_hist_days=5,
    ):
        df = make_min1_bars(
            CODE, QUERY_DATE,
            n_hist_days=n_hist_days,
            today_morning_vol=today_morning_vol,
            today_afternoon_vol=today_afternoon_vol,
            hist_morning_vol=hist_morning_vol,
            hist_afternoon_vol=hist_afternoon_vol,
            uniform_price=uniform_price,
            close_1444=close_1444,
        )
        day_start = pd.Timestamp(QUERY_DATE)
        day_end = day_start + pd.Timedelta(days=1)
        code_bars = df[df["code"] == CODE]
        m1_today = code_bars[(code_bars.index >= day_start) & (code_bars.index < day_end)]
        m1_hist = code_bars[code_bars.index < day_start]
        vwap = m1_today["money"].sum() / m1_today["volume"].sum()
        current_price = float(m1_today[m1_today.index.time == dt.time(14, 44)].iloc[-1]["close"])
        return IntradayFilter(), m1_today, m1_hist, vwap, current_price

    def test_a1_fails_morning_vol_exceeds_threshold(self):
        """A1: 今日上午量 >= 均量×1.1 → False"""
        f, today, hist, vwap, cp = self._build(today_morning_vol=1200, hist_morning_vol=1000)
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a1_boundary(self):
        """A1: 今日上午量 >= 均量×1.1 → False；严格小于 → True
        注意：conftest 按 vol/180 分配再累加，存在浮点误差，故用 1200（>>1100）
        代替精确 1100 来测试"超过阈值"分支，避免 FP 边界不稳定。
        """
        # 明显超过 1000×1.1=1100 → 条件失败（>= 1.1 触发过滤）
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=1200,
            today_afternoon_vol=300,
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

        # 严格小于 1100 → A1 通过
        f2, today2, hist2, vwap2, cp2 = self._build(
            today_morning_vol=1099,
            today_afternoon_vol=300,
            hist_morning_vol=1000,
            hist_afternoon_vol=600,
            close_1444=100.5,
        )
        assert f2._check_volume_vwap(today2, hist2, vwap2, cp2) is True

    def test_a2_fails_afternoon_vol_not_shrinking(self):
        """A2: 今日午后量 >= 均量×0.8 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=600, hist_afternoon_vol=600,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_fails_price_below_vwap_threshold(self):
        """A3: current_price < VWAP×0.995 → False"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=300, close_1444=99.4,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is False

    def test_a3_passes_price_above_vwap(self):
        """A3: current_price >= VWAP×0.995 → A3 通过"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=500, today_afternoon_vol=300, close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True

    def test_a1_a2_pass_when_no_history(self):
        """历史数据0天: A1/A2 均视为满足"""
        f, today, hist, vwap, cp = self._build(
            today_morning_vol=9999, today_afternoon_vol=9999, n_hist_days=0, close_1444=100.5,
        )
        assert f._check_volume_vwap(today, hist, vwap, cp) is True
