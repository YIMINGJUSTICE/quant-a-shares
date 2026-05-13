"""均线交叉因子。"""
import pandas as pd
from signals.factors.base import FactorBase


class MACrossFactor(FactorBase):
    @property
    def factor_names(self):
        return ["ma5", "ma20", "ma5_ma20_ratio"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            ma5 = grp["close"].rolling(5, min_periods=1).mean()
            ma20 = grp["close"].rolling(20, min_periods=1).mean()
            ratio = ma5 / ma20

            results.append(pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "ma5": ma5.values,
                "ma20": ma20.values,
                "ma5_ma20_ratio": ratio.values,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
