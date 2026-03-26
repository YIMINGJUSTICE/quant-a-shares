# risk/position.py
from typing import List

from signals import SignalResult
from risk import Portfolio, SizedOrder

# 仓位参数常量
MAX_POSITIONS = 5                  # 最大同时持仓数
POSITION_LIMIT_NORMAL = 0.70       # NORMAL 状态总仓位上限（占净值）
POSITION_LIMIT_REDUCED = 0.35      # REDUCED 状态总仓位上限（占净值）
SINGLE_POSITION_MAX = 0.20         # 单笔仓位上限（占净值）
STOP_LOSS_RATIO = 0.03             # 止损幅度（用于理论仓位计算：净值×风险比÷止损幅）
MIN_ORDER_SIZE = 10_000            # 最小开仓金额（元），低于此直接跳过


class PositionSizer:
    """
    仓位计算器：无状态，给信号列表计算实际仓位，返回带仓位的订单列表。
    调用方须先通过 CircuitBreaker.check() 获得 allowed 和 risk_ratio 再调用本方法。
    """

    def compute(
        self,
        signals: List[SignalResult],
        portfolio: Portfolio,
        market_regime: str,
        allowed: bool,
        risk_ratio: float,
    ) -> List[SizedOrder]:
        """
        给信号列表计算实际仓位，返回可执行的 SizedOrder 列表。

        Args:
            signals:       M3a 输出的信号列表（已通过 CommonFilter）
            portfolio:     当前持仓与净值（Position.current_price 须由 M5 填入）
            market_regime: "NORMAL" / "REDUCED" / "PAUSED"
            allowed:       CircuitBreaker.check() 返回的 allowed
            risk_ratio:    CircuitBreaker.check() 返回的 risk_ratio

        Returns:
            按 score 降序排列的 SizedOrder 列表（仅包含实际可开仓的信号）
        """
        if not allowed:
            return []

        if market_regime == "PAUSED":
            return []
        if market_regime not in ("NORMAL", "REDUCED"):
            raise ValueError(f"未知 market_regime: {market_regime!r}，期望 NORMAL / REDUCED / PAUSED")

        net_value = portfolio.net_value
        pos_count = len(portfolio.positions)

        if pos_count >= MAX_POSITIONS:
            return []

        # 确定总仓位上限
        if market_regime == "NORMAL":
            position_limit = net_value * POSITION_LIMIT_NORMAL
        else:  # REDUCED
            position_limit = net_value * POSITION_LIMIT_REDUCED

        # 当前持仓市值（使用当日收盘价）
        holding_value = sum(p.current_price * p.quantity for p in portfolio.positions)
        available = position_limit - holding_value

        if available <= 0:
            return []

        # 按 score 降序排列信号
        sorted_signals = sorted(signals, key=lambda s: s.score, reverse=True)

        # 理论仓位与单笔上限（在循环外计算，每笔信号相同）
        theoretical = net_value * risk_ratio / STOP_LOSS_RATIO
        single_cap = net_value * SINGLE_POSITION_MAX

        orders: List[SizedOrder] = []

        for signal in sorted_signals:
            if pos_count >= MAX_POSITIONS:
                break

            size = min(theoretical, single_cap, available)

            if size < MIN_ORDER_SIZE:
                # available 单调递减，三者中仅 available 变化；
                # 一旦 size < MIN_ORDER_SIZE，后续可用资金只会更少，直接退出
                break

            orders.append(SizedOrder(
                code=signal.code,
                signal_type=signal.signal_type,
                score=signal.score,
                size_yuan=size,
            ))
            available -= size
            pos_count += 1

        return orders
