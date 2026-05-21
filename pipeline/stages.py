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
    """Stage 3: 构造信号函数。"""

    @property
    def name(self) -> str:
        return "signal"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _build_signal_fn

        cfg = context["strategy_config"]
        signal_fn = _build_signal_fn(
            cfg,
            context["daily_bars"],
            context["universe_df"],
            context["regime_dict"],
            context["bars_by_date"],
        )
        context["signal_fn"] = signal_fn
        return context


class BacktestStage(Stage):
    """Stage 4: 三段回测执行。"""

    @property
    def name(self) -> str:
        return "backtest"

    def run(self, context: dict, **kwargs) -> dict:
        from run.run_strategy import _run_split
        from signals.exit.fixed_hold import FixedHoldExit

        cfg = context["strategy_config"]
        hold_days = kwargs.get("hold_days", 1)

        # cfg.exits 显式声明 → 优先；否则 CLI --hold-days 转 FixedHoldExit
        # 注：cfg.exits 字段在 Task 8 才加，此处 defensive access
        cfg_exits = getattr(cfg, "exits", None) or None
        if cfg_exits:
            active_exits = cfg_exits
            if hold_days != 1:
                print(
                    f"[info] 策略 {cfg.key} cfg.exits 显式声明，忽略 --hold-days={hold_days}"
                )
        else:
            active_exits = [FixedHoldExit(hold_days=hold_days)]

        entry_basis = getattr(cfg, "entry_basis", "next_open")
        result_train, result_val, result_test = _run_split(
            context["signal_fn"],
            context["trading_days"],
            context["bars_by_date"],
            exits=active_exits,
            entry_basis=entry_basis,
        )
        context["result_train"] = result_train
        context["result_val"] = result_val
        context["result_test"] = result_test
        context["hold_days"] = hold_days
        return context


class AnalyzeStage(Stage):
    """Stage 5: 路径分析 + permutation + findings。"""

    @property
    def name(self) -> str:
        return "analyze"

    def run(self, context: dict, **kwargs) -> dict:
        from backtest.path_analysis import compute as compute_path
        from backtest.permutation_test import run_combined as run_permutation
        from content.shared.findings import auto_findings

        results = [context["result_train"], context["result_val"], context["result_test"]]
        path_stats = [
            compute_path(r.trades, context["trading_days"], context["bars_by_date"])
            for r in results
        ]
        metrics_list = [r.metrics for r in results]
        cfg = context["strategy_config"]

        perm = run_permutation(results, n_iter=1000)
        findings = auto_findings(path_stats, metrics_list, cfg.passed, None, perm)

        context["path_stats"] = path_stats
        context["permutation"] = perm
        context["findings"] = findings
        context["metrics_list"] = metrics_list
        return context


