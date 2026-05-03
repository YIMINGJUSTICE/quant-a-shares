"""回调因子。输出 pullback_pct, volume_shrink_ratio。"""
import pandas as pd
from signals.factors.base import FactorBase


class PullbackFactor(FactorBase):
    """回调买入因子。

    pullback_pct = (近10日最高 - close) / 近10日最高
    volume_shrink_ratio = volume / rolling(volume, 5).mean()
    """

    @property
    def factor_names(self):
        return ["pullback_pct", "volume_shrink_ratio"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            high_10 = grp["high"].rolling(10, min_periods=1).max()
            vol_5 = grp["volume"].rolling(5, min_periods=1).mean()

            pullback = (high_10 - grp["close"]) / high_10.replace(0, float("nan"))
            vol_shrink = grp["volume"] / vol_5.replace(0, float("nan"))

            results.append(pd.DataFrame({
                "date": grp["date"].values, "code": code,
                "pullback_pct": pullback.values,
                "volume_shrink_ratio": vol_shrink.values,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
