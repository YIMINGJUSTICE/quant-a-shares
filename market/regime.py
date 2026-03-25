import pandas as pd
import numpy as np

# 评分阈值常量
TREND_NEUTRAL_BAND = 0.03           # MA120 ±3% 为中性区间
MOMENTUM_NORMAL_THRESHOLD = -0.03   # 10日涨跌幅 > -3% 为正常
MOMENTUM_BEAR_THRESHOLD = -0.07     # < -7% 为熊市
VOLATILITY_LOW = 0.15               # 年化波动率 < 15% 为低
VOLATILITY_HIGH = 0.25              # > 25% 为高

MA120_PERIOD = 120
MOMENTUM_PERIOD = 10
VOLATILITY_PERIOD = 20
ANNUALIZE_FACTOR = 252 ** 0.5       # 年化因子

# 状态数值映射（用于迟滞逻辑比较）
STATE_RANK = {"PAUSED": 0, "REDUCED": 1, "NORMAL": 2}
RANK_STATE = {v: k for k, v in STATE_RANK.items()}


class MarketRegimeFilter:
    """
    市场环境过滤器。
    每日收盘后对大盘打分，输出 NORMAL / REDUCED / PAUSED 三档状态。
    无状态，输入完整历史数据，输出整段时间的状态序列。
    """

    def compute_scores(self, benchmark_bars: pd.DataFrame) -> pd.DataFrame:
        """
        计算每日三项评分指标。

        Args:
            benchmark_bars: 沪深300日线，含 close 列，index 为 pd.Timestamp

        Returns:
            DataFrame，含 trend_score / momentum_score / volatility_score / total_score
            前 MA120_PERIOD 行因数据不足会有 NaN，调用方负责 dropna。
        """
        close = benchmark_bars["close"]

        # 长期趋势：close vs 120日均线（±3%中性区间）
        ma120 = close.rolling(MA120_PERIOD).mean()
        ratio = (close - ma120) / ma120
        trend_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid = ma120.notna()
        trend_score[valid & (ratio > TREND_NEUTRAL_BAND)] = 1
        trend_score[valid & (ratio < -TREND_NEUTRAL_BAND)] = -1
        trend_score[valid & (ratio >= -TREND_NEUTRAL_BAND) & (ratio <= TREND_NEUTRAL_BAND)] = 0

        # 短期动量：近10日涨跌幅
        momentum = close.pct_change(MOMENTUM_PERIOD)
        momentum_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid_m = momentum.notna()
        momentum_score[valid_m & (momentum > MOMENTUM_NORMAL_THRESHOLD)] = 1
        momentum_score[valid_m & (momentum < MOMENTUM_BEAR_THRESHOLD)] = -1
        momentum_score[valid_m & (momentum >= MOMENTUM_BEAR_THRESHOLD) &
                       (momentum <= MOMENTUM_NORMAL_THRESHOLD)] = 0

        # 市场波动率：近20日日收益率标准差（年化）
        daily_returns = close.pct_change()
        vol = daily_returns.rolling(VOLATILITY_PERIOD).std() * ANNUALIZE_FACTOR
        volatility_score = pd.Series(pd.NA, index=close.index, dtype="Int64")
        valid_v = vol.notna()
        volatility_score[valid_v & (vol < VOLATILITY_LOW)] = 1
        volatility_score[valid_v & (vol > VOLATILITY_HIGH)] = -1
        volatility_score[valid_v & (vol >= VOLATILITY_LOW) & (vol <= VOLATILITY_HIGH)] = 0

        result = pd.DataFrame({
            "trend_score": trend_score,
            "momentum_score": momentum_score,
            "volatility_score": volatility_score,
        })
        result["total_score"] = (
            result["trend_score"] +
            result["momentum_score"] +
            result["volatility_score"]
        )
        return result

    def scores_to_raw_regime(self, scores: pd.DataFrame) -> pd.Series:
        """
        将评分 DataFrame 映射为原始状态序列（无迟滞规则）。

        Args:
            scores: compute_scores() 的输出（已 dropna）

        Returns:
            pd.Series，值为 "NORMAL" / "REDUCED" / "PAUSED"
        """
        total = scores["total_score"]
        regime = pd.Series("REDUCED", index=total.index, dtype=str)
        regime[total >= 1] = "NORMAL"
        regime[total <= -1] = "PAUSED"
        return regime

    def apply_hysteresis(
        self,
        raw_regime: pd.Series,
        recovery_reduced_days: int = 3,
        recovery_normal_days: int = 5,
    ) -> pd.Series:
        """
        对原始状态序列应用迟滞规则：变差立即生效，恢复需连续 N 天。

        恢复规则：
        - PAUSED → REDUCED：连续 recovery_reduced_days 天 raw ≥ REDUCED
        - REDUCED → NORMAL：连续 recovery_normal_days 天 raw = NORMAL
        - 禁止跨级（PAUSED 不能直接到 NORMAL）
        - 恢复目标切换时，连续计数器重置

        Args:
            raw_regime: scores_to_raw_regime() 的输出
            recovery_reduced_days: 恢复到 REDUCED 所需连续天数（默认3）
            recovery_normal_days: 恢复到 NORMAL 所需连续天数（默认5）

        Returns:
            应用迟滞后的状态序列
        """
        if raw_regime.empty:
            return raw_regime.copy()

        result = []
        current = raw_regime.iloc[0]
        streak = 0            # 连续满足条件的天数
        streak_target = None  # 当前正在恢复的目标状态

        result.append(current)

        for i in range(1, len(raw_regime)):
            raw = raw_regime.iloc[i]
            raw_rank = STATE_RANK[raw]
            current_rank = STATE_RANK[current]

            if raw_rank < current_rank:
                # 变差：立即生效，重置计数器
                current = raw
                streak = 0
                streak_target = None

            elif raw_rank == current_rank:
                # 持平：维持状态，重置计数器
                streak = 0
                streak_target = None

            else:
                # raw 优于当前状态：尝试恢复，但不跨级
                # 下一个可恢复的目标是 current + 1 级
                next_rank = min(current_rank + 1, STATE_RANK["NORMAL"])
                next_state = RANK_STATE[next_rank]

                if raw_rank >= next_rank:
                    # raw 满足恢复到下一级的条件
                    if streak_target == next_state:
                        streak += 1
                    else:
                        # 目标切换（或首次），重置计数器
                        streak_target = next_state
                        streak = 1

                    required = (
                        recovery_normal_days
                        if next_state == "NORMAL"
                        else recovery_reduced_days
                    )
                    if streak >= required:
                        current = next_state
                        streak = 0
                        streak_target = None
                else:
                    # 理论上不可达：raw_rank > current_rank 时，必然 raw_rank >= next_rank
                    raise AssertionError(
                        f"unreachable: raw_rank={raw_rank} < next_rank={next_rank}, "
                        f"but raw_rank > current_rank={current_rank}"
                    )

            result.append(current)

        return pd.Series(result, index=raw_regime.index)

    def compute(
        self,
        benchmark_bars: pd.DataFrame,
        recovery_reduced_days: int = 3,
        recovery_normal_days: int = 5,
    ) -> pd.Series:
        """
        主接口：输入沪深300日线，输出每日市场环境状态。

        Args:
            benchmark_bars: 含 close 列的日线 DataFrame，index 为 pd.Timestamp
            recovery_reduced_days: 恢复到 REDUCED 所需连续天数
            recovery_normal_days: 恢复到 NORMAL 所需连续天数

        Returns:
            pd.Series，index=日期，values="NORMAL"/"REDUCED"/"PAUSED"
            仅返回有效日期（前 MA120_PERIOD 行因数据不足被丢弃）
        """
        if "close" not in benchmark_bars.columns:
            raise ValueError("benchmark_bars 缺少 close 列")
        if len(benchmark_bars) < MA120_PERIOD:
            raise ValueError(
                f"数据不足：需要至少 {MA120_PERIOD} 行，当前 {len(benchmark_bars)} 行"
            )

        scores = self.compute_scores(benchmark_bars).dropna()
        raw_regime = self.scores_to_raw_regime(scores)
        return self.apply_hysteresis(raw_regime, recovery_reduced_days, recovery_normal_days)
