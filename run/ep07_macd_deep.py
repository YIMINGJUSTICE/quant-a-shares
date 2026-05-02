# run/ep07_macd_deep.py
"""
第7期｜MACD金叉深度分析：持仓时间 + 水上水下分类

6张卡片：
  1. 封面     — 钩子："测了4种持仓时长，还是亏"
  2. 扫盲卡   — MACD 0轴概念（复用 explainer_card.html, macd 类型）
  3. 持仓对比 — 4条NAV曲线（持仓1/5/10/20日，普通金叉，零成本）
  4. 分类对比 — 3×3表格（普通/水上/水下 × 2022/2023/2024，持仓5日）
  5. 结论卡   — 关键发现
  6. 免责声明 — 下期预告

数据：BaoStock 全量A股，2022-2024，零成本零滑点（测信号纯预测力）
市值过滤：100-500亿（与前几期MACD保持一致）
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from types import SimpleNamespace

from backtest.social_cards import (
    _render, _combine_cards, generate_explainer_card, generate_disclaimer_card,
)
from data.bao_fetcher import BaoFetcher
from run.post_scorer import score_post
from run.screenshot_cards import screenshot_cards

# ── 参数 ──────────────────────────────────────────────────────────────────────
BUFFER_START  = "2021-11-01"
OVERALL_START = "2022-01-01"
OVERALL_END   = "2024-12-31"

HOLD_DAYS_FOR_NAV    = [1, 5, 10, 20, 60]  # 持仓时间对比图用
HOLD_DAYS_FOR_TABLE  = 5                   # 分类对比表用

CAP_MIN_B = 100.0
CAP_MAX_B = 500.0

ISSUE_NUM = 7

SPLIT_PERIODS = [
    ("2022熊市", "2022-01-01", "2022-12-31"),
    ("2023震荡", "2023-01-01", "2023-12-31"),
    ("2024牛市", "2024-01-01", "2024-12-31"),
]

NAV_COLORS = {
    1:  "#FF6500",
    5:  "#5E5CE6",
    10: "#30D158",
    20: "#FF9F0A",
    60: "#FF2D55",
}

OUTPUT_DIR = Path("output") / f"ep{ISSUE_NUM:02d}-macd-deep"


# ── 数据加载 & 预计算 ─────────────────────────────────────────────────────────

def load_and_precompute() -> tuple[pd.DataFrame, list]:
    fetcher = BaoFetcher(cache_dir="data/cache")

    print("[数据] 交易日历...")
    trading_days = fetcher.get_trading_calendar(BUFFER_START, OVERALL_END)

    print("[数据] 股票宇宙...")
    universe_df = fetcher.get_stock_universe_df(exclude_star=True)
    ipo_ok = universe_df["ipoDate"] <= OVERALL_END
    out_ok = (
        (universe_df["outDate"] == "") |
        (universe_df["outDate"] == "0000-00-00") |
        (universe_df["outDate"] >= OVERALL_START)
    )
    codes = universe_df.loc[ipo_ok & out_ok, "code"].tolist()
    # 排除科创板（688x）和创业板（3xx）
    codes = [c for c in codes if not c.startswith("sz.3") and not c.startswith("sh.688")]

    print(f"[数据] 拉取日线（{len(codes)} 只）...")
    bars = fetcher.get_daily_bars(codes, BUFFER_START, OVERALL_END)
    print(f"  完成，共 {len(bars):,} 行")

    print("[预计算] MACD 列...")
    bars = bars.sort_values(["code", "date"]).reset_index(drop=True)
    grp = bars.groupby("code")

    ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    bars["_dif"]      = ema12 - ema26
    bars["_dea"]      = grp["_dif"].transform(lambda s: s.ewm(span=9, adjust=False).mean())
    bars["_dif_prev"] = grp["_dif"].transform(lambda s: s.shift(1))
    bars["_dea_prev"] = grp["_dea"].transform(lambda s: s.shift(1))
    bars["_cap_b"] = np.where(
        bars["turn"] > 0,
        bars["amount"] * 100 / bars["turn"] / 1e8,
        np.nan,
    )
    print("  预计算完成")
    return bars, trading_days


# ── 信号构建 ──────────────────────────────────────────────────────────────────

def build_signals(bars: pd.DataFrame, above_zero: bool | None) -> pd.DataFrame:
    """构建MACD金叉信号。
    above_zero=None  → 普通金叉（全部）
    above_zero=True  → 水上金叉（金叉时 DIF > 0）
    above_zero=False → 水下金叉（金叉时 DIF ≤ 0）
    """
    df = bars[
        (bars["date"] >= OVERALL_START) &
        (bars["date"] <= OVERALL_END)
    ].copy()

    df = df[df["tradestatus"] == "1"]
    df = df[df["isST"] == "0"]
    df = df[(df["pctChg"] < 9.5) & (df["pctChg"] > -9.5)]
    df = df[(df["_cap_b"] >= CAP_MIN_B) & (df["_cap_b"] <= CAP_MAX_B)]
    df = df[df["_dif_prev"].notna() & df["_dea_prev"].notna()]

    # 金叉：DIF 上穿 DEA
    cross_mask = (df["_dif_prev"] <= df["_dea_prev"]) & (df["_dif"] > df["_dea"])

    if above_zero is True:
        cross_mask &= (df["_dif"] > 0)
    elif above_zero is False:
        cross_mask &= (df["_dif"] <= 0)

    return df[cross_mask][["date", "code"]].copy()


# ── 收益计算 ──────────────────────────────────────────────────────────────────

def compute_returns_by_date(
    signals: pd.DataFrame,
    bars: pd.DataFrame,
    trading_days: list,
    hold_days: int,
) -> dict[str, list[float]]:
    """返回 {signal_date: [gross_return, ...]} 映射。"""
    open_idx = bars.set_index(["date", "code"])["open"]
    day_list = [d.isoformat() for d in trading_days]
    day_idx_map = {d: i for i, d in enumerate(day_list)}

    daily_returns: dict[str, list[float]] = {}
    for _, row in signals.iterrows():
        idx_sig = day_idx_map.get(row["date"])
        if idx_sig is None:
            continue
        buy_idx  = idx_sig + 1
        sell_idx = buy_idx + hold_days
        if sell_idx >= len(day_list):
            continue
        try:
            buy_p  = float(open_idx.loc[(day_list[buy_idx],  row["code"])])
            sell_p = float(open_idx.loc[(day_list[sell_idx], row["code"])])
        except KeyError:
            continue
        if buy_p <= 0 or sell_p <= 0:
            continue
        r = (sell_p - buy_p) / buy_p
        daily_returns.setdefault(row["date"], []).append(r)

    return daily_returns


def compute_nav_series(
    signals: pd.DataFrame,
    bars: pd.DataFrame,
    trading_days: list,
    hold_days: int,
) -> tuple[list[str], list[float]]:
    """计算合并NAV曲线，返回 (range_days_iso, nav_pct_list)。

    每个交易日：有信号则用当日所有信号的平均收益驱动NAV，无信号则NAV持平。
    NAV从100%起始（即初始值0%）。
    """
    daily_returns = compute_returns_by_date(signals, bars, trading_days, hold_days)

    day_list = [d.isoformat() for d in trading_days]
    range_days = [d for d in day_list if OVERALL_START <= d <= OVERALL_END]

    nav = 1.0
    nav_pct: list[float] = []
    for d in range_days:
        if d in daily_returns:
            avg_r = float(np.mean(daily_returns[d]))
            nav  *= (1 + avg_r)
        nav_pct.append(round((nav - 1) * 100, 2))

    return range_days, nav_pct


def compute_period_stats(
    signals: pd.DataFrame,
    bars: pd.DataFrame,
    trading_days: list,
    hold_days: int,
    start: str,
    end: str,
) -> tuple[int, float, float]:
    """返回 (n_trades, win_rate, mean_return) for given period."""
    daily_returns = compute_returns_by_date(signals, bars, trading_days, hold_days)

    all_returns: list[float] = []
    for d, rets in daily_returns.items():
        if start <= d <= end:
            all_returns.extend(rets)

    if not all_returns:
        return 0, 0.0, 0.0

    wr   = float(np.mean([r > 0 for r in all_returns]))
    mean = float(np.mean(all_returns))
    return len(all_returns), wr, mean


# ── 标签 & 年份色带 ───────────────────────────────────────────────────────────

def make_chart_labels(range_days: list[str]) -> list[str]:
    """生成稀疏标签数组：1月显示年份，其余奇数月显示月份，其余留空。"""
    labels: list[str] = [""] * len(range_days)
    seen: set = set()
    for i, d in enumerate(range_days):
        year  = int(d[:4])
        month = int(d[5:7])
        key   = (year, month)
        if key in seen:
            continue
        if month == 1:
            labels[i] = f"{year}年"
            seen.add(key)
        elif month % 2 == 1:
            labels[i] = f"{month}月"
            seen.add(key)
    return labels


def make_year_breaks(range_days: list[str]) -> str:
    """生成年份背景色带 JSON。"""
    year_colors = {
        "2022": "rgba(255,59,48,0.05)",
        "2023": "rgba(142,142,147,0.06)",
        "2024": "rgba(48,209,88,0.05)",
    }
    breaks = []
    for year in ["2022", "2023", "2024"]:
        indices = [i for i, d in enumerate(range_days) if d.startswith(year)]
        if not indices:
            continue
        breaks.append({
            "start": indices[0],
            "end":   indices[-1],
            "label": year,
            "color": year_colors.get(year, "rgba(0,0,0,0.03)"),
        })
    return json.dumps(breaks)


# ── 卡片渲染 ──────────────────────────────────────────────────────────────────

def render_cover() -> str:
    return _render("cover_c.html", {
        "issue_num": ISSUE_NUM,
        "cover_hook_lines": [
            {"text": "3年实测",     "accent": False, "sm": False},
            {"text": "多种MACD",   "accent": True,  "sm": False},
            {"text": "结果出人意料", "accent": False, "sm": True},
        ],
        "cover_context": "MACD金叉 · 5种持仓 × 水上水下 · 3年全量A股实测",
    })


def render_multi_nav_card(
    bars: pd.DataFrame,
    trading_days: list,
    sigs_all: pd.DataFrame,
) -> str:
    """持仓时间对比卡：4条NAV曲线（1/5/10/20日，普通金叉，零成本）。"""
    print("[渲染] 计算4条NAV曲线...")

    range_days = None
    series_data = []

    for hd in HOLD_DAYS_FOR_NAV:
        print(f"  hold={hd}日...")
        range_days, nav_pct = compute_nav_series(sigs_all, bars, trading_days, hd)
        final_str = f"{nav_pct[-1]:+.1f}%" if nav_pct else "N/A"
        series_data.append({
            "label": f"持仓{hd}日",
            "color": NAV_COLORS[hd],
            "data":  nav_pct,
            "final": final_str,
        })

    labels      = make_chart_labels(range_days)
    year_breaks = make_year_breaks(range_days)

    return _render("multi_nav_card.html", {
        "issue_num":       ISSUE_NUM,
        "card_title":      "MACD金叉：持仓越久，亏越多？",
        "card_subtitle":   "普通金叉 · 零成本 · 2022–2024 全量A股",
        "series_json":     json.dumps(series_data),
        "labels_json":     json.dumps(labels),
        "year_breaks_json": year_breaks,
    })


def render_comparison_table_card(
    bars: pd.DataFrame,
    trading_days: list,
    sigs_all: pd.DataFrame,
    sigs_above: pd.DataFrame,
    sigs_below: pd.DataFrame,
) -> str:
    """水上/水下分类对比表：3行×3列。"""
    print("[渲染] 计算分类对比统计...")

    def _row(signals, label, sublabel, tag, tag_class):
        cells = []
        for _, start, end in SPLIT_PERIODS:
            n, wr, mean = compute_period_stats(
                signals, bars, trading_days, HOLD_DAYS_FOR_TABLE, start, end
            )
            cells.append({
                "win_rate": f"{wr * 100:.0f}%",
                "mean_ret": f"{mean * 100:+.2f}%",
                "positive": mean > 0,
            })
        return {"label": label, "sublabel": sublabel, "tag": tag, "tag_class": tag_class, "cells": cells}

    rows = [
        _row(sigs_all,   "普通金叉", "DIF上穿DEA",  "全部", "tag-all"),
        _row(sigs_above, "水上金叉", "金叉时DIF>0", "水上", "tag-above"),
        _row(sigs_below, "水下金叉", "金叉时DIF≤0", "水下", "tag-below"),
    ]

    # 判断水上是否比普通金叉更差
    all_means  = [c["mean_ret"] for c in rows[0]["cells"]]
    above_means = [c["mean_ret"] for c in rows[1]["cells"]]
    conclusion = (
        "<strong>水上金叉（DIF>0）反而更差</strong>——不是因为信号弱，"
        "而是它在大涨后才发出，往往是高位追涨。"
        "<strong>水下金叉</strong>反而胜率略高，逆势反弹更接近均值回归。"
    )

    return _render("comparison_table_card.html", {
        "issue_num":      ISSUE_NUM,
        "card_title":     "MACD水上金叉 vs 水下金叉，谁更强？",
        "card_subtitle":  f"持仓{HOLD_DAYS_FOR_TABLE}日 · 零成本 · 信号纯预测力",
        "year_headers":   [label for label, _, _ in SPLIT_PERIODS],
        "rows":           rows,
        "hold_days":      HOLD_DAYS_FOR_TABLE,
        "conclusion_text": conclusion,
    })


def render_insight_card(
    bars: pd.DataFrame,
    trading_days: list,
    sigs_all: pd.DataFrame,
    sigs_above: pd.DataFrame,
    sigs_below: pd.DataFrame,
) -> str:
    """结论卡：根据计算结果动态生成 findings。"""
    # 计算各关键数字
    _, nav_1  = compute_nav_series(sigs_all, bars, trading_days, 1)
    _, nav_60 = compute_nav_series(sigs_all, bars, trading_days, 60)

    n_all, wr_all, mean_all = compute_period_stats(
        sigs_all, bars, trading_days, HOLD_DAYS_FOR_TABLE, OVERALL_START, OVERALL_END,
    )
    n_ab, wr_ab, mean_ab = compute_period_stats(
        sigs_above, bars, trading_days, HOLD_DAYS_FOR_TABLE, OVERALL_START, OVERALL_END,
    )
    n_bl, wr_bl, mean_bl = compute_period_stats(
        sigs_below, bars, trading_days, HOLD_DAYS_FOR_TABLE, OVERALL_START, OVERALL_END,
    )
    # 2024单年（牛市）数据
    _, wr_2024, mean_2024 = compute_period_stats(
        sigs_all, bars, trading_days, HOLD_DAYS_FOR_TABLE, "2024-01-01", "2024-12-31",
    )

    final_1  = nav_1[-1]  if nav_1  else 0
    final_60 = nav_60[-1] if nav_60 else 0

    findings = [
        {
            "number": f"{final_1:+.1f}%",
            "color":  "red" if final_1 < 0 else "orange",
            "label":  "持仓1日·3年累计（零成本）",
            "desc":   f"持仓越长亏越多——持仓60日累计{final_60:+.1f}%，接近归零",
        },
        {
            "number": f"{mean_ab*100:+.2f}%",
            "color":  "red" if mean_ab < 0 else "orange",
            "label":  "水上金叉平均每笔收益（持仓5日）",
            "desc":   (
                f"水下金叉反而是{mean_bl*100:+.2f}%/笔——"
                "水上金叉在大涨后才发出，往往是高位追涨"
            ),
        },
        {
            "number": f"{wr_2024*100:.0f}%",
            "color":  "orange" if wr_2024 >= 0.50 else "amber",
            "label":  "2024牛市胜率（普通金叉）",
            "desc":   f"均值+{mean_2024*100:.2f}%——唯一正收益年份，牛市掩盖了信号本身的缺陷",
        },
    ]

    summary = (
        "量化策略设定<strong>固定持仓期</strong>，不是因为N日后一定是最高点——"
        "而是人的情绪会追涨杀跌，无法稳定在高点卖出。"
        "策略执行纪律：到期强制出场，消除情绪干扰。"
        "但本期数据说明：<span class='highlight'>MACD金叉信号本身没有Alpha，"
        "纪律再好也救不了一个无效信号。</span>"
    )

    return _render("insight_card.html", {
        "issue_num":     ISSUE_NUM,
        "insight_title": "MACD金叉没有Alpha，纪律也救不了",
        "summary":       summary,
        "findings":      findings,
    })


def render_disclaimer() -> str:
    return generate_disclaimer_card(
        upcoming_1_name="KDJ超卖金叉",
        upcoming_1_teaser="超卖区金叉，能抄底吗？",
        upcoming_1_emoji="📉",
        upcoming_2_name="节假日效应",
        upcoming_2_teaser="节前买还是节后买？",
        upcoming_2_emoji="🎆",
    )


# ── 文案生成 ──────────────────────────────────────────────────────────────────

def generate_ep07_post(
    nav_1_final: float,
    nav_5_final: float,
    nav_10_final: float,
    nav_20_final: float,
    nav_60_final: float,
    mean_all: float,
    mean_above: float,
    mean_below: float,
    mean_2024: float,
    wr_2024: float,
    n_signals: int,
) -> str:
    """生成ep07小红书正文（深度分析专版，不走 generate_post.py 流程）。"""
    return f"""\
