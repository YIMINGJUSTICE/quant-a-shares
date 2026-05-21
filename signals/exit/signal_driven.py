"""SignalDrivenExit：根据预计算指标列触发的信号驱动出场。

MVP 只实现 check='dif_cross_below_dea'（MACD 死叉）。
未来按需在 should_exit 里加 elif 分支并扩展 SUPPORTED_CHECKS。

设计 spec: docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 5 节
"""
from __future__ import annotations

import pandas as pd

from signals.exit.base import ExitSignal, ExitDecision


class SignalDrivenExit(ExitSignal):
    """基于 today_row 预计算列触发的出场判定器。"""

    SUPPORTED_CHECKS = {"dif_cross_below_dea", "bearish_divergence"}

    def __init__(self, check: str):
        if check not in self.SUPPORTED_CHECKS:
            raise ValueError(
                f"unknown check: {check!r}; supported: {self.SUPPORTED_CHECKS}"
            )
        self.check = check

    def required_columns(self) -> frozenset:
        if self.check == "dif_cross_below_dea":
            return frozenset({"_dif", "_dea", "_dif_prev", "_dea_prev"})
        if self.check == "bearish_divergence":
            return frozenset({"_is_bearish_divergence"})
        return frozenset()

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        if self.check == "dif_cross_below_dea":
            return self._check_dif_cross_below_dea(today_row)
        if self.check == "bearish_divergence":
            return self._check_bearish_divergence(today_row)
        # 未来加新 check 时在此 elif
        return ExitDecision(should_exit=False, reason="")

    def _check_dif_cross_below_dea(self, today_row: pd.Series) -> ExitDecision:
        """MACD 死叉：T-1 日 DIF >= DEA，T 日 DIF < DEA。"""
        d_prev = today_row.get("_dif_prev")
        e_prev = today_row.get("_dea_prev")
        d_now = today_row.get("_dif")
        e_now = today_row.get("_dea")
        if not (pd.notna(d_prev) and pd.notna(e_prev) and pd.notna(d_now) and pd.notna(e_now)):
            return ExitDecision(should_exit=False, reason="")
        if d_prev >= e_prev and d_now < e_now:
            return ExitDecision(
                should_exit=True,
                reason="dif_cross_below_dea",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")

    def _check_bearish_divergence(self, today_row: pd.Series) -> ExitDecision:
        """顶背离：由 pipeline.enrich_macd_divergence 预计算 _is_bearish_divergence 列触发。"""
        flag = today_row.get("_is_bearish_divergence")
        if pd.notna(flag) and bool(flag):
            return ExitDecision(
                should_exit=True,
                reason="bearish_divergence",
                price_basis="next_open",
            )
        return ExitDecision(should_exit=False, reason="")
