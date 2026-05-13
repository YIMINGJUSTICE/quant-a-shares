"""布林带因子。标准参数 MA20 ± 2σ。"""
import pandas as pd
from signals.factors.base import FactorBase


class BollingerFactor(FactorBase):
    N = 20   # 均线周期
    K = 2.0  # 标准差倍数

    @property
    def factor_names(self):
        return ["bb_upper", "bb_middle", "bb_lower", "bb_pct"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            mid = grp["close"].rolling(self.N, min_periods=self.N).mean()
            std = grp["close"].rolling(self.N, min_periods=self.N).std(ddof=1)
            upper = mid + self.K * std
            lower = mid - self.K * std
            band_width = (upper - lower).replace(0, float("nan"))
            bb_pct = (grp["close"] - lower) / band_width * 100

            results.append(pd.DataFrame({
                "date": grp["date"].values, "code": code,
                "bb_upper": upper.values,
                "bb_middle": mid.values,
                "bb_lower": lower.values,
                "bb_pct": bb_pct.values,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
