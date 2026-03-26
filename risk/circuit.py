# risk/circuit.py
from typing import Tuple

from risk import RiskState

# 熔断阈值常量
WEEKLY_CIRCUIT = 0.05         # 周回撤触发阈值
MONTHLY_CIRCUIT = 0.10        # 月回撤触发阈值
# 连续亏损触发阈值（从高到低：8→ALERT_HALTED > 5→CONSECUTIVE_PAUSED > 3→RISK_REDUCED）
# 注意：ALERT_LOSS_COUNT(8) 是最高级别熔断（完全禁止开仓），阈值最高，数字更大
ALERT_LOSS_COUNT = 8          # 连续亏损 ≥8 次：ALERT_HALTED（最高级别，完全停止）
PAUSE_LOSS_COUNT = 5          # 连续亏损 ≥5 次：CONSECUTIVE_PAUSED（暂停开仓）
REDUCE_LOSS_COUNT = 3         # 连续亏损 ≥3 次：RISK_REDUCED（降低风险比例）
RISK_RATIO_NORMAL = 0.010     # 正常状态单笔风险比例
RISK_RATIO_REDUCED = 0.005    # 连续亏损 ≥3 次时的降低风险比例

# 优先级由高到低：月熔断(>=10%) > 周熔断(>=5%) > 警报(>=8次) > 暂停(5~7次) > 降仓(3~4次) > 正常


class CircuitBreaker:
    """
    熔断检查器：无状态，输入 RiskState，输出是否允许开仓及有效风险比例。
    优先级由高到低逐级检查，遇到第一个触发条件立即返回。
    """

    def check(self, risk_state: RiskState) -> Tuple[bool, float, str]:
        """
        检查当前风控状态，决定是否允许开仓及有效风险比例。

        Returns:
            (allowed, risk_ratio, reason)
            - allowed:    是否允许开新仓
            - risk_ratio: 有效单笔风险比例（占净值）
            - reason:     状态说明字符串
        """
        if risk_state.monthly_pnl_ratio <= -MONTHLY_CIRCUIT:
            return False, 0.0, "ACCOUNT_HALTED"
        if risk_state.weekly_pnl_ratio <= -WEEKLY_CIRCUIT:
            return False, 0.0, "STRATEGY_HALTED"
        if risk_state.consecutive_losses >= ALERT_LOSS_COUNT:
            return False, 0.0, "ALERT_HALTED"
        if risk_state.consecutive_losses >= PAUSE_LOSS_COUNT:
            return False, 0.0, "CONSECUTIVE_PAUSED"
        if risk_state.consecutive_losses >= REDUCE_LOSS_COUNT:
            return True, RISK_RATIO_REDUCED, "RISK_REDUCED"
        return True, RISK_RATIO_NORMAL, "NORMAL"

    @staticmethod
    def update(
        risk_state: RiskState,
        trade_pnl_ratio: float,
        *,
        week_reset: bool = False,
        month_reset: bool = False,
    ) -> RiskState:
        """
        每笔交易平仓后调用，返回更新后的 RiskState（原对象不修改）。

        Args:
            risk_state:      当前风控状态
            trade_pnl_ratio: 本次交易盈亏 / 净值（正为盈，负为亏，0 计入亏损）
            week_reset:      True 表示新的一周开始，weekly_pnl_ratio 先清零
            month_reset:     True 表示新的一月开始，monthly_pnl_ratio 先清零
                             两个字段独立处理，月初第一个交易日恰为周一时两者同时重置。
        """
        # 确定各字段起始值（week_reset / month_reset 独立处理，互不影响）
        weekly = 0.0 if week_reset else risk_state.weekly_pnl_ratio
        monthly = 0.0 if month_reset else risk_state.monthly_pnl_ratio

        # 累加本次交易盈亏
        weekly += trade_pnl_ratio
        monthly += trade_pnl_ratio

        # 更新连续亏损计数：严格 > 0 才清零，== 0 视为亏损
        if trade_pnl_ratio > 0:
            consecutive = 0
        else:
            consecutive = risk_state.consecutive_losses + 1

        return RiskState(
            weekly_pnl_ratio=weekly,
            monthly_pnl_ratio=monthly,
            consecutive_losses=consecutive,
        )
