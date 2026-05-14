---
project: quant-a-shares
date: 2026-05-15
milestone: ExitSignal MVP 全套完成（9 tasks / 34 tests / 10 commits） + ep13 macd_zeroline 发布 + CoC 第 1 篇真实盲预测落盘
---

# quant-a-shares ExitSignal MVP 进化记录

## 跨度

5/11 ep13 macd_zeroline 发布 → 5/12 ep13 发布完成 + ExitSignal MVP 启动 → 5/14 brainstorming + spec + plan + 7 tasks → 5/15 Tasks 8-9 + sediment

5/11 同一会话已沉淀过一次（`2026-05-11-quant-validation-wechat-launch.md`）— 本次记录差异化收获，不重复。

---

## 技术收获

### 可复用解决方案

#### 1. 抽象判断器 + 默认 fallback 的向后兼容改造

**问题：** 改造 backtest engine 核心循环（step 4 出场逻辑），要既支持新框架（ExitSignal 列表）又不破坏 ep01-11 现有行为。

**方案：** 删除旧硬编码参数 `exit_hold_days: int = 1`，加新参数 `exits: Optional[List[ExitSignal]] = None`，**默认值的语义等同旧行为**：

```python
active_exits = exits if exits else [FixedHoldExit(hold_days=1)]
```

未传 `exits` 时自动用 `FixedHoldExit(hold_days=1)` —— `pos.hold_days >= 1` 数学上等于旧 `pos.hold_days >= exit_hold_days`。

**已更新到：** 项目 `signals/exit/` + `backtest/engine.py:148-204`。模式可复用于其他抽象化改造。

#### 2. 无状态判断器 + 状态收敛到 Position

**问题：** 出场策略形态扩散（信号驱动 / ATR / 移动止盈 / N 日兜底）—— 每种内部状态不同（peak_price / hold_days / ATR 滚动均值）。如果让 ExitSignal 实例持有状态，要么实例与 Position 1:1 绑定（复杂 lifecycle），要么 ExitSignal 内部维护 dict[code → state]（线程不安全 + 测试难）。

**方案：** **ExitSignal 永远无状态，state 全写到 Position 对象**。Engine 维护 Position（含 hold_days / peak_price / 等），调用 `exit_signal.should_exit(position, today_row)`，signal 只读不写。一个 ExitSignal 实例可被任意多 Position 复用。

未来 TrailingStopExit 需要 peak_price 时 → engine 在每日 tick 时更新 `position.peak_price`，ExitSignal 只读取。

**已更新到：** `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` 第 4 节。

#### 3. 接口契约 + 预计算列约定

**问题：** ExitSignal 子类需要看市场数据（信号驱动卖出依赖 DIF / DEA / ATR / RSI），但不应该直接访问 engine 或 historical bars（耦合 + look-ahead 风险）。

**方案：** `should_exit(position, today_row: pd.Series) -> ExitDecision` —— **today_row 是 ExitSignal 唯一的市场数据入口**，由 engine 注入。预计算列（_dif/_dea/_dif_prev/_dea_prev/...）在 data stage 统一计算并写入 daily_bars，ExitSignal 子类按需 `today_row.get(col)`。

NaN 安全：开仓初期数据缺失时 `pd.notna()` gate 返回 False，不 raise。

未来加 ATR 止损 → data stage 加 `_atr_14` 列，ATRStopExit 读取，无需改 engine。

**已更新到：** `signals/exit/base.py` docstring。

#### 4. cards.html 嵌入 nav_data_json 作为 baseline 来源

**问题：** 需要 baseline NAV 序列做回归测试，但 BacktestResult 不持久化（每次跑都重生成），且历史回测产物 git 不 track。

**方案：** `cards.html` 模板里嵌入了 `const data = [...]`（Chart.js NAV 曲线数据）。用 regex `r'const data\s*=\s*(\[[\d.,e\s\-]+\])'` grep 出来，JSON parse 即得 NAV 序列。

**已落档到：** `scripts/export_baseline_nav.py`。精度 limitation：cards.html 嵌入用 `round(v, 4)`，所以 baseline 精度只到小数点 4 位 → 回归测试容差 1e-4。

#### 5. 子类覆盖类属性而非硬编码字符串

