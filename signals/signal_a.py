# signals/signal_a.py
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult
from signals.common_filter import CommonFilter

# Signal A 参数常量
DROP_MIN = 0.03           # 跌幅绝对值最低门槛（含）
DROP_SCORE_MAX = 0.08     # 跌幅得分满分对应的跌幅，分母 = 0.08 - 0.03 = 0.05
VOLUME_SHRINK = 0.8       # 缩量门槛（相对近20日均量的倍数）
POSITION_TOP = 0.30       # 收盘价位置门槛（在当日区间的前30%以内算低位）
RETURN_5D_MIN = -0.10     # 近5日累计涨幅下限（严格大于才通过）
LOOKBACK_VOL = 20         # 均量计算窗口（天数）
LOOKBACK_5D = 5           # 近5日涨幅窗口（天数）


class SignalA:
    """
    Signal A：日内超跌反弹信号。

    假设：强流动性股票单日大跌 + 缩量，次日存在均值回归概率。
    无状态，可重复调用。
    """

    def __init__(self):
        self._filter = CommonFilter()

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
        market_regime: str,
    ) -> List[SignalResult]:
        """
        Args:
            query_date:    信号日期（当日收盘后调用）
            daily_bars:    近85日日线数据（长格式），index 为 pd.Timestamp
            market_regime: M2 输出的市场环境状态

        Returns:
            触发 Signal A 的 SignalResult 列表，按 score 降序排列
        """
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

            # 至少需要 LOOKBACK_VOL + 1 行（含今日）才能算均量
            if len(hist) < LOOKBACK_VOL + 1:
                continue

            prev_close = float(hist["close"].iloc[-2])
            close = float(row["close"])
            high = float(row["high"])
            low = float(row["low"])
            volume = float(row["volume"])

            # 条件1：当日跌幅 ≤ -3%
            change = close / prev_close - 1
            if change > -DROP_MIN:
                continue

            # 条件2：成交量 < 近20日均量 × 0.8
            # hist.iloc[-LOOKBACK_VOL-1:-1] 取今日之前的20个交易日
            mean_vol = float(hist["volume"].iloc[-LOOKBACK_VOL - 1:-1].mean())
            if mean_vol <= 0:
                continue
            if volume >= mean_vol * VOLUME_SHRINK:
                continue

            # 条件3：收盘价在当日价格区间后30%（低位）
            price_range = high - low
            if price_range <= 0 or (close - low) / price_range > POSITION_TOP:
                continue

            # 条件4：近5日累计涨幅 > -10%
            if len(hist) < LOOKBACK_5D + 1:
                continue
            close_5d_ago = float(hist["close"].iloc[-LOOKBACK_5D - 1])
            return_5d = close / close_5d_ago - 1
            if return_5d <= RETURN_5D_MIN:
                continue

            # 评分计算
            drop_score = min(abs(change) - DROP_MIN, DROP_SCORE_MAX - DROP_MIN) / (DROP_SCORE_MAX - DROP_MIN)
            volume_score = max(0.0, 1 - volume / (mean_vol * VOLUME_SHRINK))
            trend_score = max(0.0, (return_5d + 0.10) / 0.10)
            score = drop_score * 0.5 + volume_score * 0.3 + trend_score * 0.2

            results.append(SignalResult(
                code=code,
                signal_type="A",
                score=round(min(score, 1.0), 4),
                query_date=query_date,
            ))

        results.sort(key=lambda r: r.score, reverse=True)
        return results