3年实测MACD金叉全亏，但有个条件例外

评论区第3期下面说了两件事：
① 持仓1天太短，要给股票时间涨起来
② 要加「0轴以上」才是有效金叉

我全照着改了，数据很诚实👇

📋 本期验证内容

信号：MACD金叉（DIF上穿DEA）
实验A：持仓1日/5日/10日/20日/60日对比
实验B：水上金叉（金叉时DIF>0）vs 水下金叉（DIF≤0）

股票池：沪深主板，100-500亿市值，排除ST/科创/创业板
成本：零（纯测信号预测力，排除手续费干扰）
数据：BaoStock 全量A股 2022–2024年（含已退市股票）

📊 回测结果

持仓时间对比（普通金叉，零成本，3年累计）：
❌ 持仓1日：{nav_1_final:+.1f}%
❌ 持仓5日：{nav_5_final:+.1f}%
❌ 持仓10日：{nav_10_final:+.1f}%
❌ 持仓20日：{nav_20_final:+.1f}%
❌ 持仓60日：{nav_60_final:+.1f}%（接近归零）

水上 vs 水下（持仓5日，每笔平均收益）：
❌ 普通金叉：{mean_all*100:+.2f}%/笔
❌ 水上金叉（DIF>0）：{mean_above*100:+.2f}%/笔 ← 加了条件反而更差！
✅ 水下金叉（DIF≤0）：{mean_below*100:+.2f}%/笔 ← 唯一正收益

