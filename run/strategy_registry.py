# run/strategy_registry.py
"""策略注册表。

每个策略一条 StrategyConfig，包含：
  - 信号类引用（signal_class）+ 市值范围
  - 社媒卡片展示元数据（strategy_name、insight 等）

新增策略只需在 REGISTRY 末尾添加一条记录。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Type


@dataclass
class StrategyConfig:
    # ── 标识 ─────────────────────────────────────────────────────────────
    key: str                   # 命令行参数名，例如 "eod"
    issue_num: int             # 第几期

    # ── 信号 ─────────────────────────────────────────────────────────────
    signal_class: type         # 信号类，例如 EODSignal
    cap_min_b: float           # 市值预过滤下限（亿元），与信号类保持一致
    cap_max_b: float           # 市值预过滤上限（亿元）

    # ── 分析面板 & 社媒卡片元数据 ─────────────────────────────────────────
    signal_type: str           # 显示用信号标签，例如 "EOD"
    strategy_name: str         # 策略中文名
    strategy_conditions: str   # 核心条件简述（显示在卡片副标题）
    passed: bool               # 是否通过验证（人工判断，回测后填写）

    # ── 社媒卡片专用 ──────────────────────────────────────────────────────
    insight: str               # 核心结论 HTML（保留兼容旧版 strategy_card）
    cover_description: str     # 封面一句话（口语化，简短）
    cover_type: str = "c"      # "c"=单策略问题钩子型，"b"=双策略对比型
    # 卖出描述覆盖（如策略用 SignalDrivenExit 组合，写一句话覆盖 post.txt 默认 hold_days 模板）
    # 例: ep14 macd_divergence = "出现顶背离 T+1 卖出；30 日内未触发则强制平仓"
    # 留空 → fallback 到 CLI --hold-days 自动生成 "持有 N 日,持满 N 日后开盘卖出"
    exit_description: str = ""

    cover_hook_lines: list = field(default_factory=list)
    # cover_hook_lines: 封面 C 大标题行列表，每条 {text, accent, sm}
    # ⚠️ accent 规则（自 ep14 起统一执行,以前的 ep 已发布不回溯）:
    #   策略名/技术指标关键词（MACD、KDJ、RSI、布林带、均线、量价 等）
    #   永远 accent=True 高亮，不管出现在第几行。
    #   钩子文案（"真能赚？" "测完沉默了" 等）保持 accent=False。
    #   Why: 封面 1.5s 决策窗口里,读者先记的是"测什么",不是"我的感叹"
    post_title: str = ""       # 小红书标题（≤20字），空时自动生成

    # ── 结论卡（insight_card.html）专用 ─────────────────────────────────
    insight_title: str = ""    # 结论卡大标题（支持 <em> 红色高亮）
    summary: str = ""          # 一句话总结（支持 HTML）
    findings: list = field(default_factory=list)
    # findings 每条格式：
    #   {"number": "37%", "color": "red", "label": "胜率", "desc": "三年均未超过50%"}
    # color 可选："red" | "orange" | "amber"

    # ── 数据卡图表副标题（空时自动用默认值）────────────────────────────────────
    nav_chart_subtitle: str = ""

    # ── 小红书标签（精准+长尾，叠加在通用标签之后）────────────────────────────
    # 格式：["#标签A", "#标签B", ...]，空列表则只用通用标签
    hashtags_extra: list = field(default_factory=list)

    # ── 出场策略（按列表顺序问，先返回 True 者胜）─────────────────────────────
    # 留空 → 回退到 CLI --hold-days 自动生成 [FixedHoldExit(hold_days=N)]
    # 显式设 → 完全覆盖 CLI --hold-days
    # 详细 spec: docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md 第 7 节
    exits: list = field(default_factory=list)

    # ── 扫盲页（explainer_card.html）──────────────────────────────────────
    explainer_title: str = ""         # "什么是MACD金叉？"
    explainer_body: str = ""          # 2-3句小白说明
    explainer_chart_type: str = ""    # "macd" | "ma_cross" | "breakout" | "limitup" | "pullback"
    explainer_chart_label: str = ""   # 图表标题，如 "示意图：金叉信号出现时"

    # ── 免责声明页下期预告 ────────────────────────────────────────────────
    upcoming_1_name: str = ""
    upcoming_1_teaser: str = ""
    upcoming_1_emoji: str = "📊"
    upcoming_2_name: str = ""
    upcoming_2_teaser: str = ""
    upcoming_2_emoji: str = "📈"

    # ── 封面B 专用（cover_type="b" 时填写）────────────────────────────────
    cover_b_strategy_1_name:   str  = ""
    cover_b_strategy_1_result: str  = ""
    cover_b_strategy_1_pass:   bool = False
    cover_b_strategy_2_name:   str  = ""
    cover_b_strategy_2_result: str  = ""
    cover_b_strategy_2_pass:   bool = False

    # ── 多持仓期对比卡（可选，设置后自动生成额外一张卡片）──────────────────────
    # 例如 [1, 5, 10, 20]，None 表示不生成
    multi_hold_days: list | None = None

    # ── 对照策略（NAV 图叠加虚线对照）─────────────────────────────────────────
    # 例如 macd_zeroline 设 comparison_strategy_key="macd"，
    # 数据卡 NAV 曲线会从 output/ep{NN}-{macd}/cards.html 抽取 nav_data 作为对照线
    comparison_strategy_key: str = ""
    comparison_label: str = ""   # 图例文字，如 "ep03 普通金叉"


# ── 延迟导入，避免循环依赖 ───────────────────────────────────────────────────
def _build_registry() -> dict[str, StrategyConfig]:
    from signals.eod_signal        import EODSignal
    from signals.limit_up_signal   import LimitUpSignal
    from signals.breakout_signal   import BreakoutSignal
    from signals.pullback_signal   import PullbackSignal
    from signals.macd_signal       import MACDSignal
    from signals.ma_cross_signal   import MACrossSignal
    from signals.oversold_signal   import OversoldSignal
    from signals.kdj_signal        import KDJSignal
    from signals.rsi_signal        import RSISignal
    from signals.bollinger_signal  import BollingerSignal
    from signals.macd_zeroline_signal import MACDZeroLineSignal
    from signals.macd_divergence_signal import MACDDivergenceSignal
    from signals.exit.signal_driven import SignalDrivenExit
    from signals.exit.fixed_hold import FixedHoldExit

    return {

        "eod": StrategyConfig(
            key="eod",
            issue_num=1,
            signal_class=EODSignal,
            cap_min_b=EODSignal.MARKET_CAP_MIN_B,
            cap_max_b=EODSignal.MARKET_CAP_MAX_B,
            signal_type="EOD",
            strategy_name="尾盘涨幅选股策略",
            strategy_conditions="涨幅 4-5% · 换手 3-12% · 量比 >1.5 · MA多头排列 · 市值100-500亿",
            passed=False,
            insight=(
                "<strong>为什么失败？</strong>A股T+1制度让信号天然滞后一天——"
                "T日尾盘信号生成，T+1才能买入，价格早已被定价。"
                "三年胜率均卡在35-37%，"
                "<span class=\"highlight\">期望收益约-2.3%/笔</span>，"
                "换任何参数都无法突破这个天花板。"
            ),
            cover_description=(
                "小红书上最多人分享的「尾盘涨幅选股法」——"
                "我用3年真实数据、全量A股做了回测。"
            ),
            cover_hook_lines=[
                {"text": "流传最广的",  "accent": False, "sm": False},
                {"text": "选股法",      "accent": True,  "sm": False},
                {"text": "我测了3年",   "accent": False, "sm": True},
            ],
            post_title="网红选股法3年实测，数据打脸了",
            insight_title="为什么它<em>注定失败</em>？",
            summary=(
                "A股T+1制度让所有尾盘信号天然滞后一天。"
                "信号生成在T日收盘后，买入只能在T+1——"
                "<strong>价格早已被定价，期望收益约-2.3%/笔。</strong>"
            ),
            findings=[],  # 始终由 auto_findings() 从回测数据计算，勿手填
            hashtags_extra=["#选股方法", "#尾盘选股", "#A股回测", "#均线策略"],
            explainer_title="什么是尾盘涨幅选股？",
            explainer_body=(
                "在每天收盘前30分钟，筛选当日涨幅约4-5%、换手率适中的股票，"
                "次日开盘买入、持有数日——这是散户社区流传最广的短线打法之一。"
                "听起来很简单，数据说啥？"
            ),
            explainer_chart_type="pullback",
            explainer_chart_label="示意图：价格在均线上方回调后反弹",
            upcoming_1_name="打板涨停", upcoming_1_teaser="情绪最强的信号，结果呢？", upcoming_1_emoji="🎯",
            upcoming_2_name="MACD金叉", upcoming_2_teaser="人人都会看，人人都在用", upcoming_2_emoji="📊",
        ),

        "limitup": StrategyConfig(
            key="limitup",
            issue_num=2,
            signal_class=LimitUpSignal,
            cap_min_b=LimitUpSignal.MARKET_CAP_MIN_B,
            cap_max_b=LimitUpSignal.MARKET_CAP_MAX_B,
            signal_type="LIMITUP",
            strategy_name="打板涨停策略",
            strategy_conditions="盘中触达涨停（high≥前收×1.10）· 前日未涨停 · 含封板和炸板 · 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>打板买在最强信号，为什么还是亏？</strong>"
                "涨停是当日最强情绪信号，但T+1收盘往往已消化完溢价。"
                "封板拿不到筹码，炸板被套在高位——"
                "<span class=\"highlight\">打板本质上是在情绪顶点接盘。</span>"
            ),
            cover_description=(
                "打板买涨停，T+1收盘卖——"
                "这是最活跃散户最爱的操作，我用3年全量数据测了真实结果。"
            ),
            cover_hook_lines=[
                {"text": "打板买涨停",   "accent": False, "sm": False},
                {"text": "真能赚？",     "accent": True,  "sm": False},
                {"text": "3年数据说话", "accent": False, "sm": True},
            ],
            post_title="打板涨停回测3年，结果让我清醒了",
            insight_title="打板买进去，<em>结果呢？</em>",
            summary=(
                "涨停是当日最强情绪信号，但情绪顶点正是筹码最贵的时刻。"
                "T+1收盘时溢价已消化，三年一致亏损——"
                "<strong>打板越勤，亏得越稳。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="打板涨停价买入 · T+1收盘卖出",
            hashtags_extra=["#打板策略", "#涨停板战法", "#A股回测", "#涨停股"],
            explainer_title="什么是打板涨停？",
            explainer_body=(
                "股票单日涨幅达到10%就会触发涨停。"
                "「打板」是指在当天涨停板出现时买入，赌第二天继续涨。"
                "涨停是市场情绪最强的信号——但情绪最强的时刻，往往也是筹码最贵的时刻。"
            ),
            explainer_chart_type="limitup",
            explainer_chart_label="示意图：涨停日当天的日涨跌幅",
            upcoming_1_name="MACD金叉", upcoming_1_teaser="人人都在用的指标", upcoming_1_emoji="📊",
            upcoming_2_name="均线金叉", upcoming_2_teaser="MA5上穿MA20有没有用？", upcoming_2_emoji="📉",
        ),

        "breakout": StrategyConfig(
            key="breakout",
            issue_num=5,
            signal_class=BreakoutSignal,
            cap_min_b=BreakoutSignal.MARKET_CAP_MIN_B,
            cap_max_b=BreakoutSignal.MARKET_CAP_MAX_B,
            signal_type="BREAKOUT",
            strategy_name="量价突破续涨策略",
            strategy_conditions="突破前20日最高收盘 · 放量 · 涨幅1-5% · MA多头 · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>「突破前高放量」听起来最有逻辑，数据却三年全亏。</strong>"
                "信号出现时短期动能往往已耗尽，T+1买入吃的正是追高风险。"
                "<span class=\"highlight\">突破不是起点，是别人已经跑的终点。</span>"
            ),
            cover_description=(
                "趋势交易者最爱的逻辑——「突破前高+放量+均线多头，就是买入信号」，"
                "我用3年全量数据系统验证了它。"
            ),
            cover_hook_lines=[
                {"text": "突破前高",    "accent": False, "sm": False},
                {"text": "放量追入",    "accent": True,  "sm": False},
                {"text": "结果让我意外", "accent": False, "sm": True},
            ],
            post_title="量价突破3年实测，追涨逻辑翻车了",
            insight_title="听起来最完美的信号，<em>翻车了</em>",
            summary=(
                "突破前高是「过去发生了大涨」的陈述，不是「未来还会涨」的预测。"
                "T+1买入时溢价已定价，三年胜率均未达50%——"
                "<strong>追在突破点，就是追在别人已经跑的地方。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="突破前20日高点 T+1买入 · 次日开盘卖出",
            hashtags_extra=["#突破策略", "#量价关系", "#A股回测", "#趋势交易"],
            explainer_title="什么是量价突破？",
            explainer_body=(
                "「突破前20日最高收盘价+成交量放大」是趋势交易者最经典的买入信号。"
                "逻辑是：价格突破阻力+资金涌入，趋势启动买入。"
                "听起来最有逻辑的一个信号——3年数据结果让人意外。"
            ),
            explainer_chart_type="breakout",
            explainer_chart_label="示意图：价格突破20日高点 = 买入信号",
            upcoming_1_name="缩量回调", upcoming_1_teaser="主力没跑，可以抄底？", upcoming_1_emoji="📉",
            upcoming_2_name="KDJ金叉", upcoming_2_teaser="超买超卖指标靠谱吗？", upcoming_2_emoji="🔮",
            multi_hold_days=[1, 5, 10, 20],
        ),

        "pullback": StrategyConfig(
            key="pullback",
            issue_num=10,
            signal_class=PullbackSignal,
            cap_min_b=PullbackSignal.MARKET_CAP_MIN_B,
            cap_max_b=PullbackSignal.MARKET_CAP_MAX_B,
            signal_type="PULLBACK",
            strategy_name="缩量回调选股策略",
            strategy_conditions="量比<0.8 · 回调-4%~-0.5% · close>MA20 · MA多头 · 市值100-500亿",
            passed=False,
            insight=(
                "<strong>缩量回调 = 主力不出货 = 可以买入？</strong>"
                "逻辑上成立，数据上不成立。"
                "三年最大回撤高达71%，胜率仅41-43%。"
                "<span class=\"highlight\">下行路径比上行路径猛得多，逻辑再美也扛不住。</span>"
            ),
            cover_description=(
                "「缩量回调说明主力没跑，放心买」——"
                "这个经典说法，三年数据告诉你真相。"
            ),
            cover_hook_lines=[
                {"text": "缩量回调",        "accent": False, "sm": False},
                {"text": "主力没跑？",       "accent": True,  "sm": False},
                {"text": "最大亏了71%",      "accent": False, "sm": True},
            ],
            post_title="缩量回调3年实测，主力没跑但我跑了",
            insight_title="逻辑成立，<em>数据不买账</em>",
            summary=(
                "缩量确实可能意味着主力未出货，但T+1机制下"
                "下行路径依然猛烈。<strong>逻辑再美，扛不住-71%回撤。</strong>"
            ),
            findings=[],  # 始终由 auto_findings() 从回测数据计算，勿手填
            explainer_title="什么是缩量回调？",
            explainer_body=(
                "「缩量」指成交量低于近期平均，「回调」指价格小幅下跌。"
                "散户逻辑：量小说明主力没出货，价跌是洗盘，可以买入等反弹。"
                "逻辑听起来成立——数据结果如何？"
            ),
            explainer_chart_type="pullback",
            explainer_chart_label="示意图：均线上方缩量小幅回调",
            upcoming_1_name="KDJ金叉", upcoming_1_teaser="超买超卖，买卖时机？", upcoming_1_emoji="🔮",
            upcoming_2_name="布林带突破", upcoming_2_teaser="上轨突破是机会还是陷阱？", upcoming_2_emoji="📐",
        ),

        "oversold": StrategyConfig(
            key="oversold",
            issue_num=6,
            signal_class=OversoldSignal,
            cap_min_b=OversoldSignal.MARKET_CAP_MIN_B,
            cap_max_b=OversoldSignal.MARKET_CAP_MAX_B,
            signal_type="OVERSOLD",
            strategy_name="连跌超跌反弹策略",
            strategy_conditions="连续3日 pctChg<-1.5% · 非跌停 · 市值50-1000亿",
            passed=False,
            insight=(
                "<strong>「连跌必反」是散户最深的执念。</strong>"
                "三年数据告诉你：连跌3天之后，第4天往往还在跌。"
                "<span class=\"highlight\">超跌不是底部信号，是趋势延续的中途。</span>"
            ),
            cover_description=(
                "「连跌3天总该反弹了吧」——"
                "我测了3年全量A股，看看「连跌必反」到底靠不靠谱。"
            ),
            cover_hook_lines=[
                {"text": "连跌3天",       "accent": False, "sm": False},
                {"text": "必定反弹？",    "accent": True,  "sm": False},
                {"text": "测完不敢说话", "accent": False, "sm": True},
            ],
            post_title="连跌3天买入3年实测，沉默了",
            insight_title="连跌必反？<em>数据不这么认为。</em>",
            summary=(
                "超跌只是说明「跌了很多」，不是说明「要反弹了」。"
                "三年验证胜率持续偏低——"
                "<strong>趋势中途接刀，接的是加速下行的刀。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="连跌3天 T+1开盘买入 · 持有5日卖出",
            hashtags_extra=["#超跌反弹", "#抄底策略", "#A股回测", "#投资避坑"],
            explainer_title="什么是「连续超跌」信号？",
            explainer_body=(
                "「连续3天跌超1.5%」——这是散户最常见的抄底依据。"
                "逻辑是：跌太多了，橡皮筋效应，总该反弹了。"
                "3年全量A股数据给了一个很具体的答案。"
            ),
            explainer_chart_type="oversold",
            explainer_chart_label="示意图：连续3日下跌后T+1买入",
            upcoming_1_name="节假日效应", upcoming_1_teaser="节前买还是节后买？", upcoming_1_emoji="🎉",
            upcoming_2_name="KDJ超卖金叉", upcoming_2_teaser="指标到超卖区，能抄底吗？", upcoming_2_emoji="🔮",
        ),

        "macross": StrategyConfig(
            key="macross",
            issue_num=4,
            signal_class=MACrossSignal,
            cap_min_b=MACrossSignal.MARKET_CAP_MIN_B,
            cap_max_b=MACrossSignal.MARKET_CAP_MAX_B,
            signal_type="MACROSS",
            strategy_name="均线金叉策略",
            strategy_conditions="MA5 上穿 MA20（金叉）· 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>散户第一课，竟然是亏钱的第一课。</strong>"
                "MA5 上穿 MA20 是教科书第一个技术指标，三年验证胜率均不到50%。"
                "<span class=\"highlight\">金叉时的买入，正好买在短期动能耗尽的位置。</span>"
            ),
            cover_description=(
                "「5日线穿上20日线就买」——"
                "这是教科书第一课，我用3年全量A股数据测了它。"
            ),
            cover_hook_lines=[
                {"text": "散户第一课",   "accent": False, "sm": False},
                {"text": "均线金叉",     "accent": True,  "sm": False},
                {"text": "测完很心疼",   "accent": False, "sm": True},
            ],
            post_title="均线金叉3年实测，散户第一课贵吗",
            insight_title="教科书第一课，<em>亏钱第一课？</em>",
            summary=(
                "MA5 上穿 MA20 是每个炒股 App 推荐的入门信号，"
                "但金叉出现时短期动能往往已耗尽。"
                "<strong>三年胜率均未达50%，手续费让期望值稳定为负。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="MA5上穿MA20 T+1买入 · 持有5日卖出",
            hashtags_extra=["#均线策略", "#技术指标", "#A股回测", "#选股方法"],
            explainer_title="什么是均线金叉？",
            explainer_body=(
                "「5日均线从下方穿越20日均线」被称为金叉，是最常见的买入信号之一。"
                "均线代表近期平均成本，金叉意味着短期买入力量超越了长期均衡——"
                "但这个信号在3年真实数据中到底表现如何？"
            ),
            explainer_chart_type="ma_cross",
            explainer_chart_label="示意图：MA5上穿MA20 = 金叉信号",
            upcoming_1_name="量价突破", upcoming_1_teaser="放量突破前高，趋势起点？", upcoming_1_emoji="🚀",
            upcoming_2_name="缩量回调", upcoming_2_teaser="主力没跑，可以抄底？", upcoming_2_emoji="📉",
        ),

        "kdj": StrategyConfig(
            key="kdj",
            issue_num=9,
            signal_class=KDJSignal,
            cap_min_b=KDJSignal.MARKET_CAP_MIN_B,
            cap_max_b=KDJSignal.MARKET_CAP_MAX_B,
            signal_type="KDJ",
            strategy_name="KDJ超卖金叉策略",
            strategy_conditions="K<20超卖区 · K上穿D金叉 · 标准参数9/3/3 · 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>K值跌到超卖区，金叉就是抄底信号？</strong>"
                "三年数据告诉你：超卖区金叉之后，价格往往还在继续探底。"
                "<span class=\"highlight\">KDJ超卖不是见底信号，是下跌中途的喘息。</span>"
            ),
            cover_description=(
                "「KDJ到超卖区+金叉就买入」——"
                "我用3年全量A股数据测了这个最经典的抄底信号。"
            ),
            cover_hook_lines=[
                {"text": "KDJ超卖金叉",  "accent": False, "sm": False},
                {"text": "能抄底？",      "accent": True,  "sm": False},
                {"text": "3年数据说话",   "accent": False, "sm": True},
            ],
            post_title="KDJ超卖金叉3年实测，抄底信号靠谱吗",
            insight_title="超卖区金叉，<em>能抄底吗？</em>",
            summary=(
                "KDJ进入超卖区只说明「跌了很多」，金叉只说明「跌速放缓」。"
                "两者叠加不等于「要涨了」——"
                "<strong>超卖区的金叉，可能只是下跌中的喘息。</strong>"
            ),
            findings=[],  # 始终由 auto_findings() 从回测数据计算
            nav_chart_subtitle="KDJ超卖金叉 T+1买入 · 持有5日卖出",
            hashtags_extra=["#KDJ指标", "#超卖金叉", "#A股回测", "#技术指标"],
            explainer_title="什么是KDJ超卖金叉？",
            explainer_body=(
                "KDJ指标中，K线跌到20以下叫做「超卖」，意味着短期跌幅很大。"
                "当K线从下方穿过D线，就形成「金叉」——散户把这当成抄底买入信号。"
                "超卖+金叉，双重确认，听起来很稳？3年数据告诉你答案。"
            ),
            explainer_chart_type="kdj",
            explainer_chart_label="示意图：K线在超卖区上穿D线 = 金叉信号",
            upcoming_1_name="RSI超卖", upcoming_1_teaser="RSI<30就是买点？", upcoming_1_emoji="📉",
            upcoming_2_name="布林带突破", upcoming_2_teaser="触碰下轨就反弹？", upcoming_2_emoji="📐",
        ),

        "macd": StrategyConfig(
            key="macd",
            issue_num=3,
            signal_class=MACDSignal,
            cap_min_b=MACDSignal.MARKET_CAP_MIN_B,
            cap_max_b=MACDSignal.MARKET_CAP_MAX_B,
            signal_type="MACD",
            strategy_name="MACD金叉策略",
            strategy_conditions="DIF上穿DEA（金叉）· 标准参数12/26/9 · 非ST · 市值50-500亿",
            passed=False,  # 回测后更新
            insight=(
                "<strong>用了10年的MACD，测完有点沉默。</strong>"
                "金叉买入在三年验证中胜率持续低于50%，"
                "手续费进一步侵蚀期望收益。"
                "<span class=\"highlight\">MACD 擅长描述趋势，但不擅长预测未来。</span>"
            ),
            cover_description=(
                "几乎每个股票App首屏都有的 MACD——"
                "我第一次用3年全量数据系统验证了「金叉买入」这个信号。"
            ),
            cover_hook_lines=[
                {"text": "用了10年的",  "accent": False, "sm": True},
                {"text": "MACD",        "accent": True,  "sm": False},
                {"text": "测完沉默了",  "accent": False, "sm": True},
            ],
            post_title="MACD金叉买入3年实测，沉默了",
            insight_title="MACD 能预测未来？<em>不能。</em>",
            summary=(
                "MACD 金叉是描述「过去涨了」的指标，不是「未来还会涨」的信号。"
                "三年验证胜率均未达50%——"
                "<strong>它擅长总结趋势，不擅长预测未来。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="MACD金叉T+1买入 · 持有5日卖出",
            hashtags_extra=["#MACD", "#技术指标", "#A股回测"],
            explainer_title="什么是MACD金叉？",
            explainer_body=(
                "MACD 是炒股 App 默认显示的第一个技术指标。"
                "「金叉」指快线（DIF）从下方穿过慢线（DEA），被认为是买入信号。"
                "几乎每本技术分析入门书都会讲它——但3年全量数据怎么说？"
            ),
            explainer_chart_type="macd",
            explainer_chart_label="示意图：DIF上穿DEA = 金叉买入信号",
            upcoming_1_name="均线金叉", upcoming_1_teaser="MA5上穿MA20，信号有效？", upcoming_1_emoji="📉",
            upcoming_2_name="量价突破", upcoming_2_teaser="放量突破前高，追得上吗？", upcoming_2_emoji="🚀",
        ),

        "rsi": StrategyConfig(
            key="rsi",
            issue_num=11,
            signal_class=RSISignal,
            cap_min_b=RSISignal.MARKET_CAP_MIN_B,
            cap_max_b=RSISignal.MARKET_CAP_MAX_B,
            signal_type="RSI",
            strategy_name="RSI超卖反弹策略",
            strategy_conditions="RSI(14)从<30向上突破 · 标准参数14日 · 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>RSI跌到30以下，反弹是不是来了？</strong>"
                "三年数据告诉你：超卖区向上突破听起来完美，"
                "<span class=\"highlight\">但翻越30的那一刻，往往已经走了最好的反弹段。</span>"
            ),
            cover_description=(
                "「RSI<30=超卖，向上突破就买入」——"
                "这是每本技术书里最直观的抄底信号，3年全量A股告诉你真相。"
            ),
            cover_hook_lines=[
                {"text": "RSI跌到30",    "accent": False, "sm": False},
                {"text": "就该买了？",    "accent": True,  "sm": False},
                {"text": "3年数据说话",  "accent": False, "sm": True},
            ],
            post_title="RSI超卖反弹3年实测，数据颠覆认知",
            insight_title="RSI<30就是买点，<em>真的吗？</em>",
            summary=(
                "RSI进入超卖区意味着「跌得很猛」，向上突破30意味着「跌速减缓」。"
                "但T+1机制下，信号出现时最好的反弹往往已发生。"
                "<strong>超卖不是底部，是下跌路上的一个刻度。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="RSI(14)突破30 T+1买入 · 持有5日卖出",
            hashtags_extra=["#RSI指标", "#超卖反弹", "#A股回测", "#技术指标"],
            explainer_title="什么是RSI超卖信号？",
            explainer_body=(
                "RSI（相对强弱指数）是0到100的数字，衡量近期涨跌的强度。"
                "RSI跌到30以下叫「超卖」，从下方穿越30叫「超卖突破」——"
                "几乎每本投资书都说这是买点，但3年A股数据怎么说？"
            ),
            explainer_chart_type="rsi",
            explainer_chart_label="示意图：RSI从超卖区向上突破30",
            upcoming_1_name="布林带下轨", upcoming_1_teaser="触碰下轨就反弹？", upcoming_1_emoji="📐",
            upcoming_2_name="多因子组合", upcoming_2_teaser="多个失败信号叠加，会变强吗？", upcoming_2_emoji="🔗",
        ),

        "bollinger": StrategyConfig(
            key="bollinger",
            issue_num=12,
            signal_class=BollingerSignal,
            cap_min_b=BollingerSignal.MARKET_CAP_MIN_B,
            cap_max_b=BollingerSignal.MARKET_CAP_MAX_B,
            signal_type="BOLL",
            strategy_name="布林带下轨买入策略",
            strategy_conditions="收盘价≤下轨（MA20-2σ）· 标准参数20/2 · 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>价格触碰布林带下轨，是超卖还是趋势加速下跌？</strong>"
                "三年数据告诉你：下轨不是支撑，"
                "<span class=\"highlight\">是价格加速远离均值的警报信号。</span>"
            ),
            cover_description=(
                "「价格碰到布林带下轨就买」——"
                "这是技术分析里最经典的均值回归操作，3年全量A股告诉你结果。"
            ),
            cover_hook_lines=[
                {"text": "布林带下轨",    "accent": False, "sm": False},
                {"text": "就该买了？",    "accent": True,  "sm": False},
                {"text": "3年数据说话",   "accent": False, "sm": True},
            ],
            post_title="布林带下轨买入3年实测，均值回归靠谱吗",
            insight_title="触碰下轨，<em>是机会还是陷阱？</em>",
            summary=(
                "布林带下轨代表价格偏离均值2个标准差，理论上「回归」是大概率。"
                "但A股T+1机制下，触碰下轨往往是趋势加速的开始。"
                "<strong>均值回归是统计学概念，不是交易边界。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="收盘触碰下轨 T+1买入 · 持有5日卖出",
            hashtags_extra=["#布林带", "#技术指标", "#A股回测", "#均值回归"],
            explainer_title="什么是布林带下轨信号？",
            explainer_body=(
                "布林带由中轨（20日均线）和上下轨（±2个标准差）组成。"
                "价格碰到下轨意味着「偏离均值太远」，散户认为会弹回来——"
                "这个逻辑被写进了几乎每一本技术分析教材。"
            ),
            explainer_chart_type="bollinger",
            explainer_chart_label="示意图：收盘价触碰下轨 = 买入信号",
            upcoming_1_name="多因子组合", upcoming_1_teaser="多个失败信号叠加，会变强？", upcoming_1_emoji="🔗",
            upcoming_2_name="合集总结", upcoming_2_teaser="10+种策略全部测完，只有X种通过", upcoming_2_emoji="🏆",
        ),

        "macd_zeroline": StrategyConfig(
            key="macd_zeroline",
            issue_num=13,
            signal_class=MACDZeroLineSignal,
            cap_min_b=MACDZeroLineSignal.MARKET_CAP_MIN_B,
            cap_max_b=MACDZeroLineSignal.MARKET_CAP_MAX_B,
            signal_type="MACD_ZERO",
            strategy_name="MACD 水上金叉策略",
            strategy_conditions="DIF上穿DEA + DIF>0（零轴以上金叉）· 标准参数12/26/9 · 非ST · 市值50-500亿",
            passed=False,
            insight=(
                "<strong>反直觉的结论：加了过滤反而更亏。</strong>"
                "ep03 在 2024 牛市是唯一正样本（+5%），加了 DIF>0 后变成 -65.8%。"
                "熊市略有改善，震荡和牛市却灾难性恶化——"
                "<span class=\"highlight\">DIF>0 过滤本质是「只买已经走强的股票」，"
                "牛市里这正是追高被套的姿势。</span>"
            ),
            cover_description=(
                "ep03 评论区 4 个人说「零轴下金叉没用」——"
                "我加了一行 DIF>0 过滤，重新测了 3 年。"
            ),
            cover_hook_lines=[
                {"text": "评论区说改一下",  "accent": False, "sm": True},
                {"text": "MACD",            "accent": True,  "sm": False},
                {"text": "收益率惊呆我了",  "accent": False, "sm": True},
            ],
            post_title="加了零轴过滤的MACD金叉测了3年",
            insight_title="加了 0 轴过滤，<em>反而更亏？</em>",
            summary=(
                "听评论区的话，加了 DIF>0 过滤、只买「水上金叉」——"
                "三年实测：熊市略有改善，震荡和牛市灾难。"
                "<strong>ep03 唯一正收益的 2024 牛市，加过滤后做到了 -65.8%。</strong>"
            ),
            findings=[],
            nav_chart_subtitle="MACD金叉 + DIF>0 T+1买入 · 持有5日卖出",
            hashtags_extra=["#MACD", "#零轴过滤", "#A股回测", "#多条件过滤"],
            explainer_title="什么是「水上金叉」？",
            explainer_body=(
                "MACD 金叉指 DIF 从下方穿越 DEA。"
                "DIF 在 0 轴上方意味着「快线本身已经在零轴以上」——"
                "散户认为这种「水上」金叉比「水下」金叉更可信。"
                "ep03 实测过普通金叉是亏的；这一期来看加了 0 轴过滤的版本会改善吗？"
            ),
            explainer_chart_type="macd",
            explainer_chart_label="示意图：DIF 在 0 轴上方时的金叉（水上金叉）",
            upcoming_1_name="MACD 底背驰", upcoming_1_teaser="评论区第二高呼声", upcoming_1_emoji="📊",
            upcoming_2_name="MACD+RSI 共振", upcoming_2_teaser="经典双振荡组合", upcoming_2_emoji="🔄",
            multi_hold_days=[1, 5, 10, 20],
            comparison_strategy_key="macd",
            comparison_label="ep03 普通金叉",
        ),

        "macd_divergence": StrategyConfig(
            key="macd_divergence",
            issue_num=14,
            signal_class=MACDDivergenceSignal,
            cap_min_b=MACDDivergenceSignal.MARKET_CAP_MIN_B,
            cap_max_b=MACDDivergenceSignal.MARKET_CAP_MAX_B,
            signal_type="MACD_DIV",
            strategy_name="MACD 底背离策略",
            strategy_conditions=(
                "底背离入场（价格创新低 + DIF 抬升 ≥ 0.05）· "
                "顶背离/30 日兜底出场 · 5/5 fractal pivot 确认 · 标准 12/26/9 · 市值 50-500 亿"
            ),
            passed=False,
            insight=(
                "<strong>背离不是没用，只是不够用。</strong>"
                "3 年 707 笔交易，胜率比单纯金叉高出 10+ 个点（震荡市 41.6%），"
                "但 <span class=\"highlight\">三段全负：熊 -37.8% / 震荡 -17.6% / 牛 -10.2%</span>。"
                "判断更准 ≠ 能赚钱——A 股 T+1、滑点、印花税、pivot 确认延迟，"
                "把胜率优势全吃光了。"
            ),
            cover_description=(
                "教科书说 MACD 背离能预知反转。"
                "我用严格 pivot 确认 + 阈值过滤，把所有水分挤干——"
                "3 年 A 股，反着市场买，真的能「别墅靠大海」吗？"
            ),
            cover_hook_lines=[
                {"text": "MACD",          "accent": True,  "sm": False},
                {"text": "反着买",         "accent": False, "sm": False},
                {"text": "别墅靠大海？",   "accent": False, "sm": True},
            ],
            post_title="MACD反着买，别墅靠大海？",
            insight_title="胜率涨了，<em>但还是亏</em>",
            summary=(
                "3 年 707 笔实测：背离让胜率涨到 41%（vs 普通金叉 30%），"
                "<strong>但绝对收益依然三段全负。</strong>"
            ),
            exit_description="出现顶背离 T+1 开盘卖出；30 日内未触发则强制平仓",
            findings=[],
            nav_chart_subtitle="MACD 底背离 T+1买入 · 顶背离/30日兜底卖出",
            hashtags_extra=["#MACD", "#MACD背离", "#技术指标", "#A股回测"],
            explainer_title="什么是 MACD 背离？",
            explainer_body=(
                "MACD 背离指价格和 DIF 指标「说反话」。"
                "底背离：价格创新低但 DIF 反而抬高（动能衰竭，可能反弹）。"
                "顶背离：价格创新高但 DIF 反而走低（动能衰竭，可能回落）。"
                "教科书说它能「提前预知反转」——3 年 A 股全量数据，真的吗？"
            ),
            explainer_chart_type="macd_divergence",
            explainer_chart_label="示意图：价格创新低，但 DIF 抬升 = 底背离",
            upcoming_1_name="MACD+KDJ 共振", upcoming_1_teaser="单指标失效，多指标组合呢？", upcoming_1_emoji="🔄",
            upcoming_2_name="死叉就跑", upcoming_2_teaser="不等顶背离，DIF 死叉就卖", upcoming_2_emoji="🚪",
            multi_hold_days=[10, 20, 30, 60],
            comparison_strategy_key="macd",
            comparison_label="ep03 普通金叉",
            exits=[
                SignalDrivenExit(check="bearish_divergence"),
                FixedHoldExit(hold_days=30),
            ],
        ),

    }


# ── 懒加载单例 ────────────────────────────────────────────────────────────────
_registry: dict[str, StrategyConfig] | None = None


def _validate_registry(reg: dict[str, StrategyConfig]) -> None:
    """注册表一致性自检。在加载时运行，暴露最常见的配置错误。"""
    import warnings

    for key, cfg in reg.items():
        # 1. post_title: NoteRx 最优 12-22 字（警告低于12，截断超过22）
        title_len = len(cfg.post_title)
        if cfg.post_title and title_len < 12:
            warnings.warn(f"策略 '{key}': post_title 仅{title_len}字，NoteRx推荐12-22字")
        if title_len > 22:
            raise ValueError(f"策略 '{key}': post_title 超过22字（{title_len}字）")

    # 2. issue_num 在注册表内唯一
    issue_nums = [cfg.issue_num for cfg in reg.values()]
    if len(issue_nums) != len(set(issue_nums)):
        dupes = [n for n in set(issue_nums) if issue_nums.count(n) > 1]
        raise ValueError(f"issue_num 重复：{dupes}")

    # 3. exits 字段校验
    from signals.exit.base import ExitSignal
    from signals.exit.fixed_hold import FixedHoldExit
    from signals.exit.signal_driven import SignalDrivenExit

    for key, cfg in reg.items():
        if not cfg.exits:
            continue
        for e in cfg.exits:
            if not isinstance(e, ExitSignal):
                raise ValueError(
                    f"策略 '{key}': exits 含非 ExitSignal 实例 {type(e).__name__}"
                )
        has_signal_exit = any(isinstance(e, SignalDrivenExit) for e in cfg.exits)
        has_fixed_hold  = any(isinstance(e, FixedHoldExit)    for e in cfg.exits)
        if has_signal_exit and not has_fixed_hold:
            warnings.warn(
                f"策略 '{key}': 仅 SignalDrivenExit 无 FixedHoldExit 兜底，"
                f"信号永不触发会导致永久持仓。建议添加 FixedHoldExit。"
            )


def get_registry() -> dict[str, StrategyConfig]:
    global _registry
    if _registry is None:
        _registry = _build_registry()
        _validate_registry(_registry)
    return _registry


def get_strategy(key: str) -> StrategyConfig:
    reg = get_registry()
    if key not in reg:
        available = ", ".join(sorted(reg.keys()))
        raise KeyError(f"未知策略 '{key}'，可用：{available}")
    return reg[key]
