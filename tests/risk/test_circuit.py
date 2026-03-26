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


import pytest
from risk.circuit import CircuitBreaker


@pytest.fixture
def cb():
    return CircuitBreaker()


# ── check() 测试 ───────────────────────────────────────────

def test_check_account_halted_at_boundary(cb):
    """月亏恰好 -10%（含临界值），触发账户级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.10, weekly_pnl_ratio=0.0, consecutive_losses=0)
    allowed, ratio, reason = cb.check(state)
    assert not allowed
    assert ratio == 0.0
    assert reason == "ACCOUNT_HALTED"


def test_check_account_halted_exceeds(cb):
    """月亏超过 -10%，触发账户级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.11)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "ACCOUNT_HALTED"


def test_check_strategy_halted_at_boundary(cb):
    """周亏恰好 -5%（月亏未触发），触发策略级熔断。"""
    state = RiskState(monthly_pnl_ratio=-0.01, weekly_pnl_ratio=-0.05, consecutive_losses=0)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "STRATEGY_HALTED"


def test_check_alert_halted_at_boundary(cb):
    """连续亏损恰好 8 次，触发警报熔断。"""
    state = RiskState(consecutive_losses=8)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "ALERT_HALTED"


def test_check_consecutive_paused_at_boundary(cb):
    """连续亏损恰好 5 次，暂停交易（非最高级别）。"""
    state = RiskState(consecutive_losses=5)
    allowed, _, reason = cb.check(state)
    assert not allowed
    assert reason == "CONSECUTIVE_PAUSED"


def test_check_risk_reduced_at_3(cb):
    """连续亏损恰好 3 次，风险降低至 0.5%，仍允许开仓。"""
    state = RiskState(consecutive_losses=3)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.005)
    assert reason == "RISK_REDUCED"


def test_check_risk_reduced_at_4(cb):
    """连续亏损 4 次（3~4 区间），仍为 RISK_REDUCED。"""
    state = RiskState(consecutive_losses=4)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.005)
    assert reason == "RISK_REDUCED"


def test_check_normal(cb):
    """正常状态（连续亏损 < 3，无熔断），返回 NORMAL。"""
    state = RiskState(monthly_pnl_ratio=0.01, weekly_pnl_ratio=0.02, consecutive_losses=2)
    allowed, ratio, reason = cb.check(state)
    assert allowed
    assert ratio == pytest.approx(0.010)
    assert reason == "NORMAL"
