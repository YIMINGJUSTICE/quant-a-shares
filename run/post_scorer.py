"""向后兼容wrapper。实际实现已迁移到 content/xiaohongshu/scorer.py。"""
import content.xiaohongshu.scorer as _scorer  # noqa: F401
import openai  # noqa: F401 — 测试需要 mock run.post_scorer.openai

from content.xiaohongshu.scorer import (  # noqa: F401
    score_post,
    _parse_json,
    _format_report,
    _system_prompt,
    _user_prompt,
    _run_debate,
    _run_parallel_agents,
    _call_agent,
    _call_judge,
    _judge_system_prompt,
    _judge_user_prompt,
    ROLES,
    MODEL,
)
