# tests/risk/test_position.py
import pytest
from datetime import date

from signals import SignalResult
from risk import Position, Portfolio, SizedOrder
from risk.position import PositionSizer


# ── 测试辅助函数 ────────────────────────────────────────────

def make_signal(code: str, signal_type: str = "A", score: float = 0.8) -> SignalResult:
    return SignalResult(
        code=code,
        signal_type=signal_type,
        score=score,
        query_date=date(2024, 1, 15),
    )


def make_position(
    code: str,
    current_price: float = 100.0,
    quantity: int = 1000,
    signal_type: str = "A",
) -> Position:
    return Position(
        code=code,
        cost_price=current_price,   # 测试中成本价 = 当前价（简化）
        current_price=current_price,
        quantity=quantity,
        days_held=1,
        signal_type=signal_type,
    )


def make_portfolio(
    net_value: float = 1_000_000.0,
    positions: "List[Position] | None" = None,
) -> Portfolio:
    return Portfolio(net_value=net_value, positions=positions or [])


@pytest.fixture
def sizer():
    return PositionSizer()


# ── compute() 测试 ─────────────────────────────────────────

def test_compute_not_allowed(sizer):
    """allowed=False → 直接返回空列表，不计算仓位。"""
    signals = [make_signal("000001.XSHE")]
    portfolio = make_portfolio()
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=False, risk_ratio=0.010)
    assert result == []


def test_compute_paused_regime(sizer):
    """market_regime=PAUSED → 不开新仓，返回空列表。"""
    signals = [make_signal("000001.XSHE")]
    portfolio = make_portfolio()
    result = sizer.compute(signals, portfolio, "PAUSED", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_max_positions_reached(sizer):
    """当前持仓数已达 MAX_POSITIONS(5) → 返回空列表。"""
    positions = [
        make_position(f"00000{i}.XSHE", current_price=100.0, quantity=200)
        for i in range(1, 6)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000099.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_insufficient_capital(sizer):
    """可用资金 < MIN_ORDER_SIZE(10000) → 返回空列表。"""
    # net_value=100_000, NORMAL上限70%=70_000
    # 已持仓市值=65_000 → 可用=5_000 < 10_000
    positions = [make_position("000001.XSHE", current_price=100.0, quantity=650)]
    portfolio = make_portfolio(net_value=100_000, positions=positions)
    signals = [make_signal("000002.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_normal_single_signal(sizer):
    """NORMAL 状态，单信号正常开仓，三重约束取最小值。"""
    # net_value=1_000_000, 2只已持仓各20万市值 → 已用40万
    positions = [
        make_position("000001.XSHE", current_price=100.0, quantity=2000),  # 市值20万
        make_position("000002.XSHE", current_price=100.0, quantity=2000),  # 市值20万
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000003.XSHE", score=0.9)]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    order = result[0]
    assert order.code == "000003.XSHE"
    # 理论仓位：1_000_000 × 1% ÷ 3% = 333_333
    # 单笔上限：1_000_000 × 20% = 200_000
    # 可用资金：700_000 - 400_000 = 300_000
    # 实际：min(333_333, 200_000, 300_000) = 200_000
    assert order.size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_reduced_regime(sizer):
    """REDUCED 状态，总仓位上限为净值 35%（约 350_000）。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE", score=0.9)]
    result = sizer.compute(signals, portfolio, "REDUCED", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 理论：333_333；单笔上限：200_000；可用：350_000
    # 实际：min(333_333, 200_000, 350_000) = 200_000
    assert result[0].size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_multi_signal_sorted_by_score(sizer):
    """多信号按 score 降序分配，高分信号优先获得仓位。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [
        make_signal("000001.XSHE", score=0.5),
        make_signal("000002.XSHE", score=0.9),  # 最高分
        make_signal("000003.XSHE", score=0.7),
    ]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 3
    assert result[0].code == "000002.XSHE"  # 最高分排第一
    assert result[1].code == "000003.XSHE"
    assert result[2].code == "000001.XSHE"
    # 空仓时可用资金充足，单笔上限 200_000 为约束，三笔金额相同
    for order in result:
        assert order.size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_risk_reduced_ratio(sizer):
    """连续亏损 ≥3 次（risk_ratio=0.005），理论仓位约为正常的一半。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.005)

    assert len(result) == 1
    # 理论仓位：1_000_000 × 0.5% ÷ 3% ≈ 166_667
    # 单笔上限：200_000；可用：700_000
    # 实际：166_667
    assert result[0].size_yuan == pytest.approx(1_000_000 * 0.005 / 0.03, rel=1e-6)


def test_compute_single_position_cap(sizer):
    """单笔上限 20% 约束生效（理论仓位 > 20%，可用资金充足）。"""
    portfolio = make_portfolio(net_value=1_000_000)  # 空仓
    signals = [make_signal("000001.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 理论=333_333 > 单笔上限=200_000，约束生效
    assert result[0].size_yuan == pytest.approx(200_000, rel=1e-6)


def test_compute_available_capital_cap(sizer):
    """可用资金约束生效（已持仓较多，可用资金 < 理论仓位 < 单笔上限）。"""
    # net_value=1_000_000, 4只各16万市值=64万 → 可用=700_000-640_000=60_000
    positions = [
        make_position(f"00000{i}.XSHE", current_price=100.0, quantity=1600)
        for i in range(1, 5)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    signals = [make_signal("000099.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    # 三者大小：60_000(可用) < 200_000(单笔上限) < 333_333(理论)，可用资金最小，约束生效
    assert result[0].size_yuan == pytest.approx(60_000, rel=1e-6)


def test_compute_zero_available_capital(sizer):
    """持仓市值已达到仓位上限，可用资金为 0 → 返回空列表。"""
    # net_value=100_000, NORMAL上限70%=70_000, 持仓市值恰好=70_000
    positions = [make_position("000001.XSHE", current_price=100.0, quantity=700)]
    portfolio = make_portfolio(net_value=100_000, positions=positions)
    signals = [make_signal("000002.XSHE")]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)
    assert result == []


def test_compute_invalid_regime_raises(sizer):
    """传入未知 market_regime → 抛出 ValueError。"""
    portfolio = make_portfolio()
    signals = [make_signal("000001.XSHE")]
    with pytest.raises(ValueError, match="未知 market_regime"):
        sizer.compute(signals, portfolio, "INVALID", allowed=True, risk_ratio=0.010)


def test_compute_fills_to_max_positions(sizer):
    """已持仓4只时，最多再开1只新仓，后续信号均被丢弃。"""
    # 4只已持仓，每只1000元市值（极小，不影响可用资金）
    positions = [
        make_position(f"00000{i}.XSHE", current_price=10.0, quantity=100)
        for i in range(1, 5)
    ]
    portfolio = make_portfolio(net_value=1_000_000, positions=positions)
    # 6个信号，只能开1只（持仓数 4+1=5 即满 MAX_POSITIONS）
    signals = [make_signal(f"0000{90 + i:02d}.XSHE", score=0.9 - i * 0.1) for i in range(6)]
    result = sizer.compute(signals, portfolio, "NORMAL", allowed=True, risk_ratio=0.010)

    assert len(result) == 1
    assert result[0].code == "000090.XSHE"  # 最高分（score=0.9）优先
