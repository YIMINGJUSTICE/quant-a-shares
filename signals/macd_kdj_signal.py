# signals/macd_kdj_signal.py
"""MACDKDJSignal：MACD+KDJ 双振荡共振买入策略信号（ep15）。

买入条件（T+1 开盘买入）：
  1. KDJ 低位金叉：K < 30 时，K 从下方穿越 D（K_prev <= D_prev，K > D）
  2. MACD 绿柱转红柱：histogram（DIF - DEA）从负转正
  3. 两个信号在 5 个交易日窗口内都出现（顺序不限）

出场由 StrategyConfig.exits 决定（双确认 or 单确认），此信号类只负责入场。

快速路径：依赖预计算列 _macd_kdj_entry（bool）。
慢速路径：逐股从 daily_bars 推导（单元测试 fallback）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDKDJSignalResult(SignalResult):
    market_cap_b: float = 0.0
    kdj_k: float = 0.0
    dif: float = 0.0


class MACDKDJSignal:
    """MACD+KDJ 共振信号（无状态，可重复调用）。"""

    K_OVERSOLD = 30.0
    WINDOW = 5

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_KDJ"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDKDJSignalResult]:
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
            MACDKDJSignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_kdj_k", 50.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                kdj_k=round(float(row.get("_kdj_k", 50.0)), 2),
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
        """快速路径：用 _macd_kdj_entry 预计算列过滤。
        慢速路径：逐股回溯 WINDOW 天检查两个信号是否都出现过。
        """
        if "_macd_kdj_entry" in today.columns:
            return today[today["_macd_kdj_entry"] == True]  # noqa: E712

        # 慢速路径：逐股计算
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())
        valid = []

        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < 30:
                continue

            # KDJ K、D 序列
            k_ser, d_ser = self._compute_kdj(stock)
            # MACD histogram
            ema12 = stock["close"].ewm(span=12, adjust=False).mean()
            ema26 = stock["close"].ewm(span=26, adjust=False).mean()
            dif = ema12 - ema26
            dea = dif.ewm(span=9, adjust=False).mean()
            hist_ser = dif - dea

            window = stock.tail(self.WINDOW)
            idx = window.index

            kdj_cross = any(
                (k_ser.shift(1).loc[i] <= d_ser.shift(1).loc[i])
                and (k_ser.loc[i] > d_ser.loc[i])
                and (k_ser.loc[i] < self.K_OVERSOLD)
                for i in idx
                if pd.notna(k_ser.get(i)) and pd.notna(d_ser.get(i))
            )
            macd_gtr = any(
                hist_ser.shift(1).loc[i] < 0 and hist_ser.loc[i] > 0
                for i in idx
                if pd.notna(hist_ser.get(i))
            )

            if kdj_cross and macd_gtr:
                valid.append(today[today["code"] == code])

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)

    @staticmethod
    def _compute_kdj(stock: pd.DataFrame):
        low9 = stock["low"].rolling(9, min_periods=9).min()
        high9 = stock["high"].rolling(9, min_periods=9).max()
        denom = (high9 - low9).replace(0, float("nan"))
        rsv = (stock["close"] - low9) / denom * 100

        k_vals, d_vals = [], []
        k_prev, d_prev = 50.0, 50.0
        for val in rsv:
            if pd.isna(val):
                k_vals.append(float("nan"))
                d_vals.append(float("nan"))
            else:
                k = 2 / 3 * k_prev + 1 / 3 * val
                d = 2 / 3 * d_prev + 1 / 3 * k
                k_vals.append(k)
                d_vals.append(d)
                k_prev, d_prev = k, d
        return (
            pd.Series(k_vals, index=stock.index),
            pd.Series(d_vals, index=stock.index),
        )
