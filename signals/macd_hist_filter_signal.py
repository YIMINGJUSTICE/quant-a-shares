# signals/macd_hist_filter_signal.py
"""
MACDHistFilterSignal：MACD「红柱厚度」过滤金叉信号（ep17 / Phase 2 第 5 期）。

设计动机：响应知乎高赞话术「高手看红绿柱，新手才看金叉死叉」+
ep13 评论区 2 赞建议（拦住拦路虎："能不能试试看柱长短"）。

与 MACDSignal 的差异：
  金叉发生时，hist = DIF - DEA 必须超过相对厚度阈值（hist / close >= HIST_PCT_THRESHOLD）。
  这意味着「红柱有一点厚度」——金叉那一刻 DIF 不是微微高于 DEA，而是有可见上穿。
  阈值 0.1% 是宽松版本：过滤纯微弱穿越，但样本量保持充足。

为什么用相对阈值（hist / close）而非绝对阈值（hist 本身）：
  不同价位股票的 DIF 数值天然不可比（10 元股票和 100 元股票的 DIF 差一个数量级），
  必须用 close 归一化才能跨股票统一过滤。

其他过滤完全继承 MACDSignal：
  - 非周五（避免周末持仓风险）
  - 非ST、非停牌
  - 非涨跌停（|pctChg| < 9.5）
  - 市值 50–500 亿

A/B 对照对象：
  ep03 macd          ：裸金叉                         （基准）
  ep13 macd_zeroline ：金叉 + DIF>0（位置过滤）
  ep17 macd_hist_filter：金叉 + 红柱厚度（动能强度过滤）  ← 本期
"""
from __future__ import annotations

import pandas as pd

from signals.macd_signal import MACDSignal


class MACDHistFilterSignal(MACDSignal):
    """MACD 金叉 + 红柱厚度过滤信号。

    买入：T+1 开盘
    卖出：Phase 2 三层出场（-8% 止损 + MACD 死叉信号出场 + 20 日兜底）

    HIST_PCT_THRESHOLD = 0.001 表示金叉当日 (DIF - DEA) / close 必须 >= 0.1%。
    """

    SIGNAL_TYPE = "MACD_HIST"

    # 红柱厚度阈值（相对收盘价百分比）
    # 0.001 = 0.1%（宽松）/ 0.003 = 0.3%（中等）/ 0.005 = 0.5%（严格）
    HIST_PCT_THRESHOLD = 0.001

    def _filter_macd_cross(
        self,
        today: pd.DataFrame,
        all_bars: pd.DataFrame,
        query_str: str,
    ) -> pd.DataFrame:
        """金叉过滤 + 红柱厚度过滤。

        先调用父类的金叉过滤拿到金叉集，再剔除红柱过薄（hist / close < threshold）的股票。
        """
        crossed = super()._filter_macd_cross(today, all_bars, query_str)
        if crossed.empty:
            return crossed

        # 计算红柱厚度：hist = DIF - DEA（金叉当日 DIF > DEA 所以 hist > 0）
        # 归一化为相对收盘价的百分比
        hist = crossed["_dif"] - crossed["_dea"]
        hist_pct = hist / crossed["close"]

        return crossed[hist_pct >= self.HIST_PCT_THRESHOLD]
