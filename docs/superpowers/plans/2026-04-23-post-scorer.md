# Post Scorer 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 publish.py 流水线中自动运行 NoteRx 三轮辩论评分，每次发布生成 score_report.txt

**Architecture:** 新增 `run/post_scorer.py` 实现五 Agent 三轮辩论（Round1/Round2 各4线程并行，Round3 Judge 串行），通过 `anthropic` SDK 调用 claude-haiku；publish.py 在生成 post.txt 后调用 score_post()，写入 score_report.txt；任何异常均 catch 后跳过，不影响主流程。

**Tech Stack:** Python 3.9、anthropic SDK、concurrent.futures.ThreadPoolExecutor、python-dotenv（已在 requirements.txt）

**Spec:** `docs/superpowers/specs/2026-04-23-post-scorer-design.md`

---

## 文件清单

| 操作 | 文件 | 职责 |
|------|------|------|
| 新增 | `run/post_scorer.py` | 全部评分逻辑：prompts、三轮调用、格式化输出 |
| 新增 | `tests/run/test_post_scorer.py` | 单元测试：prompt 构建、JSON 解析、格式化输出 |
| 修改 | `run/publish.py` | +3行：import + 调用 + 写文件 |
| 修改 | `requirements.txt` | +1行：anthropic>=0.40.0 |

---

## Task 1：安装依赖，建立模块骨架

**Files:**
- Modify: `requirements.txt`
- Create: `run/post_scorer.py`
- Create: `tests/run/__init__.py`
- Create: `tests/run/test_post_scorer.py`

- [ ] **Step 1: 安装 anthropic SDK**

```bash
pip install "anthropic>=0.40.0"
python -c "import anthropic; print(anthropic.__version__)"
```

期望：打印版本号，无报错

- [ ] **Step 2: 更新 requirements.txt**

在 `requirements.txt` 末尾追加：
```
anthropic>=0.40.0
```

- [ ] **Step 3: 写骨架文件**

创建 `run/post_scorer.py`：

