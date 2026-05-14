"""engine.run() step 4 路径的集成测试。

验证：
- 默认 exits=None → FixedHoldExit(hold_days=1) 兜底
- 自定义 exits=[SignalDrivenExit, FixedHoldExit] 时按顺序问、先到者胜
- 同一天多触发时列表声明顺序裁决
- price_basis="next_open" 走 next_day_open_fn
"""
from datetime import date
from typing import Optional

import pandas as pd
import pytest

from backtest.engine import BacktestEngine
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit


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


# 后续 step 5.2 添加更多 fixture 和测试（如有信号触发的多日数据）
# 这里先放个 sanity check
def test_engine_accepts_exits_kwarg(simple_engine):
    """engine.run() 接受 exits 关键字参数（签名改造验证）。"""
    import inspect
    sig = inspect.signature(simple_engine.run)
    assert "exits" in sig.parameters, "engine.run() 应该有 exits 参数"
    # exit_hold_days 应被删除
    assert "exit_hold_days" not in sig.parameters, "exit_hold_days 应该已删除"


def test_default_exits_is_fixed_hold_1d():
    """exits=None 时应使用 [FixedHoldExit(hold_days=1)]（向后兼容）。"""
    # 这个测试通过查看 engine 内部逻辑或暴露的属性验证
    # 实际验证在 Task 7 回归测试中确认 NAV 一致
    pass  # 占位，正式验证在 Task 7
