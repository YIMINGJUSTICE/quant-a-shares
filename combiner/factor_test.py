"""因子质量检验：IC/ICIR/IC衰减/分组回测。"""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def compute_ic(factor_values: pd.Series, forward_returns: pd.Series) -> float:
    """计算因子值与未来收益的Spearman Rank IC。"""
    if len(factor_values) < 5 or len(forward_returns) < 5:
        return 0.0
    common_idx = factor_values.index.intersection(forward_returns.index)
    if len(common_idx) < 5:
        return 0.0
    fv = factor_values.loc[common_idx]
    fr = forward_returns.loc[common_idx]
    ic, _ = spearmanr(fv, fr)
    return float(ic) if not np.isnan(ic) else 0.0


def compute_ic_series(
    factor_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    factor_name: str,
) -> pd.Series:
    """计算因子在每个日期的截面IC序列。

    Args:
        factor_df: MultiIndex(date, code) DataFrame，包含因子值
        returns_df: MultiIndex(date, code) DataFrame，包含'fwd_return'列
        factor_name: 因子列名

    Returns:
        index=date, value=IC的Series
    """
    dates = factor_df.index.get_level_values("date").unique()
    ic_list = []
    for dt in dates:
        factor_slice = factor_df.xs(dt, level="date")[factor_name]
        returns_slice = returns_df.xs(dt, level="date")["fwd_return"]
        ic = compute_ic(factor_slice, returns_slice)
        ic_list.append(ic)
    return pd.Series(ic_list, index=dates, name="IC")


def compute_icir(ic_series: pd.Series) -> float:
    """IC均值 / IC标准差。ICIR > 0.5 视为有效因子。"""
    if len(ic_series) < 2:
        return 0.0
    std = ic_series.std()
    if std == 0.0:
        return 0.0
    return float(ic_series.mean() / std)


def ic_decay(
    factor_df: pd.DataFrame,
    daily_bars: pd.DataFrame,
    factor_name: str,
    max_days: int = 20,
) -> pd.Series:
    """计算不同持仓天数(1-20)的IC衰减曲线。"""
    df = daily_bars.sort_values(["code", "date"])
    ics = {}
    for hold in range(1, max_days + 1):
        fwd = df.groupby("code")["close"].shift(-hold) / df["close"] - 1
        returns_df = pd.DataFrame({
            "date": df["date"], "code": df["code"], "fwd_return": fwd
        }).dropna().set_index(["date", "code"])

        ic_series = compute_ic_series(factor_df, returns_df, factor_name)
        ics[hold] = ic_series.mean() if len(ic_series) > 0 else 0.0

    return pd.Series(ics, name="IC_decay")


def quantile_returns(
    factor_df: pd.DataFrame,
    returns_df: pd.DataFrame,
    factor_name: str,
    n_quantiles: int = 5,
) -> pd.DataFrame:
    """按因子值分N组，计算各组累积收益。

    Returns:
        DataFrame，列为Q1-Q5，行为日期，值为累积收益。
    """
    dates = factor_df.index.get_level_values("date").unique().sort_values()
    group_returns = {f"Q{i+1}": [] for i in range(n_quantiles)}

    for d in dates:
        if d not in factor_df.index.get_level_values("date"):
            continue
        if d not in returns_df.index.get_level_values("date"):
            continue

        f_day = factor_df.loc[d, factor_name]
        r_day = returns_df.loc[d, "fwd_return"]
        common = f_day.index.intersection(r_day.index)
        if len(common) < n_quantiles:
            for q in group_returns:
                group_returns[q].append(0.0)
            continue

        merged = pd.DataFrame({"factor": f_day[common], "ret": r_day[common]})
        merged["quantile"] = pd.qcut(
            merged["factor"], n_quantiles, labels=False, duplicates="drop"
        )

        for i in range(n_quantiles):
            q_ret = merged[merged["quantile"] == i]["ret"].mean()
            group_returns[f"Q{i+1}"].append(q_ret if not np.isnan(q_ret) else 0.0)

    result = pd.DataFrame(group_returns, index=dates[:len(group_returns["Q1"])])
    return (1 + result).cumprod()
