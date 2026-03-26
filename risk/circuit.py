# risk/circuit.py
from typing import Tuple

from risk import RiskState

# 熔断阈值常量
WEEKLY_CIRCUIT = 0.05         # 周回撤触发阈值
MONTHLY_CIRCUIT = 0.10        # 月回撤触发阈值
ALERT_LOSS_COUNT = 8          # 连续亏损触发警报
PAUSE_LOSS_COUNT = 5          # 连续亏损暂停交易
REDUCE_LOSS_COUNT = 3         # 连续亏损降低风险比例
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
