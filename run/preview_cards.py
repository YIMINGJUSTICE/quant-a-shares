# run/preview_cards.py
"""社媒卡片快速预览工具（使用假数据，无需运行回测）。

用法：
    python run/preview_cards.py --strategy eod
    python run/preview_cards.py --strategy breakout
    python run/preview_cards.py --list
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest import BacktestResult
from backtest.social_cards import generate_social_cards
from run.strategy_registry import get_registry, get_strategy


def _mock_nav(seed: int, annual: float, n: int = 252) -> pd.Series:
    """生成与年化收益率近似一致的假净值曲线。"""
    rng = np.random.default_rng(seed)
    daily_ret = (1 + annual) ** (1 / 252) - 1
    noise = rng.normal(0.0, 0.012, n)
    returns = daily_ret + noise
    nav = np.cumprod(1 + returns)
    return pd.Series(nav, index=pd.date_range("2022-01-04", periods=n, freq="B"))


def _mock_result(seed: int, annual: float, wr: float, dd: float, n_trades: int = 90) -> BacktestResult:
    return BacktestResult(
        trades=[],
        daily_nav=_mock_nav(seed, annual),
        by_signal={},
        metrics={
            "annual_return": annual,
            "win_rate": wr,
            "max_drawdown": dd,
            "sharpe_ratio": annual / 0.15 if dd > 0 else 0.0,
            "trade_count": n_trades,
        },
    )


def preview(strategy_key: str, output_path: str | None = None) -> str:
    cfg = get_strategy(strategy_key)

    # 用 findings 里的数字反推近似指标，保持预览与元数据一致
    m = cfg.findings[0]["number"] if cfg.findings else "40%"
    try:
        wr = float(m.strip("%")) / 100
    except ValueError:
        wr = 0.40

    r_train = _mock_result(1, -0.05, wr, 0.18)
    r_val   = _mock_result(2, -0.004, wr + 0.02, 0.12)
    r_test  = _mock_result(3, -0.004, wr, 0.15)

    out = output_path or f"output/preview_{strategy_key}.html"
    Path(out).parent.mkdir(parents=True, exist_ok=True)

    return generate_social_cards(
        result_train=r_train,
        result_val=r_val,
        result_test=r_test,
        signal_type=cfg.signal_type,
        strategy_name=cfg.strategy_name,
        strategy_conditions=cfg.strategy_conditions,
        passed=cfg.passed,
        insight=cfg.insight,
        cover_description=cfg.cover_description,
        cover_type=cfg.cover_type,
        issue_num=cfg.issue_num,
        insight_title=cfg.insight_title,
        summary=cfg.summary,
        findings=cfg.findings,
        cover_b_strategy_1_name=cfg.cover_b_strategy_1_name,
        cover_b_strategy_1_result=cfg.cover_b_strategy_1_result,
        cover_b_strategy_1_pass=cfg.cover_b_strategy_1_pass,
        cover_b_strategy_2_name=cfg.cover_b_strategy_2_name,
        cover_b_strategy_2_result=cfg.cover_b_strategy_2_result,
        cover_b_strategy_2_pass=cfg.cover_b_strategy_2_pass,
        output_path=out,
        auto_open=True,
    )


def main():
    parser = argparse.ArgumentParser(description="社媒卡片快速预览（假数据）")
    parser.add_argument("--strategy", "-s", help="策略名称")
    parser.add_argument("--list", "-l", action="store_true", help="列出所有策略")
    parser.add_argument("--output", "-o", default=None, help="输出 HTML 路径")
    args = parser.parse_args()

    if args.list:
        reg = get_registry()
        for key, cfg in reg.items():
            print(f"  {key:<12} 第{cfg.issue_num}期  {cfg.strategy_name}")
        return

    if not args.strategy:
        parser.print_help()
        sys.exit(1)

    path = preview(args.strategy, args.output)
    print(f"[预览] {path}")


if __name__ == "__main__":
    main()
