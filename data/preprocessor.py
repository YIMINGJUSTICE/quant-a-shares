import pandas as pd
from typing import List


class Preprocessor:
    """
    日线数据预处理器。
    职责：停牌标记、ST标记、涨跌停标记、可交易过滤。
    输入/输出均为标准日线DataFrame schema。
    """

    def mark_suspended(self, df: pd.DataFrame) -> pd.DataFrame:
        """成交量为0的行标记为停牌。"""
        df = df.copy()
        df["is_paused"] = df["volume"] == 0
        return df

    def mark_st(self, df: pd.DataFrame, st_codes: List[str]) -> pd.DataFrame:
        """传入ST股票代码列表，对应行标记is_st=True。"""
        df = df.copy()
        df["is_st"] = df["code"].isin(st_codes)
        return df

    def mark_limit_flags(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据high_limit/low_limit字段标记涨跌停。
        要求DataFrame含high_limit和low_limit列（由聚宽get_extras提供）。
        涨停：当日最高价 >= 涨停价
        跌停：当日最低价 <= 跌停价
        """
        df = df.copy()
        if "high_limit" in df.columns:
            df["is_limit_up"] = df["high"] >= df["high_limit"]
        else:
            df["is_limit_up"] = False

        if "low_limit" in df.columns:
            df["is_limit_down"] = df["low"] <= df["low_limit"]
        else:
            df["is_limit_down"] = False

        return df

    def filter_tradeable(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        过滤掉不可买入的行：
        - 停牌（is_paused=True）
        - ST/*ST（is_st=True）
        - 当日触及涨停（is_limit_up=True，买不进去）
        """
        if df.empty:
            return df

        # 检查必要列是否存在
        required_cols = ["is_paused", "is_st", "is_limit_up"]
        missing = [col for col in required_cols if col not in df.columns]
        if missing:
            raise ValueError(f"filter_tradeable 缺少必要列: {missing}，请先调用 mark_suspended/mark_st/mark_limit_flags")

        mask = (
            (~df["is_paused"]) &
            (~df["is_st"]) &
            (~df["is_limit_up"])
        )
        return df[mask].copy()