**问题：** 父类 `MACDSignal.compute()` 里 `signal_type="MACD"` 硬编码。子类 `MACDZeroLineSignal` 继承后返回的 SignalResult 也是 "MACD"，混淆下游 metrics 聚合。

**方案：** 父类加 `SIGNAL_TYPE = "MACD"` 类属性，compute() 用 `self.SIGNAL_TYPE`。子类只需覆盖类属性：

```python
class MACDZeroLineSignal(MACDSignal):
    SIGNAL_TYPE = "MACD_ZERO"
```

**已应用到：** `signals/macd_signal.py` + `signals/macd_zeroline_signal.py`。

#### 6. NAV 对照线视觉化（A/B 故事核心）

**问题：** 数据卡只有当前策略 NAV 曲线，叙事力弱。"加了过滤反而更亏"需要视觉对比才有冲击。

**方案：** `StrategyConfig` 新增 `comparison_strategy_key: str` 字段，cards.py 加 `_load_comparison_nav_json` helper（从对照策略的 cards.html 抽 nav_data），data_card.html 在 Chart.js datasets 加第 4 条 dataset（橙色虚线 + HTML 图例）。

**已应用到：** ep13 macd_zeroline 数据卡（叠加 ep03 普通金叉对照）。模式可复用于未来 ep14+ 多因子 vs 单因子对照。

### 新踩坑记录

#### 坑 1：daily_bar_fn 失败时不能 `continue`

**坑：** 改造 engine step 4 时，按 plan 写法 `try: today_row = daily_bar_fn(code, day) except: continue`。但**旧引擎的 exit 分支不调 daily_bar_fn 直接 force-close**，新代码 `continue` 跳过整个 position 处理，导致 missing-bar 阻止 hold_days 兜底出场 → 永久持仓 → ep03 NAV 跌到 -97%。

**避免方式：** 抽象化改造时，**先列出旧路径所有可能的"短路逻辑"**（exit 不需要 today_row / fallback 到 buy_price / etc），新路径必须等价或更宽。

`try: today_row = daily_bar_fn(...) except: today_row = pd.Series(dtype=float)` —— 用空 Series 兜底，让 ExitSignal 子类自己决定怎么处理（FixedHoldExit 不读 today_row 仍 trigger；SignalDrivenExit NaN-safe 返回 False）。

**已追加到：** `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` 第 6 节注释 + `backtest/engine.py:152-161` 注释。

#### 坑 2：baseline 必须用真正"改造前"的引擎跑

**坑：** Task 4 freeze baseline 时，从已有 `output/ep*-*/cards.html` 抽 nav_data。但 ep03 cards.html 是几周前 V2 升级前的引擎跑出的（hold_days=5），ep05/ep11 是 V2 默认 hold_days=1 跑的。Task 4 fix 阶段我让 implementer 重跑 ep05/ep11 with hold_days=5 — **但此时 engine 已经被 Task 5 refactor 了**，重跑出来的 baseline 是 post-refactor 的，不是真正的"改造前"。Task 7 时 ep03 fail 暴露这个问题（因为它的 baseline 是真正 pre-refactor）。

**避免方式：** 改造 engine 这种"核心算法变化"前，**必须在改造前的 commit 上**跑所有需要的 baseline。两个时序：
1. Plan Task 0 = "改造前 freeze baseline"（在改 engine 之前 commit baseline JSON）
2. Plan Task N = "改造后跑相同输入，diff vs baseline"

如果忘记 Task 0，后续没法复现真正的"改造前"行为（除非 git checkout 旧 commit 重跑）。

**已追加到：** `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` 第 12 节"开放问题"+ 本进化记录"工作流改进"段。

#### 坑 3：plan 写"13 passed"但 verbatim 代码只 12 个测试 → typo

**坑：** Task 3 plan 文本说 "Expected: 13 passed"，但 plan 内嵌的测试代码 verbatim 只有 12 个 method（3 TestConstruction + 9 TestMACDDeathCross）。implementer 严格按 plan 代码实施，得 12 passed，于是 DONE_WITH_CONCERNS 报告。

**避免方式：** 写 plan 时，每个 Task 的 "Expected: X passed" 数字必须**机械数 test code 里的 def test_***。或者直接说 "Expected: tests in step 3.1 all pass"，不写具体数字。

**已落档到：** 进化记录。

