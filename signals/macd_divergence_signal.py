# signals/macd_divergence_signal.py
"""MACDDivergenceSignal: MACD 底背离入场信号(ep14).

T 日 _is_bullish_divergence == True 的股票视为信号触发,T+1 开盘买入.

依赖 daily_bars 预计算列(由 pipeline.enrich_macd_divergence 注入):
  _is_bullish_divergence  bool

其他过滤完全沿用 MACDSignal:
  - 非周五(避免周末持仓)
  - 非ST、非停牌
  - 非涨跌停(|pctChg| < 9.5)
  - 市值 50-500 亿
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDDivergenceSignalResult(SignalResult):
    market_cap_b: float = 0.0
    dif: float = 0.0


class MACDDivergenceSignal:
    """MACD 底背离信号(无状态,可重复调用)."""

    MARKET_CAP_MIN_B = 50.0
    MARKET_CAP_MAX_B = 500.0
    SIGNAL_TYPE = "MACD_DIV"

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDDivergenceSignalResult]:
        query_str = query_date.strftime("%Y-%m-%d")

        # 非周五(避免周末持仓风险)
        if query_date.weekday() == 4:
            return []

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 基础过滤:非停牌、非ST
        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 不在涨跌停(避免无法以开盘价买入)
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        # 底背离当日(缺列时返回空,允许同 pipeline 跑非背离策略)
        if "_is_bullish_divergence" not in today.columns:
            return []
        today = today[today["_is_bullish_divergence"] == True]  # noqa: E712
        if today.empty:
            return []

        # 市值过滤(50-500 亿)
        today = today[today["turn"] > 0]
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B)
            & (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]
        if today.empty:
            return []

        return [
            MACDDivergenceSignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_dif", 0.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                dif=round(float(row.get("_dif", 0.0)), 6),
            )
            for _, row in today.iterrows()
        ]
