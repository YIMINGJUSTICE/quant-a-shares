# tests/backtest/test_portfolio.py
import pytest
import pandas as pd
from datetime import date, time

from backtest import ExitEvent, OpenPosition, TradeRecord, BacktestResult
from backtest.portfolio import PortfolioState
from tests.backtest.conftest import make_sized_order


def test_dataclasses_instantiate():
    evt = ExitEvent(exit_price=97.0, exit_reason="stop_loss", exit_bar_time=time(10, 30))
    assert evt.exit_reason == "stop_loss"

    pos = OpenPosition(
        code="000001.XSHE", signal_type="A",
        buy_date=date(2025, 1, 2), buy_price=100.13,
        shares=1000, peak_price=102.0,
        trailing_activated=False, hold_days=1, status="active",
    )
    assert pos.hold_days == 1

    trade = TradeRecord(
        code="000001.XSHE", signal_type="A",
        buy_date=date(2025, 1, 2), buy_price=100.13,
        sell_date=date(2025, 1, 3), sell_price=103.0,
        exit_reason="trailing", pnl_ratio=0.028,
    )
    assert trade.pnl_ratio == pytest.approx(0.028)

    result = BacktestResult(
        trades=[trade],
        daily_nav=pd.Series({date(2025, 1, 2): 1.0}),
        metrics={"win_rate": 1.0},
        by_signal={"A": {"win_rate": 1.0}},
    )
    assert len(result.trades) == 1


class TestPortfolioState:

    def test_open_position_deducts_cash(self):
        """开仓后现金减少，持仓正确。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        pos = p.open_position(order, buy_price_raw=100.0, buy_cost_rate=0.0013, buy_date=date(2025, 1, 2))

        # actual_price = 100.0 * 1.0013 = 100.13
        # shares = int(100_000 / 100.13 / 100) * 100 = 900
        assert pos.shares == 900
        assert pos.buy_price == pytest.approx(100.13)
        assert p.cash == pytest.approx(1_000_000 - 100.13 * 900)
        assert "000001.XSHE" in p.positions

    def test_close_position_returns_cash(self):
        """平仓后持仓清除，现金回收。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        cash_before = p.cash

        record = p.close_position("000001.XSHE", 103.0, 0.0023, date(2025, 1, 3), "trailing")

        assert "000001.XSHE" not in p.positions
        # actual_sell = 103.0 * (1 - 0.0023) = 102.7631
        assert record.sell_price == pytest.approx(103.0 * 0.9977, rel=1e-4)
        assert p.cash > cash_before  # 盈利后现金增加

    def test_nav_includes_unrealized_pnl(self):
        """nav() 含未实现盈亏，用传入的 current_prices。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        nav = p.nav({"000001.XSHE": 110.0})
        # 900 股 × 110.0 + 剩余现金
        expected = p.cash + 900 * 110.0
        assert nav == pytest.approx(expected)

    def test_increment_hold_days(self):
        """increment_hold_days 正确递增。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        assert p.positions["000001.XSHE"].hold_days == 0
        p.increment_hold_days("000001.XSHE")
        assert p.positions["000001.XSHE"].hold_days == 1

    def test_update_position_state(self):
        """update_position_state 更新追踪状态和跌停标记。"""
        p = PortfolioState(initial_cash=1_000_000)
        order = make_sized_order(code="000001.XSHE", size_yuan=100_000)
        p.open_position(order, 100.0, 0.0013, date(2025, 1, 2))
        p.update_position_state("000001.XSHE", peak_price=105.0, trailing_activated=True, status="limit_down_pending")
        pos = p.positions["000001.XSHE"]
        assert pos.peak_price == 105.0
        assert pos.trailing_activated is True
        assert pos.status == "limit_down_pending"
