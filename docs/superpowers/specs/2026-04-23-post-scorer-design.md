# Post Scorer 设计文档

**日期：** 2026-04-23  
**功能：** 将 NoteRx 五 Agent 三轮辩论机制集成进 publish.py，每次发布自动输出小红书帖子质量评分报告  
**状态：** 待实现

---

## 背景与目标

quant-a-shares 项目发布小红书帖子的质量评估目前依赖人工：每次发布后手动把截图上传到 NoteRx 网站获取评分，再根据反馈修改文案。

本功能将 NoteRx 的方法论（五维评分 + 三轮辩论）以 Python 模块的形式嵌入现有 `publish.py` 流水线，实现零人工介入的帖子质量自检。

**成功标准：**
- `python run/publish.py --strategy limitup` 结束时自动输出 `score_report.txt`
- 报告包含五维评分、必改/建议改条目、优化标题建议
- 评分流程任何失败不影响 publish 主流程完成

---

## 模块结构

```
run/
├── publish.py          ← 加3行：import + 调用 + 写文件
└── post_scorer.py      ← 新增，全部评分逻辑
```

**不新增任何其他文件，不修改 backtest/ 或 signals/ 下任何文件。**

---

## 数据流（三轮辩论）

```
score_post(post_text, cfg)
      │
      ├─ Round 1（ThreadPoolExecutor，4线程并行）
      │   ├─ _call_agent("content", post_text, cfg, round1_context=None)
      │   ├─ _call_agent("visual",  post_text, cfg, round1_context=None)
      │   ├─ _call_agent("growth",  post_text, cfg, round1_context=None)
      │   └─ _call_agent("user_sim",post_text, cfg, round1_context=None)
      │   → round1_results: dict[str, dict]
      │
      ├─ Round 2（ThreadPoolExecutor，4线程并行）
      │   每个 Agent 收到：post_text + cfg + 其他3个的 round1 结果
      │   ├─ _call_agent("content", ..., round1_context=round1_results)
      │   ├─ _call_agent("visual",  ..., round1_context=round1_results)
      │   ├─ _call_agent("growth",  ..., round1_context=round1_results)
      │   └─ _call_agent("user_sim",..., round1_context=round1_results)
      │   → round2_results: dict[str, dict]
      │
      └─ Round 3（串行）
          _call_judge(post_text, cfg, round1_results, round2_results)
          → final_report: dict
```

---

## API 与模型配置

```python
MODEL        = "claude-haiku-4-5-20251001"   # 速度快，成本低
TIMEOUT      = 30                             # 秒，单个 Agent 超时阈值
MAX_TOKENS   = 1024                           # 每次 Agent 调用输出上限
```

API Key 读取：
```python
from dotenv import load_dotenv
load_dotenv()
api_key = os.getenv("ANTHROPIC_API_KEY")
if not api_key:
    # 打印警告，返回空报告，不抛异常
```

---

## Agent Prompt 规范

所有 Agent 共享一个 `_call_agent(role, post_text, cfg, round1_context)` 函数，根据 `role` 选择 system prompt，根据 `round1_context` 是否为 None 决定调用 Round 1 还是 Round 2 的 prompt。

### Round 1 Prompt 结构（各 Agent）

**System（固定部分，注入品类参数）：**
```
你是小红书内容诊断系统的[角色名]，专注于科技/量化金融品类。
品类基准：科技类爆款阈值3325互动，标题最优12-22字，标签最优6个。
量化帖子专属规则：必须有方法论透明声明（数据来源/幸存者偏差），封面不能含负数结果。
```

**User（动态部分）：**
```
帖子标题：{post_title}
帖子正文：{post_body}
标签：{hashtags}
策略名称：{strategy_name}

请按以下 JSON 格式输出：
{
  "score": 0-100,
  "issues": ["具体问题，含数据支持"],
  "suggestions": [{"action": "...", "rationale": "...数据..."}]
}
```

**各 Agent 的评估重点（system prompt 差异部分）：**

