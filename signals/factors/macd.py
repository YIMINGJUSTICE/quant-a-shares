"""MACD指标因子。"""
import pandas as pd
from signals.factors.base import FactorBase


class MACDFactor(FactorBase):
    FAST = 12
    SLOW = 26
    SIGNAL = 9

    @property
    def factor_names(self):
        return ["dif", "dea", "histogram"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            ema_fast = grp["close"].ewm(span=self.FAST, adjust=False).mean()
            ema_slow = grp["close"].ewm(span=self.SLOW, adjust=False).mean()
            dif = ema_fast - ema_slow
            dea = dif.ewm(span=self.SIGNAL, adjust=False).mean()
            histogram = 2 * (dif - dea)

            results.append(pd.DataFrame({
                "date": grp["date"].values,
                "code": code,
                "dif": dif.values,
                "dea": dea.values,
                "histogram": histogram.values,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
