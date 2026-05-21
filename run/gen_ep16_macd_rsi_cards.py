"""生成 ep16 MACD+RSI 共振策略的 Phase 2 八卡 cards.html。

运行：
    cd /Users/zhouyiming/PycharmProjects/quant-a-shares
    python run/gen_ep16_macd_rsi_cards.py
"""
from __future__ import annotations
import json
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATE_DIR = Path(__file__).parent.parent / "content/xiaohongshu/templates"
OUTPUT_DIR   = Path(__file__).parent.parent / "output/ep16-macd_rsi"
OUTPUT_PATH  = OUTPUT_DIR / "cards.html"

env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=False)


def render(template_name: str, **ctx) -> str:
    return env.get_template(template_name).render(**ctx)


# ── 从已生成的 pipeline cards.html 中提取 NAV 图表数据 ───────────────────────────
def _extract_named_array(html: str, var_name: str) -> str:
    """按变量名动态定位 JS 数组：const {var_name} = [...]"""
    pattern = re.compile(rf"\bconst\s+{re.escape(var_name)}\s*=\s*\[")
    m = pattern.search(html)
    if not m:
        return "[]"
    bracket_pos = html.index("[", m.start())
    depth = 0
    for i, c in enumerate(html[bracket_pos:]):
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                return html[bracket_pos : bracket_pos + i + 1]
    return "[]"


# pipeline-generated cards.html 必须存在（先跑 cli.py --stage analyze 再跑此脚本）
_pipeline_cards = OUTPUT_DIR / "_pipeline_cards.html"
_current_cards  = OUTPUT_DIR / "cards.html"

# 优先读备份，否则读当前（首次运行时当前即 pipeline 生成版）
_src = _pipeline_cards if _pipeline_cards.exists() else _current_cards
_old_html = _src.read_text(encoding="utf-8") if _src.exists() else ""

nav_data_json        = _extract_named_array(_old_html, "data")
nav_labels_json      = _extract_named_array(_old_html, "labels")
nav_year_breaks_json = _extract_named_array(_old_html, "yearBreaks")
benchmark_nav_json   = _extract_named_array(_old_html, "benchmarkData")
comparison_nav_json  = _extract_named_array(_old_html, "comparisonData")


# ── 卡片数据 ─────────────────────────────────────────────────────────────────────

ISSUE_NUM = 16

# Card 1: 封面
card_cover = render(
    "cover_c.html",
    issue_num=ISSUE_NUM,
    cover_hook_lines=[
        {"text": "MACD+RSI", "accent": True,  "sm": False},
        {"text": "共振才买",   "accent": False, "sm": False},
        {"text": "3年数据说话", "accent": False, "sm": True},
    ],
    cover_context="经典双振荡组合，两个指标同时发出信号才买入",
    upcoming_1_emoji="📉",
    upcoming_1_name="均线多头+KDJ",
    upcoming_1_teaser="趋势+超卖，散户最爱组合",
    upcoming_2_emoji="🔄",
    upcoming_2_name="RSI+KDJ 双超卖",
    upcoming_2_teaser="双超卖叠加，最强抄底？",
)

# Card 2: 买入条件
card_entry = render(
    "entry_card.html",
    issue_num=ISSUE_NUM,
    entry_title="双重确认\n才能买入",
    factors=[
        {
            "icon": "📊",
            "name": "MACD 信号",
            "condition": "绿柱转红（动能回升）",
            "detail": "histogram（DIF−DEA）由负转正，当日收盘确认",
        },
        {
            "icon": "📉",
            "name": "RSI 低位",
            "condition": "RSI(14) < 35（超卖区）",
            "detail": "5 日共振窗口内两个信号同时触发",
        },
    ],
    joint_logic="5 日内 MACD 绿转红 + RSI(14)<35 同时触发",
    entry_timing="T+1 开盘买入",
    universe_desc="沪深主板 50–500亿",
)

# Card 3: 卖出条件
card_exit = render(
    "exit_card.html",
    issue_num=ISSUE_NUM,
    exit_title="两道防线\n分层出场",
    signal_exits=[],
    stop_loss_pct="-8%",
    stop_loss_detail="以收盘价对比买入成本计算",
    max_hold_days=10,
    fallback_detail="防止策略无限持仓",
    priority_items=["止损 -8%", "持满10日"],
    exit_timing="次日开盘执行",
)

