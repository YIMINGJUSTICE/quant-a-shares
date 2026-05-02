# run/ep08_generate_cards.py
"""
第8期｜节假日效应卡片生成

5张卡片：
  1. 封面     — 钩子："节假日效应实测 / 五一是例外"
  2. 扫盲卡   — 什么是节假日效应
  3. 排行榜卡 — 6个节假日节后5日收益横向条形图 + 三指数验证
  4. 五一详情卡 — 逐年数据表格
  5. 结论卡   — 核心发现 + 逻辑解释
  6. 免责声明

直接运行：python run/ep08_generate_cards.py
"""
from __future__ import annotations

import json
import platform
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from backtest.social_cards import _render, _combine_cards, generate_disclaimer_card
from run.screenshot_cards import screenshot_cards

OUTPUT_DIR = Path("output/ep08-holiday")
ISSUE_NUM  = 8

# ── 数据（从 ep08_holiday_effect.py 结果直接硬编码，保证卡片数据100%准确）────

# 节后5日均值收益（沪深300 / 上证综指 / 深证成指）
HOLIDAY_DATA = [
    # name,  csi300, sh,    sz,    consistent
    ("春节",  +1.41, +1.85, +2.26, True),
    ("国庆",  +0.91, +0.96, +0.49, True),
    ("端午",  +0.51, +0.59, +0.41, True),
    ("清明",  +0.06, +0.14, -0.25, False),
    ("中秋",  +0.03, -0.19, -0.73, False),
    ("五一",  -1.42, -1.37, -1.25, True),
]

# 五一逐年数据（沪深300，节前5日 / 节后5日）
MAY_DAY_YEARLY = [
    (2010, -3.84, -7.24),
    (2011, -3.25, -1.80),
    (2014, -1.64, +1.09),
    (2015, +0.19, -2.03),
    (2016, -0.57, -4.49),
    (2017, -0.78, -2.16),
    (2019, -2.63, -0.43),
    (2020, +2.16, +0.81),
    (2021, -0.23, -1.35),
    (2022, +0.07, -1.28),
    (2023, -0.09, -0.98),
    (2024, +2.80, +0.19),
]


# ── 封面 ──────────────────────────────────────────────────────────────────────

def render_cover() -> str:
    return _render("cover_c.html", {
        "issue_num": ISSUE_NUM,
        "cover_hook_lines": [
            {"text": "15年实测",     "accent": False, "sm": False},
            {"text": "节假日效应",   "accent": True,  "sm": False},
            {"text": "五一是例外",   "accent": False, "sm": True},
        ],
        "cover_context": "6个节假日 · 85次样本 · 三指数交叉验证 · 2010-2024",
    })


# ── 扫盲卡 ────────────────────────────────────────────────────────────────────

def render_explainer() -> str:
    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0;}
