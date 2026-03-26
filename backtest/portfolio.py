# backtest/portfolio.py
from __future__ import annotations

from datetime import date
from typing import Dict

from backtest import OpenPosition, TradeRecord
from risk import SizedOrder


class PortfolioState:
    """
    账户状态机：管理现金和持仓，无出场/信号逻辑。
    所有传入价格均为 raw price（未含成本），成本率在此处嵌入。
    """

    def __init__(self, initial_cash: float) -> None:
        self._cash: float = initial_cash
        self._positions: Dict[str, OpenPosition] = {}

    @property
    def cash(self) -> float:
        return self._cash

    @property
    def positions(self) -> Dict[str, OpenPosition]:
        return self._positions

    def open_position(
        self,
        order: SizedOrder,
        buy_price_raw: float,
        buy_cost_rate: float,
        buy_date: date,
    ) -> OpenPosition:
        """
        建仓。actual_buy_price = buy_price_raw × (1 + buy_cost_rate)。
        股数按整手（100股）向下取整，扣除对应现金。
        """
        actual_price = buy_price_raw * (1 + buy_cost_rate)
        shares = int(order.size_yuan / actual_price / 100) * 100
        if shares <= 0:
            raise ValueError(
                f"仓位太小，无法建仓: code={order.code}, size_yuan={order.size_yuan}, "
                f"price={actual_price:.2f}"
            )
        self._cash -= actual_price * shares
        pos = OpenPosition(
            code=order.code,
            signal_type=order.signal_type,
            buy_date=buy_date,
            buy_price=actual_price,
            shares=shares,
            peak_price=actual_price,
            trailing_activated=False,
            hold_days=0,
            status="active",
        )
        self._positions[order.code] = pos
        return pos

    def close_position(
        self,
        code: str,
        sell_price_raw: float,
        sell_cost_rate: float,
        sell_date: date,
        exit_reason: str,
    ) -> TradeRecord:
        """
        平仓。actual_sell_price = sell_price_raw × (1 - sell_cost_rate)。
        回收现金，返回 TradeRecord。
        """
        pos = self._positions.pop(code)
        actual_sell = sell_price_raw * (1 - sell_cost_rate)
        self._cash += actual_sell * pos.shares
        pnl = (actual_sell - pos.buy_price) / pos.buy_price
        return TradeRecord(
            code=code,
            signal_type=pos.signal_type,
            buy_date=pos.buy_date,
            buy_price=pos.buy_price,
            sell_date=sell_date,
            sell_price=actual_sell,
            exit_reason=exit_reason,
            pnl_ratio=pnl,
        )

    def increment_hold_days(self, code: str) -> None:
        """每日主循环步骤2（simulate_day 前）递增持仓天数。"""
        self._positions[code].hold_days += 1

    def update_position_state(
        self,
        code: str,
        peak_price: float,
        trailing_activated: bool,
        status: str,
    ) -> None:
        """每日主循环步骤5结束后，更新追踪止盈状态和跌停标记（不含 hold_days）。"""
        pos = self._positions[code]
        pos.peak_price = peak_price
        pos.trailing_activated = trailing_activated
        pos.status = status

    def nav(self, current_prices: Dict[str, float]) -> float:
        """当前净值 = 现金 + Σ(持仓数 × 当前价格)。"""
        holdings = sum(
            pos.shares * current_prices.get(pos.code, pos.buy_price)
            for pos in self._positions.values()
        )
        return self._cash + holdings
