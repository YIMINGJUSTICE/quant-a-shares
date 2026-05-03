"""因子间截面相关矩阵。"""
import numpy as np
import pandas as pd
from scipy.stats import spearmanr


def compute_factor_correlation(
    factor_dfs: dict[str, pd.DataFrame],
    method: str = "spearman",
) -> pd.DataFrame:
    """计算因子间截面相关矩阵（时序均值）。

    对每个日期计算因子间截面相关，然后取时序均值。
    相关>0.7的因子对视为冗余。

    Args:
        factor_dfs: {因子名: MultiIndex(date, code) DataFrame}
        method: 相关方法 ("spearman" or "pearson")

    Returns:
        因子间相关矩阵 DataFrame
    """
    names = list(factor_dfs.keys())
    n = len(names)

    # 提取所有日期
    all_dates = set()
    for df in factor_dfs.values():
        all_dates.update(df.index.get_level_values("date").unique())
    all_dates = sorted(all_dates)

    # 累积相关矩阵
    corr_sum = np.zeros((n, n))
    count = 0

    for d in all_dates:
        # 提取当日各因子截面值
        day_data = {}
        for name, df in factor_dfs.items():
            if d in df.index.get_level_values("date"):
                day_data[name] = df.loc[d].iloc[:, 0]

        if len(day_data) < 2:
            continue

        # 对齐codes
        common_codes = None
        for s in day_data.values():
            if common_codes is None:
                common_codes = set(s.index)
            else:
                common_codes &= set(s.index)

        if not common_codes or len(common_codes) < 5:
            continue

        common_codes = sorted(common_codes)
        aligned = pd.DataFrame({name: s[common_codes] for name, s in day_data.items()})

        if method == "spearman":
            day_corr = aligned.corr(method="spearman")
        else:
            day_corr = aligned.corr()

        # 补齐缺失因子
        full_corr = pd.DataFrame(0.0, index=names, columns=names)
        for i in day_corr.index:
            for j in day_corr.columns:
                full_corr.loc[i, j] = day_corr.loc[i, j]

        corr_sum += full_corr.values
        count += 1

    if count == 0:
        return pd.DataFrame(np.eye(n), index=names, columns=names)

    return pd.DataFrame(corr_sum / count, index=names, columns=names)
