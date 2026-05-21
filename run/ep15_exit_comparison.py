"""ep15 出场时机对比：4种 price_basis 生成逐日净值曲线 + 对比图。

运行：
    cd /Users/zhouyiming/PycharmProjects/quant-a-shares
    python run/ep15_exit_comparison.py
"""
from __future__ import annotations

import sys
from pathlib import Path
from datetime import date

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.font_manager as fm
import numpy as np

# 设置中文字体
plt.rcParams["font.family"] = ["PingFang HK", "STHeiti", "Heiti TC", "Arial Unicode MS", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False

sys.path.insert(0, str(Path(__file__).parent.parent))

from run.run_strategy import _load_data, _run_split, SPLIT_PERIODS, BACKTEST_PARAMS
from run.strategy_registry import get_registry
from signals.exit.base import ExitSignal, ExitDecision
from signals.exit.stop_loss import StopLossExit
from signals.exit.fixed_hold import FixedHoldExit
from run.run_strategy import _build_signal_fn


# ── 4种出场信号变体 ────────────────────────────────────────────────────────────

class _KDJSingleExit(ExitSignal):
    """KDJ死叉 OR MACD红转绿，price_basis 可配置。"""
    def __init__(self, basis: str):
        self.basis = basis

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        kdj = today_row.get("_kdj_death_cross")
        macd = today_row.get("_macd_red_to_green")
        kdj_fired = pd.notna(kdj) and bool(kdj)
        macd_fired = pd.notna(macd) and bool(macd)
        if kdj_fired or macd_fired:
            reason = "kdj_death" if kdj_fired else "macd_red_to_green"
            return ExitDecision(should_exit=True, reason=reason, price_basis=self.basis)
        return ExitDecision(should_exit=False, reason="")


class _StopLossExit(ExitSignal):
    """止损信号，price_basis 可配置。"""
    def __init__(self, stop_pct: float, basis: str):
        self.stop_pct = stop_pct
        self.basis = basis

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        close = today_row.get("close")
        buy_price = getattr(position, "buy_price", None) or getattr(position, "cost_price", None)
        if pd.isna(close) or not buy_price or buy_price <= 0:
            return ExitDecision(should_exit=False, reason="")
        loss = (float(close) - buy_price) / buy_price
        if loss <= -self.stop_pct:
            return ExitDecision(should_exit=True, reason=f"stop_loss", price_basis=self.basis)
        return ExitDecision(should_exit=False, reason="")


class _FixedHoldExit(ExitSignal):
    """固定持仓天数，price_basis 可配置。"""
    def __init__(self, hold_days: int, basis: str):
        self.hold_days = hold_days
        self.basis = basis

    def should_exit(self, position, today_row: pd.Series) -> ExitDecision:
        hd = getattr(position, "hold_days", 0)
        if hd >= self.hold_days:
            return ExitDecision(should_exit=True, reason=f"fixed_{self.hold_days}d", price_basis=self.basis)
        return ExitDecision(should_exit=False, reason="")


# ── 4种方案定义 ────────────────────────────────────────────────────────────────

SCENARIOS = {
    "当日开盘": {                 # 有bug的版本（信号当天开盘价，实盘做不到）
        "signal_basis":    "today_open",
        "stop_basis":      "today_open",
        "fixed_basis":     "today_open",
        "color":           "#FF6B00",
        "linestyle":       "-",
        "linewidth":       2.5,
        "label":           "当日开盘卖出",
    },
    "次日开盘": {                 # 最常见实盘执行方式
        "signal_basis":    "next_open",
        "stop_basis":      "next_open",
        "fixed_basis":     "today_open",
        "color":           "#2563EB",
        "linestyle":       "-",
        "linewidth":       2.0,
        "label":           "次日开盘卖出",
    },
    "次日收盘": {                 # 保守执行
        "signal_basis":    "next_close",
        "stop_basis":      "next_close",
        "fixed_basis":     "next_close",
        "color":           "#7C3AED",
        "linestyle":       "--",
        "linewidth":       1.8,
        "label":           "次日收盘卖出",
    },
    "当天收盘": {                 # 需要盘中监控
        "signal_basis":    "today_close",
        "stop_basis":      "today_close",
        "fixed_basis":     "today_open",
        "color":           "#059669",
        "linestyle":       "-.",
        "linewidth":       1.8,
        "label":           "当天收盘卖出",
    },
}


def build_exits(scenario: dict) -> list:
    return [
        _StopLossExit(0.08, scenario["stop_basis"]),
        _KDJSingleExit(scenario["signal_basis"]),
        _FixedHoldExit(30, scenario["fixed_basis"]),
    ]


def run_all_scenarios(cfg, trading_days, bars_by_date, signal_fn) -> dict:
    """返回 {scenario_name: {year: daily_nav_series}}。"""
    results = {}
    for name, sc in SCENARIOS.items():
        print(f"\n{'='*50}")
        print(f"  方案：{name}")
        exits = build_exits(sc)
        r_train, r_val, r_test = _run_split(
            signal_fn, trading_days, bars_by_date, exits=exits
        )
        results[name] = {
            "2022": r_train.daily_nav,
            "2023": r_val.daily_nav,
            "2024": r_test.daily_nav,
            "annual_returns": {
                "2022": r_train.metrics.get("annual_return", 0),
                "2023": r_val.metrics.get("annual_return", 0),
                "2024": r_test.metrics.get("annual_return", 0),
            }
        }
    return results


def plot_comparison(results: dict, output_dir: Path) -> None:
    """为每年画一张对比净值曲线图，再画3年合一张。"""
    years = ["2022", "2023", "2024"]
    year_labels = ["2022（熊市）", "2023（震荡）", "2024（牛市）"]

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))
    fig.patch.set_facecolor("#FAFAFA")

    for ax, year, year_label in zip(axes, years, year_labels):
        ax.set_facecolor("#FAFAFA")
        ax.axhline(y=1.0, color="#CCCCCC", linewidth=1.0, zorder=1)

        for name, sc in SCENARIOS.items():
            nav = results[name][year]
            if nav.empty:
                continue
            # 归一化到1
            nav_norm = nav / nav.iloc[0]
            ann_ret = results[name]["annual_returns"][year]
            label_str = f"{sc['label']}  ({ann_ret:+.0%})"
            ax.plot(
                nav_norm.index,
                nav_norm.values,
                color=sc["color"],
                linestyle=sc["linestyle"],
                linewidth=sc["linewidth"],
                label=label_str,
                zorder=3,
            )

        ax.set_title(year_label, fontsize=14, fontweight="bold", pad=10)
        ax.set_ylabel("净值（归一化）", fontsize=10)
        ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.2f}"))
        ax.tick_params(axis="x", rotation=30, labelsize=8)
        ax.legend(fontsize=9, loc="lower left", framealpha=0.8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.grid(axis="y", linestyle="--", alpha=0.3, zorder=0)

    plt.suptitle(
        "KDJ+MACD 共振策略 — 出场时机对比\n出场早一步 vs 晚一步，年化差距有多大？",
        fontsize=14, fontweight="bold", y=1.02
    )
    plt.tight_layout()
    out_path = output_dir / "exit_comparison_3years.png"
    plt.savefig(out_path, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close()
    print(f"\n✅ 保存：{out_path}")

    # 单年大图（小红书用）
    for year, year_label in zip(years, year_labels):
        fig2, ax2 = plt.subplots(figsize=(9, 7))
        fig2.patch.set_facecolor("#FFFFFF")
        ax2.set_facecolor("#FFFFFF")
        ax2.axhline(y=1.0, color="#CCCCCC", linewidth=1.0, zorder=1)

        for name, sc in SCENARIOS.items():
            nav = results[name][year]
            if nav.empty:
                continue
            nav_norm = nav / nav.iloc[0]
            ann_ret = results[name]["annual_returns"][year]
            label_str = f"{sc['label']}（{ann_ret:+.0%}）"
            ax2.plot(
                nav_norm.index,
                nav_norm.values,
                color=sc["color"],
                linestyle=sc["linestyle"],
                linewidth=sc["linewidth"] + 0.5,
                label=label_str,
                zorder=3,
            )

        ax2.set_title(f"KDJ+MACD 共振 · {year_label}\n出场时机决定一切", fontsize=14, fontweight="bold", pad=12)
        ax2.set_ylabel("净值（初始=1.00）", fontsize=11)
        ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:.2f}"))
        ax2.tick_params(axis="x", rotation=30, labelsize=9)
        ax2.legend(fontsize=10, loc="lower left", framealpha=0.9)
        ax2.spines["top"].set_visible(False)
        ax2.spines["right"].set_visible(False)
        ax2.grid(axis="y", linestyle="--", alpha=0.3, zorder=0)

        # 加水印
        ax2.text(0.99, 0.01, "量化验证室", transform=ax2.transAxes,
                 fontsize=10, color="#CCCCCC", ha="right", va="bottom",
                 fontfamily="monospace")

        plt.tight_layout()
        out2 = output_dir / f"exit_comparison_{year}.png"
        plt.savefig(out2, dpi=150, bbox_inches="tight", facecolor="white")
        plt.close()
        print(f"✅ 保存：{out2}")


def main():
    print("加载策略配置...")
    cfg = get_registry()["macd_kdj_single"]

    print("加载数据（使用缓存）...")
    trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(cfg)

    print("构建信号函数...")
    signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, bars_by_date)

    print("\n开始运行4种出场方案...")
    results = run_all_scenarios(cfg, trading_days, bars_by_date, signal_fn)

    print("\n汇总年化收益率：")
    print(f"{'方案':<12} {'2022':>8} {'2023':>8} {'2024':>8}")
    print("-" * 40)
    for name in SCENARIOS:
        r = results[name]["annual_returns"]
        print(f"{name:<12} {r['2022']:>+8.1%} {r['2023']:>+8.1%} {r['2024']:>+8.1%}")

    output_dir = Path("output/ep15-macd_kdj_single/charts")
    output_dir.mkdir(parents=True, exist_ok=True)

    print("\n生成对比图...")
    plot_comparison(results, output_dir)
    print("\n全部完成。")


if __name__ == "__main__":
    main()