```python
# run/post_scorer.py
"""NoteRx 三轮辩论评分模块。

调用方式（publish.py 内）：
    from run.post_scorer import score_post
    report = score_post(post_text, cfg)
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv

from run.strategy_registry import StrategyConfig

load_dotenv()

MODEL      = "claude-haiku-4-5-20251001"
TIMEOUT    = 30
MAX_TOKENS = 1024

ROLES = ("content", "visual", "growth", "user_sim")


def score_post(post_text: str, cfg: StrategyConfig) -> str:
    """运行三轮辩论评分，返回格式化纯文本报告。API Key 缺失或任何异常则返回跳过提示。"""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        return "[评分] 跳过：未设置 ANTHROPIC_API_KEY"
    try:
        return _run_debate(post_text, cfg, api_key)
    except Exception as e:
        return f"[评分] 跳过（{e}）"


def _run_debate(post_text: str, cfg: StrategyConfig, api_key: str) -> str:
    """执行三轮辩论，返回格式化报告文本。"""
    client = anthropic.Anthropic(api_key=api_key)

    # Round 1
    round1 = _run_parallel_agents(client, post_text, cfg, round1_ctx=None)

    # Round 2
    round2 = _run_parallel_agents(client, post_text, cfg, round1_ctx=round1)

    # Round 3: Judge
    judge  = _call_judge(client, post_text, cfg, round1, round2)

    return _format_report(cfg, round1, round2, judge)


def _run_parallel_agents(
    client: anthropic.Anthropic,
    post_text: str,
    cfg: StrategyConfig,
    round1_ctx: dict | None,
) -> dict[str, dict]:
    results: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {
            pool.submit(_call_agent, client, role, post_text, cfg, round1_ctx): role
            for role in ROLES
        }
        for future in as_completed(futures):
            role = futures[future]
            try:
                results[role] = future.result(timeout=TIMEOUT)
            except Exception as e:
                results[role] = {"score": None, "error": str(e)}
    return results


def _call_agent(
    client: anthropic.Anthropic,
    role: str,
    post_text: str,
    cfg: StrategyConfig,
    round1_ctx: dict | None,
) -> dict:
    """单次 Agent 调用，返回解析后的 dict。"""
    system = _system_prompt(role, cfg)
    user   = _user_prompt(role, post_text, cfg, round1_ctx)
    resp   = client.messages.create(
        model=MODEL, max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return _parse_json(resp.content[0].text)


def _call_judge(
    client: anthropic.Anthropic,
    post_text: str,
    cfg: StrategyConfig,
    round1: dict,
    round2: dict,
) -> dict:
    system = _judge_system_prompt(cfg)
    user   = _judge_user_prompt(post_text, round1, round2)
    resp   = client.messages.create(
        model=MODEL, max_tokens=MAX_TOKENS * 2,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    return _parse_json(resp.content[0].text)


def _parse_json(text: str) -> dict:
    """从 LLM 输出中提取 JSON，容错处理 markdown code block。"""
    import json, re
    # 提取 ```json ... ``` 块
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    # 直接找第一个 {
    start = text.find("{")
    if start != -1:
        try:
            return json.loads(text[start:])
        except json.JSONDecodeError:
            pass
    return {"raw": text, "parse_error": True}


def _format_report(
    cfg: StrategyConfig,
    round1: dict[str, dict],
    round2: dict[str, dict],
    judge: dict,
) -> str:
    """将三轮结果格式化为可读纯文本。"""
    now   = datetime.now().strftime("%Y-%m-%d %H:%M")
    score = judge.get("overall_score", "?")
    grade = judge.get("grade", "?")
    radar = judge.get("radar", {})

    def bar(v):
        if v is None:
            return "░░░░░░░░░░░░  N/A"
        filled = int(v / 100 * 12)
        return "█" * filled + "░" * (12 - filled) + f"  {v}"

    lines = [
        "══════════════════════════════════════════════",
        f"  NoteRx 帖子评分  ·  {cfg.strategy_name}（第{cfg.issue_num}期）",
        f"  生成时间：{now}",
        "══════════════════════════════════════════════",
        "",
        f"最终得分：{score}/100（等级 {grade}）",
        "",
        f"  内容质量  {bar(radar.get('content'))}",
        f"  视觉规则  {bar(radar.get('visual'))}   ⚠ 仅评估文案，封面图像不在范围",
        f"  增长潜力  {bar(radar.get('growth'))}",
        f"  用户反应  {bar(radar.get('user_reaction'))}",
        "",
    ]

    high = judge.get("high_priority", [])
    if high:
        lines.append("─── 必改（High）─────────────────────────────")
        for item in high:
            lines.append(f"▸ {item.get('action', item)}")
            if "rationale" in item:
                lines.append(f"  理由：{item['rationale']}")
        lines.append("")

    medium = judge.get("medium_priority", [])
    if medium:
        lines.append("─── 建议改（Medium）─────────────────────────")
        for item in medium:
            lines.append(f"▸ {item.get('action', item)}")
        lines.append("")

    debate = judge.get("debate_summary", "")
    if debate:
        lines.append("─── Round 2 辩论摘要 ─────────────────────────")
        lines.append(debate)
        lines.append("")

    # 模拟评论（来自 user_sim round1）
    comments = round1.get("user_sim", {}).get("simulated_comments", [])
    if comments:
        lines.append("─── 模拟用户评论 ─────────────────────────────")
        icons = ["😍", "😐", "🤔"]
        for i, c in enumerate(comments[:3]):
            icon = icons[i] if i < len(icons) else "💬"
            lines.append(f"{icon} {c.get('username','用户')}: {c.get('text','')}")
        lines.append("")

    opt_title = judge.get("optimized_title", "")
    if opt_title:
        lines.append(f"优化标题建议：「{opt_title}」")

    lines.append("══════════════════════════════════════════════")
    return "\n".join(lines)


# ── Prompt 构建函数（Task 2 填充）────────────────────────────────────────────

def _system_prompt(role: str, cfg: StrategyConfig) -> str:
    raise NotImplementedError

def _user_prompt(role: str, post_text: str, cfg: StrategyConfig, round1_ctx: dict | None) -> str:
    raise NotImplementedError

def _judge_system_prompt(cfg: StrategyConfig) -> str:
    raise NotImplementedError

def _judge_user_prompt(post_text: str, round1: dict, round2: dict) -> str:
    raise NotImplementedError
```

- [ ] **Step 4: 创建测试目录**

```bash
touch tests/run/__init__.py
```

- [ ] **Step 5: 写骨架测试**

创建 `tests/run/test_post_scorer.py`：

