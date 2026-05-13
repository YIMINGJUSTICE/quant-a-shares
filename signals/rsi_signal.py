"""
RSISignal：RSI超卖反弹买入策略信号。

T 日收盘后调用 compute()，返回当日满足 RSI 从超卖区（<30）向上突破的股票列表。

RSI 参数（标准参数14日）：
  N = 14

  RSI 超卖突破条件：
    1. 昨日 RSI < 30（超卖区）
    2. 今日 RSI >= 30（向上突破超卖线）

买入：T+1 开盘价
卖出：持有 N 个交易日后开盘卖出（默认5日），或 RSI >= 70 时提前卖出
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class RSISignalResult(SignalResult):
    """RSISignal 的输出，含 RSI 值。"""
    market_cap_b: float = 0.0
    rsi_value: float = 0.0      # 突破当日 RSI 值
    rsi_prev: float = 0.0       # 昨日 RSI 值（确认来自超卖区）


class RSISignal:
    """
    RSI 超卖突破信号（无状态，可重复调用）。

    使用方式：
        signal = RSISignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 需包含 query_date 当日及之前至少 20 个交易日的数据。

    快速路径：若 daily_bars 含预计算列 _rsi_14 / _rsi_14_prev，向量化过滤。
    慢速路径：逐股从历史数据计算 RSI。
    """

    N = 14                       # RSI 周期
    RSI_OVERSOLD = 30.0          # 超卖阈值
    RSI_OVERBOUGHT = 70.0        # 超买阈值（可选止盈）

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[RSISignalResult]:
        query_str = query_date.strftime("%Y-%m-%d")

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        today = self._filter_rsi_cross(today, daily_bars, query_str)
        if today.empty:
            return []

        today = today[today["turn"] > 0]
        if today.empty:
            return []
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            RSISignalResult(
                code=row["code"],
                signal_type="RSI",
                score=float(row.get("_rsi_14", 30.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                rsi_value=round(float(row.get("_rsi_14", 30.0)), 2),
                rsi_prev=round(float(row.get("_rsi_14_prev", 25.0)), 2),
            )
            for _, row in today.iterrows()
        ]
        # RSI 越低 = 越超卖 → 排在前面
        return sorted(results, key=lambda r: r.rsi_value)

    # ── 私有辅助 ──────────────────────────────────────────────────────────────

    def _filter_rsi_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留昨日 RSI < 30、今日 RSI >= 30 的股票（超卖区向上突破）。

        快速路径：使用预计算列 _rsi_14 / _rsi_14_prev。
        慢速路径：逐股计算 RSI。
        """
        if "_rsi_14" in today.columns and "_rsi_14_prev" in today.columns:
            mask = (
                today["_rsi_14"].notna() &
                today["_rsi_14_prev"].notna() &
                (today["_rsi_14_prev"] < self.RSI_OVERSOLD) &
                (today["_rsi_14"] >= self.RSI_OVERSOLD)
            )
            return today[mask]

        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())

        valid = []
        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < self.N + 5:
                continue

            rsi_series = self._compute_rsi(stock)
            if len(rsi_series.dropna()) < 2:
                continue

            valid_rsi = rsi_series.dropna()
            rsi_today = float(valid_rsi.iloc[-1])
            rsi_prev = float(valid_rsi.iloc[-2])

            if rsi_prev < self.RSI_OVERSOLD and rsi_today >= self.RSI_OVERSOLD:
                row = today[today["code"] == code].copy()
                row["_rsi_14"] = rsi_today
                row["_rsi_14_prev"] = rsi_prev
                valid.append(row)

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)

    def _compute_rsi(self, stock: pd.DataFrame) -> pd.Series:
        """计算 RSI 序列，返回与 stock 同长的 Series（前 N-1 期为 NaN）。"""
        import numpy as np
        delta = stock["close"].diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)

        avg_gain = gain.ewm(com=self.N - 1, min_periods=self.N, adjust=False).mean()
        avg_loss = loss.ewm(com=self.N - 1, min_periods=self.N, adjust=False).mean()

        rs = avg_gain / avg_loss.replace(0, np.nan)
        rsi = 100 - 100 / (1 + rs)
        rsi = rsi.where(avg_loss > 0, 100.0)
        rsi.iloc[: self.N - 1] = np.nan
        return rsi
