# ExitSignal MVP 设计

> **状态：** 设计已批准（2026-05-11 brainstorm 通过），待转 implementation plan
> **取代：** `2026-05-11-exit-signal-mvp-roadmap.md`（初步占位，supersede 后删除）

---

## 1. 背景与动机

Phase 2 多因子叠加，未来卖出策略形态会扩散：

```
信号驱动卖出（死叉 / 反向因子触发）
止损（固定 % / ATR / 趋势线破位）
移动止盈（跟踪止损 / 抛物线）
时间窗口 + 信号双触发
多因子打分卖出
```

继续走 quick 脚本路线，每个新形态要复制粘贴一份「数据加载 + 信号 + 回测 + 评估 + 出图」，到 ep15 就是屎山。

**复利计算：** MVP 一次性投资 ~8.5h，之后每个新策略 1-2h（add subclass + 配置）；不做 MVP 每个策略 3-4h。**做到 ep15 回本。**

**决策原则：** YAGNI 防过抽象——只做当下能想清楚的部分，未来形态以"加 subclass 不改框架"为兼容标准。

---

## 2. MVP 范围

### 包含

- `ExitSignal` 抽象基类 + `ExitDecision` 数据类
- 2 个具体子类：`FixedHoldExit`（持有 N 日兜底）/ `SignalDrivenExit`（基于预计算指标触发，MVP 只实现 MACD 死叉 check）
- 改造 `backtest/engine.py` 的 `simple_exit_mode` 路径支持 ExitSignal 列表
- 改造 `StrategyConfig` 增加 `exits` 字段
- CLI `--hold-days` 作为 fallback（cfg.exits 显式时覆盖）
- 清理 `engine_params_extra` dead code（V1 遗留，V2 不读）
- 回归测试：ep03/ep05/ep11 NAV 序列差值 ≤ 1e-4（对齐 cards.html `round(., 4)` 嵌入精度；如需 1e-6 须改用 dedicated baseline JSON 跑改造前 engine）

### 不包含（YAGNI）

- ATR 止损 / 移动止盈 / 抛物线 → 未来按需 add subclass
- 多因子打分卖出 → 同上
- 分钟级出场（`backtest/exit_tracker.py` 与此正交，服务日内策略）
- 重做打板 ep02 → 留作 Phase 2，用 SameDayCloseExit 子类
- 公众号文章模板的"出场说明"动态段 → 写 ep14 时再加

---

## 3. 关键决策清单

| # | 决策 | 选择 | 替代方案与拒因 |
|---|---|---|---|
| 1 | MVP 范围 | 「信号 OR N 日先到」复合规则 | A 极简（无兜底）有永久持仓风险；C 充分（多 ExitSignal 任意叠加）过早抽象 |
| 2 | 架构 | Engine 维护 ExitSignal 列表，先到者胜 | B 单类硬编码失去 OCP，未来加 ATR 要改老代码 |
| 3 | 接口签名 | `should_exit(position, today_row) -> ExitDecision` | A 只 position 不能看市场数据；C 加 history slice 多数子类用不到 |
| 4 | 价格基准 | T+1 开盘卖（与买入端对齐，严格无 look-ahead） | 当日最高/最高-1%/当日收盘都有 look-ahead 性质（违反量化大忌） |
| 5 | 配置方式 | `exits: List[ExitSignal]`（实例列表，Pythonic） | B 声明式字典需维护工厂 mapping，违反 OCP；C 字符串解析易出 bug |
| 6 | `engine_params_extra` | 顺手清理（B 选项） | A 留 dead code 违反可读性；C 完整重构 ep02 超出 MVP 范围 |
| 7 | 内容传播规范 | ep14+ 必须解释出场设计 3 要素（已写入 KNOWLEDGE.md 1.6） | — |
| 8 | ep13 不重做 | 维持已发布版本 | 重做会让已发布卡片/post 重新生成，浪费已沉淀的真实流量数据 |
| 9 | 同一天双触发 | 按列表声明顺序先到者胜 | 显式 priority 数字增加配置成本，无明显收益 |
| 10 | `price_basis` 未知值 | fail-fast raise ValueError | 默认到 next_open 会让未来 SameDayCloseExit 引入新值时静默失效 |

