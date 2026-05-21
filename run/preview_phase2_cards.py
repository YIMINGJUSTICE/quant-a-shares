"""预览 Phase 2 新模板，用示例数据渲染 4 张卡片，输出单 HTML 文件。

运行：
    cd /Users/zhouyiming/PycharmProjects/quant-a-shares
    python run/preview_phase2_cards.py
"""
from __future__ import annotations
from pathlib import Path
from jinja2 import FileSystemLoader, Environment

TEMPLATE_DIR = Path(__file__).parent.parent / "content/xiaohongshu/templates"
OUTPUT_PATH  = Path(__file__).parent.parent / "output/preview_phase2_cards.html"

env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)


def render(template_name: str, **ctx) -> str:
    return env.get_template(template_name).render(**ctx)


# ── 示例数据 ─────────────────────────────────────────────────────────────────

card_entry = render(
    "entry_card.html",
    issue_num=16,
    entry_title="双重确认\n才能买入",
    factors=[
        {
            "icon": "📊",
            "name": "MACD 信号",
            "condition": "绿柱转红（动能回升）",
            "detail": "MACD histogram 由负转正，当日收盘确认",
        },
        {
            "icon": "📈",
            "name": "KDJ 金叉",
            "condition": "K<30 低位上穿 D",
            "detail": "5 日共振窗口内两个信号同时触发",
        },
    ],
    joint_logic="5 日内 MACD 转红 + KDJ 低位金叉同时触发",
    entry_timing="T+1 开盘买入",
    universe_desc="沪深主板 50–500亿",
)

card_exit = render(
    "exit_card.html",
    issue_num=16,
    exit_title="三道防线\n分层出场",
    signal_exits=[
        {
            "icon": "💀",
            "name": "KDJ 死叉",
            "detail": "K 线下穿 D 线，信号当日触发",
        },
    ],
    stop_loss_pct="-8%",
    stop_loss_detail="以收盘价对比买入成本计算",
    max_hold_days=30,
    fallback_detail="防止策略无限持仓",
    priority_items=["止损 -8%", "KDJ死叉", "持满30日"],
    exit_timing="次日开盘执行",
)

card_combo = render(
    "factor_combo_card.html",
    issue_num=16,
    card_title="加了 KDJ 之后\n真的更好？",
    year_headers=["2022", "2023", "2024"],
    rows=[
        {
            "label": "只用 MACD",
            "sublabel": "单因子基准",
            "is_highlight": False,
            "cells": [
                {"text": "+8%",  "positive": True},
                {"text": "+21%", "positive": True},
                {"text": "-12%", "positive": False},
            ],
        },
        {
            "label": "只用 KDJ",
            "sublabel": "单因子基准",
            "is_highlight": False,
            "cells": [
                {"text": "-3%",  "positive": False},
                {"text": "+15%", "positive": True},
                {"text": "-8%",  "positive": False},
            ],
        },
        {
            "label": "MACD + KDJ",
            "sublabel": "本期策略",
            "is_highlight": True,
            "cells": [
                {"text": "+22%", "positive": True},
                {"text": "+47%", "positive": True},
                {"text": "+6%",  "positive": True},
            ],
        },
    ],
    conclusion_text="双重确认过滤掉了约 60% 的假信号，<strong>2022–2024 三年全正收益</strong>，单因子做不到。",
)

card_metrics = render(
    "metrics_card.html",
    issue_num=16,
    card_title="这组数字\n说明了什么",
    year_headers=["2022", "2023", "2024"],
    metrics=[
        {
            "name": "年化收益",
            "threshold": "> 0%",
            "cells": [
                {"text": "+22%", "status": "good"},
                {"text": "+47%", "status": "good"},
                {"text": "+6%",  "status": "good"},
            ],
        },
        {
            "name": "最大回撤",
            "threshold": "< -15%",
            "cells": [
                {"text": "-18%", "status": "bad"},
                {"text": "-11%", "status": "good"},
                {"text": "-9%",  "status": "good"},
            ],
        },
        {
            "name": "Sharpe",
            "threshold": "> 1.0",
            "cells": [
                {"text": "0.8",  "status": "bad"},
                {"text": "1.6",  "status": "good"},
                {"text": "1.1",  "status": "good"},
            ],
        },
        {
            "name": "历史上涨比例",
            "threshold": "> 50%",
            "cells": [
                {"text": "52%", "status": "good"},
                {"text": "58%", "status": "good"},
                {"text": "51%", "status": "good"},
            ],
        },
    ],
    benchmark_note="达标基准：Sharpe > 1.0 · 最大回撤 < -15% · 年化收益 > 0%",
)


# ── 合并为单页预览 ────────────────────────────────────────────────────────────

def scope_css(html: str, prefix: str) -> str:
    """给每张卡的 <style> 加前缀，防止样式冲突。"""
    import re
    # 给 .card, body 等选择器加前缀
    def replace_selector(m):
        block = m.group(0)
        # 简单策略：把 .card { 换成 .{prefix} .card {
        block = re.sub(r'(?<!\w)(\.[\w-]+|body|html)', lambda s: f'.{prefix} {s.group(0)}', block)
        return block
    style_match = re.search(r'<style>(.*?)</style>', html, re.DOTALL)
    if not style_match:
        return html
    # 简化：直接在 body 内容外包一层 div
    body_match = re.search(r'<body>(.*?)</body>', html, re.DOTALL)
    if not body_match:
        return html
    inner = body_match.group(1)
    new_inner = f'<div class="{prefix}">{inner}</div>'
    return html.replace(body_match.group(0), f'<body>{new_inner}</body>')


cards_html = [
    ("entry_card",   card_entry),
    ("exit_card",    card_exit),
    ("combo_card",   card_combo),
    ("metrics_card", card_metrics),
]

combined = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>Phase 2 卡片预览</title>
<style>
  body { background: #E5E5EA; padding: 40px; display: flex; gap: 24px; flex-wrap: wrap; }
  .card-wrapper { box-shadow: 0 8px 30px rgba(0,0,0,0.12); border-radius: 4px; overflow: hidden; }
  .card-label-outer { text-align: center; font-family: monospace; font-size: 11px; color: #888; margin-bottom: 6px; }
</style>
</head>
<body>
"""

for name, html in cards_html:
    import re
    body_match = re.search(r'<body>(.*?)</body>', html, re.DOTALL)
    style_match = re.search(r'<style>(.*?)</style>', html, re.DOTALL)
    head_links = re.findall(r'<link[^>]+>', html)

    inner = body_match.group(1).strip() if body_match else ""
    style = style_match.group(1) if style_match else ""

    combined += f"""
  <div>
    <div class="card-label-outer">{name}</div>
    <div class="card-wrapper">
      {''.join(head_links)}
      <style>{style}</style>
      {inner}
    </div>
  </div>
"""

combined += "\n</body>\n</html>"

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_PATH.write_text(combined, encoding="utf-8")
print(f"✅ 预览已生成：{OUTPUT_PATH}")
print("   用浏览器打开查看 4 张卡片效果。")
