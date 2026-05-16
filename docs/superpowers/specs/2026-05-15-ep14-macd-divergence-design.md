# ep14 MACD 背离策略设计 spec

**日期:** 2026-05-15
**策略 key:** `macd_divergence`
**issue_num:** 14
**标题:** MACD 反着买,别墅靠大海?
**作者:** Claude Code + 用户

---

## 1. 背景与目标

### 1.1 narrative arc

ep13 评论区 sunny 高赞:
> 「MACD 有滞后性,等金叉的时候已经晚了」

教科书的标准答案叫**背离**——号称能"提前预知反转",是"高手才看的信号"。

ep14 用 3 年 A 股数据严格回测它,验证:
- 背离能否解决"金叉滞后"问题
- 在 A 股市场上,**理论上的高级信号**和**可实盘复现的高级信号**之间有多大距离

### 1.2 与 ep03/ep13 的关系

| ep | 策略 | 信号 | 在 A 股 3 年表现 |
|---|---|---|---|
| ep03 | macd | DIF 上穿 DEA(金叉)买/下穿(死叉)卖 | 三年胜率 < 50%,长期亏 |
| ep13 | macd_zeroline | 加 DIF>0 过滤(水上金叉) | 牛市改善到 -65.8%,反而更亏 |
| **ep14** | **macd_divergence** | **底背离买/顶背离卖** | **?(本期实测)** |

ep14 既是 ep03/ep13 的**自然延伸**(从"金叉/死叉"升级到"背离"),也是**对 ep03 评论区第二高呼声**的回应(ep13 已经回应"零轴过滤")。

### 1.3 核心反差点

教科书说背离 powerful。
"高级"的本质是 **反着市场情绪买卖**(跌的时候买、涨的时候卖)。
ep14 测试: 这个"反着买"在 3 年 A 股是不是"别墅靠大海"。

---

## 2. 策略定义

### 2.1 信号

**底背离(bullish divergence,入场信号):**
- 确认两个相邻的 **fractal pivot low**(`left=5, right=5` 严格分形低点):
  - 当前 pivot 的 `close < prev_pivot.close`(价格创更低低点)
  - 当前 pivot 的 `DIF − prev_pivot.DIF > 0.05`(DIF 抬升至少 0.05)
- 信号触发日 = 当前 pivot 被确认的日(即 pivot_t + 5)
- 入场: T+1 开盘买入

**顶背离(bearish divergence,出场信号):**
- 确认两个相邻的 **fractal pivot high**(`left=5, right=5`):
  - 当前 pivot 的 `close > prev_pivot.close`(价格创更高高点)
  - `prev_pivot.DIF − 当前 pivot.DIF > 0.05`(DIF 下降至少 0.05)
- 信号触发日 = 当前 pivot 被确认的日
- 出场: T+1 开盘卖出

**兜底出场:** 持有 30 个交易日仍未触发顶背离 → T+1 开盘强制平仓(`FixedHoldExit(hold_days=30)`)

### 2.2 关键参数

```yaml
pivot:
  left: 5            # 前 5 天比它高
  right: 5           # 后 5 天比它高
  detection_field: close   # 用 close 比较(swing structure 简化版)
divergence:
  dif_min_separation: 0.05  # 绝对值阈值
max_hold:
  hold_days: 30
universe:
  market_cap_min_b: 50
  market_cap_max_b: 500
  excludes: [ST, 停牌, 涨跌停日]
prices:
  entry: T+1 开盘
  exit:  T+1 开盘
```

### 2.3 信号 timing 时序图

```
      pivot_low_1                          pivot_low_2
         ●----left=5 right=5----...----●----left=5 right=5----
         d0   d1...d5          ...    d20 d21...d25
                                                    ↑
                                                确认日 (d25)
                                                    ↓
                                                d26 = entry (T+1 开盘)
```

**重点:**
- pivot_low_2 不是在 d20 当天就确认的,**必须等到 d25**(右侧 5 天都比它高)
- entry 日是 d26(T+1)
- 整个"识别背离+下单"链路相对于真实 pivot 滞后 6 个交易日
- 这是**回测真实性的代价,但也是可实盘复现的保证**

