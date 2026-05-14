# run/publish.py
"""一键发布流程总入口。

执行顺序：
  1. 运行全量三段回测
  2. Walk-Forward 滚动窗口验证
  3. 路径分析 → 自动生成 findings（始终计算，不依赖注册表硬编码）
  4. 生成社媒卡片 HTML
  4. 自动截图三张卡片 PNG
  5. 生成小红书正文文案（写入 txt 文件）
  6. 更新 docs/content-plan.md 对应期号状态
  7. 打开截图 + 文案，等待人工发布

用法：
    python run/publish.py --strategy eod
    python run/publish.py --strategy limitup --hold-days 1 --max-stocks 200
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from datetime import date as date_cls
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest.path_analysis import auto_findings, compute as compute_path
from backtest.permutation_test import run_combined as run_permutation
from backtest.rolling_backtest import auto_window_months, run_rolling, summarize
from backtest.social_cards import generate_social_cards, render_multi_nav_card
from backtest.multi_hold_nav import (
    NAV_COLORS, compute_nav_from_trades, make_chart_labels, make_year_breaks,
)
from run.generate_post import generate as generate_post
from run.run_strategy import (
    BACKTEST_PARAMS, BUFFER_START, OVERALL_END, OVERALL_START,
    SPLIT_PERIODS, _build_signal_fn, _load_data, _run_split,
)
from run.screenshot_cards import screenshot_cards
from run.post_scorer import score_post
from run.strategy_registry import get_strategy
from signals.exit.fixed_hold import FixedHoldExit

CONTENT_PLAN = Path(__file__).parent.parent / "docs" / "content-plan.md"


# ── content-plan.md 更新 ──────────────────────────────────────────────────────

def _update_content_plan(cfg, results: tuple, screenshots: list[str], post_path: str) -> None:
    """在 content-plan.md 中将对应期号标记为「已生成，待发布」。"""
    if not CONTENT_PLAN.exists():
        return

    text    = CONTENT_PLAN.read_text(encoding="utf-8")
    r_tr, r_vl, r_te = results
    m_tr = r_tr.metrics
    m_vl = r_vl.metrics
    m_te = r_te.metrics

    # 找到对应期号的 ⬜ 状态行，替换为生成时间
    marker    = f"### ⬜ 第{cfg.issue_num}期｜"
    new_status = (
        f"### 🟡 第{cfg.issue_num}期｜"
    )
    text = text.replace(marker, new_status, 1)

    # 更新 **状态：** 行
    today = date_cls.today().strftime("%Y-%m-%d")
    text = re.sub(
        rf"(### 🟡 第{cfg.issue_num}期.*?\n\*\*状态：\*\* )待执行",
        rf"\1卡片已生成 {today}，待发布",
        text,
        flags=re.DOTALL,
    )

    # 追加回测结果
    result_block = (
        f"\n**回测结果（全量）**\n"
        f"- 2022训练：{int(m_tr.get('trade_count',0))}笔，"
        f"胜率{m_tr.get('win_rate',0):.1%}，年化{m_tr.get('annual_return',0):+.1%}\n"
        f"- 2023验证：{int(m_vl.get('trade_count',0))}笔，"
        f"胜率{m_vl.get('win_rate',0):.1%}，年化{m_vl.get('annual_return',0):+.1%}\n"
        f"- 2024测试：{int(m_te.get('trade_count',0))}笔，"
        f"胜率{m_te.get('win_rate',0):.1%}，年化{m_te.get('annual_return',0):+.1%}\n"
        f"- 截图：{', '.join(Path(p).name for p in screenshots)}\n"
        f"- 文案：{Path(post_path).name}\n"
    )

    # 插入到期号 section 下第一个 --- 之前
    pattern = rf"(### 🟡 第{cfg.issue_num}期.*?)(---)"
    text = re.sub(pattern, rf"\1{result_block}\n---", text, count=1, flags=re.DOTALL)

    CONTENT_PLAN.write_text(text, encoding="utf-8")
    print(f"[计划] content-plan.md 已更新 → 第{cfg.issue_num}期")


# ── 主流程 ────────────────────────────────────────────────────────────────────

def publish(strategy_key: str, hold_days: int = 1) -> None:
    """发布流程始终使用全量数据，不支持 max_stocks 抽样。"""
    cfg        = get_strategy(strategy_key)
    output_dir = Path("output") / f"ep{cfg.issue_num:02d}-{strategy_key}"
    output_dir.mkdir(parents=True, exist_ok=True)
    t_total    = time.time()

    print(f"\n{'='*55}")
    print(f"  发布流程：{cfg.strategy_name}（第{cfg.issue_num}期）")
    print(f"  数据：全量沪深主板（排除ST/科创/创业板）")
    print(f"{'='*55}\n")

    # ── 1. 数据加载（全量，无 max_stocks）───────────────────────────────────
    trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(
        cfg, max_stocks=None
    )

    # ── 2. 三段回测 ───────────────────────────────────────────────────────
    signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, bars_by_date)
    print("\n[回测] 开始运行...")
    t1 = time.time()
    # 合并策略专用引擎参数（打板等特殊模式），不影响其他策略
    import copy
    run_params = None
    if cfg.engine_params_extra:
        run_params = copy.deepcopy(BACKTEST_PARAMS)
        run_params["backtest"].update(cfg.engine_params_extra)

    result_train, result_val, result_test = _run_split(
        signal_fn, trading_days, bars_by_date,
        exits=[FixedHoldExit(hold_days=hold_days)],
        params=run_params,
    )
    print(f"[回测] 完成，耗时 {time.time()-t1:.1f}s")

    # ── 3. Walk-Forward 滚动窗口验证 ─────────────────────────────────────
    avg_trades = sum(
        r.metrics.get("trade_count", 0) for r in (result_train, result_val, result_test)
    ) / 3
    window_months, step_months = auto_window_months(avg_trades)
    print(f"\n[滚动] Walk-Forward 验证（{window_months}个月窗口 / {step_months}个月步长）...")
    rolling_results = run_rolling(
        signal_fn, trading_days, bars_by_date,
        start=OVERALL_START, end=OVERALL_END,
        window_months=window_months, step_months=step_months,
        hold_days=hold_days,
    )
    rolling_summary = summarize(rolling_results)

    # ── 4. 路径分析 + Permutation Test → findings ────────────────────────
    print("[分析] 路径分析中...")
    path_stats   = [compute_path(r.trades, trading_days, bars_by_date)
                    for r in (result_train, result_val, result_test)]
    metrics_list = [r.metrics for r in (result_train, result_val, result_test)]

    print("[分析] Permutation Test（1000次随机化检验）...")
    perm = run_permutation([result_train, result_val, result_test], n_iter=1000)
    if perm:
        print(f"[分析] 真实夏普百分位：{perm['percentile']:.0%}（{perm['real_sharpe']:+.2f} vs 随机均值 {perm['random_mean']:+.2f}）")

    findings = auto_findings(path_stats, metrics_list, cfg.passed, rolling_summary, perm)

    # ── 4. 多持仓期对比卡（可选）─────────────────────────────────────────
    extra_card_html = ""
    if cfg.multi_hold_days:
        print("[多持仓] 计算对比 NAV 曲线...")
        all_trades = (
            result_train.trades + result_val.trades + result_test.trades
        )
        series_data = []
        range_days  = None
        for hd in cfg.multi_hold_days:
            rdays, nav_pct = compute_nav_from_trades(
                all_trades, daily_bars, trading_days, hd
            )
            if range_days is None:
                range_days = rdays
            final_str = f"{nav_pct[-1]:+.1f}%" if nav_pct else "N/A"
            series_data.append({
                "label": f"持仓{hd}日",
                "color": NAV_COLORS.get(hd, "#AEAEB2"),
                "data":  nav_pct,
                "final": final_str,
            })
        if range_days and series_data:
            extra_card_html = render_multi_nav_card(
                issue_num=cfg.issue_num,
                series_data=series_data,
                range_days=range_days,
            )
            print(f"[多持仓] 对比卡已生成（{len(series_data)} 条曲线）")

    # ── 5. 生成社媒卡片 HTML ──────────────────────────────────────────────
    cards_path = str(output_dir / "cards.html")
    generate_social_cards(
        result_train=result_train, result_val=result_val, result_test=result_test,
        benchmark_bars=szzz_bars,
        signal_type=cfg.signal_type, strategy_name=cfg.strategy_name,
        strategy_conditions=cfg.strategy_conditions, passed=cfg.passed,
        insight=cfg.insight, cover_description=cfg.cover_description,
        cover_type=cfg.cover_type, issue_num=cfg.issue_num,
        insight_title=cfg.insight_title, summary=cfg.summary, findings=findings,
        nav_chart_subtitle=cfg.nav_chart_subtitle,
        cover_hook_lines=cfg.cover_hook_lines,
        cover_b_strategy_1_name=cfg.cover_b_strategy_1_name,
        cover_b_strategy_1_result=cfg.cover_b_strategy_1_result,
        cover_b_strategy_1_pass=cfg.cover_b_strategy_1_pass,
        cover_b_strategy_2_name=cfg.cover_b_strategy_2_name,
        cover_b_strategy_2_result=cfg.cover_b_strategy_2_result,
        cover_b_strategy_2_pass=cfg.cover_b_strategy_2_pass,
        # 扫盲页
        explainer_title=cfg.explainer_title,
        explainer_body=cfg.explainer_body,
        explainer_chart_type=cfg.explainer_chart_type,
        explainer_chart_label=cfg.explainer_chart_label,
        # 多持仓期对比卡
        extra_card_html=extra_card_html,
        # 免责声明页
        upcoming_1_name=cfg.upcoming_1_name,
        upcoming_1_teaser=cfg.upcoming_1_teaser,
        upcoming_1_emoji=cfg.upcoming_1_emoji,
        upcoming_2_name=cfg.upcoming_2_name,
        upcoming_2_teaser=cfg.upcoming_2_teaser,
        upcoming_2_emoji=cfg.upcoming_2_emoji,
        output_path=cards_path, auto_open=False,
    )
    print(f"[卡片] HTML → {cards_path}")

    # ── 5. 自动截图 ───────────────────────────────────────────────────────
    print("[截图] 开始截图...")
    screenshots = screenshot_cards(cards_path, str(output_dir / "screenshots"))

    # ── 6. 生成正文文案 ───────────────────────────────────────────────────
    post_text  = generate_post(cfg, result_train, result_val, result_test, hold_days)
    post_path  = str(output_dir / "post.txt")
    Path(post_path).write_text(post_text, encoding="utf-8")
    print(f"[文案] → {post_path}")

    # ── 6.5 NoteRx 帖子评分 ──────────────────────────────────────────────────
    score_report = score_post(post_text, cfg)
    score_path   = str(output_dir / "score_report.txt")
    Path(score_path).write_text(score_report, encoding="utf-8")
    print(f"[评分] → {score_path}")

    # ── 7. 更新 content-plan.md ───────────────────────────────────────────
    _update_content_plan(
        cfg, (result_train, result_val, result_test), screenshots, post_path
    )

    print(f"\n[完成] 总耗时 {time.time()-t_total:.1f}s")
    print("\n" + "─"*55)
    print("  接下来需要你手动完成：")
    n_cards = 6 if cfg.multi_hold_days else 5
    print(f"  1. 检查{n_cards}张截图（封面/扫盲卡/数据卡{'//持仓对比' if cfg.multi_hold_days else ''}/结论卡/免责声明）")
    print("  2. 根据 post.txt 修改文案（可选）")
    print("  3. 上传截图到小红书并发布")
    print("  4. 发布后在 content-plan.md 更新互动数据")
    print("─"*55)

    # macOS：打开截图 + 文案
    import platform
    if platform.system() == "Darwin":
        subprocess.run(["open"] + screenshots + [post_path])


def main():
    parser = argparse.ArgumentParser(
        description="一键发布策略回测社媒卡片（始终使用全量数据）\n"
                    "调试用抽样请使用 run_strategy.py --max-stocks N"
    )
    parser.add_argument("--strategy", "-s", required=True)
    parser.add_argument("--hold-days", type=int, default=1)
    args = parser.parse_args()
    publish(args.strategy, hold_days=args.hold_days)


if __name__ == "__main__":
    main()
