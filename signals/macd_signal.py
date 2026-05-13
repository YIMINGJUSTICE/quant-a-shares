# signals/macd_signal.py
"""
MACDSignal：MACD 金叉买入策略信号。

T 日收盘后调用 compute()，返回当日发生 DIF 上穿 DEA（金叉）的股票列表。

MACD 参数（标准参数，与散户常用一致）：
  EMA_FAST  = 12
  EMA_SLOW  = 26
  EMA_SIGNAL= 9
  DIF = EMA12 - EMA26
  DEA = DIF 的 9 日 EMA
  金叉条件：昨日 DIF <= DEA，今日 DIF > DEA

买入：T+1 开盘价
卖出：持有 N 个交易日后开盘卖出（默认5日，通过 publish.py --hold-days 5 指定）
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult


@dataclass
class MACDSignalResult(SignalResult):
    """MACDSignal 的输出，含市值与金叉时的 DIF 值。"""
    market_cap_b: float = 0.0
    dif: float = 0.0   # 金叉当日 DIF（正值 = 零轴以上金叉，负值 = 零轴以下金叉）


class MACDSignal:
    """
    MACD 金叉信号（无状态，可重复调用）。

    使用方式：
        signal = MACDSignal()
        results = signal.compute(query_date, daily_bars)

    daily_bars 格式同 EODSignal。
    需包含 query_date 当日及之前至少 60 个交易日的数据（EMA26 稳定所需）。

    快速路径：若 daily_bars 含预计算列 _dif / _dea / _dif_prev / _dea_prev，向量化过滤。
    慢速路径：逐股从历史数据计算 EMA（单元测试 fallback）。
    """

    EMA_FAST   = 12
    EMA_SLOW   = 26
    EMA_SIGNAL = 9

    MARKET_CAP_MIN_B = 50.0    # 流通市值下限（亿元）
    MARKET_CAP_MAX_B = 500.0   # 流通市值上限（亿元）

    SIGNAL_TYPE = "MACD"       # 子类可覆盖（如 MACDZeroLineSignal -> "MACD_ZERO"）

    def compute(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
    ) -> List[MACDSignalResult]:
        """
        计算 query_date 当日满足 MACD 金叉条件的股票。

        Returns:
            通过全部条件的 MACDSignalResult 列表，按 dif 降序（零轴以上金叉优先）
        """
        query_str = query_date.strftime("%Y-%m-%d")

        # 条件：非周五（避免周末持仓风险）
        if query_date.weekday() == 4:
            return []

        # 取当日截面
        today = daily_bars[daily_bars["date"] == query_str].copy()
        if today.empty:
            return []

        # 基础过滤：非停牌、非ST
        today = today[today["tradestatus"] == "1"]
        today = today[today["isST"] == "0"]
        if today.empty:
            return []

        # 不在涨停/跌停（避免无法以开盘价买入）
        today = today[today["pctChg"] < 9.5]
        today = today[today["pctChg"] > -9.5]
        if today.empty:
            return []

        # 金叉过滤
        today = self._filter_macd_cross(today, daily_bars, query_str)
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
            MACDSignalResult(
                code=row["code"],
                signal_type=self.SIGNAL_TYPE,
                score=float(row.get("_dif", 0.0)),   # DIF 越大越强
                query_date=query_date,
                market_cap_b=round(float(row["market_cap_b"]), 2),
                dif=round(float(row.get("_dif", 0.0)), 6),
            )
            for _, row in today.iterrows()
        ]
        # DIF > 0（零轴以上金叉）排在前面，DIF < 0 排后
        return sorted(results, key=lambda r: r.dif, reverse=True)

    # ── 私有辅助 ──────────────────────────────────────────────────────────────

    def _filter_macd_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """保留昨日 DIF <= DEA、今日 DIF > DEA 的股票（金叉）。

        快速路径：使用 _dif / _dea / _dif_prev / _dea_prev 预计算列。
        慢速路径：逐股计算 EMA。
        """
        if all(c in today.columns for c in ("_dif", "_dea", "_dif_prev", "_dea_prev")):
            mask = (
                today["_dif"].notna() &
                today["_dea"].notna() &
                today["_dif_prev"].notna() &
                today["_dea_prev"].notna() &
                (today["_dif_prev"] <= today["_dea_prev"]) &  # 昨日 DIF <= DEA
                (today["_dif"] > today["_dea"])               # 今日 DIF > DEA
            )
            return today[mask]

        # 慢速路径：逐股从历史数据计算
        hist = all_bars[all_bars["date"] <= query_str].copy()
        codes = set(today["code"].tolist())

        valid = []
        for code in codes:
            stock = hist[hist["code"] == code].sort_values("date")
            if len(stock) < self.EMA_SLOW + self.EMA_SIGNAL + 2:
                continue
            dif_series = (
                stock["close"].ewm(span=self.EMA_FAST, adjust=False).mean()
                - stock["close"].ewm(span=self.EMA_SLOW, adjust=False).mean()
            )
            dea_series = dif_series.ewm(span=self.EMA_SIGNAL, adjust=False).mean()

            if len(dif_series) < 2:
                continue
            dif_today = float(dif_series.iloc[-1])
            dea_today = float(dea_series.iloc[-1])
            dif_prev  = float(dif_series.iloc[-2])
            dea_prev  = float(dea_series.iloc[-2])

            if dif_prev <= dea_prev and dif_today > dea_today:
                row = today[today["code"] == code].copy()
                row["_dif"] = dif_today
                valid.append(row)

        return pd.concat(valid) if valid else pd.DataFrame(columns=today.columns)
