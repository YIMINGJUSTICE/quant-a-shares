"""超跌因子。输出 consecutive_drop_count, drop_magnitude。"""
import numpy as np
import pandas as pd
from signals.factors.base import FactorBase


class OversoldFactor(FactorBase):
    """超跌反弹因子。

    consecutive_drop_count: 连续下跌天数（pctChg < 0）
    drop_magnitude: 连续下跌期间的累计跌幅
    """

    @property
    def factor_names(self):
        return ["consecutive_drop_count", "drop_magnitude"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            pct = grp["pctChg"].values

            counts = np.zeros(len(grp))
            magnitudes = np.zeros(len(grp))
            for i in range(len(grp)):
                if pct[i] < 0:
                    counts[i] = (counts[i - 1] + 1) if i > 0 else 1
                    magnitudes[i] = (magnitudes[i - 1] + pct[i]) if i > 0 else pct[i]
                else:
                    counts[i] = 0
                    magnitudes[i] = 0.0

            results.append(pd.DataFrame({
                "date": grp["date"].values, "code": code,
                "consecutive_drop_count": counts,
                "drop_magnitude": magnitudes,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
