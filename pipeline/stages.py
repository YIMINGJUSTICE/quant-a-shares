"""Stage基类和所有Stage定义。

每个Stage封装一个pipeline步骤，调用现有模块完成工作。
Stage间通过context dict传递数据。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, TYPE_CHECKING

# Stage依赖关系（DAG）
STAGE_ORDER = ["data", "factor", "signal", "backtest", "analyze", "xiaohongshu", "wechat"]

STAGE_DEPS: Dict[str, List[str]] = {
    "data": [],
    "factor": ["data"],
    "signal": ["factor"],
    "backtest": ["signal"],
    "analyze": ["backtest", "factor"],
    "xiaohongshu": ["analyze"],
    "wechat": ["analyze"],
}


class Stage(ABC):
    """Stage基类。"""

    @property
    @abstractmethod
    def name(self) -> str:
        """Stage名称，对应STAGE_DEPS的key。"""
        ...

    @abstractmethod
    def run(self, context: dict, **kwargs) -> dict:
        """执行Stage，返回更新后的context。"""
        ...


class DataLoadStage(Stage):
    """Stage 1: 加载数据。"""

    @property
    def name(self) -> str:
        return "data"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _load_data
        cfg = context["strategy_config"]
        max_stocks = kwargs.get("max_stocks")
        trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(cfg, max_stocks)
        context.update({
            "trading_days": trading_days,
            "universe_df": universe_df,
            "daily_bars": daily_bars,
            "bars_by_date": bars_by_date,
            "regime_dict": regime_dict,
            "szzz_bars": szzz_bars,
        })
        return context


class FactorComputeStage(Stage):
    """Stage 2: 计算因子值。"""

    @property
    def name(self) -> str:
        return "factor"

    def run(self, context: dict, **kwargs) -> dict:
        from signals.registry import FACTOR_REGISTRY
        import pandas as pd
        strategy_key = context["strategy_key"]
        daily_bars = context["daily_bars"]

        if strategy_key in FACTOR_REGISTRY:
            factor_cls, _, _ = FACTOR_REGISTRY[strategy_key]
            factor = factor_cls()
            context["factor_values"] = factor.compute(daily_bars)
        else:
            context["factor_values"] = pd.DataFrame()
        return context


class SignalGenerateStage(Stage):
    """Stage 3: 生成信号函数。"""

    @property
    def name(self) -> str:
        return "signal"

    def run(self, context: dict, **kwargs) -> dict:
        # 占位：信号生成逻辑在Phase 5完善
        return context


class BacktestStage(Stage):
    """Stage 4: 回测执行。"""

    @property
    def name(self) -> str:
        return "backtest"

    def run(self, context: dict, **kwargs) -> dict:
        # 占位：回测逻辑在Phase 5完善
        return context


class AnalyzeStage(Stage):
    """Stage 5: 分析与指标计算。"""

    @property
    def name(self) -> str:
        return "analyze"

    def run(self, context: dict, **kwargs) -> dict:
        # 占位：分析逻辑在Phase 5完善
        return context


class RenderXiaohongshuStage(Stage):
    """Stage 6a: 小红书渲染。"""

    @property
    def name(self) -> str:
        return "xiaohongshu"

    def run(self, context: dict, **kwargs) -> dict:
        # 占位：渲染逻辑在Phase 5完善
        return context


class RenderWechatStage(Stage):
    """Stage 6b: 公众号渲染。"""

    @property
    def name(self) -> str:
        return "wechat"

    def run(self, context: dict, **kwargs) -> dict:
        # 占位：渲染逻辑在Phase 5完善
        return context


# Stage实例注册
STAGES: Dict[str, Stage] = {
    "data": DataLoadStage(),
    "factor": FactorComputeStage(),
    "signal": SignalGenerateStage(),
    "backtest": BacktestStage(),
    "analyze": AnalyzeStage(),
    "xiaohongshu": RenderXiaohongshuStage(),
    "wechat": RenderWechatStage(),
}
