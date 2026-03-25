# signals/__init__.py
from dataclasses import dataclass
from datetime import date


@dataclass
class SignalResult:
    code: str           # 股票代码，如 "000001.XSHE"
    signal_type: str    # "A" / "B" / "C"
    score: float        # 0.0 ~ 1.0，越高优先级越高
    query_date: date    # 信号触发日期