---

## 4. 数据模型

### `ExitDecision`

```python
# signals/exit/base.py
from dataclasses import dataclass

@dataclass
class ExitDecision:
    should_exit: bool                 # 是否离场
    reason: str                       # 出场原因标签，写入 trade 记录
    price_basis: str = "next_open"    # MVP 固定 "next_open"；预留 "today_close" 给未来 SameDayCloseExit
```

### `ExitSignal` 抽象基类

```python
from abc import ABC, abstractmethod
import pandas as pd
from backtest import OpenPosition

class ExitSignal(ABC):
    """无状态出场判断器。每日由 event_driven_engine 调用一次。

    所有内部状态（peak_price/hold_days 等）写入 Position 对象，不在 ExitSignal 内持有。
    保证 ExitSignal 实例可被多个 Position 复用（线程安全 / 测试简单）。
    """
    @abstractmethod
    def should_exit(self, position: OpenPosition, today_row: pd.Series) -> ExitDecision:
        """判断是否应在 T+1 开盘卖出。

        Args:
            position: 当前持仓对象，含 code/buy_price/hold_days/buy_date 等
            today_row: T 日 daily_bars 的截面行，含预计算列 (_dif/_dea/_dif_prev/_dea_prev 等)

        Returns:
            ExitDecision(should_exit=True/False, reason=<str>, price_basis=<str>)
        """
        ...
```

### `today_row` 字段约定（接口稳定面）

ExitSignal 子类**只允许读** `today_row` 的字段；不允许去 backtest engine 拿其他数据。约定必须存在的字段：

| 字段 | 来源 | 用途 |
|---|---|---|
| `date` (str) | daily_bars | 当日日期 |
| `code` (str) | daily_bars | 股票代码 |
| `close` (float) | daily_bars | T 日收盘价（NAV 估值 / today_close price_basis 用）|
| `pctChg` (float) | daily_bars | 涨跌幅（用于跌停判定）|
| `_dif / _dea / _dif_prev / _dea_prev` (float) | engine 预计算 | MACD 信号判定 |
| 其他指标预计算列 | engine 预计算 | 按需扩展（KDJ/RSI/ATR 等）|

**关键不变量：** ExitSignal 子类不能假设 `today_row` 之外的数据可达，避免 look-ahead 泄露。

---

## 5. MVP 的具体子类

### `FixedHoldExit`

```python
# signals/exit/fixed_hold.py
class FixedHoldExit(ExitSignal):
    """持有 N 日后强制 T+1 开盘出场（兜底机制 — 防止信号永不触发导致永久持仓）。"""

    def __init__(self, hold_days: int):
        if hold_days < 1:
            raise ValueError("hold_days must be >= 1")
        self.hold_days = hold_days

    def should_exit(self, position, today_row) -> ExitDecision:
        if position.hold_days >= self.hold_days:
            return ExitDecision(True, reason=f"fixed_hold_{self.hold_days}d")
        return ExitDecision(False, reason="")
```

**等价于现有 ep01-11 的"持有 N 日"逻辑** — 把 V2 的硬编码 `pos.hold_days >= exit_hold_days` 换成 FixedHoldExit 实例，行为应完全一致（这是回归测试的关键基准）。

### `SignalDrivenExit`

