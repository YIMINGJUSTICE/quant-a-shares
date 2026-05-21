"""粉丝 ATR 策略：今日尾盘买入 → 卖点专业研究分析。

入场：T 日收盘（粉丝默认）
卖点：T+1 开盘 + T+1 ~ T+10 收盘
输出：output/ep18-fan_atr/analysis/ 下若干专业研究图 + 汇总 CSV。
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from run.strategy_registry import get_strategy
from run.run_strategy import _load_data, _build_signal_fn


TARGET_YEARS = {"2022", "2023", "2024"}
MAX_HOLD = 10
OUT_DIR = Path("output/ep18-fan_atr/analysis")


# ── 论文风样式 ────────────────────────────────────────────────────────────────

def setup_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#333333",
        "axes.linewidth": 0.8,
        "axes.labelcolor": "#111111",
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "text.color": "#111111",
        "xtick.color": "#333333",
        "ytick.color": "#333333",
        "grid.color": "#dddddd",
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.7,
        "font.size": 10,
        "font.family": "sans-serif",
        "font.sans-serif": ["STHeiti", "Heiti SC", "PingFang SC", "Arial Unicode MS", "sans-serif"],
        "figure.dpi": 130,
        "savefig.dpi": 180,
        "savefig.bbox": "tight",
        "savefig.facecolor": "white",
        "axes.unicode_minus": False,
    })


# 配色
C_OVERALL = "#111111"
C_BEAR = "#C0392B"
C_SIDEWAYS = "#E67E22"
C_BULL = "#2E5BFF"
C_HIGHLIGHT = "#FF6500"
C_GRID_BAND = "#F4F4F6"


# ── 1. 数据采集 ───────────────────────────────────────────────────────────────

def collect_records() -> pd.DataFrame:
    """跑信号、按 today_close 入场，记录每笔信号在每个候选卖点的收益率。"""
    cfg = get_strategy("fan_atr")
    trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(cfg, None)
    signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, bars_by_date)
    day_index = {d: i for i, d in enumerate(trading_days)}

    # 上证综指日涨跌幅（用作 regime 分桶）—— szzz_bars 的 date 是 index
    szzz_pct: dict = {}
    if szzz_bars is not None and not szzz_bars.empty:
        szzz = szzz_bars.copy()
        szzz["pct"] = szzz["close"].pct_change() * 100
        for d, pct in szzz["pct"].items():
            key = d.strftime("%Y-%m-%d") if hasattr(d, "strftime") else str(d)[:10]
            szzz_pct[key] = float(pct) if pd.notna(pct) else 0.0

    rows = []
    for day in trading_days:
        yr = str(day.year)
        if yr not in TARGET_YEARS:
            continue
        idx = day_index[day]
        if idx + MAX_HOLD + 1 >= len(trading_days):
            continue

        sigs = signal_fn(day)
        if not sigs:
            continue

        today_df = bars_by_date.get(day.strftime("%Y-%m-%d"))
        if today_df is None:
            continue

        # T+1 open
        t1 = trading_days[idx + 1]
        t1_df = bars_by_date.get(t1.strftime("%Y-%m-%d"))

        for sig in sigs:
            code = sig.code
            if code not in today_df.index:
                continue
            try:
                entry_price = float(today_df.loc[code, "close"])
                if entry_price <= 0:
                    continue
            except (TypeError, KeyError, ValueError):
                continue

            rec = {
                "year": yr,
                "entry_day": day,
                "code": code,
                "entry_price": entry_price,
                "szzz_pct": szzz_pct.get(day.strftime("%Y-%m-%d"), np.nan),
            }

            # T+1 open
            if t1_df is not None and code in t1_df.index:
                try:
                    rec["r_t1_open"] = (float(t1_df.loc[code, "open"]) / entry_price - 1) * 100
                except (TypeError, KeyError, ValueError):
                    rec["r_t1_open"] = np.nan
            else:
                rec["r_t1_open"] = np.nan

            # T+d close
            for d in range(1, MAX_HOLD + 1):
                future = trading_days[idx + d]
                fdf = bars_by_date.get(future.strftime("%Y-%m-%d"))
                key = f"r_t{d}_close"
                if fdf is not None and code in fdf.index:
                    try:
                        rec[key] = (float(fdf.loc[code, "close"]) / entry_price - 1) * 100
                    except (TypeError, KeyError, ValueError):
                        rec[key] = np.nan
                else:
                    rec[key] = np.nan

            rows.append(rec)

    df = pd.DataFrame(rows)
    df["entry_day"] = pd.to_datetime(df["entry_day"])
    return df


# ── 2. 汇总表 ─────────────────────────────────────────────────────────────────

def build_summary(df: pd.DataFrame) -> pd.DataFrame:
    """按卖点统计 全体/年度 均值、胜率、夏普比率（trade-level）。"""
    exit_cols = ["r_t1_open"] + [f"r_t{d}_close" for d in range(1, MAX_HOLD + 1)]
    exit_labels = ["T+1 开盘"] + [f"T+{d} 收盘" for d in range(1, MAX_HOLD + 1)]

    rows = []
    for col, label in zip(exit_cols, exit_labels):
        for yr in ["全体"] + sorted(TARGET_YEARS):
            sub = df if yr == "全体" else df[df["year"] == yr]
            r = sub[col].dropna().values
            if len(r) == 0:
                continue
            rows.append({
                "卖点": label,
                "年度": yr,
                "样本": len(r),
                "均值(%)": np.mean(r),
                "中位数(%)": np.median(r),
                "胜率(%)": (r > 0).mean() * 100,
                "标准差(%)": np.std(r),
                "Sharpe(trade)": np.mean(r) / np.std(r) if np.std(r) > 0 else 0,
                "Skew": pd.Series(r).skew(),
                "P10(%)": np.percentile(r, 10),
                "P25(%)": np.percentile(r, 25),
                "P75(%)": np.percentile(r, 75),
                "P90(%)": np.percentile(r, 90),
            })
    return pd.DataFrame(rows)


# ── 3. 出图 ───────────────────────────────────────────────────────────────────

def fig1_exit_curve(df: pd.DataFrame, out: Path) -> None:
    """核心图：不同卖点的 均值 + 胜率 双轴曲线，按年度分色 + 全体。"""
    exit_cols = ["r_t1_open"] + [f"r_t{d}_close" for d in range(1, MAX_HOLD + 1)]
    xs = list(range(len(exit_cols)))
    labels = ["T+1\nopen"] + [f"T+{d}\nclose" for d in range(1, MAX_HOLD + 1)]

    means_all, wr_all = [], []
    means_yr = {yr: [] for yr in TARGET_YEARS}
    wr_yr = {yr: [] for yr in TARGET_YEARS}
    for col in exit_cols:
        r_all = df[col].dropna().values
        means_all.append(np.mean(r_all))
        wr_all.append((r_all > 0).mean() * 100)
        for yr in TARGET_YEARS:
            r = df[df["year"] == yr][col].dropna().values
            means_yr[yr].append(np.mean(r) if len(r) else np.nan)
            wr_yr[yr].append((r > 0).mean() * 100 if len(r) else np.nan)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 8), sharex=True)

    # 上图：均值
    ax1.axhline(0, color="#888", linewidth=0.7)
    ax1.plot(xs, means_yr["2022"], "--o", color=C_BEAR, label="2022 熊", markersize=5, linewidth=1.2)
    ax1.plot(xs, means_yr["2023"], "--o", color=C_SIDEWAYS, label="2023 震", markersize=5, linewidth=1.2)
    ax1.plot(xs, means_yr["2024"], "--o", color=C_BULL, label="2024 牛", markersize=5, linewidth=1.2)
    ax1.plot(xs, means_all, "-o", color=C_OVERALL, label="全体均值", markersize=7, linewidth=2.2)

    # 标注粉丝默认（T+1 open）
    ax1.scatter([0], [means_all[0]], color=C_BEAR, s=140, zorder=5, edgecolors="white", linewidths=2)
    ax1.annotate(f"粉丝默认\n{means_all[0]:+.2f}%", (0, means_all[0]),
                 xytext=(35, 5), textcoords="offset points",
                 fontsize=10, color=C_BEAR, fontweight="bold",
                 arrowprops=dict(arrowstyle="->", color=C_BEAR, lw=1))
    # 标注 T+1 close（最佳实操点）
    ax1.scatter([1], [means_all[1]], color=C_HIGHLIGHT, s=140, zorder=5, edgecolors="white", linewidths=2)
    ax1.annotate(f"实操最优\n{means_all[1]:+.2f}%", (1, means_all[1]),
                 xytext=(20, 25), textcoords="offset points",
                 fontsize=10, color=C_HIGHLIGHT, fontweight="bold",
                 arrowprops=dict(arrowstyle="->", color=C_HIGHLIGHT, lw=1))

    ax1.set_ylabel("平均收益率 (%)")
    ax1.set_title("不同卖点的平均收益（today_close 入场，trade-level 等权）", pad=12)
    ax1.legend(loc="upper left", frameon=False, fontsize=9, ncol=4)
    ax1.grid(True, axis="y")

    # 下图：胜率
    ax2.axhline(50, color=C_BEAR, linestyle="--", linewidth=1, alpha=0.7, label="50% 基准")
    ax2.plot(xs, wr_yr["2022"], "--o", color=C_BEAR, markersize=5, linewidth=1.2)
    ax2.plot(xs, wr_yr["2023"], "--o", color=C_SIDEWAYS, markersize=5, linewidth=1.2)
    ax2.plot(xs, wr_yr["2024"], "--o", color=C_BULL, markersize=5, linewidth=1.2)
    ax2.plot(xs, wr_all, "-o", color=C_OVERALL, markersize=7, linewidth=2.2)
    # 高亮
    ax2.scatter([0], [wr_all[0]], color=C_BEAR, s=140, zorder=5, edgecolors="white", linewidths=2)
    ax2.scatter([1], [wr_all[1]], color=C_HIGHLIGHT, s=140, zorder=5, edgecolors="white", linewidths=2)
    ax2.text(0, wr_all[0] - 3, f"{wr_all[0]:.1f}%", ha="center", fontsize=10,
             color=C_BEAR, fontweight="bold")
    ax2.text(1, wr_all[1] + 1.5, f"{wr_all[1]:.1f}%", ha="center", fontsize=10,
             color=C_HIGHLIGHT, fontweight="bold")

    ax2.set_ylabel("上涨概率 (%)")
    ax2.set_xticks(xs)
    ax2.set_xticklabels(labels, fontsize=9)
    ax2.set_xlabel("卖点（入场后第 N 个交易日）")
    ax2.set_title("不同卖点的上涨概率（50% 是随机基准）", pad=8)
    ax2.legend(loc="lower right", frameon=False, fontsize=9)
    ax2.grid(True, axis="y")

    fig.suptitle(f"ATR 通道下影阴线策略 · 卖点诊断（N={len(df)}）",
                 fontsize=15, fontweight="bold", y=1.00)
    fig.text(0.99, 0.01, "量化验证室 · ep18 · 粉丝投稿", ha="right", fontsize=8, color="#888")
    plt.savefig(out / "01_exit_curve.png")
    plt.close()


def fig2_return_dist(df: pd.DataFrame, out: Path) -> None:
    """4-panel 收益分布：T+1 open / T+1 close / T+5 close / T+10 close。"""
    panels = [
        ("r_t1_open", "T+1 开盘卖出（粉丝默认）", C_BEAR),
        ("r_t1_close", "T+1 收盘卖出（实操最优）", C_HIGHLIGHT),
        ("r_t5_close", "T+5 收盘卖出", C_BULL),
        ("r_t10_close", "T+10 收盘卖出", C_OVERALL),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11, 8.5))
    axes = axes.flatten()
    for ax, (col, label, color) in zip(axes, panels):
        r = df[col].dropna().values
        # 截断极端值便于观察
        clip = 15
        r_clip = np.clip(r, -clip, clip)
        mean = np.mean(r)
        median = np.median(r)
        wr = (r > 0).mean() * 100

        ax.hist(r_clip, bins=60, color=color, alpha=0.55, edgecolor="white", linewidth=0.4)
        ax.axvline(0, color="#666", linewidth=0.8)
        ax.axvline(mean, color=color, linewidth=2, label=f"均值 {mean:+.2f}%")
        ax.axvline(median, color=color, linewidth=1.5, linestyle=":", label=f"中位 {median:+.2f}%")
        ax.set_title(label, fontsize=11)
        ax.set_xlabel("持有收益 (%)")
        ax.set_ylabel("信号数")
        ax.set_xlim(-clip, clip)
        ax.grid(True, axis="y")
        # 胜率注脚
        ax.text(0.98, 0.97, f"上涨概率: {wr:.1f}%\n样本: {len(r)}",
                transform=ax.transAxes, ha="right", va="top", fontsize=9,
                bbox=dict(boxstyle="round,pad=0.4", facecolor=C_GRID_BAND, edgecolor="none"))
        ax.legend(loc="upper left", frameon=False, fontsize=8)

    fig.suptitle("不同卖点的收益分布（横轴 ±15% 截断）",
                 fontsize=15, fontweight="bold", y=1.00)
    fig.text(0.99, 0.01, "量化验证室 · ep18 · 粉丝投稿", ha="right", fontsize=8, color="#888")
    plt.tight_layout()
    plt.savefig(out / "02_return_dist.png")
    plt.close()


def fig3_pnl_accumulation(df: pd.DataFrame, out: Path) -> None:
    """信号 PnL 累积曲线：按 entry_day 排序，看 alpha 是否稳定。"""
    df = df.sort_values("entry_day").reset_index(drop=True)
    exit_cols = [
        ("r_t1_open", "T+1 开盘（粉丝默认）", C_BEAR, "--"),
        ("r_t1_close", "T+1 收盘（实操最优）", C_HIGHLIGHT, "-"),
        ("r_t5_close", "T+5 收盘", C_BULL, "-."),
        ("r_t10_close", "T+10 收盘", C_OVERALL, ":"),
    ]

    fig, ax = plt.subplots(figsize=(11, 6.5))
    for col, label, color, ls in exit_cols:
        sub = df.dropna(subset=[col]).copy()
        sub["cum_mean"] = sub[col].expanding().mean()
        ax.plot(sub["entry_day"], sub["cum_mean"], linestyle=ls, color=color,
                linewidth=1.8, label=label)

    ax.axhline(0, color="#888", linewidth=0.7)
    # 年份分割
    for yr_split in [pd.Timestamp("2023-01-01"), pd.Timestamp("2024-01-01")]:
        ax.axvline(yr_split, color="#cccccc", linestyle="--", linewidth=0.6)
    # 年份标签
    ymax = ax.get_ylim()[1]
    for yr_center, label in [
        (pd.Timestamp("2022-07-01"), "2022 熊"),
        (pd.Timestamp("2023-07-01"), "2023 震"),
        (pd.Timestamp("2024-07-01"), "2024 牛"),
    ]:
        ax.text(yr_center, ymax * 0.97, label, ha="center", fontsize=9, color="#888")

    ax.set_xlabel("信号入场日")
    ax.set_ylabel("累积平均收益 (%)")
    ax.set_title("不同卖点的平均收益累积过程（trade-level expanding mean）",
                 fontsize=13, pad=10)
    ax.legend(loc="best", frameon=False, fontsize=9)
    ax.grid(True, axis="y")
    fig.text(0.99, 0.005, "量化验证室 · ep18 · 粉丝投稿", ha="right", fontsize=8, color="#888")
    plt.tight_layout()
    plt.savefig(out / "03_pnl_accumulation.png")
    plt.close()


def fig4_yearly_heatmap(df: pd.DataFrame, out: Path) -> None:
    """年度×卖点 均值/胜率 双热力图。"""
    exit_cols = ["r_t1_open"] + [f"r_t{d}_close" for d in range(1, MAX_HOLD + 1)]
    labels = ["T+1 开盘"] + [f"T+{d} 收盘" for d in range(1, MAX_HOLD + 1)]
    years = sorted(TARGET_YEARS)

    mean_mat = np.zeros((len(years), len(exit_cols)))
    wr_mat = np.zeros((len(years), len(exit_cols)))
    for i, yr in enumerate(years):
        sub = df[df["year"] == yr]
        for j, col in enumerate(exit_cols):
            r = sub[col].dropna().values
            mean_mat[i, j] = np.mean(r) if len(r) else np.nan
            wr_mat[i, j] = (r > 0).mean() * 100 if len(r) else np.nan

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6))

    # 均值
    vmax = max(abs(np.nanmin(mean_mat)), abs(np.nanmax(mean_mat)))
    im1 = ax1.imshow(mean_mat, cmap="RdBu_r", vmin=-vmax, vmax=vmax, aspect="auto")
    ax1.set_yticks(range(len(years)))
    ax1.set_yticklabels([f"{yr} {'熊' if yr=='2022' else '震' if yr=='2023' else '牛'}" for yr in years])
    ax1.set_xticks(range(len(labels)))
    ax1.set_xticklabels(labels, rotation=30, ha="right", fontsize=9)
    ax1.set_title("各年度×卖点 平均收益（%）", pad=8)
    for i in range(len(years)):
        for j in range(len(exit_cols)):
            v = mean_mat[i, j]
            color = "white" if abs(v) > vmax * 0.5 else "#111"
            ax1.text(j, i, f"{v:+.2f}", ha="center", va="center",
                     fontsize=9, color=color, fontweight="bold")
    fig.colorbar(im1, ax=ax1, fraction=0.025, pad=0.01, label="均值 %")

    # 胜率
    im2 = ax2.imshow(wr_mat, cmap="RdBu_r", vmin=35, vmax=65, aspect="auto")
    ax2.set_yticks(range(len(years)))
    ax2.set_yticklabels([f"{yr} {'熊' if yr=='2022' else '震' if yr=='2023' else '牛'}" for yr in years])
    ax2.set_xticks(range(len(labels)))
    ax2.set_xticklabels(labels, rotation=30, ha="right", fontsize=9)
    ax2.set_title("各年度×卖点 上涨概率（%，50% 是随机基准）", pad=8)
    for i in range(len(years)):
        for j in range(len(exit_cols)):
            v = wr_mat[i, j]
            color = "white" if abs(v - 50) > 8 else "#111"
            ax2.text(j, i, f"{v:.1f}", ha="center", va="center",
                     fontsize=9, color=color, fontweight="bold")
    fig.colorbar(im2, ax=ax2, fraction=0.025, pad=0.01, label="胜率 %")

    fig.suptitle("年度 × 卖点 表现矩阵", fontsize=14, fontweight="bold", y=1.00)
    fig.text(0.99, 0.005, "量化验证室 · ep18 · 粉丝投稿", ha="right", fontsize=8, color="#888")
    plt.tight_layout()
    plt.savefig(out / "04_yearly_heatmap.png")
    plt.close()


def fig5_market_regime(df: pd.DataFrame, out: Path) -> None:
    """大盘环境分层：按上证综指当日涨跌幅分桶，看不同环境下策略表现。"""
    df = df.dropna(subset=["szzz_pct"]).copy()
    if df.empty:
        print("[warn] 上证综指数据为空，跳过 fig5")
        return

    # 分 5 桶
    bins = [-np.inf, -1.5, -0.5, 0.5, 1.5, np.inf]
    bin_labels = ["大盘跌 >1.5%", "跌 0.5~1.5%", "震荡 ±0.5%", "涨 0.5~1.5%", "大盘涨 >1.5%"]
    df["regime"] = pd.cut(df["szzz_pct"], bins=bins, labels=bin_labels)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5.5))

    exit_cols = [
        ("r_t1_open", "T+1 开盘（粉丝默认）", C_BEAR),
        ("r_t1_close", "T+1 收盘（实操最优）", C_HIGHLIGHT),
        ("r_t5_close", "T+5 收盘", C_BULL),
    ]
    n_bins = len(bin_labels)
    width = 0.27

    for i, (col, label, color) in enumerate(exit_cols):
        means, wrs, counts = [], [], []
        for reg in bin_labels:
            r = df[df["regime"] == reg][col].dropna().values
            means.append(np.mean(r) if len(r) else 0)
            wrs.append((r > 0).mean() * 100 if len(r) else 0)
            counts.append(len(r))

        xs = np.arange(n_bins) + i * width - width
        ax1.bar(xs, means, width, color=color, alpha=0.85, label=label, edgecolor="white", linewidth=0.5)
        ax2.bar(xs, wrs, width, color=color, alpha=0.85, label=label, edgecolor="white", linewidth=0.5)

    # 大盘环境样本数 注释
    sample_counts = df.groupby("regime", observed=True).size()
    note = "  ".join([f"{reg}: N={sample_counts.get(reg, 0)}" for reg in bin_labels])

    for ax, title, ylab, ref_line, ref_label in [
        (ax1, "策略在不同大盘环境的平均收益", "平均收益 (%)", 0, None),
        (ax2, "策略在不同大盘环境的上涨概率", "上涨概率 (%)", 50, "50% 基准"),
    ]:
        ax.axhline(ref_line, color=C_BEAR if ref_label else "#888",
                   linestyle="--" if ref_label else "-",
                   linewidth=1, alpha=0.7,
                   label=ref_label if ref_label else None)
        ax.set_xticks(range(n_bins))
        ax.set_xticklabels(bin_labels, rotation=20, ha="right", fontsize=9)
        ax.set_ylabel(ylab)
        ax.set_title(title, pad=8)
        ax.legend(loc="upper left", frameon=False, fontsize=8)
        ax.grid(True, axis="y")

    fig.suptitle("大盘环境分层 · 上证综指当日涨跌幅分桶", fontsize=14, fontweight="bold", y=1.02)
    fig.text(0.5, -0.04, note, ha="center", fontsize=8, color="#666")
    fig.text(0.99, 0.005, "量化验证室 · ep18 · 粉丝投稿", ha="right", fontsize=8, color="#888")
    plt.tight_layout()
    plt.savefig(out / "05_market_regime.png")
    plt.close()


# ── 主流程 ────────────────────────────────────────────────────────────────────

def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    setup_style()

    print("[1/3] 收集 trade-level 数据...")
    df = collect_records()
    df.to_parquet(OUT_DIR / "records.parquet", index=False)
    print(f"  → 信号总数: {len(df)}")

    print("[2/3] 生成汇总表...")
    summary = build_summary(df)
    summary.to_csv(OUT_DIR / "summary.csv", index=False, float_format="%.4f")
    print(summary.to_string(index=False))

    print("\n[3/3] 出图...")
    fig1_exit_curve(df, OUT_DIR)
    print("  ✓ 01_exit_curve.png")
    fig2_return_dist(df, OUT_DIR)
    print("  ✓ 02_return_dist.png")
    fig3_pnl_accumulation(df, OUT_DIR)
    print("  ✓ 03_pnl_accumulation.png")
    fig4_yearly_heatmap(df, OUT_DIR)
    print("  ✓ 04_yearly_heatmap.png")
    fig5_market_regime(df, OUT_DIR)
    print("  ✓ 05_market_regime.png")
    print(f"\n输出目录: {OUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
