# signals/macd_rsi_v2_signal.py
"""场景8：零轴上方金叉 + RSI(14) 从低位突破40。

买入条件（5日窗口内）：
  1. MACD 零轴上方金叉：DIF > 0 且 DIF 从下方穿越 DEA
  2. RSI(14) 在窗口内曾从 <40 向上突破 40（进入 40-60 区间）

对应小红书文章「场景8」：
  "MACD在零轴上方形成金叉，RSI(14)从40-60区间向上突破"
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDRSIv2SignalResult(SignalResult):
    market_cap_b: float = 0.0
    rsi_value: float = 0.0
    dif: float = 0.0


class MACDRSIv2Signal:
    """场景8：MACD 零轴上方金叉 + RSI 从低位突破40。"""

    WINDOW = 5

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_RSI_V2"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDRSIv2SignalResult]:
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
            MACDRSIv2SignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_rsi_14", 40.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                rsi_value=round(float(row.get("_rsi_14", 40.0)), 2),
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
        if "_macd_rsi_v2_entry" in today.columns:
            return today[today["_macd_rsi_v2_entry"] == True]  # noqa: E712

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
            dea = dif.ewm(span=9, adjust=False).mean()

            window = stock.tail(self.WINDOW)
            idx = window.index

            # 零轴上方金叉：DIF>0 且 DIF 从下穿过 DEA
            golden_cross_above_zero = any(
                dif.shift(1).loc[i] <= dea.shift(1).loc[i]
                and dif.loc[i] > dea.loc[i]
                and dif.loc[i] > 0
                for i in idx
                if pd.notna(dif.get(i)) and pd.notna(dea.get(i))
            )
            # RSI 从 <40 突破到 >=40
            rsi_break_40 = any(
                pd.notna(rsi_ser.get(i))
                and pd.notna(rsi_ser.shift(1).get(i))
                and rsi_ser.shift(1).loc[i] < 40
                and rsi_ser.loc[i] >= 40
                for i in idx
            )

            if golden_cross_above_zero and rsi_break_40:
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
