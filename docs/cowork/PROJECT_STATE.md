# PROJECT_STATE

> **机器维护文件 — 不要手改。**
> Pipeline (`run/cli.py` 末尾 hook) 在每次跑完 stage 后自动更新本文件。
> Cowork 读这个文件来获取项目当前进度和数据就绪状态。

---

## 顶部状态（pipeline 每次跑完自动更新）

```yaml
last_updated: 2026-05-08T00:00:00+08:00
current_active_ep: null            # 当前活跃 ep（最近一次跑 cli.py 的 ep 号），null = 无活跃
data_ready_eps: [11]               # 数据已就绪、可由 Cowork 写文章的 ep 列表
phase: phase_1_complete            # phase_1_complete / phase_2_in_progress 等
last_pipeline_run:
  strategy: rsi
  ep: 11
  stages_completed: [data, factor, signal, backtest, analyze, xiaohongshu]
  cowork_brief_ready: false        # Stage 6.5 ExportCoworkBrief 是否完成
  finished_at: null
```

---

## 阶段总览

### Phase 1：单因子全量验证（已完成 2026-05-08）

| 期号 | key | 策略 | 卡片格式 | 小红书 | 公众号 | 互动 |
|------|-----|------|---------|---------|---------|------|
| 1 | eod | 尾盘涨幅选股 | 旧3卡 | ✅ 已发 | ⬜ 未做 | 13 |
| 2 | limitup | 打板涨停策略 | 旧3卡 | 🟡 待发布 | ⬜ 未做 | — |
| 3 | macd | MACD 金叉 | 新5卡 | ✅ 已发 | ⬜ 未做 | 17 |
| 4 | macross | 均线金叉 | 旧3卡 | 🟡 待发布 | ⬜ 未做 | — |
| 5 | breakout | 量价突破 | 新5卡 | 🟡 待发布 | ⬜ 未做 | — |
| 6 | oversold | 连跌超跌反弹 | 新5卡 | ✅ 已发 | ⬜ 未做 | — |
| 7 | macd_deep | MACD 多持仓期深度 | 独立脚本 | ✅ 已发 | ⬜ 未做 | — |
| 8 | holiday | 节假日效应 | 7卡独立脚本 | ✅ 已发 | ⬜ 未做 | — |
| 9 | kdj | KDJ 超卖金叉 | 新5卡 | ✅ 已发 | ⬜ 未做 | — |
| 10 | pullback | 缩量回调 | 新5卡 | ✅ 已发 | ⬜ 未做 | — |
| 11 | rsi | RSI 超卖反弹 | 新5卡 | ✅ 已发 | ⬜ 未做 | — |
| 12 | summary | Phase 1 总结帖（A/B test） | 合集 | ✅ 已发 | ⬜ 未做 | — |

> 状态符号：✅ 已发 / 🟡 待发布 / ⬜ 未开始

### Phase 2：多因子组合（待启动）

候选方向（来源：评论区+ NoteRx + spec）：
- MACD 金叉 + RSI 超卖共振
- MACD 水下金叉 + 放量
- 均线多头 + KDJ 超卖
- 布林带下轨 + RSI<30

---

## 当前可写作的 ep（按公众号优先级）

> 公众号是从 0 开局，建议从最高互动 ep 切入，借小红书已有的注意力。

1. **ep03 macd**（小红书 17 互动，最高）— 公众号首发推荐
2. **ep08 holiday**（节假日效应，7 卡独立脚本）— 时效性已过但内容价值高
3. **ep11 rsi**（最新发布）— 深度版可同步推进

最终顺序由用户决定，待 brainstorm 问题 3（目标读者）确定后定。

---

## 数据就绪信号（Cowork 看这一段）

每个 ep 的数据就绪标准 = `output/ep{NN}-{key}/cowork_brief.md` 存在且 mtime ≥ stage_data 中最新文件 mtime。

读取建议：
```bash
# Cowork 启动时跑这条命令查就绪状态
ls -la output/*/cowork_brief.md 2>/dev/null
```

---

## 字段含义说明（给以后维护者）

| 字段 | 含义 |
|---|---|
| `current_active_ep` | 最近一次 cli.py 跑的 ep；可能数据还在跑 |
| `data_ready_eps` | brief 已就绪可写作的 ep 列表 |
| `cowork_brief_ready` | 当前活跃 ep 的 Stage 6.5 是否已完成 |
| `phase` | 当前项目阶段（影响选题方向） |

更新逻辑由 `pipeline/runner.py` 末尾的 `update_project_state()` 函数负责。