class RenderXiaohongshuStage(Stage):
    """Stage 6a: 小红书帖子文案 + 社媒卡片 + 分析面板。"""

    @property
    def name(self) -> str:
        return "xiaohongshu"

    def run(self, context: dict, **kwargs) -> dict:
        from pathlib import Path
        from content.xiaohongshu.post import generate as generate_post
        from content.xiaohongshu.cards import generate_social_cards, generate_social_cards_v2, generate_analysis_panel

        cfg = context["strategy_config"]
        output_dir = Path(f"output/ep{cfg.issue_num:02d}-{context['strategy_key']}")
        output_dir.mkdir(parents=True, exist_ok=True)

        # 帖子文案
        post_text = generate_post(
            cfg, context["result_train"], context["result_val"],
            context["result_test"], hold_days=context.get("hold_days", 1),
        )
        context["post_text"] = post_text

        # 分析面板
        panel_path = str(output_dir / "analysis.html")
        generate_analysis_panel(
            result_train=context["result_train"],
            result_val=context["result_val"],
            result_test=context["result_test"],
            signal_type=cfg.signal_type,
            strategy_name=cfg.strategy_name,
            strategy_conditions=cfg.strategy_conditions,
            passed=cfg.passed,
            issue_num=cfg.issue_num,
            output_path=panel_path,
            auto_open=False,
        )

        # 社媒卡片：v2 = Phase 2 八卡流程，v1 = 兼容旧五卡流程
        cards_path = str(output_dir / "cards.html")
        if getattr(cfg, "card_version", "v1") == "v2":
            generate_social_cards_v2(
                result_train=context["result_train"],
                result_val=context["result_val"],
                result_test=context["result_test"],
                signal_type=cfg.signal_type,
                strategy_name=cfg.strategy_name,
                strategy_conditions=cfg.strategy_conditions,
                passed=cfg.passed,
                issue_num=cfg.issue_num,
                output_path=cards_path,
                auto_open=False,
                entry_factors=getattr(cfg, "phase2_entry_factors", []),
                joint_logic=getattr(cfg, "phase2_joint_logic", ""),
                entry_timing=getattr(cfg, "phase2_entry_timing", "T+1 开盘买入"),
                universe_desc=getattr(cfg, "phase2_universe_desc", "沪深主板 · 市值50-500亿"),
                signal_exits=getattr(cfg, "phase2_signal_exits", []),
                stop_loss_pct=getattr(cfg, "phase2_stop_loss_pct", "8%"),
                max_hold_days=getattr(cfg, "phase2_max_hold_days", 10),
                priority_items=getattr(cfg, "phase2_priority_items", []),
                exit_timing=getattr(cfg, "phase2_exit_timing", "次日开盘"),
                combo_title=getattr(cfg, "phase2_combo_title", "三年市场环境验证"),
                combo_rows=getattr(cfg, "phase2_combo_rows", []),
                combo_conclusion=getattr(cfg, "phase2_combo_conclusion", ""),
                metrics_title=getattr(cfg, "phase2_metrics_title", "指标有效性分析"),
                benchmark_note=getattr(cfg, "phase2_benchmark_note", ""),
                insight_title=cfg.insight_title,
                summary=cfg.summary,
                findings=context.get("findings", []),
                benchmark_bars=context.get("szzz_bars"),
                nav_chart_subtitle=cfg.nav_chart_subtitle,
                upcoming_1_name=cfg.upcoming_1_name,
                upcoming_1_teaser=cfg.upcoming_1_teaser,
                upcoming_1_emoji=cfg.upcoming_1_emoji,
                upcoming_2_name=cfg.upcoming_2_name,
                upcoming_2_teaser=cfg.upcoming_2_teaser,
                upcoming_2_emoji=cfg.upcoming_2_emoji,
                cover_hook_lines=cfg.cover_hook_lines,
                cover_description=cfg.cover_description,
                comparison_strategy_key=cfg.comparison_strategy_key,
                comparison_label=cfg.comparison_label,
                comparison_strategy_key_2=getattr(cfg, "comparison_strategy_key_2", ""),
                comparison_label_2=getattr(cfg, "comparison_label_2", ""),
            )
        else:
            generate_social_cards(
                result_train=context["result_train"],
                result_val=context["result_val"],
                result_test=context["result_test"],
                signal_type=cfg.signal_type,
                strategy_name=cfg.strategy_name,
                strategy_conditions=cfg.strategy_conditions,
                passed=cfg.passed,
                insight=cfg.insight,
                cover_type=cfg.cover_type,
                cover_description=cfg.cover_description,
                cover_hook_lines=cfg.cover_hook_lines,
                issue_num=cfg.issue_num,
                output_path=cards_path,
                auto_open=False,
                insight_title=cfg.insight_title,
                summary=cfg.summary,
                findings=context.get("findings", []),
                benchmark_bars=context.get("szzz_bars"),
                nav_chart_subtitle=cfg.nav_chart_subtitle,
                explainer_title=cfg.explainer_title,
                explainer_body=cfg.explainer_body,
                explainer_chart_type=cfg.explainer_chart_type,
                explainer_chart_label=cfg.explainer_chart_label,
                upcoming_1_name=cfg.upcoming_1_name,
                upcoming_1_teaser=cfg.upcoming_1_teaser,
                upcoming_1_emoji=cfg.upcoming_1_emoji,
                upcoming_2_name=cfg.upcoming_2_name,
                upcoming_2_teaser=cfg.upcoming_2_teaser,
                upcoming_2_emoji=cfg.upcoming_2_emoji,
                comparison_strategy_key=cfg.comparison_strategy_key,
                comparison_label=cfg.comparison_label,
            )
        context["panel_path"] = panel_path
        context["cards_path"] = cards_path

        # 写 post.txt
        post_path = output_dir / "post.txt"
        post_path.write_text(post_text, encoding="utf-8")
        context["post_path"] = str(post_path)

        # 截图
        from run.screenshot_cards import screenshot_cards
        screenshots_dir = str(output_dir / "screenshots")
        screenshot_paths = screenshot_cards(cards_path, screenshots_dir)
        context["screenshot_paths"] = screenshot_paths

        # NoteRx 评分
        try:
            from run.post_scorer import score_post
            score_report = score_post(post_text, cfg)
            score_path = output_dir / "score_report.txt"
            score_path.write_text(score_report, encoding="utf-8")
            context["score_report"] = score_report
        except Exception:
            pass

        # 前向收益卡片（3张）
        try:
            from content.xiaohongshu.forward_return_cards import generate_forward_return_cards
            fwd_path = str(output_dir / "forward_return_cards.html")
            generate_forward_return_cards(
                signal_fn=context["signal_fn"],
                trading_days=context["trading_days"],
                bars_by_date=context["bars_by_date"],
                issue_num=cfg.issue_num,
                strategy_name=cfg.strategy_name,
                output_path=fwd_path,
                max_hold_days=getattr(cfg, "fwd_hold_days", 5),
                auto_open=False,
            )
            context["fwd_return_cards_path"] = fwd_path
            fwd_screenshots_dir = str(output_dir / "screenshots_fwd")
            from run.screenshot_cards import screenshot_cards
            fwd_screenshot_paths = screenshot_cards(fwd_path, fwd_screenshots_dir)
            context["fwd_screenshot_paths"] = fwd_screenshot_paths
        except Exception as e:
            print(f"[warn] 前向收益卡片生成失败：{e}")

        return context