# Card 4: 因子组合对比（三种 MACD+RSI 变体 vs 单因子基准）
# 单因子基准（已发布数据）：
#   MACD ep03：2022=-75%, 2023=-78%, 2024=-53%
#   RSI  ep11：2022=-32%, 2023=-67%, 2024=-66%
# 三种变体实测结果：
#   v1 绿转红+RSI<35（主策略）：2022=-45.6%, 2023=-69.5%, 2024=0.0%  | 2617笔
#   v2 水上金叉+RSI突破40（场景8）：2022=-19.2%, 2023=-12.1%, 2024=-19.9% | 495笔
#   v3 DIF穿零轴+RSI<30（场景7）：2022=-0.1%, 2023=-4.3%, 2024=-13.0%   | 67笔（不足）
card_combo = render(
    "factor_combo_card.html",
    issue_num=ISSUE_NUM,
    card_title="三种场景\n哪个最好？",
    year_headers=["2022", "2023", "2024"],
    rows=[
        {
            "label": "绿转红+RSI<35",
            "sublabel": "最常见版 · 2617笔",
            "is_highlight": False,
            "cells": [
                {"text": "-46%",  "positive": False},
                {"text": "-70%",  "positive": False},
                {"text": "0%",    "positive": False},
            ],
        },
        {
            "label": "水上金叉+RSI突破40",
            "sublabel": "场景8 · 495笔",
            "is_highlight": False,
            "cells": [
                {"text": "-19%",  "positive": False},
                {"text": "-12%",  "positive": False},
                {"text": "-20%",  "positive": False},
            ],
        },
        {
            "label": "DIF穿零轴+RSI<30",
            "sublabel": "场景7 · 仅67笔",
            "is_highlight": True,
            "cells": [
                {"text": "-0.1%", "positive": False},
                {"text": "-4%",   "positive": False},
                {"text": "-13%",  "positive": False},
            ],
        },
    ],
    conclusion_text=(
        "场景7 数字最好看，但 3 年只有 67 笔——统计上无意义。"
        "<strong>场景8 更精准，但三年全负；主策略信号最多，亏幅也最大。</strong>"
    ),
)

# Card 5: 数据卡（NAV 图表）
card_data = render(
    "data_card.html",
    issue_num=ISSUE_NUM,
    signal_type="MACD_RSI",
    strategy_name="MACD+RSI 共振策略",
    strategy_conditions="MACD绿转红 + RSI(14)<35，5日窗口共振",
    passed=False,
    year_1_label="2022 熊市",
    year_1_annual="-45.6%",
    year_1_wr="39%",
    year_1_bad=True,
    year_2_label="2023 震荡",
    year_2_annual="-69.5%",
    year_2_wr="38%",
    year_2_bad=True,
    year_3_label="2024 牛市",
    year_3_annual="0.0%",
    year_3_wr="22%",
    year_3_bad=True,
    avg_win_rate="33%",
    max_drawdown="-157%",
    sharpe="-0.0",
    trades_per_year="~872",
    nav_chart_title="策略净值曲线",
    nav_chart_subtitle="MACD绿转红+RSI<35 T+1买入 · -8%止损 · 10日兜底",
    nav_color="#30D158",
    nav_data_json=nav_data_json,
    nav_labels_json=nav_labels_json,
    nav_year_breaks_json=nav_year_breaks_json,
    benchmark_nav_json=benchmark_nav_json,
    comparison_nav_json=comparison_nav_json,
    comparison_label="ep03 普通金叉",
    data_source="BaoStock 全量A股日线 · 2022–2024",
    universe="沪深主板 · 万五手续费+印花税",
)

# Card 6: 指标有效性分析
card_metrics = render(
    "metrics_card.html",
    issue_num=ISSUE_NUM,
    card_title="这组数字\n说明了什么",
    year_headers=["2022", "2023", "2024"],
    metrics=[
        {
            "name": "年化收益",
            "threshold": "> 0%",
            "cells": [
                {"text": "-45.6%", "status": "bad"},
                {"text": "-69.5%", "status": "bad"},
                {"text": "0.0%",   "status": "bad"},
            ],
        },
        {
            "name": "最大回撤",
            "threshold": "< -20%",
            "cells": [
                {"text": "-49.6%",  "status": "bad"},
                {"text": "-81.5%",  "status": "bad"},
                {"text": "-157.2%", "status": "bad"},
            ],
        },
        {
            "name": "历史上涨比例",
            "threshold": "> 50%",
            "cells": [
                {"text": "39.4%", "status": "bad"},
                {"text": "38.1%", "status": "bad"},
                {"text": "22.0%", "status": "bad"},
            ],
        },
        {
            "name": "交易笔数",
            "threshold": "> 100",
            "cells": [
                {"text": "1018", "status": "good"},
                {"text": "1213", "status": "good"},
                {"text": "386",  "status": "good"},
            ],
        },
    ],
    benchmark_note="达标基准：年化>0% · 历史上涨比例>50% · 最大回撤<-20%",
)

