# signals/signal_c.py
from datetime import date
from typing import List

import numpy as np
import pandas as pd

from signals import SignalResult
from signals.common_filter import CommonFilter

TOP_PERCENTILE = 80        # 近20日涨幅前20% = 第80百分位
LOOKBACK_20D = 20
LOOKBACK_3D = 3
PULLBACK_MIN = -0.06
PULLBACK_MAX = -0.02
MA60_PERIOD = 60
MAX_DRAWDOWN_THRESH = 0.15


class SignalC:
    """
    Signal C：强势股短期回调信号。
    近期领涨股票短暂回调后，动能延续概率高。
    无状态。需 85 日窗口（MA60预热 + 余量）。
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

        # ── 截面计算：所有股票的近20日涨幅 ──────────────────────────
        all_codes = daily_bars["code"].unique()
        returns_20d: dict = {}
        for code in all_codes:
            hist = daily_bars[daily_bars["code"] == code]
            hist = hist[hist.index <= ts].sort_index()
            if len(hist) < LOOKBACK_20D + 1:
                continue
            ret = float(hist["close"].iloc[-1]) / float(hist["close"].iloc[-LOOKBACK_20D - 1]) - 1
            returns_20d[code] = ret

        if not returns_20d:
            return []

        threshold = float(np.percentile(list(returns_20d.values()), TOP_PERCENTILE))

        # ── 逐股检查触发条件 ────────────────────────────────────────
        today = daily_bars[
            (daily_bars.index == ts) & (daily_bars["code"].isin(candidates))
        ]
        results = []

        for _, row in today.iterrows():
            code = row["code"]
            if code not in returns_20d:
                continue

            # 条件1：近20日涨幅前20%（截面排名）
            if returns_20d[code] < threshold:
                continue

            hist = daily_bars[daily_bars["code"] == code]
            hist = hist[hist.index <= ts].sort_index()
            close = float(row["close"])

            # 条件2：近3日回调 -2% ~ -6%
            if len(hist) < LOOKBACK_3D + 1:
                continue
            close_3d_ago = float(hist["close"].iloc[-LOOKBACK_3D - 1])
            pullback = close / close_3d_ago - 1
            if not (PULLBACK_MIN <= pullback <= PULLBACK_MAX):
                continue

            # 条件4：收盘价 > MA60（先检查，确保后续均量窗口有足够数据）
            if len(hist) < MA60_PERIOD + 1:
                continue
            ma60 = float(hist["close"].rolling(MA60_PERIOD).mean().iloc[-1])
            if pd.isna(ma60) or close <= ma60:
                continue

            # 条件3：回调日均量 < 上涨日均量
            vol_pullback = float(hist["volume"].iloc[-LOOKBACK_3D:].mean())
            hist_20 = hist.iloc[-(LOOKBACK_20D + 1):]
            daily_ret = hist_20["close"].pct_change()
            up_vol = hist_20["volume"][daily_ret > 0]
            if up_vol.empty or vol_pullback >= float(up_vol.mean()):
                continue

            # 条件5：近20日最大回撤 < 15%
            close_window = hist["close"].iloc[-LOOKBACK_20D:]
            max_close = float(close_window.max())
            min_close = float(close_window.min())
            if max_close <= 0:
                continue
            max_dd = 1 - min_close / max_close
            if max_dd >= MAX_DRAWDOWN_THRESH:
                continue

            # 评分
            momentum_score = max(0.0, min(returns_20d[code] / 0.20, 1.0))
            pullback_quality = max(0.0, 1 - abs(pullback + 0.035) / 0.015)
            up_vol_mean = float(up_vol.mean())
            volume_score = max(0.0, 1 - vol_pullback / up_vol_mean)
            score = momentum_score * 0.4 + pullback_quality * 0.35 + volume_score * 0.25

            results.append(SignalResult(
                code=code,
                signal_type="C",
                score=round(min(score, 1.0), 4),
                query_date=query_date,
            ))

        results.sort(key=lambda r: r.score, reverse=True)
        return results
