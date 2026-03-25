# signals/signal_b.py
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult
from signals.common_filter import CommonFilter

UPTREND_PERIOD = 60
MA20_PERIOD = 20
MA20_SLOPE_PERIOD = 20
VOL_LOOKBACK = 10
VOL_MULT = 1.2
LAST_TOUCH_DAYS = 10


class SignalB:
    """
    Signal B：均线支撑回踩信号。
    趋势向上的股票回踩20日均线后支撑有效，动量延续概率高。
    无状态。需 80 日窗口（60日趋势 + 20日MA20预热）。
    """

    def __init__(self):
        self._filter = CommonFilter()

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
        market_regime: str,
    ) -> List[SignalResult]:
        candidates = self._filter.apply(query_date, daily_bars, market_regime)
        if not candidates:
            return []

        ts = pd.Timestamp(query_date)
        today = daily_bars[
            (daily_bars.index == ts) & (daily_bars["code"].isin(candidates))
        ]
        if today.empty:
            return []

        results = []
        for _, row in today.iterrows():
            code = row["code"]
            hist = daily_bars[daily_bars["code"] == code]
            hist = hist[hist.index <= ts].sort_index()

            if len(hist) < MA20_PERIOD + UPTREND_PERIOD:
                continue

            ma20 = hist["close"].rolling(MA20_PERIOD).mean()
            ma20_today = float(ma20.iloc[-1])
            if pd.isna(ma20_today):
                continue

            close = float(row["close"])
            low = float(row["low"])

            # 条件1：近60日每日 close > MA20（不含今日）
            window_close = hist["close"].iloc[-(UPTREND_PERIOD + 1):-1]
            window_ma20 = ma20.iloc[-(UPTREND_PERIOD + 1):-1]
            valid_mask = window_ma20.notna()
            if not valid_mask.all():
                continue
            if not (window_close.values > window_ma20.values).all():
                continue

            # 条件2：今日 low <= MA20
            if low > ma20_today:
                continue

            # 条件3：今日 close > MA20
            if close <= ma20_today:
                continue

            # 条件4：volume < mean_vol_10 * 1.2
            mean_vol = float(hist["volume"].iloc[-VOL_LOOKBACK - 1:-1].mean())
            if mean_vol <= 0:
                continue
            if float(row["volume"]) >= mean_vol * VOL_MULT:
                continue

            # 条件5：距上次触及 MA20 > 10 个交易日
            hist_excl = hist.iloc[:-1]
            ma20_excl = ma20.iloc[:-1]
            touched = hist_excl[hist_excl["low"] <= ma20_excl]
            if not touched.empty:
                last_touch_pos = hist.index.get_loc(touched.index[-1])
                today_pos = len(hist) - 1
                if today_pos - last_touch_pos <= LAST_TOUCH_DAYS:
                    continue

            # 评分
            if len(ma20) < MA20_SLOPE_PERIOD + 1:
                continue
            ma20_20d_ago = float(ma20.iloc[-MA20_SLOPE_PERIOD - 1])
            if pd.isna(ma20_20d_ago) or ma20_20d_ago == 0:
                continue

            slope_score = max(0.0, min(
                (ma20_today - ma20_20d_ago) / ma20_20d_ago / 0.05, 1.0
            ))
            deviation_score = max(0.0, min(
                (close - ma20_today) / ma20_today / 0.02, 1.0
            ))
            volume_score = max(0.0, 1 - float(row["volume"]) / (mean_vol * VOL_MULT))
            score = slope_score * 0.4 + deviation_score * 0.3 + volume_score * 0.3

            results.append(SignalResult(
                code=code,
                signal_type="B",
                score=round(min(score, 1.0), 4),
                query_date=query_date,
            ))

        results.sort(key=lambda r: r.score, reverse=True)
        return results