```python
# signals/exit/signal_driven.py
import pandas as pd

class SignalDrivenExit(ExitSignal):
    """根据 today_row 预计算列触发的信号驱动出场。

    check 参数 = 字符串标识，对应一个具体的判定逻辑。MVP 只实现 "dif_cross_below_dea"
    （MACD 死叉），未来按需在 should_exit 里加 elif 分支并扩展 SUPPORTED_CHECKS。
    """

    SUPPORTED_CHECKS = {"dif_cross_below_dea"}  # MVP 范围

    def __init__(self, check: str):
        if check not in self.SUPPORTED_CHECKS:
            raise ValueError(f"unknown check: {check}; supported: {self.SUPPORTED_CHECKS}")
        self.check = check

    def should_exit(self, position, today_row) -> ExitDecision:
        if self.check == "dif_cross_below_dea":
            d_prev, e_prev = today_row.get("_dif_prev"), today_row.get("_dea_prev")
            d_now,  e_now  = today_row.get("_dif"),       today_row.get("_dea")
            if pd.notna(d_prev) and pd.notna(e_prev) and pd.notna(d_now) and pd.notna(e_now):
                if d_prev >= e_prev and d_now < e_now:
                    return ExitDecision(True, reason="dif_cross_below_dea")
        return ExitDecision(False, reason="")
```

### 未来扩展示例（证明设计够灵活，不在 MVP）

| 子类 | 触发 | 工时（add subclass） |
|---|---|---|
| `SignalDrivenExit(check="ma_cross_below")` | MA5 下穿 MA20 | 加 1 个 elif，~30min |
| `SignalDrivenExit(check="rsi_cross_above_70")` | RSI 上穿 70（超买离场）| 加 1 个 elif，~30min |
| `ATRStopExit(multiplier=2.0)` | 当日价 ≤ 买入价 - 2×ATR(14) | 新 subclass，~1.5h（含 data stage 预计算 `_atr_14`）|
| `TrailingStopExit(activate=0.05, pullback=0.03)` | 浮盈 5% 后回撤 3% | 新 subclass，~2h（含 engine 维护 `position.peak_price`）|
| `SameDayCloseExit()` | T 日收盘卖（打板模式，`price_basis="today_close"`）| 新 subclass，~1h |

---

## 6. Engine 集成（控制流）

现有 `backtest/engine.py` 已有 `simple_exit_mode` 路径（V2 使用），出场逻辑硬编码在 line 146-176。MVP 改造**只动这一段**，其他部分零侵入。

### `engine.run()` 签名变化

```python
def run(
    self,
    start_date, end_date, trading_days,
    signal_fn, intraday_filter_fn, market_regime_fn,
    data_fn, prev_close_fn, daily_bar_fn,
    simple_exit_mode: bool = False,
    next_day_open_fn = None,
    # 旧：exit_hold_days: int = 1,                          ← 删
    exits: Optional[List[ExitSignal]] = None,            # 新增
) -> BacktestResult:
```

**向后兼容：** `exits=None` 时默认 `[FixedHoldExit(hold_days=1)]`（行为等同于旧 `exit_hold_days=1`）。

### 步骤 4 出场逻辑（替换 line 146-175）

```python
if simple_exit_mode:
    # 默认兜底：未传 exits 时等同旧行为
    exits = exits or [FixedHoldExit(hold_days=1)]

    for code in list(portfolio.positions.keys()):
        pos = portfolio.positions.get(code)
        if pos is None:
            continue

        today_row = daily_bar_fn(code, trading_day)  # 含预计算列

        # 按列表顺序问每个 ExitSignal，先到者胜
        decision = None
        for exit_signal in exits:
            result = exit_signal.should_exit(pos, today_row)
            if result.should_exit:
                decision = result
                break   # 顺序优先 = 先发生者胜（同一天多触发时按声明顺序裁决）

        if decision is not None:
            # 按 price_basis 路由价格（MVP 只用 next_open）
            if decision.price_basis == "next_open":
                exit_price = next_day_open_fn(code, trading_day)
            elif decision.price_basis == "today_close":
                exit_price = float(today_row["close"])
            else:
                raise ValueError(f"unknown price_basis: {decision.price_basis}")

            record = portfolio.close_position(
                code, exit_price, self._sell_cost, trading_day, decision.reason
            )
            trades.append(record)
            today_closed_trades.append(record)
            risk_state = self._update_risk_state(risk_state, record)
        else:
            closing_prices[code] = float(today_row["close"])

    # 日末回填机会成本字段（不变）
    for record in today_closed_trades: ...
```

