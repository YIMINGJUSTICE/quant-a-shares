# signals/breakout_signal.py
"""
BreakoutSignal：量价突破续涨策略信号。

T 日收盘后调用 compute()，选出当日突破近20日最高收盘价且放量的股票。

逻辑：
  前20日价格在某区间整理 → 今日量价齐升突破前高
  → 机构资金进场信号 → T+1 趋势延续概率高

与 PullbackSignal/EODSignal 的核心区别：
  不做均值回归，做**动量延续**。
  A 股 2022-2024 散户追涨、机构趋势跟随，突破高点后继续走强比均值回归更稳。

条件执行顺序（尽早排除 + 防除零）：
  4(周五) → 2(停牌) → 3(ST) → 5(pctChg) → 8(turn) → 9(振幅) → 6(量比) → 7(突破前高) → 10(MA) → 1(市值)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class BreakoutSignalResult(SignalResult):
    """BreakoutSignal 的输出，含市值记录。"""
    market_cap_b: float = 0.0


class BreakoutSignal:
    """
    量价突破续涨信号（无状态，可重复调用）。

    今日收盘价突破前20日最高收盘价，同时放量（量比 > 1.5），
    涨幅温和（1%~5%），趋势向上（MA5 > MA10）。

    使用方式：
        signal = BreakoutSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式同 EODSignal。
    预计算加速：smoke_test 向 daily_bars 写入 _vol5、_high20_prev 列后走快速路径。
    """

    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）—— 比 PullbackSignal 更宽，接受小盘突破
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）
    PCTCHG_MIN = 1.0           # 当日最小涨幅（%）：必须是阳线突破
    PCTCHG_MAX = 5.0           # 当日最大涨幅（%）：排除追涨极端日
    VOLUME_RATIO_MIN = 1.5     # 量比下限：放量确认突破
    TURN_MIN = 2.0             # 换手率下限（%）
    TURN_MAX = 8.0             # 换手率上限（%）：过高可能是游资炒作
    AMPLITUDE_MAX = 0.07       # 振幅上限（小数）

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[BreakoutSignalResult]:
        """
        计算 query_date 当日满足全部条件的股票。

        Returns:
            通过全部条件的 BreakoutSignalResult 列表，按 market_cap_b 降序排列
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

        # 条件5：当日涨幅 1%~5%（温和阳线突破）
        today = today[
            (today["pctChg"] >= self.PCTCHG_MIN) &
            (today["pctChg"] < self.PCTCHG_MAX)
        ]
        if today.empty:
            return []

        # 条件8：换手率 2%~8%（有人气但非极端炒作）
        today = today[
            (today["turn"] >= self.TURN_MIN) &
            (today["turn"] <= self.TURN_MAX)
        ]
        if today.empty:
            return []

        # 条件9：振幅 < 7%（排除高波动日）
        today = today[today["preclose"] > 0]
        if today.empty:
            return []
        today = today[
            (today["high"] - today["low"]) / today["preclose"] < self.AMPLITUDE_MAX
        ]
        if today.empty:
            return []

        # 条件6：量比 > 1.5（放量突破）
        today = self._filter_high_volume_ratio(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件7：突破前20日最高收盘价（_high20_prev 为 T 日之前的20日最高值）
        today = self._filter_breakout(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件10：MA5 > MA10（短期趋势向上，至少短线排列）
        today = self._filter_ma_uptrend(today, daily_bars, query_str)
        if today.empty:
            return []

        # 条件1：市值（turn > 0 已由条件8保证）
        today["market_cap_b"] = today["amount"] * 100 / today["turn"] / 1e8
        today = today[
            (today["market_cap_b"] >= self.MARKET_CAP_MIN_B) &
            (today["market_cap_b"] <= self.MARKET_CAP_MAX_B)
        ]

        results = [
            BreakoutSignalResult(
                code=row["code"],
                signal_type="BREAKOUT",
                score=1.0,
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
            )
            for _, row in today.iterrows()
        ]
        return sorted(results, key=lambda r: r.market_cap_b, reverse=True)

    # ── 私有辅助方法 ──────────────────────────────────────────────────

    def _filter_high_volume_ratio(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留量比 > 1.5 的股票（今日成交量 / 近5日均量）。

        快速路径：若 daily_bars 已预计算 _vol5 列，向量化过滤。
        慢速路径：逐股从历史数据计算（单元测试 fallback）。
        """
        if "_vol5" in today.columns:
            mask = (today["_vol5"] > 0) & (
                today["volume"] / today["_vol5"] > self.VOLUME_RATIO_MIN
            )
            return today[mask]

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
            if avg_vol > 0 and row["volume"] / avg_vol > self.VOLUME_RATIO_MIN:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]

    def _filter_breakout(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留今日收盘价突破前20日最高收盘价的股票。

        快速路径：若 daily_bars 已预计算 _high20_prev 列，向量化过滤。
        慢速路径：逐股从历史数据计算（单元测试 fallback）。
        """
        if "_high20_prev" in today.columns:
            mask = today["_high20_prev"].notna() & (today["close"] > today["_high20_prev"])
            return today[mask]

        # 慢速路径（单元测试 fallback）
        codes_in_today = set(today["code"].tolist())
        hist = all_bars[
            all_bars["code"].isin(codes_in_today) &
            (all_bars["date"] < query_str)
        ]
        high20 = (
            hist.sort_values("date")
            .groupby("code")["close"]
            .apply(lambda s: s.tail(20).max())
        )
        today_close = today.set_index("code")["close"]
        valid_codes = [
            code for code in codes_in_today
            if code in high20.index and
               high20[code] > 0 and
               today_close.get(code, 0) > high20[code]
        ]
        return today[today["code"].isin(valid_codes)]

    def _filter_ma_uptrend(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留 MA5 > MA10 > MA20 的股票（完整多头排列）。

        要求完整多头排列而非仅 MA5 > MA10，可过滤掉熊市/震荡中的短暂反弹假突破。

        快速路径：若 daily_bars 已预计算 _ma5/_ma10/_ma20 列，向量化过滤。
        慢速路径：逐股从历史数据计算（单元测试 fallback）。
        """
        if "_ma5" in today.columns and "_ma10" in today.columns and "_ma20" in today.columns:
            mask = (
                today["_ma5"].notna() &
                today["_ma10"].notna() &
                today["_ma20"].notna() &
                (today["_ma5"] > today["_ma10"]) &
                (today["_ma10"] > today["_ma20"])
            )
            return today[mask]

        # 慢速路径（单元测试 fallback）
        hist_with_today = all_bars[all_bars["date"] <= query_str]
        codes_in_today = set(today["code"].tolist())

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
            if ma5 > ma10 > ma20:
                valid_codes.append(code)
        return today[today["code"].isin(valid_codes)]