#### 坑 4：implementer 主动 propagation 超出 plan 范围（必要但需空间）

**坑：** Task 5 implementer 改 engine.run() 签名删 `exit_hold_days`，需要修所有 caller（`run/run_strategy.py` + `analytics/rolling.py` + `run/publish.py`）。Plan 只列了 backtest/engine.py + tests/。implementer 主动 propagation 是正确的，但 plan 没明确给空间。

**避免方式：** plan 改 API 签名的 Task 必须显式列 "all callers grep 后修复" 作为子步骤。implementer prompt 应留空间："grep 出 callers 数 > 期望时立即 BLOCKED 报告"。

**已应用到：** Task 8 prompt 加了 "如果 grep 出 engine_params_extra 在意外位置出现，立即 BLOCKED"。

---

## 工作流收获

### 有效的做法（保留）

#### 1. 双 Agent 协作 4 件套真正运行起来
- CLAUDE.md（协作宪法）+ KNOWLEDGE.md（项目知识）+ PROJECT_STATE.md（实时状态）+ PROPOSALS.md（变更提议）
- 5/11 第一次设计，5/14-15 第一次 deploy 通过整套 workflow（brainstorm → spec → plan → 实施）
- **保留**：作为 quant-a-shares 项目标准协作流程

#### 2. subagent-driven-development skill 流程稳定有效
- 每个 Task：dispatch implementer → spec compliance review → code quality review → mark complete
- TDD 在 subagent 内部自然落地（write failing test → fail → impl → pass → commit）
- **保留**：作为大型 plan 的标准实施流程

#### 3. brainstorming → spec → plan → impl 4 阶段
- 每阶段 user gate（user 必须 explicit ok）
- spec 包含决策清单（10 项 trade-off + 选择理由）
- plan 拆 atomic 步骤（每步 2-5 分钟）
- **保留**：复杂功能的标准设计-实施流水线

#### 4. git 整理在 implementer 启动前
- 6 个语义 commit 把所有 pre-existing uncommitted changes 落档
- 后续 implementer 的每个 Task commit 单一职责，未来 rebase 不必要
- **保留**：脏树启动 implementer 前必须先 git 整理

#### 5. baseline 容差对齐数据源精度
- cards.html 嵌入 NAV 精度 round(v, 4) → 容差 1e-4
- 不用 spec 写的 1e-6（数据源不达此精度）
- plan 显式 documented trade-off
- **保留**：容差选择必须对齐数据源真实精度，不要照抄 spec 数字

### 低效的做法（改进）

#### 1. plan 改 engine 前没先 freeze 真实 baseline

**问题：** Task 4 plan "导出 baseline" 假设已有 cards.html 是改造前的，实际 ep05/ep11 是 V2 默认 hold_days=1 跑的旧产物 + ep03 是更老 engine 的产物。Task 7 时才暴露不一致。debug + 修复花了额外 ~1.5h。

**改进方案：** brainstorming → spec 阶段，凡是"改造现有 algorithm/engine"的任务，**显式加 Task 0 = freeze baseline using PRE-CHANGE engine**。Plan 时序：
```
Task 0: 跑 cli.py 在 pre-change commit，导出 baseline → commit baseline JSON  
Task 1-N: implementation  
Task N+1: regression vs baseline  
```

**已更新到：** `docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md` 第 12 节 + 本记录"技术坑 2"。下次 brainstorm engine 改造时 controller 必须主动建议 Task 0。

#### 2. reviewer subagent hit org limit 阻塞流程

**问题：** Task 3 code quality reviewer subagent hit "org monthly usage limit"，无法走 subagent 流程。Task 8 也部分 hit limit。

**改进方案：** controller 应有 fallback strategy：
- 优先 dispatch subagent（preserves controller context）
- subagent 不可用时 controller self-review（带 explicit self-review framework：strengths / critical / important / minor / assessment）
- self-review 不是降级，是流程合规的备用路径

**已应用到：** Task 3 / Task 8。下次写 subagent-driven flow 时应在 prompt 里说明 self-review fallback 是 acceptable continuation。

#### 3. memory stale 直接当现状用（重犯）

