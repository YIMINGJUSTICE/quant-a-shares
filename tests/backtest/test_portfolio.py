# tests/backtest/test_portfolio.py
import pytest
import pandas as pd
from datetime import date, time

from backtest import ExitEvent, OpenPosition, TradeRecord, BacktestResult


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
