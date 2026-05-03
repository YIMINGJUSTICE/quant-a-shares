"""统一CLI入口。"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


def main():
    parser = argparse.ArgumentParser(description="量化验证室 Pipeline")
    parser.add_argument("--strategy", "-s", required=True, help="策略key (如 kdj, macd)")
    parser.add_argument("--stage", default="all", help="执行到哪个Stage (data/factor/signal/backtest/analyze/xiaohongshu/wechat/all)")
    parser.add_argument("--hold-days", type=int, default=1, help="持仓天数")
    parser.add_argument("--max-stocks", type=int, default=None, help="调试用：限制股票数量")
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新执行")
    parser.add_argument("--combine", default=None, help="多因子组合，逗号分隔 (如 kdj,macd,oversold)")

    args = parser.parse_args()

    from pipeline.runner import run
    run(
        strategy_key=args.strategy,
        target_stage=args.stage,
        force=args.force,
        hold_days=args.hold_days,
        max_stocks=args.max_stocks,
    )


if __name__ == "__main__":
    main()