**问题：** 我用 `audience_insights_macd.md` 里 4/27 时的 ep03 数据（17 互动）去质疑 CoC 用的 108 评论数，但用户当时告知"今天 142/168/113"——memory 是 2 周前的 snapshot。这是 5/11 已经存过的 `feedback_assumption_validation.md` 规则的重犯。

**改进方案：** memory 里所有 "interaction/exposure/views" 数字必须标 **timestamp + decay 提醒**："这是 X 日 snapshot，6 个月后必然过时，要去后台拉最新"。我已加固到 `audience_xhs_baseline.md` 末尾。

但**根因**是规则没真正内化——5/11 写过 rule 5/14 又犯。需要 stronger trigger：grep memory 文件时如果包含数字字段 + 日期，强制问 user "今天还是这个数吗" 再用。

**已加固到：** `audience_insights_macd.md` 时间序列表格 + 6 个月规则。

#### 4. 等 reviewer 触发 limit 才发现问题，浪费一次 dispatch

**问题：** Task 3 reviewer hit limit，但 prompt 已经发出去 + 消耗 token。

**改进方案：** subagent-driven flow 文档里加 "limit-aware budget"：每 Task 期望 dispatch 数（implementer + 2 reviewers = 3）。如果之前 task 已 hit limit，下次直接 skip code quality reviewer 用 controller self-review。

不在本会话改 skill 文档（superpowers skill 是 plugin cache），但记到这个 evolution 记录里，将来需要时升级。

---

## 用户收获

### 新偏好/习惯

#### 1. 用户偏好 controller 快速决策（信任）
- 多次连续 "ok" 跨越 brainstorming 节展示
- 不要求事事确认，但关键 trade-off（路径 1+ MVP / hold_days 默认 / baseline 容差）要明确说明
- **已更新到：** 本进化记录。controller 应：分清"信息汇报"vs"需要 user 决策的 trade-off"，前者简洁陈述，后者明确给 A/B/C 选项。

#### 2. 用户对 git history 在意
- 选了"先整理 uncommitted 为 6 个语义 commit"路径 A，不选 implementer 边干边 dump
- git history 是项目可追溯性的核心
- **已更新到：** 项目 CLAUDE.md（commit 习惯 + co-author）。controller 在 implementer 启动前必须先确认 working tree 干净。

#### 3. 用户主动给数据资产 → 期望 controller 用真实数据修正判断
- 5/14 主动放了 "笔记列表明细表.xlsx" 在桌面
- 期望 controller 拿到后立即更新 baseline 分析 + memory
- **已应用到：** `audience_xhs_baseline.md` 含 14 篇真实后台数据 + nearest-neighbor 方法论。controller 应主动接收数据 → 即时分析 → 更新 memory。

#### 4. 用户对数据可视化敏感
- "数据卡 NAV 把 ep03 也叠进来对比" — 关键洞察
- 数据可视化能讲故事，胜过文字描述 100 倍
- **已更新到：** `audience_xhs_baseline.md` "合集帖被低估"洞察 + NAV 对照线设计。后续策略帖应主动考虑视觉对比。

### 需要改变的 Claude 行为

#### 1. 不要拿 memory 数字当现状（再次加固）

**行为：** 我用 memory 里 4/27 的 ep03 数据（17 互动）去质疑 CoC 用的 108 评论数。
**用户期望：** memory 是 point-in-time snapshot，不是 live state。引用任何 interaction/exposure 数字前**先问 user "今天还是这个数吗"** 或主动从后台拉。
**已更新到：** `audience_insights_macd.md` 末尾 timestamp 表格 + 6 个月 decay 规则。`audience_xhs_baseline.md` 同样规则。

#### 2. 关键校准事实修订后必须重新 frame，不是只调数字

**行为：** 拿到 14 篇笔记数据后，我意识到 ep03 是 outlier，但仍用"承接率 35%"frame 给出押注。CoC 用 nearest-neighbor framing（对标 5/8 合集帖 41 × 1.22）— 更精准。
**用户期望：** 数据驱动的判断 framework 升级了（sample mean → nearest neighbor），整个分析框架都要重 frame，不只是改数字。
**已更新到：** `audience_xhs_baseline.md` 核心方法论 — heavy-tail 分布下用 nearest-neighbor。

---

## 产品/业务收获

### 1. ep14+ 内容公式已锁定

