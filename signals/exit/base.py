"""ExitSignal 抽象基类 + ExitDecision 数据类。

设计原则：
- 无状态判断器：所有内部状态（peak_price/hold_days 等）写入 Position 对象
- ExitSignal 实例可被多个 Position 复用（线程安全 / 测试简单）
- 子类必须实现 should_exit(position, today_row) -> ExitDecision

详细设计：docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 4 节
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd


@dataclass
class ExitDecision:
    """出场决策。should_exit=True 时按 price_basis 决定卖出价格。"""
    should_exit: bool
    reason: str                       # 写入 trade.exit_reason 字段
    price_basis: str = "next_open"    # MVP 固定 "next_open"；预留 "today_close"


class ExitSignal(ABC):
    """无状态出场判断器。

    子类约定：
    - 不允许持有任何与 Position 绑定的状态
    - 仅读 today_row 的字段，不能访问历史数据或 engine 上下文
    - 不变量违反时 should_exit 必须 fail-fast (raise ValueError) 而非静默返回 False
    """

    @abstractmethod
    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        """判断是否应在 T+1 开盘卖出。

        Args:
            position: 持仓对象（含 code/buy_price/hold_days/buy_date 等）
            today_row: T 日 daily_bars 截面行（含预计算列 _dif/_dea/_dif_prev/_dea_prev）

        Returns:
            ExitDecision(should_exit, reason, price_basis)
        """
        ...
