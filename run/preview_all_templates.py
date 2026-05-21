"""预览所有小红书卡片模板，用示例数据渲染，输出单 HTML 文件。
跑完会自动执行 lint 检查，有 error 时终端打印红色报告。

运行：
    cd /Users/zhouyiming/PycharmProjects/quant-a-shares
    python run/preview_all_templates.py
"""
from __future__ import annotations
import re
import sys
from pathlib import Path
from jinja2 import FileSystemLoader, Environment

sys.path.insert(0, str(Path(__file__).parent.parent))
from run.lint_templates import lint_all, print_report

TEMPLATE_DIR = Path(__file__).parent.parent / "content/xiaohongshu/templates"
OUTPUT_PATH  = Path(__file__).parent.parent / "output/preview_all_templates.html"

env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)

def render(tpl: str, **ctx) -> str:
    return env.get_template(tpl).render(**ctx)

# ─── 示例数据 ──────────────────────────────────────────────────────────────────

# 1. cover_c
card_cover_c = render("cover_c.html",
    issue_num=16,
    cover_hook_lines=[
        {"text": "突然发现", "accent": False, "sm": False},
        {"text": "MACD+KDJ", "accent": True,  "sm": False},
        {"text": "这么有用？", "accent": False, "sm": True},
    ],
    cover_context="测了3年数据，结果比我预想的更有意思",
)

# 2. cover_b
card_cover_b = render("cover_b.html",
    issue_num=16,
    strategy_1_name="MACD 死叉反向买入",
    strategy_1_result="年化 -34%",
    strategy_1_pass=False,
    strategy_2_name="MACD+KDJ 双因子",
    strategy_2_result="年化 +22%",
    strategy_2_pass=True,
)

# 3. explainer_card
card_explainer = render("explainer_card.html",
    explainer_title="KDJ 低位金叉是什么？",
    explainer_body="KDJ 是动量指标。K 线从低位上穿 D 线叫「金叉」，通常表示短期超卖后出现反弹动能。",
    chart_type="kdj",
    chart_label="KDJ 超卖金叉示意图",
)

# 4. data_card（strategy_card 的变量集，用 data_card.html 渲染）
card_data = render("data_card.html",
    issue_num=16,
    signal_type="KDJ+MACD",
    strategy_name="双因子共振策略",
    strategy_conditions="KDJ 低位金叉 + MACD 绿转红 · 5日窗口",
    year_1_label="2022 · 熊市",
    year_1_annual="+22%", year_1_wr="52%", year_1_bad=False,
    year_2_label="2023 · 震荡",
    year_2_annual="+47%", year_2_wr="58%", year_2_bad=False,
    year_3_label="2024 · 牛市",
    year_3_annual="+6%",  year_3_wr="51%", year_3_bad=False,
    avg_win_rate="54%", is_bad_wr=False,
    max_drawdown="-18%", is_bad_dd=True,
    sharpe="1.2",         is_bad_sharpe=False,
    trades_per_year="~80",
    nav_chart_title="2024 净值曲线",
    nav_chart_subtitle="初始净值 = 1.00",
    comparison_label="",
    data_source="BaoStock 全量A股 2022–2024",
    universe="沪深主板 50–500亿 · 排除科创/创业/ST",
    nav_data_json="[1.0,1.02,1.05,1.08,1.06,1.10,1.13,1.09,1.12,1.15,1.14,1.16]",
    nav_labels_json='["1月","","","","","","7月","","","","","12月"]',
    nav_color="#FF3B30",
    passed=False,
    insight="出场时机比入场更关键",
)

