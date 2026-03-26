# backtest/exit_tracker.py
from __future__ import annotations

import datetime as dt
from typing import Optional, Tuple

import pandas as pd

from backtest import ExitEvent, OpenPosition

TIME_HARD_EXIT = dt.time(14, 55)


class ExitTracker:
    """
    分钟级出场模拟器（无状态）。每日调用一次。

    出场优先级（高→低）：
    1. 兜底清仓：hold_days >= hard_exit_hold_days 且 bar_time == 14:55
    2. 止损：close <= buy_price × (1 - stop_loss_rate)
    3. 追踪止盈（激活后）：三条件同时满足
    """

    def simulate_day(
        self,
        position: OpenPosition,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        params: dict,
        is_limit_down: bool = False,
    ) -> Tuple[Optional[ExitEvent], float, bool]:
        """
        模拟当日出场逻辑。

        Returns:
            (ExitEvent 或 None, new_peak_price, new_trailing_activated)
        """
        stop_loss_rate = params["risk"]["stop_loss_pct"]
        trailing_activate_rate = params["exit"]["trailing_activation"]
        trailing_pullback_rate = params["exit"]["trailing_stop_pct"]
        hard_exit_days = params["risk"]["max_holding_days"]

        buy_price = position.buy_price
        peak_price = position.peak_price
        trailing_activated = position.trailing_activated

        for bar_index, (ts, bar) in enumerate(min1_bars.iterrows()):
            bar_time = ts.time()

            # 优先级1：兜底清仓
            if position.hold_days >= hard_exit_days and bar_time == TIME_HARD_EXIT:
                return (
                    ExitEvent(
                        exit_price=float(bar["close"]),
                        exit_reason="hard_exit",
                        exit_bar_time=bar_time,
                    ),
                    peak_price,
                    trailing_activated,
                )

            # 优先级2：止损
            if bar["close"] <= buy_price * (1 - stop_loss_rate):
                return (
                    ExitEvent(
                        exit_price=float(bar["close"]),
                        exit_reason="stop_loss",
                        exit_bar_time=bar_time,
                    ),
                    max(peak_price, float(bar["high"])),
                    trailing_activated,
                )

            # 更新 peak_price（止损未触发后才更新）
            peak_price = max(peak_price, float(bar["high"]))

            # 优先级3：追踪止盈出场（激活后）
            if trailing_activated:
                pullback = (peak_price - float(bar["close"])) / peak_price
                if pullback > trailing_pullback_rate:
                    if self._confirm_trailing_exit(bar, bar_index, min1_bars, min5_bars, params):
                        return (
                            ExitEvent(
                                exit_price=float(bar["close"]),
                                exit_reason="trailing",
                                exit_bar_time=bar_time,
                            ),
                            peak_price,
                            trailing_activated,
                        )

            # 追踪止盈激活线检查
            if not trailing_activated:
                if bar["close"] >= buy_price * (1 + trailing_activate_rate):
                    trailing_activated = True

        return None, peak_price, trailing_activated

    def _confirm_trailing_exit(
        self,
        bar: pd.Series,
        bar_index: int,
        min1_bars: pd.DataFrame,
        min5_bars: pd.DataFrame,
        params: dict,
    ) -> bool:
        """
        追踪止盈三条件确认：
        条件1（调用方已判断）：peak 回落 > trailing_stop_pct
        条件2：close < 最新已收盘5分钟K线的MA5
        条件3：当前1分钟量 > 近N根均量 × volume_confirm_ratio
        """
        volume_lookback = params["exit"].get("volume_lookback", 5)
        volume_confirm_ratio = params["exit"].get("volume_confirm_ratio", 1.0)
        bar_time = bar.name.time()

        # 条件2：close < MA5（取截至当前时刻的最新5分钟K线的MA5）
        relevant_5min = min5_bars[min5_bars.index.time <= bar_time]
        if relevant_5min.empty:
            return False
        n5 = len(relevant_5min)
        ma5 = float(relevant_5min["close"].iloc[max(0, n5 - 5):].mean())
        if float(bar["close"]) >= ma5:
            return False

        # 条件3：当前量 > 近N根均量 × confirm_ratio
        start_vol = max(0, bar_index - volume_lookback)
        recent_vols = min1_bars["volume"].iloc[start_vol:bar_index]
        if len(recent_vols) == 0:
            return True  # 无历史量，视为满足
        avg_vol = float(recent_vols.mean())
        if float(bar["volume"]) <= avg_vol * volume_confirm_ratio:
            return False

        return True