---

## 3. 关键技术细节(回测真实性)

### 3.1 lookahead bias 避免

**❌ 错误实现(已弃用):** `run/quick_divergence.py`

```python
# rolling 20 日 min — close[t] <= 前 19 日 close 最低
# 等价于"今天创了 20 日新低"——但今天的"新低"是否真的是低点,要看明天
```

**✅ 正确实现:** fractal pivot 确认延迟

```python
# 一根 K 线在 d+5 才能被宣告为 pivot_low
# 因此 _is_bullish_divergence 列在 d+5 才置 True
```

### 3.2 DIF 阈值过滤

**❌ 错误实现:** `DIF_2 > DIF_1`(任意正差)
会产生大量 -0.512 → -0.511 级别的浮动噪音信号。

**✅ 正确实现:** `DIF_2 − DIF_1 > 0.05`(绝对值)

A 股 DIF 通常在 -1 到 +1 之间,0.05 大约是 5% 量级的动能差,过滤掉数值噪音。

### 3.3 数据预计算 vs signal stage 计算

**所有 pivot/divergence 标识在 data stage 预计算到 `daily_bars`**,signal class 只读列,**不调用 history slicing**。

理由:
- 性能(O(N) 一次扫描 vs O(N²) 每天滑窗)
- ExitSignal 接口契约(`today_row: pd.Series` 不允许访问历史)
- 测试友好(可注入合成 daily_bars)

---

## 4. 架构

### 4.1 涉及模块

```
data stage (run/run_strategy.py:_load_data)
  └─ 新增 _enrich_macd_divergence_columns(daily_bars)
     向 daily_bars 注入:
       _is_pivot_low_confirmed   (bool, t+5 那天置 True)
       _is_pivot_high_confirmed  (bool, 同上)
       _prev_pivot_low_close     (float, 上一个已确认 pivot_low 的 close)
       _prev_pivot_low_dif       (float, 上一个已确认 pivot_low 的 DIF)
       _prev_pivot_high_close    (float)
       _prev_pivot_high_dif      (float)
       _is_bullish_divergence    (bool, 三条件 AND)
       _is_bearish_divergence    (bool, 三条件 AND)

signals/
  ├─ macd_divergence_signal.py   (新增, 入场信号)
  │    class MACDDivergenceSignal:
  │      MARKET_CAP_MIN_B = 50.0
  │      MARKET_CAP_MAX_B = 500.0
  │      SIGNAL_TYPE = "MACD_DIV"
  │      def compute(query_date, daily_bars) -> List[SignalResult]:
  │          return rows where today["_is_bullish_divergence"] == True
  │
  └─ exit/signal_driven.py        (扩展)
      SUPPORTED_CHECKS += {"bearish_divergence"}
      def _check_bearish_divergence(today_row) -> ExitDecision:
          if today_row.get("_is_bearish_divergence") == True:
              return ExitDecision(True, "bearish_divergence", "next_open")
          return ExitDecision(False, "")

run/strategy_registry.py (新增 entry)
  "macd_divergence": StrategyConfig(
      key="macd_divergence",
      issue_num=14,
      signal_class=MACDDivergenceSignal,
      exits=[
          SignalDrivenExit("bearish_divergence"),
          FixedHoldExit(hold_days=30),
      ],
      multi_hold_days=[10, 20, 30, 60],
      comparison_strategy_key="macd",   # 主对照 ep03
      comparison_label="ep03 普通金叉",
      ...
  )
```

### 4.2 双对照线实现

ep13 `comparison_strategy_key` 是单值字段。ep14 要求 ep03 + ep13 双对照,需要:

**选项 A**(改造): `comparison_strategy_key` 改成 list 字段,向后兼容(单字符串自动转 list)
**选项 B**(取舍): 保留单对照线,**主对照 ep03**,文案/分析区域以文字 callback ep13

→ **选 B**(零侵入,narrative 完全可承接)

### 4.3 explainer_chart_type = "macd_divergence"