### 关键不变量

| 不变量 | 说明 |
|---|---|
| **ExitTracker 路径不动** | `simple_exit_mode=False` 走的分钟级出场逻辑（line 177+）原封不动 — 不在 MVP 范围 |
| **顺序优先 = 先到者胜** | 同一天多个 ExitSignal 返回 True 时，列表中先声明的获胜（用户可控）|
| **trade.exit_reason = ExitDecision.reason** | 自然分类便于 metrics 按 reason 分组统计 |
| **price_basis 未知值 fail-fast** | 防止未来 SameDayCloseExit 引入新 basis 时静默失效 |

---

## 7. StrategyConfig 配置层

### 新增字段

```python
@dataclass
class StrategyConfig:
    ...
    # ── 出场策略（按列表顺序问，先返回 True 者胜）─────────────────────────────
    # 留空 → 回退到 CLI --hold-days 自动生成 [FixedHoldExit(hold_days=N)]
    # 显式设 → 完全覆盖 CLI --hold-days
    exits: list = field(default_factory=list)
```

### CLI / Pipeline runner 的 fallback 逻辑

```python
# pipeline/runner.py
hold_days = kwargs.get("hold_days", 5)
cfg = get_strategy(strategy_key)

if cfg.exits:
    exits = cfg.exits
    if hold_days != 5:
        print(f"[info] cfg.exits 显式声明，忽略 --hold-days={hold_days}")
else:
    from signals.exit.fixed_hold import FixedHoldExit
    exits = [FixedHoldExit(hold_days=hold_days)]
```

### 配置示例

**ep01-11 旧策略不动：** 维持 `exits=[]`，cli fallback 走 FixedHoldExit。

**ep14+ 新策略显式声明：**
```python
"macd_divergence": StrategyConfig(
    ...
    exits=[
        SignalDrivenExit(check="dif_cross_below_dea"),  # ⭐ 死叉触发优先
        FixedHoldExit(hold_days=30),                    # ⭐ 30 日兜底
    ],
),
```

**ep13 macd_zeroline 维持不动**（已发布，无需重做 cards/post）。

### `_validate_registry` 更新

**删（dead code 清理）：** strategy_registry.py line 631-647 的 `engine_params_extra` 校验段全删，包括字段定义本身和 ep02-limitup 配置里的相关行。

**加（新校验）：**
```python
from signals.exit.base import ExitSignal
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.signal_driven import SignalDrivenExit

for key, cfg in reg.items():
    if cfg.exits:
        for e in cfg.exits:
            if not isinstance(e, ExitSignal):
                raise ValueError(f"策略 '{key}': exits 含非 ExitSignal 实例 {type(e).__name__}")
        has_signal_exit = any(isinstance(e, SignalDrivenExit) for e in cfg.exits)
        has_fixed_hold  = any(isinstance(e, FixedHoldExit)    for e in cfg.exits)
        if has_signal_exit and not has_fixed_hold:
            import warnings
            warnings.warn(
                f"策略 '{key}': 仅 SignalDrivenExit 无 FixedHoldExit 兜底，"
                f"信号永不触发会导致永久持仓。建议添加 FixedHoldExit。"
            )
```

---

## 8. 回归测试 + 迁移策略

### 关键不变量

ep01-11 在新框架下用 `cfg.exits=[]`（CLI fallback 路径），engine step 4 等价于改造前的硬编码。**回归基准 = 改造前 ep01-11 的 NAV 序列。**

### 测试金字塔

| 层 | 内容 | 工具 |
|---|---|---|
| **L1 单元测试** | `FixedHoldExit.should_exit()` 各 hold_days 边界 / `SignalDrivenExit("dif_cross_below_dea")` 真假叉条件矩阵 | pytest + mock Position + today_row |
| **L2 集成测试** | Engine step 4 改造路径 — 单股票 + 多 ExitSignal 列表 + 顺序优先验证 | pytest + 假 daily_bars fixtures |
| **L3 回归测试** | ep03/ep05/ep11 跑新 engine，NAV 序列 vs 改造前 baseline，差值容差 ≤ 1e-4 | 跑实际 cli.py，diff JSON |