**评论区驱动 + 续作 + 反差结论 + 情绪结语 = 强公式**（ep13 押注 50 收藏 vs 5/8 合集帖 41 = +20% 评论区互动溢价）。

**含义：** ep14 macd_divergence 可直接走同公式 — 评论区第二高呼声"金叉没用，背离才管用"驱动；续作回应；预期反差结论（连背离也亏）；情绪结语。

### 2. 合集帖是被低估的强形态

5/8「11 种选股法」观看→收藏率 6%（全账号最高，3.3x ep03）。曝光不爆只是流量池没打开，内容浓度本身最高。

**含义：** ep14+ 排期可优先复用合集形态（如 "Phase 2 多因子组合 5 种试错合集"），不必全部走"单因子独立 1 期"路线。

### 3. ep03 是真正 outlier，不是 baseline

账号 14 篇里只 ep03 进了"大流量池"（曝光 56k vs 均值 1.9k）。base rate ≈ 7%。

**含义：** 押注新笔记时 framing 应是 binary（触发流量池 = 100+ 收藏，base rate 10% / 未触发 = 5-30 收藏，base rate 90%）。

### 4. 算法推流主导曝光，CTR 是结果不是因

ep03 CTR 16.7%（账号最低）但被算法推 17 倍曝光。说明被推到流量池后内容质量决定算法继续推，**初始推流是关键但不可控**。

**含义：** 不必为提升 CTR 过度优化封面数字 — 重点是内容质量 + 评论区互动密度（触发算法二次推流的真正信号）。

### 5. 内容真实性 > 文案完整性

ep02 V2 下已不按"涨停价买入+收盘卖"实际运行（engine_params_extra 是 V1 才读），保留打板专属文案 = 误导性承诺。Task 8 删了 is_daiban 分支，让所有策略走标准 T+1 文案。

**含义：** 内容文案必须与系统真实行为 1:1 对应。后续任何"特殊行为"文案，必须由系统真实支持，不能为"故事感"保留 misleading 文字。

---

## 本次新建/更新的文件清单

### 新建 memory
- `~/.claude/projects/-Users-zhouyiming/memory/audience_xhs_baseline.md`（5/14 写，14 篇笔记真实后台数据 + outlier 识别 + nearest-neighbor 方法论 + algorithm 推流主导认知）

### 更新 memory
- `~/.claude/projects/-Users-zhouyiming/memory/audience_insights_macd.md`（加 T+1d / T+3d / T+15d 时间序列表格）
- `~/.claude/projects/-Users-zhouyiming/memory/MEMORY.md`（加 audience_xhs_baseline 索引 + T+3d retro 待办）
- `~/.claude/projects/-Users-zhouyiming/memory/project_quant_ashares.md`（加 ep13 macd_zeroline 发布 + CoC 盲预测 + ExitSignal MVP 里程碑）

### 项目代码（10 commits / 34 tests）
- 新建 4 个 ExitSignal 模块：`signals/exit/{__init__,base,fixed_hold,signal_driven}.py`
- 新建 4 个测试文件：`tests/signals/exit/test_*.py` (25 tests), `tests/test_strategy_registry_exits.py` (4), `tests/integration/test_engine_with_exits.py` (2), `tests/integration/test_regression_baseline.py` (3)
- 新建 1 个脚本：`scripts/export_baseline_nav.py`
- 新建 3 个 baseline JSON：`tests/fixtures/baseline_nav/ep{03,05,11}_baseline.json`
- 新建 spec + plan：`docs/superpowers/specs/2026-05-11-exit-signal-mvp-design.md`、`docs/superpowers/plans/2026-05-11-exit-signal-mvp.md`
- 改造：`backtest/engine.py` + `pipeline/stages.py` + `run/{run_strategy,publish,strategy_registry}.py` + `content/xiaohongshu/post.py` + `CLAUDE.md` + `pytest.ini`

### 项目知识库
- `docs/cowork/KNOWLEDGE.md` 加 1.6 出场设计内容传播规范（每篇 ep14+ 策略帖必须解释出场逻辑 3 要素）

### Tooling
- 6 个语义 commit pre-implementation 整理工作树
- subagent-driven-development 流程跑通（每 task implementer + spec reviewer + code quality reviewer/self-review）

### 进化索引
- `~/.claude/evolution/EVOLUTION-INDEX.md` 加本记录指针
