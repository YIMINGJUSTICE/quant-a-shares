# signals/intraday_filter.py
import datetime as dt
from datetime import date
from typing import List

import numpy as np
import pandas as pd


def _hist_avg(hist_df: pd.DataFrame, t_start: dt.time, t_end: dt.time) -> float:
    """计算历史各日时间窗口内的平均成交量。无历史数据返回 0.0。"""
    if hist_df.empty:
        return 0.0
    dates = pd.DatetimeIndex(hist_df.index).normalize().unique()
    day_vols = []
    for d in dates:
        day_mask = hist_df.index.normalize() == d
        window = hist_df[
            day_mask &
            (hist_df.index.time >= t_start) &
            (hist_df.index.time < t_end)
        ]
        day_vols.append(window["volume"].sum())
    return float(np.mean(day_vols)) if day_vols else 0.0


class IntradayFilter:
    """盘面二次过滤器。无状态，可多次调用。"""

    def apply(
        self,
        codes: List[str],
        query_date: date,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        prev_close: pd.Series,
    ) -> List[str]:
        """批量过滤：返回通过盘面条件的 code 列表（顺序与输入 codes 一致）。"""
        result = []
        day_start = pd.Timestamp(query_date)
        day_end = day_start + pd.Timedelta(days=1)

        for code in codes:
            code_m1 = min1_bars[min1_bars["code"] == code]
            m1_today = code_m1[
                (code_m1.index >= day_start) &
                (code_m1.index < day_end) &
                (code_m1.index.time <= dt.time(14, 44))
            ]
            m1_hist = code_m1[code_m1.index < day_start]

            code_m5 = min5_bars[min5_bars["code"] == code]
            m5_today = code_m5[
                (code_m5.index >= day_start) &
                (code_m5.index < day_end) &
                (code_m5.index.time <= dt.time(14, 40))
            ]

            bars_1444 = m1_today[m1_today.index.time == dt.time(14, 44)]
            if bars_1444.empty:
                continue
            current_price = float(bars_1444.iloc[-1]["close"])

            bars_0930 = m1_today[m1_today.index.time == dt.time(9, 30)]
            if bars_0930.empty:
                continue
            open_price = float(bars_0930.iloc[0]["open"])

            total_volume = m1_today["volume"].sum()
            total_money = m1_today["money"].sum()
            if total_volume == 0:
                continue
            # VWAP = 累计成交额 / 累计成交量（含14:44 bar，即当日截至评估时点的全量VWAP，符合 spec 定义）
            vwap = total_money / total_volume

            if not self._check_volume_vwap(m1_today, m1_hist, vwap, current_price):
                continue
            if not self._check_pattern(m5_today, vwap, prev_close.get(code, 0.0), open_price, current_price):
                continue

            result.append(code)

        return result

    def _check_volume_vwap(
        self,
        m1_today: pd.DataFrame,
        m1_hist: pd.DataFrame,
        vwap: float,
        current_price: float,
    ) -> bool:
        """A 组：A1 + A2 + A3 全部满足。"""

        # A1：[09:30, 14:00) 今日量 < 均量×1.1
        today_morning_vol = m1_today[
            (m1_today.index.time >= dt.time(9, 30)) &
            (m1_today.index.time < dt.time(14, 0))
        ]["volume"].sum()
        hist_morning_avg = _hist_avg(m1_hist, dt.time(9, 30), dt.time(14, 0))
        if hist_morning_avg > 0 and today_morning_vol >= hist_morning_avg * 1.1:
            return False

        # A2：[14:00, 14:30) 今日量 < 均量×0.8（缩量：尾盘蓄势，避免放量出货）
        today_afternoon_vol = m1_today[
            (m1_today.index.time >= dt.time(14, 0)) &
            (m1_today.index.time < dt.time(14, 30))
        ]["volume"].sum()
        hist_afternoon_avg = _hist_avg(m1_hist, dt.time(14, 0), dt.time(14, 30))
        if hist_afternoon_avg > 0 and today_afternoon_vol >= hist_afternoon_avg * 0.8:
            return False

        # A3：current_price >= VWAP × 0.995
        if current_price < vwap * 0.995:
            return False

        return True

    def _check_pattern(
        self,
        m5_today: pd.DataFrame,
        vwap: float,
        prev_close_price: float,
        open_price: float,
        current_price: float,
    ) -> bool:
        """B 组桩实现，Task 3 完善。"""
        return True
