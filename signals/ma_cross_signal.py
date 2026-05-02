# signals/ma_cross_signal.py
"""
MACrossSignal：均线金叉买入策略信号。

T 日收盘后调用 compute()，返回当日发生 MA5 上穿 MA20（金叉）的股票列表。

条件：
  昨日 MA5 <= MA20，今日 MA5 > MA20（上穿）
  非ST、非停牌、涨跌幅不在涨跌停边界
  市值 50-500 亿

买入：T+1 开盘价
卖出：持有 N 个交易日后开盘卖出（通过 --hold-days 指定，默认5日）
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List, Optional

import pandas as pd

from signals import SignalResult


@dataclass
class MACrossSignalResult(SignalResult):
    """MACrossSignal 的输出，含均线差值（今日MA5-MA20，正值表示金叉已在上方）。"""
    market_cap_b: float = 0.0
    ma_gap: float = 0.0   # MA5 - MA20（>0 表示多头排列强度）


class MACrossSignal:
    """
    MA5/MA20 金叉信号（无状态，可重复调用）。

    使用方式：
        signal = MACrossSignal()
        results = signal.compute(query_date, daily_bars)

    快速路径：若 daily_bars 含预计算列 _ma5 / _ma20 / _ma5_prev / _ma20_prev，向量化过滤。
    慢速路径：逐股从历史数据计算均线（单元测试 fallback）。
    """

    MA_FAST = 5
    MA_SLOW = 20

    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACrossSignalResult]:
        """
        计算 query_date 当日满足 MA5 上穿 MA20 条件的股票。

        Returns:
            通过全部条件的 MACrossSignalResult 列表，按 MA 差值降序
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 取当日截面
        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 基础过滤：非停牌、非ST
        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 不在涨跌停（避免无法以开盘价买入）
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        # 金叉过滤
        today = self._filter_ma_cross(today, daily_bars, query_str)
        if today.empty:
            return []

        # 市值过滤
        today = today[today["turn"] > 0]
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            MACrossSignalResult(
                code=row["code"],
                signal_type="MACROSS",
                score=float(row.get("_ma5", 0.0) - row.get("_ma20", 0.0)),
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                ma_gap=round(float(row.get("_ma5", 0.0) - row.get("_ma20", 0.0)), 4),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.ma_gap, reverse=True)

    # ── 私有辅助 ──────────────────────────────────────────────────────────────

    def _filter_ma_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留昨日 MA5 <= MA20、今日 MA5 > MA20 的股票（金叉）。

        快速路径：使用 _ma5 / _ma20 / _ma5_prev / _ma20_prev 预计算列。
        慢速路径：逐股计算滚动均线。
        """
        if all(c in today.columns for c in ("_ma5", "_ma20", "_ma5_prev", "_ma20_prev")):
            mask = (
                today["_ma5"].notna() &
                today["_ma20"].notna() &
                today["_ma5_prev"].notna() &
                today["_ma20_prev"].notna() &
                (today["_ma5_prev"] <= today["_ma20_prev"]) &  # 昨日 MA5 <= MA20
                (today["_ma5"] > today["_ma20"])               # 今日 MA5 > MA20
            )
            return today[mask]

        # 慢速路径：逐股从历史数据计算
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())

        valid = []
        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < self.MA_SLOW + 2:
                continue
            ma5  = stock["close"].rolling(self.MA_FAST,  min_periods=self.MA_FAST).mean()
            ma20 = stock["close"].rolling(self.MA_SLOW, min_periods=self.MA_SLOW).mean()

            if ma5.isna().iloc[-1] or ma20.isna().iloc[-1]:
                continue
            if ma5.isna().iloc[-2] or ma20.isna().iloc[-2]:
                continue

            ma5_today  = float(ma5.iloc[-1])
            ma20_today = float(ma20.iloc[-1])
            ma5_prev   = float(ma5.iloc[-2])
            ma20_prev  = float(ma20.iloc[-2])

            if ma5_prev <= ma20_prev and ma5_today > ma20_today:
                row = today[today["code"] == code].copy()
                row["_ma5"]  = ma5_today
                row["_ma20"] = ma20_today
                valid.append(row)

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)
