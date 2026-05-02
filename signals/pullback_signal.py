# signals/pullback_signal.py
"""
PullbackSignal：缩量回调选股策略信号。

T 日收盘后调用 compute()，选出在上升趋势中发生缩量小幅回调的股票。

逻辑：量比低（主力未主动出货）+ 价格在均线支撑之上小幅回调 → 次日恢复上涨概率较高。
与 EODSignal 的核心区别：买"冷静回调"而非"追热股"，避开主力出货窗口。

条件执行顺序（尽早排除 + 防除零）：
  4(周五) → 2(停牌) → 3(ST) → 5(pctChg) → 7(turn) → 10(振幅) → 6(量比) → 8+9(MA) → 1(市值)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import numpy as np
import pandas as pd

from signals import SignalResult


@dataclass
class PullbackSignalResult(SignalResult):
    """PullbackSignal 的输出，含市值记录。"""
    market_cap_b: float = 0.0


class PullbackSignal:
    """
    缩量回调信号（无状态，可重复调用）。

    在上升趋势（MA5 > MA10 > MA20）中，股价以低于历史均量的成交量
    出现小幅回调（-4% ~ -0.5%），且收盘价仍在 MA20 之上。

    使用方式：
        signal = PullbackSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式同 EODSignal，需包含 query_date 前至少 25 个交易日。
    """

    MARKET_CAP_MIN_B = 100.0  # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0  # 流通市值上限（亿元）
    PCTCHG_MIN = -4.0         # 回调幅度下限（%）：不能崩
    PCTCHG_MAX = -0.5         # 回调幅度上限（%）：必须有回调
    VOLUME_RATIO_MAX = 0.8    # 量比上限：缩量（主力未主动出货）
    TURN_MIN = 0.5            # 换手率下限（%）：要有基础流动性
    TURN_MAX = 5.0            # 换手率上限（%）：不能是被主力打压
    AMPLITUDE_MAX = 0.06      # 振幅上限（小数）：排除大幅震荡

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[PullbackSignalResult]:
        """
        计算 query_date 当日满足全部条件的股票。

        Returns:
            通过全部条件的 PullbackSignalResult 列表，按 market_cap_b 降序排列
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 条件4：非周五
        if query_date.weekday() == 4:
            return []

        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 条件2：非停牌
        today = today[today["tradestatus"] == "1"]
        if today.empty:
            return []

        # 条件3：非ST
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 条件5：回调幅度 -4% ~ -0.5%
        today = today[
            (today["pctChg"] >= self.PCTCHG_MIN) &
            (today["pctChg"] <= self.PCTCHG_MAX)
        ]
        if today.empty:
            return []

        # 条件7：换手率 0.5% ~ 5%（保证基础流动性且非大单打压）
        today = today[
            (today["turn"] >= self.TURN_MIN) &
            (today["turn"] <= self.TURN_MAX)
        ]
        if today.empty:
            return []

        # 条件10：振幅 < 6%（排除高波动日，preclose > 0 防除零）
        today = today[today["preclose"] > 0]
        if today.empty:
            return []
        today = today[
            (today["high"] - today["low"]) / today["preclose"] < self.AMPLITUDE_MAX
        ]
        if today.empty:
            return []

        # 条件6：量比 < 0.8（缩量：今日成交量 < 近5日均量 × 0.8）
        today = self._filter_low_volume_ratio(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件8+9：close > MA20 且 MA5 > MA10 > MA20（上升趋势内回调）
        today = self._filter_ma_conditions(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件1：市值（turn > 0 已由条件7保证）
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            PullbackSignalResult(
                code=row["code"],
                signal_type="PULLBACK",
                score=1.0,
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.market_cap_b, reverse=True)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_low_volume_ratio(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留量比 < 0.8 的股票（今日成交量 / 近5日均量）。

        若 daily_bars 已预计算 _vol5 列，直接向量化过滤（快速路径）。
        否则逐股从历史数据计算（慢速回退路径，仅用于单元测试）。
        """
        if "_vol5" in today.columns:
            mask = (today["_vol5"] > 0) & (
                today["volume"] / today["_vol5"] < self.VOLUME_RATIO_MAX
            )
            return today[mask]

        # 慢速路径（单元测试 fallback）
        codes_in_today = set(today["code"].tolist())
        hist = all_bars[
            all_bars["code"].isin(codes_in_today) &
            (all_bars["date"] < query_str)
        ]
        vol5 = (
            hist.sort_values("date")
            .groupby("code")["volume"]
            .apply(lambda s: s.tail(5).mean())
        )
        valid_codes = []
        for _, row in today.iterrows():
            code = row["code"]
            avg_vol = vol5.get(code, 0)
            if avg_vol > 0 and row["volume"] / avg_vol < self.VOLUME_RATIO_MAX:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_ma_conditions(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留 close > MA20 且 MA5 > MA10 > MA20 的股票。

        若 daily_bars 已预计算 _ma5/_ma10/_ma20 列，直接向量化过滤（快速路径）。
        否则逐股从历史数据计算（慢速回退路径，仅用于单元测试）。
        """
        if "_ma5" in today.columns:
            mask = (
                today["_ma5"].notna() &
                today["_ma20"].notna() &
                (today["_ma5"] > today["_ma10"]) &
                (today["_ma10"] > today["_ma20"]) &
                (today["close"] > today["_ma20"])
            )
            return today[mask]

        # 慢速路径（单元测试 fallback）
        hist_with_today = all_bars[all_bars["date"] <= query_str]
        codes_in_today = set(today["code"].tolist())
        today_close = today.set_index("code")["close"]

        price_grouped = (
            hist_with_today[hist_with_today["code"].isin(codes_in_today)]
            .sort_values("date")
            .groupby("code")["close"]
        )

        valid_codes = []
        for code, prices in price_grouped:
            tail = prices.tail(25).to_numpy()
            if len(tail) < 20:
                continue
            ma5 = tail[-5:].mean()
            ma10 = tail[-10:].mean()
            ma20 = tail[-20:].mean()
            close = today_close.get(code, 0.0)
            if ma5 > ma10 > ma20 and close > ma20:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]