```python
# tests/run/test_post_scorer.py
import pytest
from run.post_scorer import _parse_json, _format_report, score_post
from unittest.mock import patch, MagicMock


# ── _parse_json ──────────────────────────────────────────────────────────────

def test_parse_json_plain():
    text = '{"score": 75, "issues": ["标题太短"]}'
    result = _parse_json(text)
    assert result["score"] == 75

def test_parse_json_markdown_block():
    text = '```json\n{"score": 80}\n```'
    result = _parse_json(text)
    assert result["score"] == 80

def test_parse_json_with_preamble():
    text = '分析如下：\n{"score": 65, "issues": []}'
    result = _parse_json(text)
    assert result["score"] == 65

def test_parse_json_invalid_returns_raw():
    result = _parse_json("这不是JSON内容")
    assert "raw" in result or result == {"raw": "这不是JSON内容", "parse_error": True}


# ── score_post（无 API Key）──────────────────────────────────────────────────

def test_score_post_no_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    result = score_post("测试帖子内容", cfg)
    assert "跳过" in result
```

- [ ] **Step 6: 运行测试，确认骨架通过**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
python -m pytest tests/run/test_post_scorer.py -v
```

期望：`test_parse_json_*` 4 个通过，`test_score_post_no_api_key` 因 `NotImplementedError` 可能失败（待 Task 2 后全通过）

- [ ] **Step 7: Commit**

```bash
git add run/post_scorer.py tests/run/__init__.py tests/run/test_post_scorer.py requirements.txt
git commit -m "feat: add post_scorer skeleton with parse_json and format_report"
```

---

## Task 2：实现四个 Agent 的 Prompt

**Files:**
- Modify: `run/post_scorer.py`（填充 `_system_prompt` / `_user_prompt`）
- Modify: `tests/run/test_post_scorer.py`（+prompt 测试）

- [ ] **Step 1: 写 prompt 测试**

在 `tests/run/test_post_scorer.py` 追加：

```python
# ── prompt 构建 ──────────────────────────────────────────────────────────────

from run.post_scorer import _system_prompt, _user_prompt

def test_system_prompt_contains_category_data():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    prompt = _system_prompt("content", cfg)
    assert "科技" in prompt
    assert "3325" in prompt   # 爆款阈值
    assert "12-22" in prompt  # 标题字数

def test_system_prompt_contains_quant_rules():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    prompt = _system_prompt("growth", cfg)
    assert "幸存者偏差" in prompt or "方法论" in prompt

def test_user_prompt_round1_contains_post():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    post   = "打板策略回测3年\n\n测试内容"
    prompt = _user_prompt("content", post, cfg, round1_ctx=None)
    assert "打板策略回测3年" in prompt
    assert "JSON" in prompt

def test_user_prompt_round2_contains_other_agents():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    ctx    = {
        "content":  {"score": 70, "issues": ["标题太短"]},
        "visual":   {"score": 75, "issues": []},
        "growth":   {"score": 80, "issues": []},
        "user_sim": {"score": 65, "issues": []},
    }
    prompt = _user_prompt("visual", "帖子内容", cfg, round1_ctx=ctx)
    assert "content" in prompt or "内容分析师" in prompt
    assert "disagreements" in prompt
```

- [ ] **Step 2: 运行测试，确认失败**

```bash
python -m pytest tests/run/test_post_scorer.py::test_system_prompt_contains_category_data -v
```

期望：FAIL（`NotImplementedError`）

- [ ] **Step 3: 实现 `_system_prompt`**

在 `run/post_scorer.py` 中替换 `_system_prompt` 的 `raise NotImplementedError`：

```python
_ROLE_FOCUS = {
    "content": (
        "你是内容分析师。评估：标题字数(12-22字最优)、Hook数量(3个最优，4+递减)、"
        "三段式结构(钩子+正文+CTA)、平均句长(15-35字)、emoji使用。"
    ),
    "visual": (
        "你是视觉诊断师。基于文案评估：封面是否暗示了负数结果（直接劝退）、"
        "文案是否为封面设计留出钩子空间、多卡片内容梯度是否清晰。"
        "注意：你只能评估文案，无法看到实际封面图像，请说明此局限。"
    ),
    "growth": (
        "你是增长策略师。评估：标签总数(4-8个最优，6个最佳)是否分层(高流量/中流量/长尾/场景)、"
        "CTA是否有问句形式的互动引导、收藏引导语是否存在。"
    ),
    "user_sim": (
        "你是用户模拟器。模拟三类用户反应：核心粉(量化爱好者)、路人(普通投资者，能看懂吗?)、"
        "挑剔用户(质疑数据真实性/方法论)。生成3条代表性评论，必须有至少1条争议性评论。"
    ),
}