新增类型,渲染示意图:
- 两根价格轴(K 线/折线): pivot_low_1 < pivot_low_2(价格新低)
- DIF 曲线(下方): pivot_low_1 < pivot_low_2 的 DIF 反而抬升
- 标注: "价格说新低,DIF 说有力气了"

---

## 5. data stage 预计算算法(精确定义)

### 5.1 按股票 groupby 处理

```python
def _enrich_macd_divergence_columns(daily_bars: pd.DataFrame) -> pd.DataFrame:
    """
    依赖: daily_bars 已含 _dif 列(MACDFactor 已 enrich)
    时间复杂度: O(N) (N = 总 bar 数)
    """
    LEFT, RIGHT = 5, 5
    DIF_MIN_SEP = 0.05

    out = []
    for code, g in daily_bars.sort_values(["code", "date"]).groupby("code"):
        g = g.reset_index(drop=True)
        n = len(g)
        close = g["close"].values
        dif = g["_dif"].values

        is_pivot_low_raw  = np.zeros(n, dtype=bool)
        is_pivot_high_raw = np.zeros(n, dtype=bool)

        # raw pivot detection (居中,值在 pivot 时间点为 True)
        for t in range(LEFT, n - RIGHT):
            window = close[t - LEFT : t + RIGHT + 1]
            if close[t] < window.min() + 1e-12 and (window == close[t]).sum() == 1:
                # 严格小于左右窗口,且唯一(避免双低点)
                is_pivot_low_raw[t] = True
            if close[t] > window.max() - 1e-12 and (window == close[t]).sum() == 1:
                is_pivot_high_raw[t] = True

        # 确认时间 = pivot 时间 + RIGHT (信号可用日)
        is_pivot_low_confirmed  = np.zeros(n, dtype=bool)
        is_pivot_high_confirmed = np.zeros(n, dtype=bool)
        is_pivot_low_confirmed[RIGHT:]  = is_pivot_low_raw[:-RIGHT]
        is_pivot_high_confirmed[RIGHT:] = is_pivot_high_raw[:-RIGHT]

        # prev_pivot_low_close / prev_pivot_low_dif (用 raw pivot 时间的值,但确认日才可见)
        prev_low_close  = np.full(n, np.nan)
        prev_low_dif    = np.full(n, np.nan)
        prev_high_close = np.full(n, np.nan)
        prev_high_dif   = np.full(n, np.nan)

        last_low_close = last_low_dif = np.nan
        last_high_close = last_high_dif = np.nan
        for t in range(n):
            # 在 t 这天对外可见的"上一个已确认 pivot"
            prev_low_close[t]  = last_low_close
            prev_low_dif[t]    = last_low_dif
            prev_high_close[t] = last_high_close
            prev_high_dif[t]   = last_high_dif
            # 如果 t 是某 pivot 的确认日,本日 t 还看不到自己作为 prev
            # 但 t+1 起 last_* 应该更新为本次 pivot 的原始时间点(t - RIGHT)的值
            if is_pivot_low_confirmed[t]:
                pivot_t = t - RIGHT
                last_low_close = close[pivot_t]
                last_low_dif   = dif[pivot_t]
            if is_pivot_high_confirmed[t]:
                pivot_t = t - RIGHT
                last_high_close = close[pivot_t]
                last_high_dif   = dif[pivot_t]

        # divergence (用 current pivot 在确认日 t 的原始 pivot 值 vs prev)
        is_bullish = np.zeros(n, dtype=bool)
        is_bearish = np.zeros(n, dtype=bool)
        for t in range(n):
            if is_pivot_low_confirmed[t]:
                pivot_t = t - RIGHT
                cur_close = close[pivot_t]
                cur_dif = dif[pivot_t]
                if not np.isnan(prev_low_close[t]) and not np.isnan(prev_low_dif[t]):
                    if cur_close < prev_low_close[t] and (cur_dif - prev_low_dif[t]) > DIF_MIN_SEP:
                        is_bullish[t] = True
            if is_pivot_high_confirmed[t]:
                pivot_t = t - RIGHT
                cur_close = close[pivot_t]
                cur_dif = dif[pivot_t]
                if not np.isnan(prev_high_close[t]) and not np.isnan(prev_high_dif[t]):
                    if cur_close > prev_high_close[t] and (prev_high_dif[t] - cur_dif) > DIF_MIN_SEP:
                        is_bearish[t] = True

        g["_is_pivot_low_confirmed"]  = is_pivot_low_confirmed
        g["_is_pivot_high_confirmed"] = is_pivot_high_confirmed
        g["_prev_pivot_low_close"]    = prev_low_close
        g["_prev_pivot_low_dif"]      = prev_low_dif
        g["_prev_pivot_high_close"]   = prev_high_close
        g["_prev_pivot_high_dif"]     = prev_high_dif
        g["_is_bullish_divergence"]   = is_bullish
        g["_is_bearish_divergence"]   = is_bearish
        out.append(g)

    return pd.concat(out, ignore_index=True)
```

