"""验证 StrategyConfig 的 exits 字段 + _validate_registry 行为。"""
import warnings

import pytest

from run.strategy_registry import StrategyConfig, _validate_registry
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit
from signals.macd_signal import MACDSignal


def _make_cfg(key="test", exits=None):
    """造一个最简 StrategyConfig 用于校验测试。"""
    return StrategyConfig(
        key=key,
        issue_num=99,
        signal_class=MACDSignal,
        cap_min_b=50.0, cap_max_b=500.0,
        signal_type="TEST",
        strategy_name="test",
        strategy_conditions="",
        passed=False,
        insight="",
        cover_description="",
        post_title="testpostsdftitlex2",  # 18字（>=12 且 <=22）
        exits=exits or [],
    )


def test_empty_exits_passes():
    """exits 为空（CLI fallback）应通过校验。"""
    _validate_registry({"test": _make_cfg()})


def test_valid_exits_passes():
    """有效 ExitSignal 实例列表应通过。"""
    _validate_registry({
        "test": _make_cfg(exits=[
            SignalDrivenExit("dif_cross_below_dea"),
            FixedHoldExit(30),
        ])
    })


def test_non_exit_signal_in_list_raises():
    """exits 含非 ExitSignal 对象应 raise。"""
    with pytest.raises(ValueError, match="非 ExitSignal 实例"):
        _validate_registry({"test": _make_cfg(exits=["not_a_signal"])})


def test_signal_only_no_fixed_hold_warns():
    """仅 SignalDrivenExit 无兜底应 warning（不 raise）。"""
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        _validate_registry({
            "test": _make_cfg(exits=[SignalDrivenExit("dif_cross_below_dea")])
        })
        assert any("FixedHoldExit 兜底" in str(x.message) for x in w)
