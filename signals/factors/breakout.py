"""突破因子：衡量价格突破近期高点程度及成交量放大倍数。"""
import pandas as pd
from signals.factors.base import FactorBase


class BreakoutFactor(FactorBase):

    @property
    def factor_names(self) -> list[str]:
        return ["high_20d_ratio", "volume_ratio"]

    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            high_20d = grp["high"].rolling(20, min_periods=1).max()
            vol_20d = grp["volume"].rolling(20, min_periods=1).mean()

            results.append(pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "high_20d_ratio": grp["close"] / high_20d,
                "volume_ratio": grp["volume"] / vol_20d,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
