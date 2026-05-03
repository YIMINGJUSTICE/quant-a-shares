"""因子 + 阈值规则 → 二值信号。"""
import operator
from datetime import date
from typing import List

import pandas as pd

from signals import SignalResult

OPS = {
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
    "==": operator.eq,
}


class SignalGenerator:
    """将因子连续值通过阈值规则转换为SignalResult。"""

    def __init__(self, factor_names: list, rules: dict, signal_type: str):
        """
        Args:
            factor_names: 因子列名
            rules: 阈值规则，如 {"kdj_k": {"op": "<", "value": 20}}
            signal_type: 信号类型标签（如 "KDJ"）
        """
        self.factor_names = factor_names
        self.rules = rules
        self.signal_type = signal_type

    def generate(self, factor_values: pd.DataFrame, query_date: str) -> List[SignalResult]:
        """对给定日期应用阈值规则，输出信号列表。

        Args:
            factor_values: MultiIndex(date, code) DataFrame
            query_date: 查询日期，str "YYYY-MM-DD"

        Returns:
            符合所有规则的股票信号列表
        """
        dates_in_index = factor_values.index.get_level_values("date")
        if query_date not in dates_in_index:
            return []

        day_data = factor_values.loc[query_date]

        mask = pd.Series(True, index=day_data.index)
        for col, rule in self.rules.items():
            op_fn = OPS[rule["op"]]
            mask &= op_fn(day_data[col], rule["value"])

        selected = day_data[mask]
        signals = []
        for code in selected.index:
            qd = date.fromisoformat(query_date) if isinstance(query_date, str) else query_date
            signals.append(SignalResult(
                code=code,
                signal_type=self.signal_type,
                score=0.5,
                query_date=qd,
            ))
        return signals