| Agent | 评估重点 |
|-------|---------|
| content | 标题字数(12-22)、Hook数量(最优3)、三段式结构、句长(15-35字)、emoji |
| visual | 封面是否有负数、文案是否为封面设计留空间、多卡片内容梯度 |
| growth | 标签分层(6个最优)、CTA有无问句、互动引导语质量 |
| user_sim | 模拟3类用户反应(核心粉/路人/挑剔用户)、生成3条代表性评论 |

### Round 2 Prompt 结构

在 Round 1 的 system prompt 基础上，user 消息追加：

```
以下是其他三位分析师的意见：
[ContentAgent Round 1 结果]
[VisualAgent Round 1 结果]
[GrowthAgent Round 1 结果]
[UserSimAgent Round 1 结果]

请基于数据对上述意见进行审查，输出：
{
  "disagreements": ["反驳：数据显示...因此..."],  // 至少1条，必须数据驱动
  "agreements": ["同意XX，补充：..."],             // 仅当有新理由时填写
  "additions": ["其他Agent未提到的点：..."],
  "revised_score": 0-100
}

禁止：纯粹说"我同意"而不补充新reasoning。
```

### Round 3 Judge Prompt

```
你是最终仲裁者，综合以下8份意见（4个Agent × 2轮）输出最终报告。

[round1_results JSON]
[round2_results JSON]

输出格式：
{
  "overall_score": 0-100,
  "grade": "S/A/B/C/D",
  "radar": {"content": x, "visual": x, "growth": x, "user_reaction": x},
  "high_priority": [{"action": "...", "rationale": "..."}],
  "medium_priority": [{"action": "...", "rationale": "..."}],
  "debate_summary": "各Agent主要分歧与裁决",
  "optimized_title": "12-20字优化标题，含2+个Hook"
}
```

---

## 错误处理

```python
# 单个 Agent 失败（超时 / JSON 解析失败）
try:
    result = _call_agent(...)
except Exception as e:
    result = {"score": None, "error": str(e)}

# 整个评分模块失败
try:
    report = score_post(post_text, cfg)
except Exception as e:
    report = f"[评分] 跳过（{e}）"
    print(f"[评分] ⚠ 评分失败，已跳过：{e}")
```

Judge 在 round1/round2 结果中遇到 `error` 字段时，注明该 Agent 失败，基于剩余结果正常输出。

---

## publish.py 集成（diff）

```python
# run/publish.py，在 step 6 generate_post 之后、step 7 _update_content_plan 之前

from run.post_scorer import score_post          # 新增 import

# step 6（原有）
post_text = generate_post(cfg, result_train, result_val, result_test, hold_days)
post_path = str(output_dir / "post.txt")
Path(post_path).write_text(post_text, encoding="utf-8")
print(f"[文案] → {post_path}")

# step 6.5（新增）
score_report = score_post(post_text, cfg)
score_path   = str(output_dir / "score_report.txt")
Path(score_path).write_text(score_report, encoding="utf-8")
print(f"[评分] → {score_path}")
```

---

## score_report.txt 输出格式

```
══════════════════════════════════════════════
  NoteRx 帖子评分  ·  打板涨停策略（第2期）
  生成时间：2026-04-23 14:30
══════════════════════════════════════════════

最终得分：76/100（等级 A）

  内容质量  ██████████░░  72
  视觉规则  ████████████  80   ⚠ 仅评估文案，封面图像不在范围
  增长潜力  ████████████  78
  用户反应  ████████░░░░  68

─── 必改（High）─────────────────────────────
▸ [具体问题 → 具体行动 → 数据理由]

─── 建议改（Medium）─────────────────────────
▸ [...]

─── Round 2 辩论摘要 ─────────────────────────
[各 Agent 主要分歧与 Judge 裁决]

─── 模拟用户评论 ─────────────────────────────
😍 核心粉：[评论]
😐 路人：[评论]
🤔 挑剔用户：[评论]

优化标题建议：「...」
══════════════════════════════════════════════
```

---

## 依赖变更

`requirements.txt` 新增一行：
```
anthropic>=0.40.0
```

---

## 文件清单

| 操作 | 文件 |
|------|------|
| 新增 | `run/post_scorer.py` |
| 修改 | `run/publish.py`（+3行）|
| 修改 | `requirements.txt`（+1行）|