_COMMON_SYSTEM = """\
你是小红书内容诊断系统的专业分析师，专注于科技/量化金融品类。

品类基准（科技类）：
- 爆款互动阈值：3325（样本235条，数据来源 NoteRx）
- 标题最优字数：12-22字（平均17.2字）
- 最优Hook数量：3个（4个以上出现递减效应）
- 最优标签数量：6个（4-8范围）
- 标签分层：高流量(100万+) 1-2个、中流量(10万-100万) 2-3个、长尾(<10万) 1-2个、场景 1个

量化帖子专属规则：
- 必须有方法论透明声明（数据来源/幸存者偏差处理/手续费模型）
- 封面不能展示负数结果（直接劝退用户）
- 必须披露 intraday 理论上界（如有）
- 结论语气要克制，不能夸大

你的角色：{role_focus}

输出必须是合法 JSON，不加任何前缀说明。
"""


def _system_prompt(role: str, cfg: StrategyConfig) -> str:
    focus = _ROLE_FOCUS.get(role, "")
    return _COMMON_SYSTEM.format(role_focus=focus)
```

- [ ] **Step 4: 实现 `_user_prompt`**

```python
def _user_prompt(
    role: str,
    post_text: str,
    cfg: StrategyConfig,
    round1_ctx: dict | None,
) -> str:
    # 分离标题、正文、标签
    lines  = post_text.strip().split("\n")
    title  = lines[0] if lines else ""
    body   = "\n".join(lines[1:]) if len(lines) > 1 else ""

    base = f"""\
策略名称：{cfg.strategy_name}
帖子标题：{title}
帖子正文：
{body}
"""

    if round1_ctx is None:
        # Round 1：独立评估
        if role == "content":
            schema = '{"score": 0-100, "issues": ["..."], "suggestions": [{"action": "...", "rationale": "..."}]}'
        elif role == "visual":
            schema = '{"score": 0-100, "issues": ["..."], "suggestions": [{"aspect": "...", "action": "..."}]}'
        elif role == "growth":
            schema = '{"score": 0-100, "issues": ["..."], "tag_suggestions": ["..."], "cta_suggestion": "..."}'
        else:  # user_sim
            schema = '{"score": 0-100, "user_concerns": ["..."], "simulated_comments": [{"username": "...", "text": "...", "sentiment": "positive/neutral/negative"}]}'

        return base + f"\n请按以下 JSON 格式输出（不加任何说明）：\n{schema}"

    else:
        # Round 2：交叉辩论
        import json
        others = {k: v for k, v in round1_ctx.items() if k != role}
        others_str = json.dumps(others, ensure_ascii=False, indent=2)
        schema = (
            '{"disagreements": ["反驳：数据显示...因此...（至少1条，必须数据驱动）"], '
            '"agreements": ["同意XX，补充：...（仅当有新reasoning时填写）"], '
            '"additions": ["其他Agent未提到的点：..."], '
            '"revised_score": 0-100}'
        )
        return (
            base
            + f"\n其他三位分析师的 Round 1 意见：\n{others_str}\n\n"
            + "请审查以上意见，禁止纯粹说'我同意'而不补充新理由。\n"
            + f"按以下 JSON 格式输出：\n{schema}"
        )
```

- [ ] **Step 5: 运行 prompt 测试**

```bash
python -m pytest tests/run/test_post_scorer.py -k "prompt" -v
```

期望：4 个 prompt 测试全部 PASS

- [ ] **Step 6: Commit**

```bash
git add run/post_scorer.py tests/run/test_post_scorer.py
git commit -m "feat: implement agent prompts for round1 and round2"
```

---

## Task 3：实现 Judge Prompt + 集成测试

**Files:**
- Modify: `run/post_scorer.py`（填充 judge prompts）
- Modify: `tests/run/test_post_scorer.py`（+judge + mock 集成测试）

- [ ] **Step 1: 写 Judge prompt 测试**

```python
from run.post_scorer import _judge_system_prompt, _judge_user_prompt, _format_report

def test_judge_system_prompt_has_grade_scale():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    prompt = _judge_system_prompt(cfg)
    assert "S" in prompt and "A" in prompt and "90" in prompt

def test_judge_user_prompt_contains_all_rounds():
    round1 = {r: {"score": 70} for r in ("content", "visual", "growth", "user_sim")}
    round2 = {r: {"revised_score": 72} for r in ("content", "visual", "growth", "user_sim")}
    prompt = _judge_user_prompt("帖子内容", round1, round2)
    assert "round1" in prompt.lower() or "第一轮" in prompt
    assert "round2" in prompt.lower() or "第二轮" in prompt