# Card 7: 结论卡
card_insight = render(
    "insight_card.html",
    issue_num=ISSUE_NUM,
    insight_title="换个场景，<em>还是亏</em>",
    summary=(
        "测了三种 MACD+RSI 变体：常见版、场景8、场景7——"
        "<strong>信号越少越好看，但 67 笔根本不够下结论。</strong>"
    ),
    findings=[
        {
            "number": "3",
            "color": "orange",
            "label": "场景变体全部失败",
            "desc": "常见版/场景7/场景8，换哪个条件都没正收益",
        },
        {
            "number": "67",
            "color": "red",
            "label": "场景7最少信号数",
            "desc": "3年67笔，数字最好看，统计上完全无意义",
        },
        {
            "number": "495",
            "color": "red",
            "label": "场景8有效样本数",
            "desc": "信号更严格，三年依然-19%/-12%/-20%全负",
        },
    ],
    upcoming_1_emoji="📉",
    upcoming_1_name="均线多头+KDJ",
    upcoming_1_teaser="趋势+超卖，散户最爱组合",
    upcoming_2_emoji="🔄",
    upcoming_2_name="RSI+KDJ 双超卖",
    upcoming_2_teaser="双超卖叠加，最强抄底？",
)

# Card 8: 免责声明
card_disclaimer = render(
    "disclaimer_card.html",
    issue_num=ISSUE_NUM,
    upcoming_1_emoji="📉",
    upcoming_1_name="均线多头+KDJ",
    upcoming_1_teaser="趋势+超卖，散户最爱组合",
    upcoming_2_emoji="🔄",
    upcoming_2_name="RSI+KDJ 双超卖",
    upcoming_2_teaser="双超卖叠加，最强抄底？",
)


# ── 合并为单页（Playwright 截图用） ──────────────────────────────────────────────

def _extract_body_and_style(html: str) -> tuple[str, str, list[str]]:
    body_m = re.search(r"<body>(.*?)</body>", html, re.DOTALL)
    style_m = re.search(r"<style>(.*?)</style>", html, re.DOTALL)
    links = re.findall(r"<link[^>]+>", html)
    scripts = re.findall(r"<script[^>]*>.*?</script>", html, re.DOTALL)
    inner = body_m.group(1).strip() if body_m else ""
    style = style_m.group(1) if style_m else ""
    return inner, style, links + scripts


cards = [
    ("封面",     card_cover),
    ("买入条件", card_entry),
    ("卖出条件", card_exit),
    ("因子对比", card_combo),
    ("数据卡",   card_data),
    ("指标分析", card_metrics),
    ("结论卡",   card_insight),
    ("免责声明", card_disclaimer),
]

combined_parts = []
head_resources = set()

for label, html in cards:
    inner, style, resources = _extract_body_and_style(html)
    for r in resources:
        head_resources.add(r)
    combined_parts.append(f"""
  <!-- ===== {label} ===== -->
  <div class="card-wrapper">
    <style>{style}</style>
    {inner}
  </div>""")

combined = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
{''.join(sorted(head_resources))}
<style>
  body {{
    background: #E5E5EA;
    padding: 40px 20px;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 32px;
    font-family: "SF Pro Display","Inter",-apple-system,BlinkMacSystemFont,
                 "PingFang SC","Noto Sans SC","Microsoft YaHei",sans-serif;
  }}
  .card-wrapper {{
    box-shadow: 0 8px 30px rgba(0,0,0,0.12);
  }}
</style>
</head>
<body>
{''.join(combined_parts)}
</body>
</html>"""

OUTPUT_PATH.write_text(combined, encoding="utf-8")
print(f"✅ Phase 2 八卡生成完成：{OUTPUT_PATH}")
print("   正在截图...")

import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from run.screenshot_cards import screenshot_cards
screenshots_dir = str(OUTPUT_DIR / "screenshots")
screenshot_cards(str(OUTPUT_PATH), screenshots_dir)
print(f"✅ 截图完成：{screenshots_dir}/")
