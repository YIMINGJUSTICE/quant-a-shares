# signals/common_filter.py
from datetime import date
from typing import List

import pandas as pd


# 过滤参数常量
TURNOVER_THRESHOLD = 1e8    # 近20日均成交额门槛：1亿元
TURNOVER_LOOKBACK = 20      # 均成交额计算窗口


class CommonFilter:
    """
    公共前置过滤器：返回当日通过所有前置条件的股票代码列表。
    无状态，可多次调用。

    本期有意跳过（TODO，M5 回测前补充）：
    - 距财报披露日 < 7天
    - 节假日前最后一个交易日
    """

    def apply(
        self,
        query_date: date,
        daily_bars: pd.DataFrame,
        market_regime: str,
    ) -> List[str]:
        """
        Args:
            query_date: 查询日期
            daily_bars: 近85日日线数据（长格式），index 为 pd.Timestamp
            market_regime: "NORMAL" / "REDUCED" / "PAUSED"

        Returns:
            当日通过所有前置条件的股票代码列表
        """
        # 条件1：市场环境非 PAUSED
        if market_regime == "PAUSED":
            return []

        ts = pd.Timestamp(query_date)
        today = daily_bars[daily_bars.index == ts].copy()
        if today.empty:
            return []

        # 条件2：未停牌
        today = today[today["is_paused"] == False]
        # 条件3：非 ST / *ST
        today = today[today["is_st"] == False]
        # 条件4：当日任意时段未触及涨停
        # high >= high_limit 代表盘中触板（含触及后打开），均排除
        today = today[today["high"] < today["high_limit"]]

        if today.empty:
            return []

        codes = today["code"].tolist()

        # 条件5：近20日均成交额 ≥ 1亿
        # 取截至 query_date（含）的数据，按 code 分组取最后20行均值
        recent = daily_bars[
            (daily_bars["code"].isin(codes)) & (daily_bars.index <= ts)
        ]
        avg_money = (
            recent.groupby("code")["money"]
            .apply(lambda s: s.iloc[-TURNOVER_LOOKBACK:].mean())
        )
        valid_codes = set(avg_money[avg_money >= TURNOVER_THRESHOLD].index)

        return [c for c in codes if c in valid_codes]