def test_format_report_contains_score():
    from run.strategy_registry import get_strategy
    cfg   = get_strategy("limitup")
    r1    = {r: {"score": 70, "simulated_comments": []} for r in ("content", "visual", "growth", "user_sim")}
    r2    = {r: {"revised_score": 72} for r in ("content", "visual", "growth", "user_sim")}
    judge = {
        "overall_score": 75, "grade": "A",
        "radar": {"content": 72, "visual": 80, "growth": 78, "user_reaction": 68},
        "high_priority": [{"action": "标题加数字", "rationale": "数字标题互动高25%"}],
        "medium_priority": [],
        "debate_summary": "增长Agent与内容Agent对标题长度有分歧",
        "optimized_title": "打板买涨停亏了多少？3年数据说话",
    }
    report = _format_report(cfg, r1, r2, judge)
    assert "75/100" in report
    assert "等级 A" in report
    assert "标题加数字" in report
    assert "打板买涨停亏了多少？" in report
```

- [ ] **Step 2: 运行测试，确认失败**

```bash
python -m pytest tests/run/test_post_scorer.py -k "judge or format" -v
```

期望：FAIL（`NotImplementedError`）

- [ ] **Step 3: 实现 Judge prompts**

```python
def _judge_system_prompt(cfg: StrategyConfig) -> str:
    return f"""\
你是最终仲裁者，综合4个Agent两轮（共8份）意见，输出最终帖子质量报告。

评分等级：S(90-100)优秀 / A(75-89)良好 / B(60-74)中等 / C(40-59)需改进 / D(0-39)建议重写

科技品类权重：标题(0.37) > 增长潜力(0.267) > 视觉(0.17) > 标签(0.148) > 内容(0.12)

优化标题要求：12-20字，含至少2个Hook，科技公式「时间+功能+数字」

策略名称：{cfg.strategy_name}

输出必须是合法 JSON，不加任何前缀说明。
"""


def _judge_user_prompt(post_text: str, round1: dict, round2: dict) -> str:
    import json
    return f"""\
帖子内容：
{post_text}

第一轮各Agent独立评估：
{json.dumps(round1, ensure_ascii=False, indent=2)}

第二轮各Agent交叉辩论：
{json.dumps(round2, ensure_ascii=False, indent=2)}

请综合以上意见，输出：
{{
  "overall_score": 0-100,
  "grade": "S/A/B/C/D",
  "radar": {{"content": x, "visual": x, "growth": x, "user_reaction": x}},
  "high_priority": [{{"action": "做什么→怎么做", "rationale": "为什么（含数据）"}}],
  "medium_priority": [{{"action": "...", "rationale": "..."}}],
  "debate_summary": "各Agent主要分歧与裁决（1-3句）",
  "optimized_title": "12-20字优化标题"
}}
"""
```

- [ ] **Step 4: 写 mock 集成测试（不消耗真实 API）**

```python
def test_score_post_full_flow_mock(monkeypatch):
    """用 mock 验证三轮辩论流程完整跑通，不调真实 API。"""
    import json
    from run.strategy_registry import get_strategy

    fake_r1 = json.dumps({"score": 70, "issues": [], "suggestions": [],
                          "simulated_comments": []})
    fake_r2 = json.dumps({"disagreements": ["数据显示X，因此Y"],
                          "agreements": [], "additions": [], "revised_score": 72})
    fake_judge = json.dumps({
        "overall_score": 75, "grade": "A",
        "radar": {"content": 72, "visual": 80, "growth": 78, "user_reaction": 68},
        "high_priority": [{"action": "加数字", "rationale": "互动高25%"}],
        "medium_priority": [],
        "debate_summary": "无重大分歧",
        "optimized_title": "打板3年亏了多少？数据说话",
    })

    call_count = {"n": 0}

    def fake_create(**kwargs):
        call_count["n"] += 1
        # 前8次是Agent，第9次是Judge
        text = fake_judge if call_count["n"] == 9 else fake_r1 if call_count["n"] <= 4 else fake_r2
        msg  = MagicMock()
        msg.content = [MagicMock(text=text)]
        return msg

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("anthropic.Anthropic") as mock_cls:
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = fake_create
        mock_cls.return_value = mock_client

        cfg    = get_strategy("limitup")
        report = score_post("打板策略回测3年，结果让我清醒了\n\n内容...", cfg)

    assert "75/100" in report
    assert "等级 A" in report
    assert call_count["n"] == 9   # 4(R1) + 4(R2) + 1(Judge)
