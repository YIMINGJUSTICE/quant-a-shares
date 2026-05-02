"""KDJ指标因子。"""
import numpy as np
import pandas as pd
from signals.factors.base import FactorBase


class KDJFactor(FactorBase):
    N = 9; M1 = 3; M2 = 3

    @property
    def factor_names(self):
        return ["kdj_k", "kdj_d", "kdj_j"]

    def compute(self, daily_bars):
        df = daily_bars.sort_values(["code", "date"]).copy()
        results = []
        for code, grp in df.groupby("code"):
            grp = grp.reset_index(drop=True)
            high_n = grp["high"].rolling(self.N, min_periods=1).max()
            low_n = grp["low"].rolling(self.N, min_periods=1).min()
            denom = high_n - low_n
            rsv = np.where(denom > 0, (grp["close"] - low_n) / denom * 100, 50.0)

            k_vals = np.zeros(len(grp)); d_vals = np.zeros(len(grp))
            k_vals[0] = 2/3 * 50 + 1/3 * rsv[0]
            d_vals[0] = 2/3 * 50 + 1/3 * k_vals[0]
            for i in range(1, len(grp)):
                k_vals[i] = 2/3 * k_vals[i-1] + 1/3 * rsv[i]
                d_vals[i] = 2/3 * d_vals[i-1] + 1/3 * k_vals[i]
            j_vals = 3 * k_vals - 2 * d_vals

            results.append(pd.DataFrame({
                "date": grp["date"].values, "code": code,
                "kdj_k": k_vals, "kdj_d": d_vals, "kdj_j": j_vals,
            }))
        combined = pd.concat(results, ignore_index=True)
        return combined.set_index(["date", "code"])[self.factor_names]
