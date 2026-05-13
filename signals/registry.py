"""因子+阈值注册表。将策略key映射到因子类+规则。"""
from signals.factors.kdj import KDJFactor
from signals.factors.macd import MACDFactor
from signals.factors.ma_cross import MACrossFactor
from signals.factors.breakout import BreakoutFactor
from signals.factors.oversold import OversoldFactor
from signals.factors.pullback import PullbackFactor
from signals.factors.rsi import RSIFactor
from signals.factors.bollinger import BollingerFactor

# 因子注册表：strategy_key → (FactorClass, threshold_rules, signal_type)
FACTOR_REGISTRY = {
    "kdj": (
        KDJFactor,
        {"kdj_k": {"op": "<", "value": 20}},
        "KDJ",
    ),
    "macd": (
        MACDFactor,
        {},  # MACD金叉需要跨日比较，规则更复杂
        "MACD",
    ),
    "macross": (
        MACrossFactor,
        {"ma5_ma20_ratio": {"op": ">", "value": 1.0}},
        "MACROSS",
    ),
    "breakout": (
        BreakoutFactor,
        {"high_20d_ratio": {"op": ">", "value": 0.95}},
        "BREAKOUT",
    ),
    "oversold": (
        OversoldFactor,
        {"consecutive_drop_count": {"op": ">=", "value": 3}},
        "OVERSOLD",
    ),
    "pullback": (
        PullbackFactor,
        {"pullback_pct": {"op": ">", "value": 0.05}},
        "PULLBACK",
    ),
    "rsi": (
        RSIFactor,
        {"rsi_14": {"op": ">=", "value": 30}},
        "RSI",
    ),
    "bollinger": (
        BollingerFactor,
        {"bb_pct": {"op": "<=", "value": 0}},
        "BOLL",
    ),
}
