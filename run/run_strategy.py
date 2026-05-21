# run/run_strategy.py
"""通用策略验证入口。

用法：
    python run/run_strategy.py --strategy eod
    python run/run_strategy.py --strategy breakout --output output/breakout/
    python run/run_strategy.py --list

流程：
    1. 从 strategy_registry 读取策略配置
    2. 加载数据（BaoStock）
    3. 运行 2022/2023/2024 三段独立回测
    4. 输出 analysis_panel.html（分析面板）+ cards.html（社媒卡片）
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path
from typing import Dict, List

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest import BacktestResult
from backtest.engine import BacktestEngine
from backtest.path_analysis import auto_findings, compute as compute_path
from backtest.permutation_test import run_combined as run_permutation
from backtest.rolling_backtest import auto_window_months, run_rolling, summarize
from backtest.social_cards import generate_analysis_panel, generate_rolling_panel, generate_social_cards
from data.bao_fetcher import BaoFetcher
from market.regime import MarketRegimeFilter
from run.strategy_registry import StrategyConfig, get_registry, get_strategy
from signals import SignalResult
from signals.exit.base import ExitSignal
from signals.exit.fixed_hold import FixedHoldExit

# ── 回测参数 ─────────────────────────────────────────────────────────────────────
# 成本模型：commission（双向佣金）+ slippage（单边滑点）+ 印花税（引擎按日期自动计算）
# 印花税：2023-08-28 前 千1，之后 千0.5（engine.py 自动处理）
COMMISSION_RATE = 0.0005   # 万5
SLIPPAGE_RATE   = 0.001    # 0.1% 开盘滑点（单边）

BACKTEST_PARAMS = {
    "backtest": {
        "commission_rate": COMMISSION_RATE,
        "slippage_rate":   SLIPPAGE_RATE,
        # BacktestEngine 新接口：buy/sell 综合成本率（commission + slippage；卖出含印花税0.1%）
        "buy_cost_rate":   COMMISSION_RATE + SLIPPAGE_RATE,            # 0.0015
        "sell_cost_rate":  COMMISSION_RATE + SLIPPAGE_RATE + 0.001,    # 0.0025
        "initial_cash":    1_000_000,
    },
    "risk": {
        "position_sizing":  {"base_pct": 0.10, "max_positions": 10},
        "circuit_breaker":  {
            "consecutive_losses": 3,
            "weekly_loss_pct":    0.05,
            "monthly_loss_pct":   0.10,
        },
        "reduced_ratio": 0.5,
    },
}

SPLIT_PERIODS = [
    ("2022（熊市）",  "2022-01-01", "2022-12-31"),
    ("2023（震荡）",  "2023-01-01", "2023-12-31"),
    ("2024（牛市）",  "2024-01-01", "2024-12-31"),
]
OVERALL_START = "2022-01-01"
OVERALL_END   = "2024-12-31"
BUFFER_START  = "2021-11-01"   # 给 MA 计算留 ~40 交易日 buffer


# ── 指标预计算 helpers ────────────────────────────────────────────────────────

def _compute_rsi_series(close: pd.Series, n: int = 14) -> pd.Series:
    """单只股票的 RSI(n)，Wilder EWM平滑，前 n-1 期为 NaN。"""
    import numpy as np
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(com=n - 1, min_periods=n, adjust=False).mean()
    avg_loss = loss.ewm(com=n - 1, min_periods=n, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - 100 / (1 + rs)
    rsi = rsi.where(avg_loss > 0, 100.0)
    rsi.iloc[: n - 1] = np.nan
    return rsi


# ── 出场器预计算列依赖校验 ────────────────────────────────────────────────────

def _check_exit_required_columns(exits, available_columns, strategy_key: str = "") -> None:
    """校验所有出场器声明的预计算列都已存在于 daily_bars，缺失则 fail-fast。

    防御「预计算分支遗漏 → 出场器读不到列 → should_exit 静默 False → 出场器形同虚设」
    这类隐性失效（daily_bar_fn 断供 bug 的同类陷阱）。在数据预计算完成后、回测开始前调用。
    """
    required = set()
    for e in (exits or []):
        required |= e.required_columns()
    missing = required - set(available_columns)
    if missing:
        raise ValueError(
            f"策略 '{strategy_key}' 的出场器依赖预计算列 {sorted(missing)}，"
            f"但 daily_bars 未提供。检查 _load_data 的预计算分支"
            f"（_needs_rsi / _needs_atr 等）是否覆盖了这些 exits。"
        )


# ── 回测辅助闭包工厂 ──────────────────────────────────────────────────────────

def _make_daily_bar_fn(bars_by_date: dict):
    """构造 engine 用的 daily_bar_fn。

    返回完整 row（含所有预计算列 _dif/_dea/_rsi_14/_atr_14 等），
    否则信号驱动型 ExitSignal（死叉/RSI/ATR）读不到指标列，永远 NaN-fallback 不触发。
    这是 2026-05-20 修复的结构性 bug：旧实现只返回 open/high/low/close 5 字段。
    """
    def daily_bar_fn(code: str, d: date) -> pd.Series:
        day_df = bars_by_date.get(d.strftime("%Y-%m-%d"))
        if day_df is not None and code in day_df.index:
            row = day_df.loc[code].copy()
            if "is_limit_down" not in row.index:
                row["is_limit_down"] = False
            return row
        return pd.Series({"open": 0.0, "high": 0.0, "low": 0.0,
                           "close": 0.0, "is_limit_down": False})
    return daily_bar_fn


# ── 数据加载 ──────────────────────────────────────────────────────────────────

def _load_data(
    cfg: StrategyConfig,
    max_stocks: int | None = None,
) -> tuple:
    """加载交易日历、股票宇宙、日线数据，并预计算 rolling 列。

    Returns:
        (trading_days, universe_df, daily_bars, _bars_by_date, regime_dict)
    """
    fetcher = BaoFetcher(cache_dir="data/cache")

    # 1. 交易日历
    print("[数据] 获取交易日历...")
    trading_days = fetcher.get_trading_calendar(BUFFER_START, OVERALL_END)
    backtest_days = [
        d for d in trading_days
        if date.fromisoformat(OVERALL_START) <= d <= date.fromisoformat(OVERALL_END)
    ]
    print(f"  回测交易日：{len(backtest_days)} 天")

    # 2. 股票宇宙（消除幸存者偏差）
    print("[数据] 获取历史股票宇宙...")
    universe_df = fetcher.get_stock_universe_df(exclude_star=True)
    ipo_ok  = universe_df["ipoDate"] <= OVERALL_END
    out_ok  = (
        (universe_df["outDate"] == "") |
        (universe_df["outDate"] == "0000-00-00") |
        (universe_df["outDate"] >= OVERALL_START)
    )
    all_codes = universe_df.loc[ipo_ok & out_ok, "code"].tolist()
    all_codes = [c for c in all_codes if not c.startswith("sz.3")]  # 排除创业板

    if max_stocks:
        all_codes = all_codes[:max_stocks]
        print(f"  使用 {len(all_codes)} 只股票（--max-stocks 模式）")
    else:
        print(f"  沪深主板：{len(all_codes)} 只股票")

    # 3. 指数数据（在大量股票拉取之前，趁连接新鲜；失败时降级）
    print("[数据] 拉取指数数据（上证指数 + 沪深300）...")
    try:
        szzz_bars  = fetcher.get_index_bars("sh.000001", BUFFER_START, OVERALL_END)
    except Exception as e:
        print(f"  [警告] 上证指数获取失败，基准线将不显示: {e}")
        szzz_bars = None
    try:
        csi300_bars = fetcher.get_index_bars("sh.000300", "2021-05-01", OVERALL_END)
    except Exception as e:
        print(f"  [警告] 沪深300获取失败，市场环境过滤将跳过: {e}")
        csi300_bars = None

    # 4. 日线数据
    print("[数据] 拉取日线数据...")
    t0 = time.time()
    daily_bars = fetcher.get_daily_bars(all_codes, BUFFER_START, OVERALL_END)
    print(f"  完成，耗时 {time.time()-t0:.1f}s，共 {len(daily_bars):,} 行")

    # 4. 市值预过滤（剔除市值始终在范围外的股票）
    if not max_stocks:
        bars_pos = daily_bars[daily_bars["turn"] > 0].copy()
        bars_pos["_cap"] = bars_pos["amount"] * 100 / bars_pos["turn"] / 1e8
        max_cap = bars_pos.groupby("code")["_cap"].max()
        min_cap = bars_pos.groupby("code")["_cap"].min()
        keep = max_cap[
            (max_cap >= cfg.cap_min_b) & (min_cap <= cfg.cap_max_b)
        ].index
        before = len(daily_bars)
        daily_bars = daily_bars[daily_bars["code"].isin(keep)]
        print(f"  市值预过滤（{cfg.cap_min_b:.0f}-{cfg.cap_max_b:.0f}亿）："
              f"{before:,} → {len(daily_bars):,} 行，保留 {len(keep)} 只股票")

    # 5. 预计算 rolling 列
    print("[数据] 预计算均线与量比列...")
    t_pre = time.time()
    daily_bars = daily_bars.sort_values(["code", "date"]).reset_index(drop=True)
    grp = daily_bars.groupby("code")
    daily_bars["_vol5"]       = grp["volume"].transform(lambda s: s.shift(1).rolling(5,  min_periods=5).mean())
    daily_bars["_ma5"]        = grp["close"].transform(lambda s: s.rolling(5,  min_periods=5).mean())
    daily_bars["_ma10"]       = grp["close"].transform(lambda s: s.rolling(10, min_periods=10).mean())
    daily_bars["_ma20"]       = grp["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    daily_bars["_high20_prev"]= grp["close"].transform(lambda s: s.shift(1).rolling(20, min_periods=20).max())
    daily_bars["_prev_pctchg"]= grp["pctChg"].transform(lambda s: s.shift(1))
    daily_bars["_pctchg_lag2"]= grp["pctChg"].transform(lambda s: s.shift(2))
    daily_bars["_ma5_prev"]   = grp["_ma5"].transform(lambda s: s.shift(1))
    daily_bars["_ma20_prev"]  = grp["_ma20"].transform(lambda s: s.shift(1))
    # MACD 预计算（标准参数 12/26/9）
    _ema12 = grp["close"].transform(lambda s: s.ewm(span=12, adjust=False).mean())
    _ema26 = grp["close"].transform(lambda s: s.ewm(span=26, adjust=False).mean())
    daily_bars["_dif"] = _ema12 - _ema26
    daily_bars["_dea"] = (
        daily_bars.groupby("code")["_dif"]
        .transform(lambda s: s.ewm(span=9, adjust=False).mean())
    )
    daily_bars["_dif_prev"] = daily_bars.groupby("code")["_dif"].transform(lambda s: s.shift(1))
    daily_bars["_dea_prev"] = daily_bars.groupby("code")["_dea"].transform(lambda s: s.shift(1))
    # MACD 背离预计算（仅 macd_divergence 策略需要）
    if cfg.key == "macd_divergence":
        from pipeline.enrich_macd_divergence import enrich_macd_divergence
        daily_bars = enrich_macd_divergence(daily_bars)
    # KDJ 预计算（仅 KDJ 策略需要；标准参数 9/3/3）
    if cfg.key == "kdj":
        _low9  = grp["low"].transform(lambda s: s.rolling(9, min_periods=9).min())
        _high9 = grp["high"].transform(lambda s: s.rolling(9, min_periods=9).max())
        _denom = (_high9 - _low9).replace(0, float('nan'))
        _rsv   = (daily_bars["close"] - _low9) / _denom * 100

        def _kdj_smooth(rsv_series: pd.Series) -> tuple:
            k_vals, d_vals = [], []
            k_prev, d_prev = 50.0, 50.0
            for val in rsv_series:
                if pd.isna(val):
                    k_vals.append(float('nan'))
                    d_vals.append(float('nan'))
                else:
                    k = 2 / 3 * k_prev + 1 / 3 * val
                    d = 2 / 3 * d_prev + 1 / 3 * k
                    k_vals.append(k)
                    d_vals.append(d)
                    k_prev, d_prev = k, d
            return pd.Series(k_vals, index=rsv_series.index), pd.Series(d_vals, index=rsv_series.index)

        _kdj_results = daily_bars.groupby("code").apply(
            lambda g: pd.DataFrame(dict(zip(["_kdj_k", "_kdj_d"], _kdj_smooth(
                _rsv.loc[g.index]
            ))), index=g.index)
        )
        if hasattr(_kdj_results, 'droplevel'):
            _kdj_results = _kdj_results.droplevel(0)
        daily_bars["_kdj_k"] = _kdj_results["_kdj_k"]
        daily_bars["_kdj_d"] = _kdj_results["_kdj_d"]
        daily_bars["_kdj_j"] = 3 * daily_bars["_kdj_k"] - 2 * daily_bars["_kdj_d"]
        daily_bars["_kdj_k_prev"] = daily_bars.groupby("code")["_kdj_k"].transform(lambda s: s.shift(1))
        daily_bars["_kdj_d_prev"] = daily_bars.groupby("code")["_kdj_d"].transform(lambda s: s.shift(1))

    # 布林带预计算（仅 bollinger 策略；标准参数 MA20 ± 2σ）
    if cfg.key == "bollinger":
        _bb_mid   = grp["close"].transform(lambda s: s.rolling(20, min_periods=20).mean())
        _bb_std   = grp["close"].transform(lambda s: s.rolling(20, min_periods=20).std(ddof=1))
        daily_bars["_bb_lower"]  = _bb_mid - 2 * _bb_std
        daily_bars["_bb_middle"] = _bb_mid
        daily_bars["_bb_upper"]  = _bb_mid + 2 * _bb_std
        _band_w = (daily_bars["_bb_upper"] - daily_bars["_bb_lower"]).replace(0, float("nan"))
        daily_bars["_bb_pct"]   = (daily_bars["close"] - daily_bars["_bb_lower"]) / _band_w * 100

    # 按 exits 类型动态触发预计算（出场策略声明依赖）
    _exit_type_names = {type(e).__name__ for e in (cfg.exits or [])}
    _needs_rsi = cfg.key == "rsi" or "RSIReverseExit" in _exit_type_names
    _needs_atr = "ATRExit" in _exit_type_names

    # RSI 预计算（标准参数 14日，Wilder EWM）
    if _needs_rsi:
        daily_bars["_rsi_14"] = (
            daily_bars.groupby("code")
            .apply(lambda g: _compute_rsi_series(g["close"]))
            .reset_index(level=0, drop=True)
        )
        daily_bars["_rsi_14_prev"] = daily_bars.groupby("code")["_rsi_14"].transform(lambda s: s.shift(1))

    # ATR 预计算（Wilder smoothing，等价 ewm(alpha=1/14)）
    if _needs_atr:
        _prev_close = grp["close"].transform(lambda s: s.shift(1))
        _tr1 = daily_bars["high"] - daily_bars["low"]
        _tr2 = (daily_bars["high"] - _prev_close).abs()
        _tr3 = (daily_bars["low"]  - _prev_close).abs()
        _tr = pd.concat([_tr1, _tr2, _tr3], axis=1).max(axis=1)
        daily_bars["_atr_14"] = (
            _tr.groupby(daily_bars["code"])
            .transform(lambda s: s.ewm(alpha=1/14, adjust=False, min_periods=14).mean())
        )

    print(f"  预计算完成，耗时 {time.time()-t_pre:.1f}s")

    # 出场器预计算列依赖校验（fail-fast：缺列=配置/预计算遗漏，避免出场器静默失效）
    _check_exit_required_columns(cfg.exits, daily_bars.columns, cfg.key)

    # 6. O(1) 点查索引
    _bars_by_date: Dict[str, pd.DataFrame] = {
        d_str: grp_df.set_index("code")
        for d_str, grp_df in daily_bars.groupby("date")
    }

    # 7. 市场环境（M2）
    if csi300_bars is not None:
        print("[数据] 计算市场环境（沪深300 MarketRegime）...")
        regime_series = MarketRegimeFilter().compute(csi300_bars)
        regime_dict = {ts.date(): state for ts, state in regime_series.items()}
    else:
        print("  [警告] 沪深300数据缺失，市场环境过滤跳过（所有日期视为 BULL）")
        regime_dict = {}

    return trading_days, universe_df, daily_bars, _bars_by_date, regime_dict, szzz_bars


# ── 信号函数构造 ──────────────────────────────────────────────────────────────

def _build_signal_fn(
    cfg: StrategyConfig,
    daily_bars: pd.DataFrame,
    universe_df: pd.DataFrame,
    regime_dict: dict,
    bars_by_date: dict,
) -> callable:
    """根据策略配置实例化信号，包装成 signal_fn(date) -> List[SignalResult]。"""
    signal_instance = cfg.signal_class()
    _active_cache: Dict[str, set] = {}

    def _active_codes_on(d: date) -> set:
        date_str = d.strftime("%Y-%m-%d")
        if date_str not in _active_cache:
            ipo_ok = universe_df["ipoDate"] <= date_str
            out_ok = (
                (universe_df["outDate"] == "") |
                (universe_df["outDate"] == "0000-00-00") |
                (universe_df["outDate"] > date_str)
            )
            _active_cache[date_str] = set(universe_df.loc[ipo_ok & out_ok, "code"])
        return _active_cache[date_str]

    def signal_fn(d: date) -> List[SignalResult]:
        if regime_dict.get(d, "NORMAL") == "PAUSED":
            return []
        signals = signal_instance.compute(d, daily_bars)
        active  = _active_codes_on(d)
        # 过滤 ST / *ST 股票（isST=="1" 表示当日为ST状态）
        day_df  = bars_by_date.get(d.strftime("%Y-%m-%d"))
        if day_df is not None and "isST" in day_df.columns:
            non_st = set(day_df.index[day_df["isST"] != "1"])
        else:
            non_st = None
        return [
            s for s in signals
            if s.code in active and (non_st is None or s.code in non_st)
        ]

    return signal_fn


# ── 回测执行 ──────────────────────────────────────────────────────────────────

def _run_split(
    signal_fn,
    trading_days: list,
    _bars_by_date: dict,
    exits: List[ExitSignal],
    params: dict | None = None,
    entry_basis: str = "next_open",
) -> tuple[BacktestResult, BacktestResult, BacktestResult]:
    """运行三段独立回测，返回 (result_train, result_val, result_test)。

    exits: 退出信号列表，由调用方决定（pipeline 层处理 cfg.exits 优先级）
    params: 可选，覆盖全局 BACKTEST_PARAMS（打板等特殊策略专用）
    entry_basis: "next_open"（默认T+1开盘）或 "today_close"（尾盘买进）
    """
    effective_params = params if params is not None else BACKTEST_PARAMS
    results = []
    print("=" * 55)
    print("  三段验证结果（万五手续费，含幸存者偏差修正）")

    for label, p_start, p_end in SPLIT_PERIODS:
        engine = BacktestEngine(effective_params)

        def prev_close_fn(code: str, d: date) -> float:
            # simple_exit_mode 下用于定仓的价格基准，返回当日收盘价
            day_df = _bars_by_date.get(d.strftime("%Y-%m-%d"))
            if day_df is not None and code in day_df.index:
                return float(day_df.at[code, "close"])
            return 0.0

        def next_day_open_fn(code: str, d: date) -> float:
            day_df = _bars_by_date.get(d.strftime("%Y-%m-%d"))
            return float(day_df.at[code, "open"]) if day_df is not None and code in day_df.index else 0.0

        daily_bar_fn = _make_daily_bar_fn(_bars_by_date)

        r = engine.run(
            start_date=date.fromisoformat(p_start),
            end_date=date.fromisoformat(p_end),
            trading_days=trading_days,
            signal_fn=signal_fn,
            intraday_filter_fn=None,
            market_regime_fn=None,
            data_fn=None,
            prev_close_fn=prev_close_fn,
            daily_bar_fn=daily_bar_fn,
            simple_exit_mode=True,
            next_day_open_fn=next_day_open_fn,
            exits=exits,
            entry_basis=entry_basis,
        )
        m = r.metrics
        print(f"\n{'─'*55}")
        print(f"  {label}")
        print(f"{'─'*55}")
        print(f"  总交易笔数：{len(r.trades)}")
        print(f"  胜率：        {m.get('win_rate', 0):.1%}")
        print(f"  年化收益：    {m.get('annual_return', 0):.1%}")
        print(f"  最大回撤：    {m.get('max_drawdown', 0):.1%}")
        print(f"  夏普比率：    {m.get('sharpe_ratio', 0):.2f}")
        results.append(r)

    return tuple(results)  # type: ignore[return-value]


# ── 主函数 ────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="策略验证通用入口")
    parser.add_argument(
        "--strategy", "-s",
        help="策略名称（使用 --list 查看全部可用策略）",
    )
    parser.add_argument(
        "--list", "-l",
        action="store_true",
        help="列出所有已注册策略",
    )
    parser.add_argument(
        "--output", "-o",
        default=None,
        help="输出目录（默认 output/<strategy>/）",
    )
    parser.add_argument(
        "--max-stocks",
        type=int,
        default=None,
        help="【仅调试用】限制股票数量，发布时请用 publish.py（始终全量）",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="生成文件后不自动打开浏览器",
    )
    parser.add_argument(
        "--hold-days",
        type=int,
        default=1,
        help="持仓天数（默认1，即T+1买入T+2开盘卖出）",
    )
    parser.add_argument(
        "--rolling",
        action="store_true",
        help="额外运行滚动窗口验证（Walk-Forward Analysis）",
    )
    parser.add_argument(
        "--window-months",
        type=int,
        default=0,
        help="滚动窗口长度（月），0=自动推荐",
    )
    parser.add_argument(
        "--step-months",
        type=int,
        default=0,
        help="滚动步长（月），0=自动推荐",
    )
    args = parser.parse_args()

    # ── 列出策略 ──────────────────────────────────────────────────────────
    if args.list:
        registry = get_registry()
        print(f"{'KEY':<12} {'第N期':>5}  {'策略名称':<20}  {'是否通过'}")
        print("─" * 60)
        for key, cfg in registry.items():
            verdict = "✓ 通过" if cfg.passed else "✗ 未通过"
            print(f"{key:<12} {cfg.issue_num:>5}期  {cfg.strategy_name:<20}  {verdict}")
        return

    if not args.strategy:
        parser.print_help()
        sys.exit(1)

    cfg = get_strategy(args.strategy)
    output_dir = Path(args.output) if args.output else Path("output") / args.strategy
    output_dir.mkdir(parents=True, exist_ok=True)
    auto_open = not args.no_open

    print(f"[策略] {cfg.strategy_name}（{cfg.signal_type}）")
    print(f"[输出] {output_dir.resolve()}/")
    print()

    # ── 加载数据 ──────────────────────────────────────────────────────────
    t_total = time.time()
    trading_days, universe_df, daily_bars, _bars_by_date, regime_dict, _szzz_bars = _load_data(
        cfg, max_stocks=args.max_stocks
    )

    # ── 构造信号函数 ──────────────────────────────────────────────────────
    signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, _bars_by_date)

    # ── 三段回测 ──────────────────────────────────────────────────────────
    print("\n[回测] 开始运行...")
    t1 = time.time()
    result_train, result_val, result_test = _run_split(
        signal_fn, trading_days, _bars_by_date,
        exits=[FixedHoldExit(hold_days=args.hold_days)],
    )
    print(f"\n[回测] 完成，耗时 {time.time()-t1:.1f}s")

    # ── 路径分析 → findings（始终计算，不依赖注册表硬编码）──────────────
    print("[分析] 运行路径分析...")
    path_stats = [
        compute_path(r.trades, trading_days, _bars_by_date)
        for r in (result_train, result_val, result_test)
    ]
    metrics_list = [r.metrics for r in (result_train, result_val, result_test)]

    # 滚动窗口（有 --rolling 时已跑，否则先跑再算 findings）
    rolling_summary_for_findings: dict | None = None
    if args.rolling:
        # 此时 rolling_results 已在下方计算，但 findings 需要先用，
        # 所以在 --rolling 路径下提前运行（后面会复用结果）
        avg_trades = sum(
            r.metrics.get("trade_count", 0)
            for r in (result_train, result_val, result_test)
        ) / 3
        w_months, s_months = auto_window_months(avg_trades)
        if args.window_months > 0:
            w_months = args.window_months
        if args.step_months > 0:
            s_months = args.step_months
        print(f"[滚动] Walk-Forward Analysis（{w_months}个月窗口 / {s_months}个月步长）...")
        rolling_results = run_rolling(
            signal_fn, trading_days, _bars_by_date,
            window_months=w_months, step_months=s_months,
            hold_days=args.hold_days,
        )
        rolling_summary_for_findings = summarize(rolling_results)

    print("[分析] Permutation Test（1000次随机化检验）...")
    perm = run_permutation([result_train, result_val, result_test], n_iter=1000)
    if perm:
        print(f"[分析] 真实夏普百分位：{perm['percentile']:.0%}（随机均值 {perm['random_mean']:+.2f}）")

    findings = auto_findings(
        path_stats, metrics_list, cfg.passed,
        rolling_summary_for_findings, perm
    )
    print("[分析] findings 已从本次回测数据计算")

    # ── 生成分析面板 ──────────────────────────────────────────────────────
    panel_path = str(output_dir / "analysis.html")
    p = generate_analysis_panel(
        result_train=result_train,
        result_val=result_val,
        result_test=result_test,
        signal_type=cfg.signal_type,
        strategy_name=cfg.strategy_name,
        strategy_conditions=cfg.strategy_conditions,
        passed=cfg.passed,
        issue_num=cfg.issue_num,
        output_path=panel_path,
        auto_open=auto_open,
    )
    print(f"[面板] {p}")

    # ── 生成社媒卡片 ──────────────────────────────────────────────────────
    cards_path = str(output_dir / "cards.html")
    c = generate_social_cards(
        result_train=result_train,
        result_val=result_val,
        result_test=result_test,
        signal_type=cfg.signal_type,
        strategy_name=cfg.strategy_name,
        strategy_conditions=cfg.strategy_conditions,
        passed=cfg.passed,
        insight=cfg.insight,
        cover_description=cfg.cover_description,
        cover_type=cfg.cover_type,
        issue_num=cfg.issue_num,
        output_path=cards_path,
        auto_open=auto_open,
        cover_b_strategy_1_name=cfg.cover_b_strategy_1_name,
        cover_b_strategy_1_result=cfg.cover_b_strategy_1_result,
        cover_b_strategy_1_pass=cfg.cover_b_strategy_1_pass,
        cover_b_strategy_2_name=cfg.cover_b_strategy_2_name,
        cover_b_strategy_2_result=cfg.cover_b_strategy_2_result,
        cover_b_strategy_2_pass=cfg.cover_b_strategy_2_pass,
        insight_title=cfg.insight_title,
        summary=cfg.summary,
        findings=findings,
    )
    print(f"[卡片] {c}")

    # ── 滚动窗口面板输出（若已跑则直接输出 HTML）──────────────────────────
    if args.rolling:
        rolling_path = str(output_dir / "rolling.html")
        generate_rolling_panel(
            window_results=rolling_results,
            summary=rolling_summary_for_findings,
            strategy_name=cfg.strategy_name,
            window_months=w_months,
            step_months=s_months,
            start=OVERALL_START,
            end=OVERALL_END,
            output_path=rolling_path,
            auto_open=auto_open,
        )
        print(f"[滚动] 面板 → {rolling_path}")

    print(f"\n[完成] 总耗时 {time.time()-t_total:.1f}s")


if __name__ == "__main__":
    main()