# 5. comparison_table_card
card_cmp = render("comparison_table_card.html",
    issue_num=16,
    card_title="水上 vs 水下\n出场时机对比",
    card_subtitle="同买入条件，4种出场时机",
    year_headers=["2022", "2023", "2024"],
    rows=[
        {"label": "当日开盘", "sublabel": "信号触发日开盘卖", "tag": "实盘做不到", "tag_class": "tag-below",
         "cells": [{"win_rate": "52%", "mean_ret": "+22%", "positive": True},
                   {"win_rate": "58%", "mean_ret": "+47%", "positive": True},
                   {"win_rate": "51%", "mean_ret": "+6%",  "positive": True}]},
        {"label": "次日开盘", "sublabel": "最常见实盘方式",   "tag": "可执行",    "tag_class": "tag-above",
         "cells": [{"win_rate": "48%", "mean_ret": "-38%", "positive": False},
                   {"win_rate": "44%", "mean_ret": "-36%", "positive": False},
                   {"win_rate": "40%", "mean_ret": "-84%", "positive": False}]},
        {"label": "次日收盘", "sublabel": "保守执行",         "tag": "可执行",    "tag_class": "tag-above",
         "cells": [{"win_rate": "46%", "mean_ret": "-40%", "positive": False},
                   {"win_rate": "43%", "mean_ret": "-32%", "positive": False},
                   {"win_rate": "38%", "mean_ret": "-94%", "positive": False}]},
    ],
    hold_days=30,
    conclusion_text="出场晚6小时，年化差了 <strong>60个百分点</strong>。",
)

# 6. insight_card
card_insight = render("insight_card.html",
    issue_num=16,
    insight_title="这组数据\n告诉我们什么",
    findings=[
        {"number": "1+1>2", "color": "orange", "label": "因子组合", "desc": "MACD+KDJ 同时触发，3年年化均为正，单因子各有一年亏损。"},
        {"number": "出场>入场", "color": "red",    "label": "核心结论", "desc": "同样的买入信号，出场时机差6小时，年化相差60个百分点。"},
        {"number": "T+1是坑", "color": "orange", "label": "制度影响", "desc": "当日开盘卖出在实盘里做不到，A股T+1制度让所有当日卖出信号天然滞后。"},
    ],
    summary="<strong>技术指标只是钥匙，何时用才是锁。</strong>出场逻辑比入场信号更值得研究。",
)

# 7. disclaimer_card
card_disclaimer = render("disclaimer_card.html",
    upcoming_1_emoji="📉",
    upcoming_1_name="MACD 死叉反向买",
    upcoming_1_teaser="反着操作会更好吗？测了你不一定猜得到",
    upcoming_2_emoji="📊",
    upcoming_2_name="均线+KDJ 多头",
    upcoming_2_teaser="多因子能不能在牛熊切换时保住收益",
)

# 8. strategy_card
card_strategy = render("strategy_card.html",
    issue_num=16,
    signal_type="KDJ+MACD",
    strategy_name="双因子共振策略",
    strategy_conditions="KDJ 低位金叉 + MACD 绿转红 · 5日窗口 · T+1开盘",
    passed=False,
    year_1_label="2022 · 训练集",
    year_1_annual="+22%", year_1_wr="52%", year_1_bad=False,
    year_2_label="2023 · 验证集",
    year_2_annual="+47%", year_2_wr="58%", year_2_bad=False,
    year_3_label="2024 · 测试集",
    year_3_annual="+6%",  year_3_wr="51%", year_3_bad=False,
    avg_win_rate="54%", is_bad_wr=False,
    max_drawdown="-18%", is_bad_dd=True,
    sharpe="1.2",         is_bad_sharpe=False,
    trades_per_year="~80",
    nav_data_json="[1.0,1.02,1.05,1.08,1.06,1.10,1.13,1.09,1.12,1.15,1.14,1.16]",
    nav_labels_json='["1月","","","","","","7月","","","","","12月"]',
    nav_color="#FF3B30",
    insight="出场时机比入场信号更关键——同样的 MACD+KDJ 信号，出场晚6小时年化差60个百分点。",
    data_source="BaoStock 全量A股 2022–2024",
    universe="沪深主板 50–500亿 · 万五双向+印花税+0.1%滑点",
)

# 9. multi_nav_card
card_multi_nav = render("multi_nav_card.html",
    issue_num=16,
    card_title="4种出场时机\n净值曲线对比",
    card_subtitle="同买入条件，2023年数据",
    series_json="[[1.0,1.05,1.12,1.20,1.35,1.47],[1.0,0.95,0.88,0.80,0.72,0.64],[1.0,0.94,0.85,0.78,0.70,0.60],[1.0,0.96,0.88,0.82,0.74,0.68]]",
    labels_json='["1月","3月","5月","7月","9月","12月"]',
    year_breaks_json="[]",
)

