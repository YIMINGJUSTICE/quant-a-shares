"""RSI指标因子。"""
import numpy as np
import pandas as pd
from signals.factors.base import FactorBase


class RSIFactor(FactorBase):
    N = 14  # 标准参数

    @property
    def factor_names(self):
        return ["rsi_14"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            delta = grp["close"].diff()

            gain = delta.clip(lower=0)
            loss = (-delta).clip(lower=0)

            # Wilder平滑（等价于EMA with alpha=1/N）
            avg_gain = gain.ewm(com=self.N - 1, min_periods=self.N, adjust=False).mean()
            avg_loss = loss.ewm(com=self.N - 1, min_periods=self.N, adjust=False).mean()

            rs = avg_gain / avg_loss.replace(0, np.nan)
            rsi = 100 - 100 / (1 + rs)
            # avg_loss==0 时（纯上涨）RSI=100
            rsi = rsi.where(avg_loss > 0, 100.0)
            # 前N-1期数据不足，填NaN
            rsi.iloc[: self.N - 1] = np.nan

            results.append(pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "rsi_14": rsi.values,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