class RenderWechatStage(Stage):
    """Stage 6b: 公众号Markdown文章 + 图表。"""

    @property
    def name(self) -> str:
        return "wechat"

    def run(self, context: dict, **kwargs) -> dict:
        from pathlib import Path
        import pandas as pd
        from content.wechat.article import render_article
        from content.wechat.charts import plot_nav_comparison

        cfg = context["strategy_config"]
        output_dir = Path(f"output/ep{cfg.issue_num:02d}-{context['strategy_key']}")
        output_dir.mkdir(parents=True, exist_ok=True)
        charts_dir = output_dir / "charts"
        charts_dir.mkdir(parents=True, exist_ok=True)

        # NAV曲线图
        results = [context["result_train"], context["result_val"], context["result_test"]]
        all_nav = pd.concat([r.daily_nav for r in results])

        benchmark = context.get("szzz_bars")
        benchmark_nav = None
        if benchmark is not None and isinstance(benchmark, pd.DataFrame) and "date" in benchmark.columns and "close" in benchmark.columns and not benchmark.empty:
            benchmark_nav = benchmark.set_index("date")["close"]
            benchmark_nav = benchmark_nav / benchmark_nav.iloc[0]

        nav_chart_path = str(charts_dir / "nav_comparison.png")
        plot_nav_comparison(all_nav, benchmark_nav, nav_chart_path)

        # 渲染Markdown文章
        article_data = {
            "strategy_name": cfg.strategy_name,
            "strategy_conditions": cfg.strategy_conditions,
            "signal_type": cfg.signal_type,
            "findings": context.get("findings", []),
            "metrics_list": context.get("metrics_list", []),
            "nav_chart_path": nav_chart_path,
        }
        article_md = render_article(article_data)
        article_path = output_dir / "wechat_article.md"
        article_path.write_text(article_md, encoding="utf-8")
        context["article_path"] = str(article_path)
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
