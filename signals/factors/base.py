"""因子计算基类。"""
from abc import ABC, abstractmethod
import pandas as pd


class FactorBase(ABC):
    @property
    @abstractmethod
    def factor_names(self) -> list[str]:
        ...

    @abstractmethod
    def compute(self, daily_bars: pd.DataFrame) -> pd.DataFrame:
        """Returns DataFrame with MultiIndex(date, code), columns = self.factor_names."""
        ...
