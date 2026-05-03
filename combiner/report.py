"""多因子分析报告数据生成。"""
import pandas as pd
from typing import Dict, Any
from pipeline.result import StrategyResult


def factor_comparison_table(
    results: Dict[str, StrategyResult],
) -> pd.DataFrame:
    """所有因子横向对比表。

    Returns:
        DataFrame，行为因子名，列为：IC, ICIR, Sharpe, MDD, 胜率, 年化, Profit Factor
    """
    rows = []
    for key, sr in results.items():
        metrics = sr.overall_metrics if sr.overall_metrics else {}
        rows.append({
            "因子": key,
            "IC": metrics.get("ic_mean", 0.0),
            "ICIR": metrics.get("icir", 0.0),
            "Sharpe": metrics.get("sharpe_ratio", 0.0),
            "最大回撤": metrics.get("max_drawdown", 0.0),
            "胜率": metrics.get("win_rate", 0.0),
            "年化收益": metrics.get("annual_return", 0.0),
            "Profit Factor": metrics.get("profit_factor", 0.0),
        })
    return pd.DataFrame(rows).set_index("因子")


def combination_vs_single(
    combined_metrics: dict,
    single_results: Dict[str, dict],
) -> pd.DataFrame:
    """组合策略 vs 各单因子 对比表。"""
    rows = []
    rows.append({"策略": "多因子组合", **combined_metrics})
    for key, metrics in single_results.items():
        rows.append({"策略": key, **metrics})
    return pd.DataFrame(rows).set_index("策略")