### 5.2 不变量(测试要覆盖)

1. **`_is_bullish_divergence == True` 隐含 `_is_pivot_low_confirmed == True`**
2. **`_is_pivot_low_confirmed` 永远不会在某天 == True 而对应 raw pivot 在该天之后**(即没有 future leak)
3. **`prev_pivot_*` 在 pivot 自己的确认日**应该是**上一个** pivot 的值,**不是本次 pivot**(本次 pivot 在 t+1 才进 last_*)
4. 第一个 pivot_low 的确认日,`_is_bullish_divergence` 应该是 False(没有 prev)
5. 重复值: `close[t] == close[t-1]`(连续两天最低)→ 都不算 pivot(严格唯一)

---

## 6. ExitSignal 集成

```python
# strategy_registry "macd_divergence" 条目:
exits=[
    SignalDrivenExit(check="bearish_divergence"),
    FixedHoldExit(hold_days=30),
]
```

按 ExitSignal MVP 列表顺序"先到者胜":
- 每天 step 4 先问 SignalDrivenExit(顶背离),再问 FixedHoldExit(30 天兜底)
- 任一为 True → T+1 开盘平仓
- 30 天内既无顶背离也未到 30 天 → 继续持有

**SignalDrivenExit 扩展:**
```python
SUPPORTED_CHECKS = {"dif_cross_below_dea", "bearish_divergence"}  # 新增

def _check_bearish_divergence(self, today_row: pd.Series) -> ExitDecision:
    flag = today_row.get("_is_bearish_divergence")
    if pd.notna(flag) and bool(flag):
        return ExitDecision(True, "bearish_divergence", "next_open")
    return ExitDecision(False, "")
```

---

## 7. 测试策略

### 7.1 单元测试

**`tests/signals/test_macd_divergence_enrich.py`** (新增):
- pivot 确认延迟: 合成数据中 pivot_low 在 d10,验证 `_is_pivot_low_confirmed` 在 d15(d10+5) 而非 d10 置 True
- 严格唯一: 双连续低点都不算 pivot
- 阈值过滤: DIF 抬升 0.04 不算,0.06 算
- prev 指针: 第一个 pivot 时 prev 列为 NaN
- bullish_divergence 完整链路: 合成两个 pivot_low 满足全部条件后 `_is_bullish_divergence == True`
- bearish 对称测试
- 不变量 1-5 覆盖

**`tests/signals/test_macd_divergence_signal.py`** (新增):
- MACDDivergenceSignal.compute() 返回正确 SignalResult
- 涨跌停 / ST / 停牌 / 市值越界 全过滤

**`tests/signals/test_exit_bearish_divergence.py`** (新增):
- SignalDrivenExit("bearish_divergence") 触发条件
- NaN 安全
- _is_bearish_divergence == False 时不触发

### 7.2 集成测试

**`tests/integration/test_engine_macd_divergence_smoke.py`** (新增):
- 3 只虚拟股 + 60 个交易日合成数据,跑完整 engine
- 至少 1 次入场 + 1 次出场(通过顶背离 OR 30 天兜底)
- NAV 序列单调地"投资+卖出+持有"切换

### 7.3 回归测试

**ep03/ep05/ep11 baseline 不动**(`tests/integration/test_regression_baseline.py` TOLERANCE=1e-4)

