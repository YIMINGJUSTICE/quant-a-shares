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
    parser.add_argument("--force", action="store_true", help="忽略缓存，强制重新执行（已发布策略同样需要此参数才能重跑）")
    parser.add_argument("--publish", action="store_true", help="运行完成后标记为已发布，锁定数据防止覆盖")
    parser.add_argument("--combine", default=None, help="多因子组合，逗号分隔 (如 kdj,macd,oversold)")

    args = parser.parse_args()

    from pipeline.runner import run
    from run.strategy_registry import get_registry
    run(
        strategy_key=args.strategy,
        target_stage=args.stage,
        force=args.force,
        hold_days=args.hold_days,
        max_stocks=args.max_stocks,
    )

    if args.publish:
        cfg = get_registry()[args.strategy]
        lock_path = Path(f"output/ep{cfg.issue_num:02d}-{args.strategy}") / "published.lock"
        lock_path.write_text(
            f"published by cli --publish\nstrategy: {args.strategy}\n",
            encoding="utf-8",
        )
        print(f"✅ 已标记为已发布：{lock_path}")


if __name__ == "__main__":
    main()
