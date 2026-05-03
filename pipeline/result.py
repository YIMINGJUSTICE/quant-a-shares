"""StrategyResult — pipeline中枢数据结构。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import pandas as pd

from analytics.monte_carlo import MonteCarloResult
from analytics.robustness import RobustnessResult


@dataclass
class RollingSummary:
    """Walk-Forward滚动验证汇总。"""
    windows: list
    pass_rate: float
    avg_sharpe: float
    sharpe_std: float


@dataclass
class StrategyResult:
    """单策略完整分析结果。Pipeline各Stage逐步填充。"""

    # 必填
    strategy_key: str
    strategy_config: Any  # StrategyConfig（避免循环导入用Any）
    results: Dict[str, Any]  # {"bear": BacktestResult, "range": ..., "bull": ...}
    factor_values: pd.DataFrame  # 全时段因子连续值，MultiIndex(date, code)

    # 专业指标（Stage 5填充）
    pro_metrics: Dict[str, dict] = field(default_factory=dict)
    overall_metrics: dict = field(default_factory=dict)

    # 验证结果（Stage 5填充）
    rolling: Optional[RollingSummary] = None
    permutation: Optional[dict] = None
    monte_carlo: Optional[MonteCarloResult] = None
    robustness: List[RobustnessResult] = field(default_factory=list)

    # 路径分析
    path_stats: list = field(default_factory=list)

    # 自动发现
    findings: List[dict] = field(default_factory=list)