# 10. entry_card (new)
card_entry = render("entry_card.html",
    issue_num=16,
    entry_title="双重确认\n才能买入",
    factors=[
        {"icon": "📊", "name": "MACD 信号",
         "condition": "绿柱转红（动能回升）",
         "detail": "MACD histogram 由负转正，当日收盘确认"},
        {"icon": "📈", "name": "KDJ 金叉",
         "condition": "K<30 低位上穿 D",
         "detail": "5日共振窗口内两个信号同时触发"},
    ],
    joint_logic="5 日内 MACD 转红 + KDJ 低位金叉同时触发",
    entry_timing="T+1 开盘买入",
    universe_desc="沪深主板 50–500亿",
)

# 11. exit_card (new)
card_exit = render("exit_card.html",
    issue_num=16,
    exit_title="三道防线\n分层出场",
    signal_exits=[
        {"icon": "💀", "name": "KDJ 死叉",
         "detail": "K 线下穿 D 线，信号当日触发"},
    ],
    stop_loss_pct="-8%",
    stop_loss_detail="以收盘价对比买入成本计算",
    max_hold_days=30,
    fallback_detail="防止策略无限持仓",
    priority_items=["止损 -8%", "KDJ死叉", "持满30日"],
    exit_timing="次日开盘执行",
)

# 12. factor_combo_card (new)
card_combo = render("factor_combo_card.html",
    issue_num=16,
    card_title="加了 KDJ 之后\n真的更好？",
    year_headers=["2022", "2023", "2024"],
    rows=[
        {"label": "只用 MACD", "sublabel": "单因子基准", "is_highlight": False,
         "cells": [{"text": "+8%",  "positive": True},
                   {"text": "+21%", "positive": True},
                   {"text": "-12%", "positive": False}]},
        {"label": "只用 KDJ",  "sublabel": "单因子基准", "is_highlight": False,
         "cells": [{"text": "-3%",  "positive": False},
                   {"text": "+15%", "positive": True},
                   {"text": "-8%",  "positive": False}]},
        {"label": "MACD + KDJ", "sublabel": "本期策略",  "is_highlight": True,
         "cells": [{"text": "+22%", "positive": True},
                   {"text": "+47%", "positive": True},
                   {"text": "+6%",  "positive": True}]},
    ],
    conclusion_text="双重确认过滤约 60% 假信号，<strong>2022–2024 三年全正收益</strong>，单因子做不到。",
)

# 13. metrics_card (new)
card_metrics = render("metrics_card.html",
    issue_num=16,
    card_title="这组数字\n说明了什么",
    year_headers=["2022", "2023", "2024"],
    metrics=[
        {"name": "年化收益",     "threshold": "> 0%",
         "cells": [{"text": "+22%", "status": "good"},
                   {"text": "+47%", "status": "good"},
                   {"text": "+6%",  "status": "good"}]},
        {"name": "最大回撤",     "threshold": "< -15%",
         "cells": [{"text": "-18%", "status": "bad"},
                   {"text": "-11%", "status": "good"},
                   {"text": "-9%",  "status": "good"}]},
        {"name": "Sharpe",       "threshold": "> 1.0",
         "cells": [{"text": "0.8",  "status": "bad"},
                   {"text": "1.6",  "status": "good"},
                   {"text": "1.1",  "status": "good"}]},
        {"name": "历史上涨比例", "threshold": "> 50%",
         "cells": [{"text": "52%", "status": "good"},
                   {"text": "58%", "status": "good"},
                   {"text": "51%", "status": "good"}]},
    ],
    benchmark_note="达标基准：Sharpe > 1.0 · 最大回撤 < -15% · 年化收益 > 0%",
)

# ─── 合并为单页 ────────────────────────────────────────────────────────────────