### 迁移步骤

```
Step 1：建 ExitSignal 框架 + L1 单元测试通过（不动 engine）
Step 2：改 engine.run() step 4，保留旧逻辑作为 dead code 注释
Step 3：ep03 跑新 engine，diff NAV vs baseline，必须 ≤ 1e-4
Step 4：通过后 ep05/ep11 各跑一次确认
Step 5：删旧 hardcoded 逻辑 + exit_hold_days 参数
```

### Baseline 快照

改造前先把 ep03/ep05/ep11 的 NAV 序列导出到 `tests/fixtures/baseline_nav/`，作为回归断言来源。

---

## 9. 实施步骤（TDD 顺序 + 工时）

每步独立可验证 + 可回滚：

| Step | 内容 | 工时 | 验证 |
|---|---|---|---|
| **1** | 写 `signals/exit/base.py`：ExitSignal 抽象基类 + ExitDecision 数据类 | 0.5h | mypy 通过 |
| **2** | 写 `signals/exit/fixed_hold.py` + 单元测试 | 1h | pytest 全绿 |
| **3** | 写 `signals/exit/signal_driven.py` + 单元测试 | 1.5h | pytest 全绿 |
| **4** | 导出 ep03/ep05/ep11 baseline NAV → `tests/fixtures/baseline_nav/` | 0.5h | 文件落盘 |
| **5** | 改 `engine.run()` step 4：加 `exits` 参数 + 替换 hardcoded 逻辑 + 集成测试 | 2h | pytest 集成测试全绿 |
| **6** | 改 `pipeline/runner.py`：CLI fallback 逻辑（hold_days → FixedHoldExit）| 0.5h | smoke test |
| **7** | 回归：ep03/ep05/ep11 跑新 engine，NAV diff ≤ 1e-4 | 1h | 3 个 diff 通过 |
| **8** | 改 `strategy_registry.py`：删 `engine_params_extra` 字段 + 加新 `exits` 校验 | 1h | `_validate_registry` 通过 |
| **9** | 清理 ep02-limitup 配置里的 `engine_params_extra` 行 | 0.2h | registry 加载无异常 |
| **10** | spec self-review + commit | 0.3h | 文档闭环 |
| | **合计** | **8.5h** | |

**未来开 ep14 增量工作：**
- 改 `content/xiaohongshu/post.py` 加"出场说明"动态段（按 KNOWLEDGE.md 1.6 规范）：1h
- 写 ep14 cfg.exits 配置 + 跑回测：0.5h

---

## 10. 内容层传播规范

**规则：** 每篇使用新出场形态的策略帖（post.txt / 数据卡 / 公众号长文），**必须显式向读者解释出场逻辑 + 价格基准**。

**Why：**
1. 避免歧义 — 读者看到「亏 -65.8%」时要知道这是按什么价位算出来的
2. 教育小白 — 没有量化背景的读者需要理解"为什么不能用今天最高点卖"
3. 防止 look-ahead 指控 — 把"无未来信息泄露"作为方法论卖点之一

**最少要解释 3 点：**
1. **触发时机**：信号在 T 日什么时候被确认（如"T 日收盘后扫描 DIF/DEA"）
2. **执行价格**：T+1 开盘价（不是当日最高、不是当日收盘）
3. **为什么是这个**：一句话点出 look-ahead 原则（"不能用今天才知道的最高点假装今天能卖到"）

**示例文案模板：**
```
卖出：
- 触发条件：[具体信号]，例如「死叉」= DIF 下穿 DEA
- 执行时机：T 日收盘后确认信号，T+1 开盘价卖出
- 兜底规则：若信号迟迟不出现，最多持有 N 日后强制 T+1 开盘卖
- 为什么是 T+1 开盘？信号 T 日收盘后才能确认，T+1 开盘是最早可执行时间。用「当日最高点」是看了未来——量化大忌
```