```

- [ ] **Step 5: 运行全部测试**

```bash
python -m pytest tests/run/test_post_scorer.py -v
```

期望：所有测试 PASS

- [ ] **Step 6: Commit**

```bash
git add run/post_scorer.py tests/run/test_post_scorer.py
git commit -m "feat: implement judge prompts and full debate flow with mock test"
```

---

## Task 4：集成进 publish.py

**Files:**
- Modify: `run/publish.py`（+3行）

- [ ] **Step 1: 在 publish.py 的 imports 区追加**

在 `run/publish.py` 顶部 import 区末尾加：

```python
from run.post_scorer import score_post
```

- [ ] **Step 2: 在 step 6 post.txt 写入后追加**

找到以下代码段（约第186-188行）：

```python
    post_path  = str(output_dir / "post.txt")
    Path(post_path).write_text(post_text, encoding="utf-8")
    print(f"[文案] → {post_path}")
```

其后立即追加：

```python
    # ── 6.5 NoteRx 帖子评分 ──────────────────────────────────────────────────
    score_report = score_post(post_text, cfg)
    score_path   = str(output_dir / "score_report.txt")
    Path(score_path).write_text(score_report, encoding="utf-8")
    print(f"[评分] → {score_path}")
```

- [ ] **Step 3: 验证 publish.py 在无 API Key 时正常运行**

```bash
cd /Users/zhouyiming/PycharmProjects/quant-a-shares
ANTHROPIC_API_KEY="" python run/publish.py --strategy eod --max-stocks 50 2>&1 | grep -E "\[评分\]|\[文案\]|\[完成\]"
```

期望输出包含：
```
[文案] → output/ep01-eod/post.txt
[评分] → output/ep01-eod/score_report.txt
[完成] 总耗时 ...
```

且 `score_report.txt` 内容为 `[评分] 跳过：未设置 ANTHROPIC_API_KEY`

- [ ] **Step 4: 配置 .env，验证真实调用**

在项目根目录创建或编辑 `.env`：
```
ANTHROPIC_API_KEY=sk-ant-xxxx
```

然后运行：
```bash
python run/publish.py --strategy limitup --max-stocks 50
```

期望：
- `score_report.txt` 包含实际评分（不是跳过提示）
- 终端显示 `[评分] → output/ep02-limitup/score_report.txt`
- publish 总耗时比原来多 15-25 秒

- [ ] **Step 5: Commit**

```bash
git add run/publish.py .env.example
git commit -m "feat: integrate post_scorer into publish pipeline"
```

（`.env` 不进 git，只提交 `.env.example` 模板）

---

## Task 5：边界情况验证

**Files:**
- Modify: `tests/run/test_post_scorer.py`（+边界测试）

- [ ] **Step 1: 补充边界测试**

```python
def test_score_post_agent_timeout_gracefully(monkeypatch):
    """单个Agent超时不阻断整体流程。"""
    import json
    from run.strategy_registry import get_strategy

    call_count = {"n": 0}

    def fake_create(**kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise TimeoutError("Agent timeout")
        msg = MagicMock()
        msg.content = [MagicMock(text='{"score": 70, "issues": [], "simulated_comments": []}')]
        return msg

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("anthropic.Anthropic") as mock_cls:
        mock_client = MagicMock()
        mock_client.messages.create.side_effect = fake_create
        mock_cls.return_value = mock_client

        cfg    = get_strategy("limitup")
        # 整体不抛异常
        result = score_post("帖子内容", cfg)
    assert isinstance(result, str)


def test_score_post_api_exception_returns_skip(monkeypatch):
    """API整体报错时返回跳过提示，不抛异常。"""
    from run.strategy_registry import get_strategy
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("anthropic.Anthropic") as mock_cls:
        mock_cls.side_effect = Exception("connection error")
        cfg    = get_strategy("limitup")
        result = score_post("帖子内容", cfg)
    assert "跳过" in result
```

- [ ] **Step 2: 运行所有测试**

```bash
python -m pytest tests/run/test_post_scorer.py -v
```

期望：全部 PASS

- [ ] **Step 3: 最终 Commit**

```bash
git add tests/run/test_post_scorer.py
git commit -m "test: add edge case tests for post_scorer (timeout, api error)"
```