### 7.4 端到端 smoke

```bash
python run/cli.py --strategy macd_divergence --stage all --hold-days 30 --force
```

通过验收:
- 三段(熊/震荡/牛)各产生 ≥1 笔交易(否则信号定义太严,需调阈值)
- cards.html 生成成功 + 含对照线
- 文案稿件 post.txt 含基础占位

---

## 8. 配置(strategy_registry 条目)

```python
"macd_divergence": StrategyConfig(
    key="macd_divergence",
    issue_num=14,
    signal_class=MACDDivergenceSignal,
    cap_min_b=50.0,
    cap_max_b=500.0,
    signal_type="MACD_DIV",
    strategy_name="MACD 底背离策略",
    strategy_conditions=(
        "底背离入场(价格创新低 + DIF 抬升 ≥ 0.05)· "
        "顶背离/30 天兜底出场 · "
        "5/5 fractal pivot 确认延迟 · 标准 12/26/9 · 市值 50-500 亿"
    ),
    passed=False,
    insight=(
        "<strong>「高级版 MACD」就能赚钱吗?</strong>"
        "(等回测后填具体数字) ..."
        # 回测后填
    ),
    cover_description=(
        "教科书说 MACD 背离能预知反转。"
        "我用严格 pivot 确认 + 阈值过滤,把所有水分挤干——"
        "3 年 A 股,反着市场买,真的能"别墅靠大海"吗?"
    ),
    cover_hook_lines=[
        {"text": "MACD",          "accent": False, "sm": False},
        {"text": "反着买",         "accent": True,  "sm": False},
        {"text": "别墅靠大海?",   "accent": False, "sm": True},
    ],
    post_title="MACD反着买,别墅靠大海?",
    insight_title="背离能预知反转?<em>3 年实测...</em>",
    summary="(回测后填)",
    findings=[],
    nav_chart_subtitle="MACD 底背离 T+1买入 · 顶背离/30日兜底卖出",
    hashtags_extra=["#MACD", "#MACD背离", "#技术指标", "#A股回测"],
    explainer_title="什么是 MACD 背离?",
    explainer_body=(
        "MACD 背离指价格和 DIF 指标"说反话"。"
        "底背离: 价格创新低但 DIF 反而抬高(动能衰竭,可能反弹)。"
        "顶背离: 价格创新高但 DIF 反而走低(动能衰竭,可能回落)。"
        "教科书说它能"提前预知反转"——3 年 A 股全量数据,真的吗?"
    ),
    explainer_chart_type="macd_divergence",   # 新增类型
    explainer_chart_label="示意图: 价格创新低,但 DIF 抬升 = 底背离",
    upcoming_1_name="MACD+KDJ 共振", upcoming_1_teaser="单指标失效,多指标组合呢?", upcoming_1_emoji="🔄",
    upcoming_2_name="死叉就跑", upcoming_2_teaser="不等顶背离,DIF 死叉就卖", upcoming_2_emoji="🚪",
    multi_hold_days=[10, 20, 30, 60],
    comparison_strategy_key="macd",
    comparison_label="ep03 普通金叉",
    exits=[
        # 顶背离触发就跑,否则 30 天兜底
        # 注: 实际类对象在 _build_registry 内构造,这里是示意
        # SignalDrivenExit("bearish_divergence"),
        # FixedHoldExit(hold_days=30),
    ],
)
```

**注意:** `exits` 字段需要在 `_build_registry()` 内构造实例(因为 SignalDrivenExit/FixedHoldExit 是延迟导入),不能写在 dataclass 默认值。

---

## 9. 卡片设计

按 V2 标准 5 张:
1. **封面卡(cover_c)**: "MACD 反着买,别墅靠大海?"
2. **结论卡(insight)**: 回测后填核心反差
3. **扫盲卡(explainer)**: macd_divergence 示意图 + 类比解释
4. **数据卡(nav)**: 三段 NAV 曲线 + ep03 对照线 + multi_hold_days 副图
5. **免责声明 + 下期预告(disclaimer)**: ep14+1(死叉就跑) + ep14+2(MACD+KDJ 共振)