body{font-family:"SF Pro Display","Inter",-apple-system,"PingFang SC","Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased;}
.card{width:390px;height:520px;background:#fff;overflow:hidden;display:flex;flex-direction:column;}
.top-bar{height:4px;background:#FF6500;flex-shrink:0;}
.body{flex:1;display:flex;flex-direction:column;padding:20px 22px 16px;overflow:hidden;}
.tag{font-size:9px;font-weight:700;color:#FF6500;letter-spacing:.12em;text-transform:uppercase;background:#FFF3EC;border-radius:4px;padding:2px 7px;display:inline-block;margin-bottom:10px;}
.title{font-size:20px;font-weight:800;color:#1C1C1E;line-height:1.3;margin-bottom:14px;}
.title span{color:#FF6500;}
.section{margin-bottom:14px;}
.section-label{font-size:10px;font-weight:700;color:#8E8E93;letter-spacing:.08em;text-transform:uppercase;margin-bottom:6px;}
.def-box{background:#F2F2F7;border-radius:10px;padding:12px 14px;}
.def-text{font-size:13px;color:#3A3A3C;line-height:1.6;}
.flow{display:flex;align-items:center;gap:6px;margin-top:12px;}
.flow-item{flex:1;background:#FFF3EC;border-radius:8px;padding:8px;text-align:center;}
.flow-item .num{font-size:18px;font-weight:800;color:#FF6500;}
.flow-item .lbl{font-size:10px;color:#636366;margin-top:2px;}
.flow-arrow{font-size:14px;color:#C7C7CC;flex-shrink:0;}
.note{font-size:10px;color:#8E8E93;line-height:1.5;margin-top:10px;padding:8px 10px;background:#F9F9FB;border-radius:6px;border-left:2px solid #FF6500;}
.page-hint{margin-top:auto;padding-top:8px;display:flex;justify-content:space-between;align-items:center;}
.page-hint-text{font-size:9px;color:#C7C7CC;letter-spacing:.06em;}
</style></head><body>
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <span class="tag">EXPLAINER · 第②张</span>
    <div class="title">什么是<span>节假日效应</span>？</div>

    <div class="section">
      <div class="section-label">定义</div>
      <div class="def-box">
        <div class="def-text">
          股市在节假日前后，收益率是否存在系统性规律。<br>
          比如：节前资金是否倾向于建仓？节后是否倾向于卖出？
        </div>
      </div>
    </div>

    <div class="section">
      <div class="section-label">我们怎么测</div>
      <div class="flow">
        <div class="flow-item"><div class="num">15</div><div class="lbl">年数据</div></div>
        <div class="flow-arrow">→</div>
        <div class="flow-item"><div class="num">6</div><div class="lbl">个节假日</div></div>
        <div class="flow-arrow">→</div>
        <div class="flow-item"><div class="num">3</div><div class="lbl">个指数</div></div>
        <div class="flow-arrow">→</div>
        <div class="flow-item"><div class="num">85</div><div class="lbl">次样本</div></div>
      </div>
    </div>

    <div class="note">
      三指数（沪深300 / 上证综指 / 深证成指）方向一致，才认为结论有效。
      方向不一致 = 无效应，不强行下结论。
    </div>

    <div class="page-hint">
      <span class="page-hint-text">扫盲卡 · 第②张</span>
      <span class="page-hint-text">量化验证室 第8期</span>
    </div>
  </div>
</div>
</body></html>"""
    return html


# ── 排行榜卡（核心卡片）──────────────────────────────────────────────────────

def render_ranking_card() -> str:
    # 构建条形图数据
    bars_data = []
    for name, csi, sh, sz, consistent in HOLIDAY_DATA:
        color  = "#30D158" if csi < 0 else "#FF3B30"  # A股红涨绿跌
        border = "2px solid #30D158" if csi < 0 else "none"
        bars_data.append({
            "name": name, "csi": csi, "sh": sh, "sz": sz,
            "consistent": consistent, "color": color, "border": border,
        })

    # 最大绝对值用于归一化条形宽度
    max_abs = max(abs(d["csi"]) for d in bars_data)

    rows_html = ""
    for d in bars_data:
        bar_pct = abs(d["csi"]) / max_abs * 55  # 最宽55%
        sign    = "+" if d["csi"] >= 0 else ""
        val_str = f"{sign}{d['csi']:.1f}%"
        # 三指数一致性标记
        check = "✓" if d["consistent"] else "≈0"
        check_color = "#FF3B30" if d["consistent"] and d["csi"] > 0 else ("#30D158" if d["consistent"] and d["csi"] < 0 else "#8E8E93")  # A股红涨绿跌

        rows_html += f"""
        <div class="row {'highlight' if d['name']=='五一' else ''}">
          <div class="name">{d['name']}</div>
          <div class="bar-wrap">
            <div class="bar" style="width:{bar_pct:.1f}%;background:{d['color']};"></div>
          </div>
          <div class="val" style="color:{d['color']}">{val_str}</div>
          <div class="check" style="color:{check_color}">{check}</div>
        </div>"""

    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:"SF Pro Display","Inter",-apple-system,"PingFang SC","Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums;}}
.card{{width:390px;height:520px;background:#fff;overflow:hidden;display:flex;flex-direction:column;}}
.top-bar{{height:4px;background:#FF6500;flex-shrink:0;}}
.body{{flex:1;display:flex;flex-direction:column;padding:18px 22px 14px;overflow:hidden;}}
.tag{{font-size:9px;font-weight:700;color:#FF6500;letter-spacing:.12em;text-transform:uppercase;background:#FFF3EC;border-radius:4px;padding:2px 7px;display:inline-block;margin-bottom:8px;}}
.title{{font-size:17px;font-weight:800;color:#1C1C1E;line-height:1.3;margin-bottom:4px;}}
.title span{{color:#FF6500;}}
.subtitle{{font-size:10px;color:#8E8E93;margin-bottom:14px;}}
.col-header{{display:flex;align-items:center;margin-bottom:6px;padding:0 2px;}}
.col-header .h-name{{width:36px;font-size:9px;color:#C7C7CC;}}
.col-header .h-bar{{flex:1;font-size:9px;color:#C7C7CC;text-align:left;padding-left:4px;}}
.col-header .h-val{{width:44px;font-size:9px;color:#C7C7CC;text-align:right;}}
.col-header .h-check{{width:28px;font-size:9px;color:#C7C7CC;text-align:center;}}
.row{{display:flex;align-items:center;padding:6px 2px;border-radius:6px;margin-bottom:2px;}}
.row.highlight{{background:#FFF8F6;border:1px solid #FFE5DC;border-radius:8px;padding:7px 6px;}}
.name{{width:36px;font-size:13px;font-weight:700;color:#1C1C1E;}}
.bar-wrap{{flex:1;height:14px;background:#F2F2F7;border-radius:7px;overflow:hidden;margin:0 6px;}}
.bar{{height:100%;border-radius:7px;transition:width .3s;}}
.val{{width:44px;font-size:13px;font-weight:700;text-align:right;}}
.check{{width:28px;font-size:10px;font-weight:600;text-align:center;}}
.legend{{display:flex;gap:10px;margin-top:10px;padding:8px 10px;background:#F9F9FB;border-radius:8px;}}
.legend-item{{display:flex;align-items:center;gap:4px;font-size:10px;color:#636366;}}
.legend-dot{{width:8px;height:8px;border-radius:50%;}}
.page-hint{{margin-top:auto;padding-top:8px;display:flex;justify-content:space-between;align-items:center;}}
.page-hint-text{{font-size:9px;color:#C7C7CC;letter-spacing:.06em;}}
</style></head><body>
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <span class="tag">DATA · 第③张</span>
    <div class="title">节假日节后<span>5日收益</span>排行</div>
    <div class="subtitle">沪深300 · 2010-2024 · 15年均值 · 三指数交叉验证</div>

    <div class="col-header">
      <div class="h-name"></div>
      <div class="h-bar">节后5日累积收益</div>
      <div class="h-val">均值</div>
      <div class="h-check">一致?</div>
    </div>

    {rows_html}

    <div class="legend">
      <div class="legend-item"><div class="legend-dot" style="background:#FF3B30"></div>正效应（三指数一致）</div>
      <div class="legend-item"><div class="legend-dot" style="background:#30D158"></div>负效应（三指数一致）</div>
      <div class="legend-item"><div class="legend-dot" style="background:#8E8E93"></div>≈0无效应</div>
    </div>

    <div class="page-hint">
      <span class="page-hint-text">排行榜 · 第③张</span>
      <span class="page-hint-text">量化验证室 第8期</span>
    </div>
  </div>
</div>
</body></html>"""
    return html


# ── 出场时机卡（节后1日/3日/5日多窗口）──────────────────────────────────────

# 沪深300 各节日 节后1日/3日/5日 均值（from results.txt）
WINDOW_DATA = [
    # name,  d1,    d3,    d5,    consistent
    ("春节",  +0.68, +1.53, +1.41, True),
    ("国庆",  +0.20, +0.63, +0.91, True),
    ("端午",  +0.34, -0.22, +0.51, True),
    ("清明",  +0.26, +0.01, +0.06, False),
    ("中秋",  +0.01, +0.08, +0.03, False),
    ("五一",  -0.75, -1.97, -1.42, True),
]


def render_window_card() -> str:
    def fmt(v):
        color = "#FF3B30" if v > 0 else ("#30D158" if v < 0 else "#8E8E93")
        s = f"+{v:.2f}%" if v >= 0 else f"{v:.2f}%"
        return f'<td class="val" style="color:{color};font-weight:{"800" if abs(v)>1 else "600"}">{s}</td>'

    rows_html = ""
    for name, d1, d3, d5, consistent in WINDOW_DATA:
        is_labor = name == "五一"
        tr_class = "highlight" if is_labor else ""
        marker = "★" if is_labor else ""
        rows_html += f"""
        <tr class="{tr_class}">
          <td class="name">{name}{marker}</td>
          {fmt(d1)}{fmt(d3)}{fmt(d5)}
          <td class="cons">{"✓" if consistent else "≈0"}</td>
        </tr>"""

    # 五一逐日说明文字
    note_html = """
    <div class="note">
      <span class="note-icon">⚠</span>
      五一节后第3日亏损最深（-1.97%），此后略有回升——但胜率仍仅31%，<b>持股等反弹风险大于换股或空仓</b>。
    </div>"""

    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:"SF Pro Display","Inter",-apple-system,"PingFang SC","Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums;}}
.card{{width:390px;height:520px;background:#fff;overflow:hidden;display:flex;flex-direction:column;}}
.top-bar{{height:4px;background:#FF6500;flex-shrink:0;}}
.body{{flex:1;display:flex;flex-direction:column;padding:18px 22px 14px;overflow:hidden;}}
.tag{{font-size:9px;font-weight:700;color:#FF6500;letter-spacing:.12em;text-transform:uppercase;background:#FFF3EC;border-radius:4px;padding:2px 7px;display:inline-block;margin-bottom:8px;}}
.title{{font-size:17px;font-weight:800;color:#1C1C1E;margin-bottom:3px;}}
.title span{{color:#FF6500;}}
.subtitle{{font-size:10px;color:#8E8E93;margin-bottom:12px;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{font-size:9px;font-weight:700;color:#8E8E93;text-align:right;padding:5px 6px;border-bottom:1.5px solid #E5E5EA;letter-spacing:.06em;}}
th:first-child{{text-align:left;}}
th:last-child{{text-align:center;font-size:8px;}}
td{{padding:6px 6px;border-bottom:1px solid #F2F2F7;}}
td.name{{font-weight:700;color:#1C1C1E;font-size:13px;}}
td.val{{text-align:right;font-size:12px;}}
td.cons{{text-align:center;font-size:10px;color:#8E8E93;}}
tr.highlight td{{background:#FFF8F6;}}
tr.highlight td.name{{color:#FF6500;}}
.note{{margin-top:12px;font-size:11px;color:#3A3A3C;line-height:1.5;padding:10px 12px;background:#FFF3EC;border-radius:8px;border-left:3px solid #FF6500;}}
.note-icon{{margin-right:4px;}}
.page-hint{{margin-top:auto;padding-top:8px;display:flex;justify-content:space-between;}}
.page-hint-text{{font-size:9px;color:#C7C7CC;letter-spacing:.06em;}}
</style></head><body>
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <span class="tag">DATA · 第④张</span>
    <div class="title">想早点出场？<span>不同窗口收益</span>一览</div>
    <div class="subtitle">沪深300 · 2010-2024 · 节后累积均值（可任意一天离场）</div>

    <table>
      <thead>
        <tr>
          <th>节日</th>
          <th>节后1日</th>
          <th>节后3日</th>
          <th>节后5日</th>
          <th>一致?</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>

    {note_html}

    <div class="page-hint">
      <span class="page-hint-text">出场时机 · 第④张</span>
      <span class="page-hint-text">量化验证室 第8期</span>
    </div>
  </div>
</div>
</body></html>"""
    return html


# ── 五一逐年详情卡 ───────────────────────────────────────────────────────────

def render_mayday_detail() -> str:
    rows_html = ""
    for year, pre5, post5 in MAY_DAY_YEARLY:
        pre_color  = "#FF3B30" if pre5  >= 0 else "#30D158"  # A股红涨绿跌
        post_color = "#FF3B30" if post5 >= 0 else "#30D158"
        pre_str    = f"+{pre5:.1f}%" if pre5  >= 0 else f"{pre5:.1f}%"
        post_str   = f"+{post5:.1f}%" if post5 >= 0 else f"{post5:.1f}%"
        highlight  = "highlight" if post5 < -3 else ""
        rows_html += f"""
        <tr class="{highlight}">
          <td class="year">{year}</td>
          <td class="val" style="color:{pre_color}">{pre_str}</td>
          <td class="val" style="color:{post_color};font-weight:700">{post_str}</td>
          <td class="mark">{'↓↓' if post5 < -3 else ('↓' if post5 < 0 else '↑')}</td>
        </tr>"""

    # 统计
    n_down = sum(1 for _, _, p in MAY_DAY_YEARLY if p < 0)
    n_total = len(MAY_DAY_YEARLY)
    avg_post = sum(p for _, _, p in MAY_DAY_YEARLY) / n_total

    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{font-family:"SF Pro Display","Inter",-apple-system,"PingFang SC","Noto Sans SC",sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums;}}
.card{{width:390px;height:520px;background:#fff;overflow:hidden;display:flex;flex-direction:column;}}
.top-bar{{height:4px;background:#FF6500;flex-shrink:0;}}
.body{{flex:1;display:flex;flex-direction:column;padding:18px 22px 14px;overflow:hidden;}}
.tag{{font-size:9px;font-weight:700;color:#FF6500;letter-spacing:.12em;text-transform:uppercase;background:#FFF3EC;border-radius:4px;padding:2px 7px;display:inline-block;margin-bottom:8px;}}
.title{{font-size:17px;font-weight:800;color:#1C1C1E;margin-bottom:3px;}}
.title span{{color:#FF6500;}}
.subtitle{{font-size:10px;color:#8E8E93;margin-bottom:12px;}}
.stats{{display:flex;gap:8px;margin-bottom:12px;}}
.stat-box{{flex:1;background:#F9F9FB;border-radius:8px;padding:8px 10px;text-align:center;}}
.stat-box.red{{background:#FFF0EE;}}
.stat-num{{font-size:20px;font-weight:800;}}
.stat-num.neg{{color:#FF3B30;}}
.stat-lbl{{font-size:9px;color:#8E8E93;margin-top:2px;}}
table{{width:100%;border-collapse:collapse;font-size:12px;}}
th{{font-size:9px;font-weight:700;color:#8E8E93;text-align:left;padding:4px 6px;border-bottom:1px solid #F2F2F7;letter-spacing:.06em;text-transform:uppercase;}}
th:not(:first-child){{text-align:right;}}
td{{padding:5px 6px;border-bottom:1px solid #F9F9FB;}}
td.year{{font-weight:600;color:#3A3A3C;}}
td.val{{text-align:right;font-size:12px;}}
td.mark{{text-align:right;font-size:11px;color:#FF3B30;width:24px;}}
tr.highlight td{{background:#FFF8F6;}}
.page-hint{{margin-top:auto;padding-top:8px;display:flex;justify-content:space-between;}}
.page-hint-text{{font-size:9px;color:#C7C7CC;letter-spacing:.06em;}}
</style></head><body>
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <span class="tag">DETAIL · 第⑤张</span>
    <div class="title">五一节后表现<span>逐年验证</span></div>
    <div class="subtitle">沪深300 · 2010-2024 · 节前5日 vs 节后5日</div>

    <div class="stats">
      <div class="stat-box red">
        <div class="stat-num neg">{n_down}/{n_total}</div>
        <div class="stat-lbl">节后5日收跌次数</div>
      </div>
      <div class="stat-box red">
        <div class="stat-num neg">{avg_post:+.1f}%</div>
        <div class="stat-lbl">节后5日平均收益</div>
      </div>
      <div class="stat-box">
        <div class="stat-num" style="color:#8E8E93">{(n_total-n_down)}/{n_total}</div>
        <div class="stat-lbl">节后5日上涨次数</div>
      </div>
    </div>

    <table>
      <thead>
        <tr>
          <th>年份</th>
          <th>节前5日</th>
          <th>节后5日</th>
          <th></th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>

    <div class="page-hint">
      <span class="page-hint-text">五一详情 · 第⑤张</span>
      <span class="page-hint-text">量化验证室 第8期</span>
    </div>
  </div>
</div>
</body></html>"""
    return html


# ── 结论卡 ────────────────────────────────────────────────────────────────────

def render_insight() -> str:
    return _render("insight_card.html", {
        "issue_num":    ISSUE_NUM,
        "signal_type":  "节假日效应",
        "strategy_name": "A股节假日效应实测",
        "passed":       False,
        "insight_title": "节假日效应是真实的，但五一是例外",
        "summary":      "15年数据验证：春节/国庆/端午节后均有正效应，三指数一致。五一是唯一确认为负效应的节假日——节后5日均值-1.42%，胜率仅31%，12年中9年跌。",
        "findings": [
            {
                "color":  "red",
                "number": "①",
                "label": "五一节后最差",
                "desc":  "节后5日均值-1.42%，胜率31%，三指数全部一致确认为负效应。",
            },
            {
                "color":  "orange",
                "number": "②",
                "label": "春节效应最强",
                "desc":  "节后5日均值+1.41%～+2.26%，胜率67%～73%，三指数一致。",
            },
            {
                "color":  "orange",
                "number": "③",
                "label": "清明中秋无效应",
                "desc":  "三指数方向不一致，均值接近零，不存在统计意义上的节假日效应。",
            },
            {
                "color":  "amber",
                "number": "④",
                "label": "为什么五一跌？",
                "desc":  "五一恰逢年报季结束 + 机构季末调仓，节前炒预期、节后落地卖出。",
            },
        ],
    })


# ── 免责声明 ──────────────────────────────────────────────────────────────────

def render_disclaimer() -> str:
    return generate_disclaimer_card(
        upcoming_1_name="KDJ超卖金叉",
        upcoming_1_teaser="KDJ抄底信号真的有效吗？",
        upcoming_1_emoji="📊",
        upcoming_2_name="RSI超卖买入",
        upcoming_2_teaser="RSI<30就是买点？15年数据告诉你",
        upcoming_2_emoji="📉",
    )


# ── 主函数 ────────────────────────────────────────────────────────────────────

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("[卡片] 生成各张卡片HTML...")
    cover       = render_cover()
    explainer   = render_explainer()
    ranking     = render_ranking_card()
    window      = render_window_card()
    detail      = render_mayday_detail()
    insight     = render_insight()
    disclaimer  = render_disclaimer()

    labels = [
        "封面·第①张",
        "扫盲卡·第②张",
        "排行榜·第③张",
        "出场时机·第④张",
        "五一详情·第⑤张",
        "结论卡·第⑥张",
        "免责声明·第⑦张",
    ]

    cards_html = _combine_cards(
        [cover, explainer, ranking, window, detail, insight, disclaimer],
        labels=labels,
    )

    cards_path = str(OUTPUT_DIR / "cards.html")
    Path(cards_path).write_text(cards_html, encoding="utf-8")
    print(f"[卡片] HTML → {cards_path}")

    print("[截图] 开始截图...")
    shots = screenshot_cards(cards_path, str(OUTPUT_DIR / "screenshots"))
    print(f"[完成] {len(shots)} 张截图")

    if platform.system() == "Darwin" and shots:
        subprocess.run(["open"] + shots)


if __name__ == "__main__":
    # 需要先导入 generate_disclaimer_card
    from backtest.social_cards import generate_disclaimer_card
    main()
