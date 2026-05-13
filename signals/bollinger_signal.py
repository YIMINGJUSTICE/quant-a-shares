"""
BollingerSignal：布林带下轨触碰买入策略信号。

T 日收盘价 ≤ 布林带下轨（MA20 - 2σ）时，T+1 开盘价买入。

参数（标准，与散户常用一致）：
  N = 20（均线周期）
  K = 2.0（标准差倍数）

  中轨 = 20日收盘均线
  上轨 = 中轨 + 2σ
  下轨 = 中轨 - 2σ

  买入条件：今日收盘价 ≤ 下轨

买入：T+1 开盘价
卖出：持有 5 个交易日后开盘卖出
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import numpy as np
import pandas as pd

from signals import SignalResult


@dataclass
class BollingerSignalResult(SignalResult):
    market_cap_b: float = 0.0
    bb_lower: float = 0.0    # 下轨价格
    bb_middle: float = 0.0   # 中轨价格
    bb_pct: float = 0.0      # 价格在布林带中的位置（≤0 = 触碰下轨）


class BollingerSignal:
    N = 20
    K = 2.0

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0

    def compute(self, query_date: date, daily_bars: pd.DataFrame) -> List[BollingerSignalResult]:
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

        today = self._filter_lower_band(today, daily_bars, query_str)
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
            BollingerSignalResult(
                code=row["code"],
                signal_type="BOLL",
                score=float(row.get("_bb_pct", 0.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                bb_lower=round(float(row.get("_bb_lower", 0.0)), 3),
                bb_middle=round(float(row.get("_bb_middle", 0.0)), 3),
                bb_pct=round(float(row.get("_bb_pct", 0.0)), 2),
            )
            for _, row in today.iterrows()
        ]
        # bb_pct 越低 = 越深入下轨以下 → 排在前面
        return sorted(results, key=lambda r: r.bb_pct)

    def _filter_lower_band(self, today, all_bars, query_str):
        """保留今日收盘价 ≤ 布林带下轨的股票。

        快速路径：使用预计算列 _bb_lower / _bb_middle / _bb_pct。
        慢速路径：逐股计算布林带。
        """
        if all(c in today.columns for c in ("_bb_lower", "_bb_middle", "_bb_pct")):
            mask = (
                today["_bb_lower"].notna() &
                today["close"] <= today["_bb_lower"]
            )
            return today[mask]

        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())
        valid = []
        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < self.N:
                continue
            mid = stock["close"].rolling(self.N, min_periods=self.N).mean()
            std = stock["close"].rolling(self.N, min_periods=self.N).std(ddof=1)
            lower = mid - self.K * std
            if pd.isna(lower.iloc[-1]):
                continue
            close_today = float(stock["close"].iloc[-1])
            lower_today = float(lower.iloc[-1])
            mid_today = float(mid.iloc[-1])
            upper_today = float(mid.iloc[-1] + self.K * std.iloc[-1])
            band_width = upper_today - lower_today
            bb_pct = (close_today - lower_today) / band_width * 100 if band_width > 0 else 0.0
            if close_today <= lower_today:
                row = today[today["code"] == code].copy()
                row["_bb_lower"] = lower_today
                row["_bb_middle"] = mid_today
                row["_bb_pct"] = bb_pct
                valid.append(row)
        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)

    @staticmethod
    def _compute_bollinger(stock):
        mid = stock["close"].rolling(20, min_periods=20).mean()
        std = stock["close"].rolling(20, min_periods=20).std(ddof=1)
        return mid - 2 * std, mid, mid + 2 * std
