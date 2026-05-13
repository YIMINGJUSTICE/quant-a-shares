# signals/macd_zeroline_signal.py
"""
MACDZeroLineSignal：MACD「水上金叉」策略信号（ep12 / Phase 2 第一期）。

与 MACDSignal 的唯一差异：
  金叉发生时 DIF[t] > 0（"零轴以上"金叉）。

其他过滤完全继承 MACDSignal：
  - 非周五（避免周末持仓风险）
  - 非ST、非停牌
  - 非涨跌停（|pctChg| < 9.5）
  - 市值 50–500 亿

设计动机：响应 ep03 评论区最高呼声（4 条独立评论提出"零轴以下金叉无效"），
做最干净的 A/B 对照——同样的卖出规则（持有 N 日），只在买入端加一行
`DIF > 0` 过滤，看胜率/期望收益是否改善。
"""
from __future__ import annotations

import pandas as pd

from signals.macd_signal import MACDSignal


class MACDZeroLineSignal(MACDSignal):
    """水上 MACD 金叉信号（继承 MACDSignal，仅加 DIF>0 过滤）。

    买入：T+1 开盘
    卖出：持有 N 个交易日后开盘（与 ep03 完全一致，保证 A/B 对照公平）
    """

    SIGNAL_TYPE = "MACD_ZERO"

    def _filter_macd_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """金叉过滤 + DIF[t] > 0（水上）过滤。

        先调用父类的金叉过滤拿到金叉集，再剔除 DIF<=0 的"水下金叉"。
        慢速路径（不含预计算列）也会在父类内部计算 _dif，正确传递。
        """
        crossed = super()._filter_macd_cross(today, all_bars, query_str)
        if crossed.empty:
            return crossed
        return crossed[crossed["_dif"] > 0]