**适用范围：** ep14+ 所有用 ExitSignal 框架的策略帖。**ep01-13 不溯及**（持有 N 日体系，描述已存在）。

**实现层：** 在 `content/xiaohongshu/post.py` 增加一个根据 cfg.exits 动态生成的"卖出说明段"。具体文案每个策略可在 cfg 里 override。

---

## 11. 未来路线（不在 MVP）

按出现频率排序：

1. **ATRStopExit** — 用 ATR 做止损，需 data stage 预计算 `_atr_14` 列
2. **TrailingStopExit** — 移动止盈，需 engine 维护 `position.peak_price`
3. **SameDayCloseExit** — 打板模式（T 日收盘卖），`price_basis="today_close"`；同时重做 ep02-limitup 用此 ExitSignal 替代废弃的 `engine_params_extra`
4. **SignalDrivenExit 新 check 扩展** — `ma_cross_below`/`rsi_cross_above_70`/...
5. **复合 reason 输出** — 同一天多 ExitSignal 都触发时，记录所有触发的 reason（当前只记第一个）

每项独立工时见节 5 末尾表格。

---

## 12. 开放问题（实施期间可能浮现，spec 阶段未确认）

1. **跌停日的 T+1 卖出处理** — 死叉信号触发，但 T+1 开盘价跌停无法成交。当前 `engine.py` 已有 `limit_down_pending` 状态处理（line 81-91），需确认是否兼容新路径
2. **data_stage 预计算列的稳定面契约** — 哪些预计算列必须存在、由谁负责注入？目前依赖 `quick_macd_above_zero.py` 风格的 transform，但需要在 data_stage 形式化
3. **ep01-11 NAV baseline 的精确生成方式** — 是改造前先用旧版本跑一遍存档，还是直接对比 `cards.html` 里嵌入的 nav_data_json？后者更轻量但精度只到小数点 4 位

这些问题留给 implementation plan 阶段解决。

---

## 13. Known Limitations（MVP 完成后保留，未来按需修）

> 由 final code review (2026-05-15) 识别 + plan 实施中浮现。**全部 deferred，不阻塞 ep14**。

| # | Limitation | 影响 | 计划 |
|---|---|---|---|
| 1 | **wechat stage `benchmark.set_index("date")` KeyError** | `--stage all` 跑到 wechat stage 报错；不影响 xiaohongshu stage 产物 | V2 pipeline 通用 bug，不在 ExitSignal MVP scope；与 ep13 现状一致 |
| 2 | **`ExitDecision` 非 frozen=True** | 理论上 engine 可 mutate decision after return | 当 API 有真正多 consumer 时升 frozen；MVP 期单 consumer 不必要 |
| 3 | **多 ExitSignal 同日触发只记 reason of first** | trade.exit_reason 只反映"赢家"，丢失"也触发了但被压下"的信息 | 需要时扩展 ExitDecision 支持 `secondary_reasons: List[str]` |
| 4 | **NAV baseline 不是真正 pre-refactor anchor** | 3 个 baseline 都是 post-refactor self-reproduction（cards.html 历史已丢失）| forward-deterministic 足够；如需历史 anchor，git checkout pre-Task5 重跑 |
| 5 | **bar miss 日 NAV 用 buy_price 兜底** | 持续 bar miss 让 NAV 在缺失期间虚假平直线 | 罕见 case；退市/停牌等场景需要单独处理时再加 last-valid-close 缓存 |
| 6 | **`SUPPORTED_CHECKS` set + elif dispatch** | 加新 check 要同步改 2 处（set + 方法） | 检查类型超过 3 种时重构成 `_CHECK_FNS: dict[str, callable]` |
| 7 | **`getattr(cfg, "exits", None)` defensive 残留** | exits 字段加上后 getattr 可简化为 `cfg.exits` | 下次 maintenance window 简化 |

**触发升级：** 每个 limitation 在自己 trigger 条件出现时升（ep14 多 reason 需求 → fix #3；ep15+ 5 种 check → fix #6；等等）。
