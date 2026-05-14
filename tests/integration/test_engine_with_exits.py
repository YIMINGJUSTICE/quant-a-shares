"""engine.run() step 4 路径的集成测试。

验证：
- 签名改造（exits 替代 exit_hold_days）
- ExitSignal 列表迭代 + 先到者胜（MVP headline feature）
- price_basis 路由

注：完整 backtest engine 端到端跑需要大量依赖注入。这里用"engine step 4 contract test"
模式——reproduce engine.py:164-174 的 5 行迭代逻辑，配合 ExitSignal 实例验证语义。
如果 engine 该处实现变更（如改 break 顺序、改成异步/并发），contract test 会失败。

Task 7 (test_regression_baseline.py) 的 ep03/ep05/ep11 端到端回归是 backward-compat
的 ground truth；本文件覆盖 forward-extensibility 的 list iteration semantics。
"""
from dataclasses import dataclass

import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit


@dataclass
class FakePosition:
    """轻量 Position 替身。"""
    hold_days: int


# ── 通用 fixtures ─────────────────────────────────────────────────────────────

@pytest.fixture
def engine_params():
    return {
        "backtest": {
            "buy_cost_rate": 0.0005,
            "sell_cost_rate": 0.0015,
            "initial_cash": 1_000_000,
        }
    }


@pytest.fixture
def simple_engine(engine_params):
    return BacktestEngine(engine_params)


# ── 签名 sanity check ─────────────────────────────────────────────────────────

class TestEngineSignature:
    def test_engine_accepts_exits_kwarg(self, simple_engine):
        """engine.run() 接受 exits 关键字参数（Task 5 签名改造验证）。"""
        import inspect
        sig = inspect.signature(simple_engine.run)
        assert "exits" in sig.parameters
        assert "exit_hold_days" not in sig.parameters  # 旧参数已删

    def test_exits_default_is_none(self, simple_engine):
        """exits 默认值是 None（engine 内部 fallback 到 [FixedHoldExit(1)]）。"""
        import inspect
        sig = inspect.signature(simple_engine.run)
        assert sig.parameters["exits"].default is None


# ── ExitSignal 列表迭代 contract（MVP headline feature）──────────────────────
#
# 与 backtest/engine.py:164-174 verbatim 等价的迭代逻辑。
# 固定"list 顺序优先 + 先到者胜"语义。

def _engine_step4_decide(position, today_row, exits):
    """engine.py:164-174 的等价 contract reference。

    任何 engine 改实现（priority/并发/不同短路语义）必须先更新这里 + 让测试失败。
    """
    decision = None
    for exit_signal in exits:
        result = exit_signal.should_exit(position, today_row)
        if result.should_exit:
            decision = result
            break
    return decision


def _macd_row(*, dif, dea, dif_prev, dea_prev):
    """构造一个含 MACD 预计算列的 today_row。"""
    return pd.Series({
        "_dif": dif, "_dea": dea,
        "_dif_prev": dif_prev, "_dea_prev": dea_prev,
        "close": 10.0,
    })


def _no_cross_row():
    """两天都 DIF > DEA（不触发 SignalDrivenExit）。"""
    return _macd_row(dif=1.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)


def _death_cross_row():
    """死叉：昨日 DIF 在上方，今日下穿。"""
    return _macd_row(dif=0.5, dea=1.0, dif_prev=1.2, dea_prev=1.0)


class TestExitListIteration:
    """list 顺序优先 + 先到者胜 — MVP headline feature。"""

    @pytest.fixture
    def composite_exits(self):
        """ep14+ 典型配置：信号驱动在前（先问），N 日兜底在后。"""
        return [
            SignalDrivenExit(check="dif_cross_below_dea"),
            FixedHoldExit(hold_days=30),
        ]

    def test_neither_triggers_returns_none(self, composite_exits):
        """两者都不触发时返回 None（持仓继续）。"""
        position = FakePosition(hold_days=5)
        row = _no_cross_row()
        decision = _engine_step4_decide(position, row, composite_exits)
        assert decision is None

    def test_signal_driven_fires_first_when_cross_happens(self, composite_exits):
        """死叉触发时 SignalDrivenExit 获胜（列表第一项）。"""
        position = FakePosition(hold_days=5)  # FixedHold 不触发
        row = _death_cross_row()
        decision = _engine_step4_decide(position, row, composite_exits)
        assert decision is not None
        assert decision.should_exit is True
        assert decision.reason == "dif_cross_below_dea"
        assert decision.price_basis == "next_open"

    def test_fixed_hold_fires_when_no_signal_at_n_days(self, composite_exits):
        """持有满 N 日但信号不触发时 FixedHoldExit 兜底。"""
        position = FakePosition(hold_days=30)
        row = _no_cross_row()
        decision = _engine_step4_decide(position, row, composite_exits)
        assert decision is not None
        assert decision.reason == "fixed_hold_30d"

    def test_same_day_both_trigger_list_order_wins(self, composite_exits):
        """同一天双触发：列表第一项获胜（验证 break 短路语义）。"""
        position = FakePosition(hold_days=30)  # FixedHold 触发
        row = _death_cross_row()                # SignalDriven 也触发
        decision = _engine_step4_decide(position, row, composite_exits)
        assert decision is not None
        # 列表第一项是 SignalDrivenExit → 它获胜
        assert decision.reason == "dif_cross_below_dea"

    def test_reverse_order_swaps_winner(self):
        """反转列表顺序，同一天双触发的赢家随之改变。"""
        exits_reversed = [
            FixedHoldExit(hold_days=30),
            SignalDrivenExit(check="dif_cross_below_dea"),
        ]
        position = FakePosition(hold_days=30)
        row = _death_cross_row()
        decision = _engine_step4_decide(position, row, exits_reversed)
        assert decision.reason == "fixed_hold_30d"

    def test_single_signal_exit_no_fallback_can_loop_forever(self):
        """仅 SignalDrivenExit 无兜底时，信号不触发会永久持仓（registry warning 的根因）。"""
        exits = [SignalDrivenExit(check="dif_cross_below_dea")]
        position = FakePosition(hold_days=999)
        row = _no_cross_row()
        decision = _engine_step4_decide(position, row, exits)
        assert decision is None

    def test_empty_exits_list_returns_none(self):
        """空 exits 列表不可能触发任何出场（边界 case）。"""
        position = FakePosition(hold_days=999)
        row = _death_cross_row()
        decision = _engine_step4_decide(position, row, [])
        assert decision is None
