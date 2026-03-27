# tests/backtest/test_trade_record_fields.py
from datetime import date
from backtest import TradeRecord


def test_trade_record_new_fields_have_defaults():
    """新增字段应有默认值 0.0，不影响现有构造代码。"""
    r = TradeRecord(
        code="sh.600000",
        signal_type="EOD",
        buy_date=date(2022, 1, 4),
        buy_price=10.0,
        sell_date=date(2022, 1, 5),
        sell_price=10.3,
        exit_reason="next_open_exit",
        pnl_ratio=0.03,
    )
    assert r.sell_day_open == 0.0
    assert r.sell_day_high == 0.0
    assert r.intraday_upside == 0.0
    assert r.market_cap_b == 0.0


def test_trade_record_new_fields_can_be_set():
    """新增字段可以显式赋值。"""
    r = TradeRecord(
        code="sh.600000",
        signal_type="EOD",
        buy_date=date(2022, 1, 4),
        buy_price=10.0,
        sell_date=date(2022, 1, 5),
        sell_price=10.3,
        exit_reason="next_open_exit",
        pnl_ratio=0.03,
        sell_day_open=10.3,
        sell_day_high=10.8,
        intraday_upside=0.0485,
        market_cap_b=120.5,
    )
    assert r.sell_day_high == 10.8
    assert abs(r.intraday_upside - 0.0485) < 1e-9
    assert r.market_cap_b == 120.5
