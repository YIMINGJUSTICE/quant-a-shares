import pandas as pd
import numpy as np


class VWAPCalculator:
    """
    VWAP（成交量加权平均价）计算器。
    - 从开盘起累计计算，不是滚动窗口
    - 输入：单只股票的分钟K线DataFrame
    - 输出：附加vwap列的DataFrame
    """

    def compute(self, minute_bars: pd.DataFrame) -> pd.DataFrame:
        """
        计算累计VWAP。

        Args:
            minute_bars: 分钟K线，含money和volume列，index为datetime

        Returns:
            原DataFrame + vwap列
        """
        df = minute_bars.copy()
        cumulative_money = df["money"].cumsum()
        cumulative_volume = df["volume"].cumsum()
        # 防止除以零（停牌或成交量为0的分钟）
        df["vwap"] = cumulative_money / cumulative_volume.replace(0, np.nan)
        df["vwap"] = df["vwap"].ffill()  # 用前值填充零成交量的分钟
        return df

    def price_vs_vwap(self, bars_with_vwap: pd.DataFrame) -> pd.DataFrame:
        """
        计算收盘价相对VWAP的偏离百分比。

        Returns:
            原DataFrame + vwap_deviation列（正数=高于VWAP，负数=低于VWAP）
        """
        if "vwap" not in bars_with_vwap.columns:
            raise ValueError("price_vs_vwap 需要含 vwap 列的 DataFrame，请先调用 compute()")
        df = bars_with_vwap.copy()
        df["vwap_deviation"] = (df["close"] - df["vwap"]) / df["vwap"]
        return df

    def volume_rhythm_ratio(
        self,
        current_bars: pd.DataFrame,
        reference_bars: pd.DataFrame,
    ) -> float:
        """
        计算当前时段成交量与参照时段均量的比值。
        用于判断量能是否异常（>1.1=放量，<0.8=缩量）。

        Args:
            current_bars: 当前时段的分钟K线
            reference_bars: 参照时段的分钟K线（通常是近5日同时段均值）

        Returns:
            ratio: 当前量/参照量，1.0表示正常
        """
        current_volume = current_bars["volume"].sum()
        reference_volume = reference_bars["volume"].sum()
        if reference_volume == 0:
            return 1.0
        return current_volume / reference_volume
