#!/usr/bin/env python3
"""
M6 冒烟测试：用聚宽测试账号数据端到端跑通 BacktestEngine。

用途：验证引擎逻辑正确（未来函数、交易记录、净值曲线等），不评判策略好坏。
测试账号数据范围：2024-12-15 ~ 2025-12-22（约1年）。
市场环境计算需 MA120（120交易日），建议回测开始日设在数据开始后约6个月：

    python -m run.smoke_test \\
        --start 2025-06-01 \\
        --end   2025-12-22 \\
        --username <聚宽用户名> \\
        --password <聚宽密码>

注意：首次运行会大量调用聚宽 API（日线+分钟线），消耗 API 单元额度。
      Parquet 缓存写入 cache/ 目录，再次运行直接读缓存，无需重复请求。
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import List, Tuple

import pandas as pd

# 确保项目根目录在 sys.path（支持 python run/smoke_test.py 和 python -m run.smoke_test 两种方式）
_ROOT = Path(__file__).parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from backtest.engine import BacktestEngine
from data.config_loader import load_params
from data.fetcher import JQFetcher
from data.universe import UniverseManager
from market.regime import MarketRegimeFilter
from signals import SignalResult
from signals.intraday_filter import IntradayFilter
from signals.signal_a import SignalA
from signals.signal_b import SignalB
from signals.signal_c import SignalC

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# 适配器构建函数
# ─────────────────────────────────────────────────────────────────────────────

def build_market_regime_fn(regime_series: pd.Series):
    """market_regime_fn: (date) → str"""
    def fn(d: date) -> str:
        ts = pd.Timestamp(d)
        if ts in regime_series.index:
            return str(regime_series[ts])
        # 数据范围外默认保守
        return "REDUCED"
    return fn


def build_signal_fn(
    daily_bars: pd.DataFrame,
    regime_fn,
    signal_a: SignalA,
    signal_b: SignalB,
    signal_c: SignalC,
):
    """signal_fn: (date) → List[SignalResult]"""
    def fn(d: date) -> List[SignalResult]:
        regime = regime_fn(d)
        ts = pd.Timestamp(d)
        # 只传截止到当日的数据，防止未来函数
        hist = daily_bars[daily_bars.index <= ts]
        if hist.empty:
            return []
        results: List[SignalResult] = []
        for sig in [signal_a, signal_b, signal_c]:
            try:
                results.extend(sig.compute(d, hist, regime))
            except Exception as e:
                log.debug(f"Signal {sig.__class__.__name__} error on {d}: {e}")
        return results
    return fn


def build_intraday_filter_fn(
    fetcher: JQFetcher,
    daily_bars: pd.DataFrame,
    hist_days: int,
):
    """intraday_filter_fn: (codes, date) → List[str]

    批量加载当日+历史分钟数据，调用 IntradayFilter.apply()。
    注意：hist_days 对应的历史分钟线用于 A1/A2 均量对比；
          如果历史数据不足，_hist_avg 返回 0.0，A1/A2 条件自动跳过（等效放宽）。
    """
    ifilter = IntradayFilter()

    def fn(codes: List[str], d: date) -> List[str]:
        if not codes:
            return []
        # 获取 hist_days 个自然日前的日期（乘2以粗略覆盖节假日）
        hist_start = (d - timedelta(days=hist_days * 2)).isoformat()
        date_str = d.isoformat()
        try:
            min1 = fetcher.get_minute_bars(codes, hist_start, date_str, "1m")
            min5 = fetcher.get_minute_bars(codes, hist_start, date_str, "5m")
        except Exception as e:
            log.warning(f"盘面过滤分钟数据加载失败 {d}: {e}")
            return []

        # 昨日收盘价
        ts = pd.Timestamp(d)
        prev_dates = daily_bars[daily_bars.index < ts].index.unique()
        if len(prev_dates) == 0:
            prev_close = pd.Series(dtype=float)
        else:
            prev_ts = prev_dates.max()
            prev_day = daily_bars[
                (daily_bars.index == prev_ts) & (daily_bars["code"].isin(codes))
            ]
            prev_close = prev_day.set_index("code")["close"]

        return ifilter.apply(codes, d, min1, min5, prev_close)

    return fn


def build_data_fn(fetcher: JQFetcher):
    """data_fn: (code, date) → (min1_df, min5_df)

    仅加载当日分钟数据（ExitTracker 用），不含历史。
    JQFetcher Parquet 缓存确保同一 (code, date) 只调用一次 API。
    """
    def fn(code: str, d: date) -> Tuple[pd.DataFrame, pd.DataFrame]:
        date_str = d.isoformat()
        min1 = fetcher.get_minute_bars([code], date_str, date_str, "1m")
        min5 = fetcher.get_minute_bars([code], date_str, date_str, "5m")
        # 防御性过滤：确保只返回该 code 的数据
        if not min1.empty:
            min1 = min1[min1["code"] == code]
        if not min5.empty:
            min5 = min5[min5["code"] == code]
        return min1, min5
    return fn


def build_prev_close_fn(daily_bars: pd.DataFrame):
    """prev_close_fn: (code, date) → float"""
    def fn(code: str, d: date) -> float:
        ts = pd.Timestamp(d)
        prev = daily_bars[
            (daily_bars.index < ts) & (daily_bars["code"] == code)
        ]
        if prev.empty:
            return 0.0
        return float(prev["close"].iloc[-1])
    return fn


def build_daily_bar_fn(daily_bars: pd.DataFrame):
    """daily_bar_fn: (code, date) → pd.Series{open, close, is_limit_down}

    is_limit_down 简化为 False——沪深300/500 大盘股跌停概率极低，
    smoke test 阶段不值得增加 get_extras() 调用复杂度。
    """
    def fn(code: str, d: date) -> pd.Series:
        ts = pd.Timestamp(d)
        rows = daily_bars[
            (daily_bars.index == ts) & (daily_bars["code"] == code)
        ]
        if rows.empty:
            return pd.Series({"open": 0.0, "close": 0.0, "is_limit_down": False})
        r = rows.iloc[0]
        return pd.Series({
            "open": float(r["open"]),
            "close": float(r["close"]),
            "is_limit_down": False,  # 简化，见上方注释
        })
    return fn


# ─────────────────────────────────────────────────────────────────────────────
# 主函数
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="M6 量化策略冒烟测试")
    parser.add_argument("--start", required=True, help="回测开始日期 YYYY-MM-DD")
    parser.add_argument("--end", required=True, help="回测结束日期 YYYY-MM-DD")
    parser.add_argument("--username", required=True, help="聚宽用户名（手机号）")
    parser.add_argument("--password", required=True, help="聚宽密码")
    parser.add_argument(
        "--config",
        default=str(_ROOT / "config" / "params.yaml"),
        help="params.yaml 路径（默认 config/params.yaml）",
    )
    args = parser.parse_args()

    start_date = date.fromisoformat(args.start)
    end_date = date.fromisoformat(args.end)

    # ── 0. 加载配置 ────────────────────────────────────────────────────────
    params = load_params(args.config)
    cache_dir = str(_ROOT / params["data"]["cache_dir"])

    fetcher = JQFetcher(cache_dir, args.username, args.password)
    universe = UniverseManager(
        cache_dir=cache_dir,
        index_symbols=params["data"]["index_symbols"],
        username=args.username,
        password=args.password,
    )

    # ── 1. 获取交易日列表 ──────────────────────────────────────────────────
    log.info("获取交易日列表...")
    trading_days = fetcher.get_trading_days(args.start, args.end)
    log.info(f"共 {len(trading_days)} 个交易日")

    # ── 2. 预取所有成分股日线数据（含历史 lookback）────────────────────────
    # 信号层最长需要 85 天历史，再加节假日缓冲取 ×2
    lookback = params["runner"]["signal_lookback_days"]
    data_start = (start_date - timedelta(days=lookback * 2)).isoformat()
    data_end = args.end

    log.info("采样成分股列表（每5日取一次，合并去重）...")
    all_codes: set = set()
    for d in trading_days[::5]:
        all_codes.update(universe.get_stocks(d))
    all_codes_list = sorted(all_codes)
    log.info(f"成分股总数：{len(all_codes_list)}")

    log.info(f"拉取日线数据 {data_start} ~ {data_end}（首次运行需数分钟）...")
    stock_bars = fetcher.get_daily_bars(all_codes_list, data_start, data_end)
    log.info(f"日线数据：{len(stock_bars)} 行")

    benchmark_symbol = params["data"]["benchmark_symbol"]
    log.info(f"拉取基准指数 {benchmark_symbol} 数据...")
    bench_raw = fetcher.get_daily_bars([benchmark_symbol], data_start, data_end)
    benchmark_bars = bench_raw[bench_raw["code"] == benchmark_symbol].copy()
    log.info(f"基准数据：{len(benchmark_bars)} 行")

    # ── 3. 计算市场环境序列（整段一次性计算）─────────────────────────────
    log.info("计算市场环境序列...")
    regime_filter = MarketRegimeFilter()
    try:
        regime_series = regime_filter.compute(
            benchmark_bars,
            recovery_reduced_days=params["market"]["recovery_reduced_days"],
            recovery_normal_days=params["market"]["recovery_normal_days"],
        )
    except ValueError as e:
        log.error(f"❌ 市场环境计算失败：{e}")
        log.error(
            "原因：benchmark 数据不足 120 行。"
            "请将 --start 推后到数据开始日（2024-12-15）约 120 个交易日后，"
            "即 2025-06-01 左右。"
        )
        sys.exit(1)

    counts = regime_series.value_counts().to_dict()
    log.info(f"市场环境分布：{counts}")

    # ── 4. 构建 6 个 callable 适配器 ─────────────────────────────────────
    signal_a, signal_b, signal_c = SignalA(), SignalB(), SignalC()
    regime_fn       = build_market_regime_fn(regime_series)
    signal_fn       = build_signal_fn(stock_bars, regime_fn, signal_a, signal_b, signal_c)
    intraday_fn     = build_intraday_filter_fn(
        fetcher, stock_bars, params["runner"]["intraday_hist_days"]
    )
    data_fn         = build_data_fn(fetcher)
    prev_close_fn   = build_prev_close_fn(stock_bars)
    daily_bar_fn    = build_daily_bar_fn(stock_bars)

    # ── 5. 运行回测 ────────────────────────────────────────────────────────
    log.info(f"开始回测：{start_date} ~ {end_date}")
    engine = BacktestEngine(params)
    result = engine.run(
        start_date=start_date,
        end_date=end_date,
        trading_days=trading_days,
        signal_fn=signal_fn,
        intraday_filter_fn=intraday_fn,
        market_regime_fn=regime_fn,
        data_fn=data_fn,
        prev_close_fn=prev_close_fn,
        daily_bar_fn=daily_bar_fn,
    )

    # ── 6. 打印结果 ────────────────────────────────────────────────────────
    sep = "=" * 55
    print(f"\n{sep}")
    print("M6 冒烟测试结果")
    print(sep)
    print(f"回测区间：{start_date} ~ {end_date}")
    print(f"总交易笔数：{len(result.trades)}")

    m = result.metrics
    print(f"胜率：        {m.get('win_rate', 0):.1%}")
    print(f"年化收益：    {m.get('annual_return', 0):.1%}")
    print(f"最大回撤：    {m.get('max_drawdown', 0):.1%}")
    print(f"夏普比率：    {m.get('sharpe_ratio', 0):.2f}")
    print(f"盈亏比：      {m.get('pnl_ratio', 0):.3f}")

    print("\n按信号类型：")
    for sig_type, stats in sorted(result.by_signal.items()):
        print(
            f"  Signal {sig_type}: "
            f"胜率={stats.get('win_rate', 0):.1%}  "
            f"笔数={int(stats.get('trade_count', 0))}"
        )

    print(sep)

    # ── 7. 冒烟验收检查 ───────────────────────────────────────────────────
    if len(result.trades) == 0:
        log.warning(
            "⚠️  无交易记录！可能原因：\n"
            "    1. 信号未触发（数据期间不满足选股条件）\n"
            "    2. 盘面过滤全部剔除（1分钟数据缺失）\n"
            "    3. 市场环境全程 PAUSED（检查 regime 分布）\n"
            "    4. 数据起点不够早（信号计算的历史窗口不足）"
        )
        sys.exit(1)

    # 净值曲线基本检查
    nav = result.daily_nav
    assert len(nav) > 0, "daily_nav 为空"
    assert abs(nav.iloc[0] - 1.0) < 0.05, f"初始净值异常：{nav.iloc[0]:.4f}（预期约1.0）"
    assert nav.min() > 0, "净值出现负数，引擎有 bug"

    log.info("✅ 冒烟测试通过：引擎正常运行，净值曲线合理")


if __name__ == "__main__":
    main()