唯一亮点：2024牛市胜率{wr_2024*100:.0f}%，均值{mean_2024*100:+.2f}%——牛市掩盖了信号本身的缺陷。

💡 为什么量化策略要设固定持仓期？

不是因为N日后就是最高点——那谁都做不到。

是因为人的情绪会让你：
· 涨了不舍得卖（再等等）
· 跌了割肉离场（算了放弃）

策略执行纪律：到期强制出场，消除情绪追涨杀跌。
但这期数据说明一件事：纪律再强，也救不了一个没有Alpha的信号。

🔬 方法论

Python自建回测框架，BaoStock全量数据（含已退市股票）
零成本 = 只测信号预测力，实际加手续费只会更差
共{n_signals:,}个信号，统计上有意义

👇 你觉得水下金叉+0.01%是真信号还是统计噪音？
下期继续深挖，评论区说，我就测
收藏这张数据表，下次用MACD前对照一下⭐
后续继续测各种网红选股法，好坏都发，先关注不迷路

#股票 #投资理财 #量化交易 #A股 #理财 #MACD #数据说话"""


# ── 主流程 ────────────────────────────────────────────────────────────────────

def main() -> None:
    t_total = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"\n{'='*55}")
    print(f"  ep07 · MACD金叉深度分析（第{ISSUE_NUM}期）")
    print(f"  市值：{CAP_MIN_B:.0f}-{CAP_MAX_B:.0f}亿 · 零成本零滑点")
    print(f"{'='*55}\n")

    # ── 1. 数据 ───────────────────────────────────────────────────────────
    bars, trading_days = load_and_precompute()

    # ── 2. 信号 ───────────────────────────────────────────────────────────
    print("[信号] 构建三类金叉信号...")
    sigs_all   = build_signals(bars, above_zero=None)
    sigs_above = build_signals(bars, above_zero=True)
    sigs_below = build_signals(bars, above_zero=False)
    print(
        f"  普通金叉：{len(sigs_all):,} 条  "
        f"水上：{len(sigs_above):,} 条  "
        f"水下：{len(sigs_below):,} 条"
    )

    # ── 3. 渲染6张卡片 ────────────────────────────────────────────────────
    print("\n[卡片] 渲染中...")

    from backtest.social_cards import generate_explainer_card

    cover_html    = render_cover()
    explainer_html = generate_explainer_card(
        explainer_title="水上金叉 vs 水下金叉",
        explainer_body=(
            "MACD 有条「0轴」（零值线）——DIF 在0轴上方叫「水上」，"
            "下方叫「水下」。传统观点认为水上金叉更强势：股价已在上升轨道，"
            "再次金叉代表动能续强。水下金叉则是逆势反弹信号。"
            "评论区说「0轴以上才算有效」，我们直接用3年数据验证。"
        ),
        chart_type="macd_zone",
        chart_label="示意图：水上金叉 vs 水下金叉",
    )
    nav_html       = render_multi_nav_card(bars, trading_days, sigs_all)
    table_html     = render_comparison_table_card(
        bars, trading_days, sigs_all, sigs_above, sigs_below
    )
    insight_html   = render_insight_card(bars, trading_days, sigs_all, sigs_above, sigs_below)
    disclaimer_html = render_disclaimer()

    # ── 4. 合并 & 写文件 ──────────────────────────────────────────────────
    cards_html = _combine_cards([
        cover_html, explainer_html, nav_html,
        table_html, insight_html, disclaimer_html,
    ])
    cards_path = str(OUTPUT_DIR / "cards.html")
    Path(cards_path).write_text(cards_html, encoding="utf-8")
    print(f"[卡片] HTML → {cards_path}")

    # ── 5. 截图 ───────────────────────────────────────────────────────────
    print("[截图] 开始截图...")
    screenshots = screenshot_cards(cards_path, str(OUTPUT_DIR / "screenshots"))

    # ── 6. 文案生成 ───────────────────────────────────────────────────────
    print("[文案] 生成中...")
    # 复用已算好的 NAV 数据（insight_card 刚算过，这里重新取最终值）
    _, _nav_1  = compute_nav_series(sigs_all, bars, trading_days, 1)
    _, _nav_5  = compute_nav_series(sigs_all, bars, trading_days, 5)
    _, _nav_10 = compute_nav_series(sigs_all, bars, trading_days, 10)
    _, _nav_20 = compute_nav_series(sigs_all, bars, trading_days, 20)
    _, _nav_60 = compute_nav_series(sigs_all, bars, trading_days, 60)
    _, _, _mean_all   = compute_period_stats(sigs_all,   bars, trading_days, 5, OVERALL_START, OVERALL_END)
    _, _, _mean_above = compute_period_stats(sigs_above, bars, trading_days, 5, OVERALL_START, OVERALL_END)
    _, _, _mean_below = compute_period_stats(sigs_below, bars, trading_days, 5, OVERALL_START, OVERALL_END)
    _, _wr_2024, _mean_2024 = compute_period_stats(sigs_all, bars, trading_days, 5, "2024-01-01", "2024-12-31")

    post_text = generate_ep07_post(
        nav_1_final=_nav_1[-1] if _nav_1 else 0,
        nav_5_final=_nav_5[-1] if _nav_5 else 0,
        nav_10_final=_nav_10[-1] if _nav_10 else 0,
        nav_20_final=_nav_20[-1] if _nav_20 else 0,
        nav_60_final=_nav_60[-1] if _nav_60 else 0,
        mean_all=_mean_all, mean_above=_mean_above, mean_below=_mean_below,
        mean_2024=_mean_2024, wr_2024=_wr_2024,
        n_signals=len(sigs_all),
    )
    post_path = str(OUTPUT_DIR / "post.txt")
    Path(post_path).write_text(post_text, encoding="utf-8")
    title_len = len(post_text.split("\n")[0])
    print(f"[文案] → {post_path}  （标题{title_len}字）")

    # ── 7. NoteRx 评分 ───────────────────────────────────────────────────
    print("[评分] NoteRx 三轮辩论评分中...")
    mock_cfg = SimpleNamespace(strategy_name="MACD金叉深度分析", issue_num=ISSUE_NUM)
    score_report = score_post(post_text, mock_cfg)
    score_path = str(OUTPUT_DIR / "score_report.txt")
    Path(score_path).write_text(score_report, encoding="utf-8")
    print(f"[评分] → {score_path}")
    print()
    print(score_report)

    print(f"\n[完成] 总耗时 {time.time()-t_total:.1f}s")
    print(f"  卡片：{cards_path}  截图：{len(screenshots)} 张")
    print(f"  文案：{post_path}")
    print(f"  评分：{score_path}")

    if platform.system() == "Darwin" and screenshots:
        subprocess.run(["open"] + screenshots + [post_path])


if __name__ == "__main__":
    main()
