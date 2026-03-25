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
