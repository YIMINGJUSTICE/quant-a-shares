# tests/risk/test_circuit.py
from risk import Position, Portfolio, RiskState, SizedOrder


def test_imports():
    """验证数据类可以正常导入和实例化。"""
    state = RiskState()
    assert state.weekly_pnl_ratio == 0.0
    assert state.consecutive_losses == 0

    pos = Position(
        code="000001.XSHE",
        cost_price=100.0,
        current_price=98.0,
        quantity=1000,
        days_held=1,
        signal_type="A",
    )
    assert pos.code == "000001.XSHE"