SECTIONS = [
    ("Phase 1 — 封面类", [
        ("cover_c",    "封面C · 单策略问题钩子",  card_cover_c),
        ("cover_b",    "封面B · 双策略对比预告",  card_cover_b),
    ]),
    ("Phase 1 — 内容类", [
        ("explainer",  "扫盲卡 · 指标科普",       card_explainer),
        ("data_card",  "数据卡 · 旧版综合",        card_data),
        ("strategy",   "策略体检卡 · V1",          card_strategy),
        ("cmp_table",  "对比表格卡",               card_cmp),
        ("insight",    "结论卡 · Findings",        card_insight),
        ("disclaimer", "免责声明卡",               card_disclaimer),
        ("multi_nav",  "多曲线净值卡",             card_multi_nav),
    ]),
    ("Phase 2 — 新模板", [
        ("entry",      "买入条件卡 ✨",            card_entry),
        ("exit",       "卖出条件卡 ✨",            card_exit),
        ("combo",      "因子组合对比卡 ✨",         card_combo),
        ("metrics",    "指标有效性卡 ✨",           card_metrics),
    ]),
]

def extract_parts(html: str):
    """提取 <style>、<link>、<body> 内容。"""
    style   = (re.search(r'<style>(.*?)</style>', html, re.DOTALL) or type('', (), {'group': lambda *a: ''})()).group(1)
    links   = " ".join(re.findall(r'<link[^>]+>', html))
    body_m  = re.search(r'<body>(.*?)</body>', html, re.DOTALL)
    body    = body_m.group(1).strip() if body_m else html
    scripts = "\n".join(re.findall(r'<script[\s\S]*?</script>', html))
    return links, style, body, scripts

# 读入 tokens CSS 内容，内联注入到预览页
_tokens_css = (TEMPLATE_DIR / "_tokens.css").read_text(encoding="utf-8")

page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>全模板预览 · 量化验证室</title>
<style>
{_tokens_css}
</style>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: #D1D1D6;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
    padding: 40px 32px 80px;
  }}
  h1 {{
    font-size: 18px; font-weight: 800; color: #1D1D1F;
    margin-bottom: 32px; letter-spacing: -0.01em;
  }}
  h1 span {{ color: #FF6500; }}
  .section {{ margin-bottom: 48px; }}
  .section-title {{
    font-size: 11px; font-weight: 700; color: #8E8E93;
    letter-spacing: 0.1em; text-transform: uppercase;
    margin-bottom: 16px; padding-bottom: 8px;
    border-bottom: 1px solid rgba(0,0,0,0.1);
  }}
  .row {{ display: flex; gap: 20px; flex-wrap: wrap; }}
  .card-wrap {{ display: flex; flex-direction: column; gap: 6px; }}
  .card-label {{
    font-size: 10px; font-weight: 600; color: #6E6E73;
    font-family: monospace; letter-spacing: 0.04em;
  }}
  .card-shell {{
    box-shadow: 0 8px 32px rgba(0,0,0,0.15);
    overflow: hidden;
    border-radius: 2px;
    background: #fff;
    width: 390px;
  }}
</style>
</head>
<body>
<h1>量化验证室 · <span>全模板预览</span></h1>
"""

uid = 0
for section_title, cards in SECTIONS:
    page += f'<div class="section">\n<div class="section-title">{section_title}</div>\n<div class="row">\n'
    for slug, label, html in cards:
        links, style, body, scripts = extract_parts(html)
        scoped_id = f"scope_{uid}"
        uid += 1
        page += f"""
  <div class="card-wrap">
    <div class="card-label">{label}</div>
    <div class="card-shell" id="{scoped_id}">
      {links}
      <style>
        #{scoped_id} * {{ box-sizing: border-box; }}
        {style}
      </style>
      {body}
      {scripts}
    </div>
  </div>
"""
    page += "</div>\n</div>\n"

page += "\n</body>\n</html>"

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_PATH.write_text(page, encoding="utf-8")
print(f"✅ 全模板预览：{OUTPUT_PATH}")

# ── Lint 检查 ──────────────────────────────────────────────────────────────────
results = lint_all()
print_report(results)
