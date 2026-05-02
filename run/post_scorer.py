# run/post_scorer.py
"""NoteRx 三轮辩论评分模块。

调用方式（publish.py 内）：
    from run.post_scorer import score_post
    report = score_post(post_text, cfg)
"""
from __future__ import annotations

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import openai
from dotenv import load_dotenv

from run.strategy_registry import StrategyConfig

load_dotenv()

# DeepSeek OpenAI 兼容端点
_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
MODEL      = "deepseek-chat"
TIMEOUT    = 30
MAX_TOKENS = 1024

ROLES = ("content", "visual", "growth", "user_sim")


def score_post(post_text: str, cfg: StrategyConfig) -> str:
    """运行三轮辩论评分，返回格式化纯文本报告。API Key 缺失或任何异常则返回跳过提示。"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        return "[评分] 跳过：未设置 DEEPSEEK_API_KEY"
    try:
        return _run_debate(post_text, cfg, api_key)
    except Exception as e:
        return f"[评分] 跳过（{e}）"


def _run_debate(post_text: str, cfg: StrategyConfig, api_key: str) -> str:
    """执行三轮辩论，返回格式化报告文本。"""
    client = openai.OpenAI(api_key=api_key, base_url=_DEEPSEEK_BASE_URL)

    # Round 1
    round1 = _run_parallel_agents(client, post_text, cfg, round1_ctx=None)

    # Round 2
    round2 = _run_parallel_agents(client, post_text, cfg, round1_ctx=round1)

    # Round 3: Judge
    judge  = _call_judge(client, post_text, cfg, round1, round2)

    return _format_report(cfg, round1, round2, judge)


def _run_parallel_agents(
    client: openai.OpenAI,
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
    client: openai.OpenAI,
    role: str,
    post_text: str,
    cfg: StrategyConfig,
    round1_ctx: dict | None,
) -> dict:
    """单次 Agent 调用，返回解析后的 dict。"""
    system = _system_prompt(role, cfg)
    user   = _user_prompt(role, post_text, cfg, round1_ctx)
    resp   = client.chat.completions.create(
        model=MODEL, max_tokens=MAX_TOKENS,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
    )
    return _parse_json(resp.choices[0].message.content)


def _call_judge(
    client: openai.OpenAI,
    post_text: str,
    cfg: StrategyConfig,
    round1: dict,
    round2: dict,
) -> dict:
    system = _judge_system_prompt(cfg)
    user   = _judge_user_prompt(post_text, round1, round2)
    resp   = client.chat.completions.create(
        model=MODEL, max_tokens=MAX_TOKENS * 2,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
    )
    return _parse_json(resp.choices[0].message.content)


def _parse_json(text: str) -> dict:
    """从 LLM 输出中提取 JSON，容错处理 markdown code block。"""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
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
- 结论语气要克制，不能夸大

你的角色：{role_focus}

输出必须是合法 JSON，不加任何前缀说明。
"""


def _system_prompt(role: str, cfg: StrategyConfig) -> str:
    focus = _ROLE_FOCUS.get(role, "")
    return _COMMON_SYSTEM.format(role_focus=focus)


def _user_prompt(
    role: str,
    post_text: str,
    cfg: StrategyConfig,
    round1_ctx: dict | None,
) -> str:
    lines = post_text.strip().split("\n")
    title = lines[0] if lines else ""
    body  = "\n".join(lines[1:]) if len(lines) > 1 else ""

    base = f"""\
策略名称：{cfg.strategy_name}
帖子标题：{title}
帖子正文：
{body}
"""

    if round1_ctx is None:
        # Round 1：各 Agent 独立评估
        schemas = {
            "content":  '{"score": 0-100, "issues": ["..."], "suggestions": [{"action": "...", "rationale": "..."}]}',
            "visual":   '{"score": 0-100, "issues": ["..."], "suggestions": [{"aspect": "...", "action": "..."}]}',
            "growth":   '{"score": 0-100, "issues": ["..."], "tag_suggestions": ["..."], "cta_suggestion": "..."}',
            "user_sim": '{"score": 0-100, "user_concerns": ["..."], "simulated_comments": [{"username": "...", "text": "...", "sentiment": "positive/neutral/negative"}]}',
        }
        schema = schemas.get(role, '{"score": 0-100, "issues": [], "suggestions": []}')
        return base + f"\n请按以下 JSON 格式输出（不加任何说明）：\n{schema}"

    else:
        # Round 2：交叉辩论，看到其他3个 Agent 的结果
        others     = {k: v for k, v in round1_ctx.items() if k != role}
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
  "radar": {{"content": 0-100, "visual": 0-100, "growth": 0-100, "user_reaction": 0-100}},
  "high_priority": [{{"action": "做什么→怎么做", "rationale": "为什么（含数据）"}}],
  "medium_priority": [{{"action": "...", "rationale": "..."}}],
  "debate_summary": "各Agent主要分歧与裁决（1-3句）",
  "optimized_title": "12-20字优化标题"
}}
"""