---

## 10. 文案 narrative anchors(发布时填)

回测前预判 narrative(待实测校准):
- ✅ 胜率可能比 ep03 略高
- ❌ 但绝对收益**大概率仍是负**
- 反差点: 教科书 powerful ≠ 严格回测能赚

回测后必须更新:
- `insight` 含具体数字
- `summary` 三段表现具体
- `findings` 由 `auto_findings()` 计算

---

## 11. 风险与边界

### 11.1 信号稀疏风险

5/5 pivot + 0.05 阈值 + 50-500 亿市值过滤后,3 年可能信号 < 50 笔。
**应对:** smoke 阶段统计样本数,若 < 50,在文案中明确"样本数 N,统计意义弱"。
**不修阈值救信号数**(违反"修参数找漂亮结果"原则)。

### 11.2 与 quick_divergence 的关系

`run/quick_divergence.py` 是早期 rolling-min 实现,**有 lookahead bias**。
ep14 spec 不沿用该实现。`quick_divergence.py` 保留作历史参考,**不删但不引用**。

### 11.3 双对照线降级

`comparison_strategy_key` 单值字段,ep14 仅设 ep03,**ep13 在文案 callback,不在数据卡叠加**。

---

## 12. 未来扩展(明确不在 ep14 范围)

| 扩展 | 哪期 | 备注 |
|---|---|---|
| 死叉就跑(SignalDrivenExit `dif_cross_below_dea`) | ep14+1 | upcoming_2 钩子,复用 ExitSignal MVP |
| MACD+KDJ 共振 | ep14+2 | upcoming_1 钩子 |
| EMA200 趋势过滤 | ep14+3 | 评论区候选 |
| Histogram divergence | ep15+ | DIF/Histogram 双版本对比 |
| 确认延迟(等金叉/红柱翻红) | ep15+ | "稳健版"复合信号 |

---

## 13. Known Limitations

| # | 限制 | 影响 | 决策 |
|---|---|---|---|
| L-1 | pivot 只用 close,不用 low/high | swing 结构略简化 | 接受。close 在 A 股 daily 已经足够稳定 |
| L-2 | DIF 阈值用绝对值 0.05,不分股票尺度 | 大盘/小盘 DIF 量级不同时,小盘容易过滤掉 | 接受。50-500 亿市值范围内 DIF 量级近似 |
| L-3 | 双 pivot 相邻无最大间隔限制 | 一年前的 pivot 可与今日 pivot 配对 | 接受。但 backtest 期内最多差 ~250 个交易日,实际 narrative 影响小 |
| L-4 | 严格唯一(`(window == close[t]).sum() == 1`)排除等值点 | 平台型低点不计为 pivot | 接受。降低噪音,代价是漏部分信号 |
| L-5 | `comparison_strategy_key` 单值 | ep13 对照在文案,不在图上 | 接受。改造字段成 list 留给 ep14+3 |
| L-6 | 信号触发到 entry 间隔 6 个交易日(5 right + T+1) | 反应迟钝 | 这是 lookahead-free 的必然代价 |
| L-7 | 无趋势过滤 | 震荡市易亏 | 设计意图(narrative 需要),ep14+3 续作 |

---

## 14. 验收清单

实施 plan 执行完后,以下必须 PASS:

- [ ] `tests/signals/test_macd_divergence_enrich.py` 全部通过
- [ ] `tests/signals/test_macd_divergence_signal.py` 全部通过
- [ ] `tests/signals/test_exit_bearish_divergence.py` 全部通过
- [ ] `tests/integration/test_engine_macd_divergence_smoke.py` 通过(至少 1 入场 1 出场)
- [ ] `tests/integration/test_regression_baseline.py` 不变(ep03/ep05/ep11)
- [ ] `python run/cli.py --strategy macd_divergence --stage all --hold-days 30 --force` 跑通
- [ ] `output/ep14-macd_divergence/cards.html` 生成且含对照线 + 5 张卡片 + multi_hold 副图
- [ ] `output/ep14-macd_divergence/post.txt` 生成
- [ ] 文案占位符全部就绪(等真实数据填 insight)
