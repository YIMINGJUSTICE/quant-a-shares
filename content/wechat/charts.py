"""matplotlib专业图表生成。统一深色主题。"""
import matplotlib
matplotlib.use("Agg")  # 无GUI后端
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import pandas as pd
import numpy as np
from typing import List


def setup_style() -> None:
    """设置统一深色主题的matplotlib样式。"""
    plt.rcParams.update({
        "figure.facecolor": "#1a1a2e",
        "axes.facecolor": "#16213e",
        "axes.edgecolor": "#e0e0e0",
        "axes.labelcolor": "#e0e0e0",
        "text.color": "#e0e0e0",
        "xtick.color": "#e0e0e0",
        "ytick.color": "#e0e0e0",
        "grid.color": "#2a2a4a",
        "grid.alpha": 0.5,
        "font.size": 12,
        "figure.dpi": 150,
        "savefig.bbox": "tight",
        "savefig.facecolor": "#1a1a2e",
    })


def plot_nav_comparison(
    strategy_nav: pd.Series,
    benchmark_nav: pd.Series,
    path: str,
    title: str = "策略 vs 基准",
) -> None:
    """NAV对比曲线 + 回撤阴影。"""
    setup_style()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), height_ratios=[3, 1], sharex=True)

    ax1.plot(strategy_nav.index, strategy_nav.values, label="策略", color="#00d4ff", linewidth=1.5)
    ax1.plot(benchmark_nav.index, benchmark_nav.values, label="基准", color="#ff6b6b", linewidth=1.0, alpha=0.7)
    ax1.set_title(title, fontsize=14)
    ax1.legend()
    ax1.grid(True)

    # 回撤
    peak = strategy_nav.cummax()
    dd = (strategy_nav - peak) / peak
    ax2.fill_between(dd.index, dd.values, 0, color="#ff6b6b", alpha=0.5)
    ax2.set_ylabel("回撤")
    ax2.yaxis.set_major_formatter(mticker.PercentFormatter(1.0))
    ax2.grid(True)

    plt.savefig(path)
    plt.close(fig)


def plot_monthly_heatmap(data: pd.DataFrame, path: str, title: str = "月度收益热力图") -> None:
    """月度收益热力图。data: index=年份, columns=月份(1-12)。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(14, 4))
    im = ax.imshow(data.values, cmap="RdYlGn", aspect="auto", vmin=-0.1, vmax=0.1)

    ax.set_xticks(range(12))
    ax.set_xticklabels([f"{m}月" for m in range(1, 13)])
    ax.set_yticks(range(len(data.index)))
    ax.set_yticklabels(data.index)
    ax.set_title(title)

    # 标注数值
    for i in range(len(data.index)):
        for j in range(12):
            val = data.iloc[i, j]
            color = "white" if abs(val) > 0.05 else "black"
            ax.text(j, i, f"{val:.1%}", ha="center", va="center", color=color, fontsize=9)

    fig.colorbar(im, ax=ax, format=mticker.PercentFormatter(1.0))
    plt.savefig(path)
    plt.close(fig)


def plot_mc_distribution(
    terminal_values: List[float],
    var_5: float,
    var_95: float,
    path: str,
    title: str = "Monte Carlo 终值分布",
) -> None:
    """MC模拟1000条路径终值直方图。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.hist(terminal_values, bins=50, color="#00d4ff", alpha=0.7, edgecolor="#1a1a2e")
    ax.axvline(var_5, color="#ff6b6b", linestyle="--", label=f"VaR 5% = {var_5:.2f}")
    ax.axvline(var_95, color="#4ecdc4", linestyle="--", label=f"VaR 95% = {var_95:.2f}")
    ax.axvline(1.0, color="#ffd93d", linestyle="-", alpha=0.5, label="本金线")
    ax.set_xlabel("终值（1.0 = 本金）")
    ax.set_ylabel("频次")
    ax.set_title(title)
    ax.legend()
    ax.grid(True)
    plt.savefig(path)
    plt.close(fig)


def plot_robustness(
    param_name: str,
    param_values: list,
    sharpe_values: list,
    path: str,
    title: str = "参数稳健性检验",
) -> None:
    """核心参数±20% Sharpe变化曲线。"""
    setup_style()
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.plot(param_values, sharpe_values, "o-", color="#00d4ff", linewidth=2, markersize=8)

    # 标注中心参数
    mid_idx = len(param_values) // 2
    ax.axvline(param_values[mid_idx], color="#ffd93d", linestyle="--", alpha=0.5, label="基准参数")

    ax.set_xlabel(param_name)
    ax.set_ylabel("Sharpe Ratio")
    ax.set_title(title)
    ax.legend()
    ax.grid(True)
    plt.savefig(path)
    plt.close(fig)
