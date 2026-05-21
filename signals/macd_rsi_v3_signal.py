# signals/macd_rsi_v3_signal.py
"""场景7：DIF 穿越零轴 + RSI(14) < 30（深度超卖）。

买入条件（5日窗口内）：
  1. DIF 从下方穿越零轴（DIF_prev < 0 且 DIF > 0）
  2. RSI(14) < 30（深度超卖区）

对应小红书文章「场景7」：
  "MACD的DIF线从零轴下方穿越到零轴上方，RSI(14)<30（深度超卖）"
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDRSIv3SignalResult(SignalResult):
    market_cap_b: float = 0.0
    rsi_value: float = 0.0
    dif: float = 0.0


class MACDRSIv3Signal:
    """场景7：DIF 穿越零轴 + RSI(14) < 30 深度超卖。"""

    RSI_LOW = 30.0
    WINDOW = 5

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_RSI_V3"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDRSIv3SignalResult]:
        query_str = query_date.strftime("%Y-%m-%d")

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        today = today[(today["pctChg"] < 9.5) & (today["pctChg"] > -9.5)]
        if today.empty:
            return []

        today = self._filter_resonance(today, daily_bars, query_str)
        if today.empty:
            return []

        today = today[today["turn"] > 0].copy()
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B)
            & (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]
        if today.empty:
            return []

        return [
            MACDRSIv3SignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_rsi_14", 30.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                rsi_value=round(float(row.get("_rsi_14", 30.0)), 2),
                dif=round(float(row.get("_dif", 0.0)), 6),
            )
            for _, row in today.iterrows()
        ]

    def _filter_resonance(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        if "_macd_rsi_v3_entry" in today.columns:
            return today[today["_macd_rsi_v3_entry"] == True]  # noqa: E712

        # 慢速路径
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())
        valid = []

        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < 30:
                continue

            rsi_ser = self._compute_rsi(stock)
            ema12 = stock["close"].ewm(span=12, adjust=False).mean()
            ema26 = stock["close"].ewm(span=26, adjust=False).mean()
            dif = ema12 - ema26

            window = stock.tail(self.WINDOW)
            idx = window.index

            # DIF 从零轴下方穿越到上方
            dif_cross_zero = any(
                dif.shift(1).loc[i] is not None
                and pd.notna(dif.shift(1).loc[i])
                and pd.notna(dif.loc[i])
                and dif.shift(1).loc[i] < 0
                and dif.loc[i] > 0
                for i in idx
                if i in dif.index
            )
            # RSI < 30 深度超卖
            rsi_deep_oversold = any(
                pd.notna(rsi_ser.get(i))
                and rsi_ser.loc[i] < self.RSI_LOW
                for i in idx
                if i in rsi_ser.index
            )

            if dif_cross_zero and rsi_deep_oversold:
                valid.append(today[today["code"] == code])

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)

    @staticmethod
    def _compute_rsi(stock: pd.DataFrame) -> pd.Series:
        import numpy as np
        n = 14
        delta = stock["close"].diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)
        avg_gain = gain.ewm(com=n - 1, min_periods=n, adjust=False).mean()
        avg_loss = loss.ewm(com=n - 1, min_periods=n, adjust=False).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - 100 / (1 + rs)
        rsi = rsi.where(avg_loss > 0, 100.0)
        rsi.iloc[:n - 1] = np.nan
        return rsi
