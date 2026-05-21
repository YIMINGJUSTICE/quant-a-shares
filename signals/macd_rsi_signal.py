# signals/macd_rsi_signal.py
"""MACDRSISignal：MACD+RSI 共振买入策略信号（ep16）。

买入条件（T+1 开盘买入）：
  1. MACD 绿柱转红柱：histogram（DIF - DEA）从负转正
  2. RSI(14) 进入低位区域（< 35），在近 5 个交易日内

两个信号在 5 个交易日窗口内都出现（顺序不限）。

快速路径：依赖预计算列 _macd_rsi_entry（bool）。
慢速路径：逐股从 daily_bars 推导（单元测试 fallback）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDRSISignalResult(SignalResult):
    market_cap_b: float = 0.0
    rsi_value: float = 0.0
    dif: float = 0.0


class MACDRSISignal:
    """MACD+RSI 共振信号（无状态，可重复调用）。"""

    RSI_LOW = 35.0   # RSI 低位阈值（偏宽松，捕捉超卖边缘+修复初期）
    WINDOW = 5

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_RSI"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDRSISignalResult]:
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
            MACDRSISignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_rsi_14", 35.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                rsi_value=round(float(row.get("_rsi_14", 35.0)), 2),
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
        """快速路径：用 _macd_rsi_entry 预计算列过滤。
        慢速路径：逐股回溯 WINDOW 天检查两个信号是否都出现过。
        """
        if "_macd_rsi_entry" in today.columns:
            return today[today["_macd_rsi_entry"] == True]  # noqa: E712

        # 慢速路径：逐股计算
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())
        valid = []

        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < 30:
                continue

            # RSI(14) 序列
            rsi_ser = self._compute_rsi(stock)
            # MACD histogram
            ema12 = stock["close"].ewm(span=12, adjust=False).mean()
            ema26 = stock["close"].ewm(span=26, adjust=False).mean()
            dif = ema12 - ema26
            dea = dif.ewm(span=9, adjust=False).mean()
            hist_ser = dif - dea
            hist_prev = hist_ser.shift(1)

            window = stock.tail(self.WINDOW)
            idx = window.index

            rsi_low = any(
                pd.notna(rsi_ser.get(i)) and rsi_ser.loc[i] < self.RSI_LOW
                for i in idx
            )
            macd_gtr = any(
                pd.notna(hist_ser.get(i))
                and pd.notna(hist_prev.get(i))
                and hist_prev.loc[i] < 0
                and hist_ser.loc[i] > 0
                for i in idx
            )

            if rsi_low and macd_gtr:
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
