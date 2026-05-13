"""ExitSignal 出场判断器框架（参见 docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md）。"""
from signals.exit.base import ExitSignal, ExitDecision
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit

__all__ = ["ExitSignal", "ExitDecision", "FixedHoldExit", "SignalDrivenExit"]
