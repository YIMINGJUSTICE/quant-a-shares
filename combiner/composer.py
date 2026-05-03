"""多因子组合器：投票制和打分制。"""
import pandas as pd
import numpy as np
from typing import Dict, List


def vote_combine(
    signals: Dict[str, pd.DataFrame],
    min_votes: int = 3,
) -> pd.DataFrame:
    """投票制组合：某stock在某date被≥K个因子同时选中才买入。

    Args:
        signals: {策略key: DataFrame(index=date, columns=codes, values=bool)}
        min_votes: 最少需要几个因子同时看多

    Returns:
        组合后的信号矩阵
    """
    if not signals:
        return pd.DataFrame()

    all_dfs = list(signals.values())
    all_dates = sorted(set().union(*(set(df.index) for df in all_dfs)))
    all_codes = sorted(set().union(*(set(df.columns) for df in all_dfs)))

    vote_count = pd.DataFrame(0, index=all_dates, columns=all_codes)
    for df in all_dfs:
        aligned = df.reindex(index=all_dates, columns=all_codes, fill_value=False)
        vote_count += aligned.astype(int)

    return vote_count >= min_votes


def score_combine(
    factor_values: Dict[str, pd.DataFrame],
    weights: Dict[str, float],
    top_n: int = 20,
) -> List[str]:
    """打分制组合：加权打分后取top N。

    Args:
        factor_values: 各因子截面值 {因子名: DataFrame(index=code, columns含'val')}
        weights: 因子权重 {因子名: float}
        top_n: 选取前N只

    Returns:
        排名前N的股票代码列表
    """
    if not factor_values:
        return []

    all_codes = sorted(set().union(*(set(df.index) for df in factor_values.values())))
    scores = pd.Series(0.0, index=all_codes)

    for name, df in factor_values.items():
        w = weights.get(name, 1.0)
        vals = df["val"].reindex(all_codes, fill_value=0.0)
        v_min, v_max = vals.min(), vals.max()
        if v_max > v_min:
            normalized = (vals - v_min) / (v_max - v_min)
        else:
            normalized = pd.Series(0.5, index=all_codes)
        scores += normalized * w

    return scores.nlargest(top_n).index.tolist()
