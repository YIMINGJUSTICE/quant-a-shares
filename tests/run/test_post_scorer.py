# tests/run/test_post_scorer.py
import pytest
from unittest.mock import patch, MagicMock

from run.post_scorer import _parse_json, _format_report, score_post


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
    assert "raw" in result or result.get("parse_error") is True


# ── score_post（无 API Key）──────────────────────────────────────────────────

def test_score_post_no_api_key(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    result = score_post("测试帖子内容", cfg)
    assert "跳过" in result


# ── prompt 构建 ──────────────────────────────────────────────────────────────

from run.post_scorer import _system_prompt, _user_prompt

def test_system_prompt_contains_category_data():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    prompt = _system_prompt("content", cfg)
    assert "科技" in prompt
    assert "3325" in prompt
    assert "12-22" in prompt

def test_system_prompt_contains_quant_rules():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    prompt = _system_prompt("growth", cfg)
    assert "方法论" in prompt or "幸存者偏差" in prompt

def test_user_prompt_round1_contains_post():
    from run.strategy_registry import get_strategy
    cfg    = get_strategy("limitup")
    post   = "打板策略回测3年\n\n测试内容"
    prompt = _user_prompt("content", post, cfg, round1_ctx=None)
    assert "打板策略回测3年" in prompt
    assert "JSON" in prompt

def test_user_prompt_round2_contains_other_agents():
    from run.strategy_registry import get_strategy
    cfg = get_strategy("limitup")
    ctx = {
        "content":  {"score": 70, "issues": ["标题太短"]},
        "visual":   {"score": 75, "issues": []},
        "growth":   {"score": 80, "issues": []},
        "user_sim": {"score": 65, "issues": []},
    }
    prompt = _user_prompt("visual", "帖子内容", cfg, round1_ctx=ctx)
    assert "disagreements" in prompt
    assert "content" in prompt or "内容" in prompt


# ── judge prompts + _format_report ──────────────────────────────────────────

from run.post_scorer import _judge_system_prompt, _judge_user_prompt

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

# ── mock 集成测试（不消耗真实 API）──────────────────────────────────────────

def test_score_post_full_flow_mock(monkeypatch):
    """验证三轮辩论完整跑通：4(R1) + 4(R2) + 1(Judge) = 9次API调用。"""
    import json as _json
    from run.strategy_registry import get_strategy

    fake_agent = _json.dumps({
        "score": 70, "issues": [], "suggestions": [],
        "simulated_comments": [],
        "tag_suggestions": [], "cta_suggestion": "",
        "user_concerns": [],
    })
    fake_r2 = _json.dumps({
        "disagreements": ["数据显示X，因此Y"],
        "agreements": [], "additions": [], "revised_score": 72,
    })
    fake_judge = _json.dumps({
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
        if call_count["n"] <= 4:
            text = fake_agent   # Round 1
        elif call_count["n"] <= 8:
            text = fake_r2      # Round 2
        else:
            text = fake_judge   # Judge
        msg = MagicMock()
        msg.choices = [MagicMock(message=MagicMock(content=text))]
        return msg

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    with patch("run.post_scorer.openai.OpenAI") as mock_cls:
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = fake_create
        mock_cls.return_value = mock_client

        cfg    = get_strategy("limitup")
        report = score_post("打板策略回测3年，结果让我清醒了\n\n内容...", cfg)

    assert "75/100" in report
    assert "等级 A" in report
    assert call_count["n"] == 9


# ── 边界情况 ──────────────────────────────────────────────────────────────────

def test_score_post_agent_timeout_gracefully(monkeypatch):
    """单个Agent超时不阻断整体流程，返回字符串报告。"""
    import json as _json
    from run.strategy_registry import get_strategy

    call_count = {"n": 0}
    fake_ok = _json.dumps({
        "score": 70, "issues": [], "suggestions": [],
        "simulated_comments": [], "tag_suggestions": [],
        "cta_suggestion": "", "user_concerns": [],
        "disagreements": ["数据显示X"],
        "agreements": [], "additions": [], "revised_score": 70,
    })
    fake_judge = _json.dumps({
        "overall_score": 65, "grade": "B",
        "radar": {"content": 65, "visual": 65, "growth": 65, "user_reaction": 65},
        "high_priority": [], "medium_priority": [],
        "debate_summary": "部分Agent失败", "optimized_title": "测试标题",
    })

    def fake_create(**kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise TimeoutError("Agent timeout")
        text = fake_ok if call_count["n"] <= 8 else fake_judge
        msg = MagicMock()
        msg.choices = [MagicMock(message=MagicMock(content=text))]
        return msg

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    with patch("run.post_scorer.openai.OpenAI") as mock_cls:
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = fake_create
        mock_cls.return_value = mock_client

        cfg    = get_strategy("limitup")
        result = score_post("帖子内容", cfg)

    # 整体不抛异常，返回字符串
    assert isinstance(result, str)


def test_score_post_api_exception_returns_skip(monkeypatch):
    """Anthropic 客户端初始化失败时返回跳过提示，不抛异常。"""
    from run.strategy_registry import get_strategy
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    with patch("run.post_scorer.openai.OpenAI") as mock_cls:
        mock_cls.side_effect = Exception("connection error")
        cfg    = get_strategy("limitup")
        result = score_post("帖子内容", cfg)
    assert "跳过" in result
    assert isinstance(result, str)
