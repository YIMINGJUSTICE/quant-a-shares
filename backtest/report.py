# backtest/report.py
"""
回测结果 HTML 报告生成器。

使用 Chart.js（CDN）渲染交互式图表，无需额外 Python 依赖。
生成单个自包含 HTML 文件，直接用浏览器打开即可。
"""
from __future__ import annotations

import json
import os
import webbrowser
from datetime import date
from pathlib import Path
from typing import List

import pandas as pd

from backtest import BacktestResult, TradeRecord


def generate_html_report(
    result: BacktestResult,
    output_path: str,
    title: str = "回测报告",
    auto_open: bool = True,
) -> str:
    """
    将 BacktestResult 渲染为自包含 HTML 报告。

    Args:
        result:      BacktestEngine.run() 返回的结果
        output_path: 输出 HTML 文件路径
        title:       报告标题（显示在浏览器标签页）
        auto_open:   生成后自动在默认浏览器打开

    Returns:
        输出文件的绝对路径
    """
    nav = result.daily_nav
    trades = result.trades
    metrics = result.metrics

    # ── 数据准备 ────────────────────────────────────────────────────────────
    nav_labels = [str(d.date() if hasattr(d, 'date') else d) for d in nav.index]
    nav_values = [round(float(v), 6) for v in nav.values]

    # 回撤序列：(nav - cummax) / cummax
    cummax = nav.cummax()
    drawdown = ((nav - cummax) / cummax * 100).round(4)
    dd_values = [round(float(v), 4) for v in drawdown.values]

    # 交易记录 → JSON
    trade_rows: List[dict] = []
    for t in trades:
        trade_rows.append({
            "buy_date":    str(t.buy_date),
            "code":        t.code,
            "signal":      t.signal_type,
            "buy_price":   round(t.buy_price, 4),
            "sell_date":   str(t.sell_date),
            "sell_price":  round(t.sell_price, 4),
            "hold_days":   (t.sell_date - t.buy_date).days,
            "pnl_pct":     round(t.pnl_ratio * 100, 2),
            "exit_reason": t.exit_reason,
        })

    # 信号分组统计
    by_signal_rows: List[dict] = []
    for sig, stats in sorted(result.by_signal.items()):
        by_signal_rows.append({
            "signal":      sig,
            "win_rate":    f"{stats.get('win_rate', 0):.1%}",
            "trade_count": int(stats.get("trade_count", 0)),
            "avg_pnl":     f"{stats.get('avg_pnl_ratio', 0)*100:.2f}%",
        })

    # 指标卡片数据
    cards = [
        ("总交易笔数",  len(trades),                       ""),
        ("胜率",        f"{metrics.get('win_rate',0):.1%}", _color(metrics.get('win_rate',0), good=0.55)),
        ("年化收益",    f"{metrics.get('annual_return',0):.1%}", _color(metrics.get('annual_return',0), good=0.1)),
        ("最大回撤",    f"{metrics.get('max_drawdown',0):.1%}", _color(-metrics.get('max_drawdown',0), good=-0.15)),
        ("夏普比率",    f"{metrics.get('sharpe_ratio',0):.2f}", _color(metrics.get('sharpe_ratio',0), good=1.0)),
        ("盈亏比",      f"{metrics.get('pnl_ratio',0):.3f}", _color(metrics.get('pnl_ratio',0), good=0.18)),
    ]

    html = _render_html(
        title=title,
        cards=cards,
        nav_labels=nav_labels,
        nav_values=nav_values,
        dd_values=dd_values,
        trade_rows=trade_rows,
        by_signal_rows=by_signal_rows,
    )

    out = Path(output_path).resolve()
    out.write_text(html, encoding="utf-8")

    if auto_open:
        webbrowser.open(out.as_uri())

    return str(out)


def _color(value: float, good: float) -> str:
    """根据值是否达到阈值返回颜色 class。"""
    if value >= good:
        return "good"
    return "bad"


def _render_html(
    title: str,
    cards: list,
    nav_labels: list,
    nav_values: list,
    dd_values: list,
    trade_rows: list,
    by_signal_rows: list,
) -> str:
    """渲染完整 HTML 字符串。"""

    cards_html = "\n".join(
        f'<div class="card"><div class="card-label">{label}</div>'
        f'<div class="card-value {cls}">{value}</div></div>'
        for label, value, cls in cards
    )

    trade_rows_html = "\n".join(
        f"""<tr class="{'win' if r['pnl_pct'] > 0 else 'loss'}">
          <td>{r['buy_date']}</td>
          <td>{r['code']}</td>
          <td>{r['signal']}</td>
          <td class="num">{r['buy_price']:.3f}</td>
          <td>{r['sell_date']}</td>
          <td class="num">{r['sell_price']:.3f}</td>
          <td class="num">{r['hold_days']}天</td>
          <td class="num {'pnl-pos' if r['pnl_pct'] > 0 else 'pnl-neg'}">{r['pnl_pct']:+.2f}%</td>
          <td>{_exit_label(r['exit_reason'])}</td>
        </tr>"""
        for r in trade_rows
    )

    by_signal_html = "\n".join(
        f'<tr><td>{r["signal"]}</td><td>{r["trade_count"]}</td>'
        f'<td>{r["win_rate"]}</td><td>{r["avg_pnl"]}</td></tr>'
        for r in by_signal_rows
    )

    nav_json    = json.dumps(nav_values)
    dd_json     = json.dumps(dd_values)
    labels_json = json.dumps(nav_labels)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
          background: #0f1117; color: #e0e0e0; padding: 24px; }}
  h1 {{ font-size: 22px; font-weight: 600; margin-bottom: 20px; color: #fff; }}
  h2 {{ font-size: 15px; font-weight: 600; color: #aaa; margin: 28px 0 12px; text-transform: uppercase; letter-spacing: 0.05em; }}

  /* 指标卡片 */
  .cards {{ display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 8px; }}
  .card {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 10px;
           padding: 16px 20px; min-width: 130px; flex: 1; }}
  .card-label {{ font-size: 12px; color: #888; margin-bottom: 6px; }}
  .card-value {{ font-size: 22px; font-weight: 700; color: #fff; }}
  .card-value.good {{ color: #4ade80; }}
  .card-value.bad  {{ color: #f87171; }}

  /* 图表区 */
  .chart-wrap {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 10px;
                 padding: 20px; margin-bottom: 16px; }}
  canvas {{ max-height: 280px; }}

  /* 信号分组 */
  .signal-table {{ width: auto; border-collapse: collapse; font-size: 13px; }}
  .signal-table th, .signal-table td {{ padding: 8px 16px; text-align: center; }}
  .signal-table th {{ color: #888; font-weight: 500; }}
  .signal-table td:first-child {{ font-weight: 600; color: #60a5fa; }}

  /* 交易记录表 */
  .trade-section {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 10px; padding: 20px; overflow-x: auto; }}
  table.trades {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  table.trades th {{ color: #888; font-weight: 500; padding: 8px 10px; border-bottom: 1px solid #2a2d3a; text-align: left; }}
  table.trades td {{ padding: 8px 10px; border-bottom: 1px solid #1e2130; }}
  table.trades tr:last-child td {{ border-bottom: none; }}
  table.trades tr.win  {{ }}
  table.trades tr.loss {{ opacity: 0.75; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .pnl-pos {{ color: #4ade80; font-weight: 600; }}
  .pnl-neg {{ color: #f87171; font-weight: 600; }}

  .section-wrap {{ background: #1a1d27; border: 1px solid #2a2d3a; border-radius: 10px; padding: 20px; margin-bottom: 16px; }}
</style>
</head>
<body>
<h1>📊 {title}</h1>

<h2>核心指标</h2>
<div class="cards">
{cards_html}
</div>

<h2>净值曲线 &amp; 回撤</h2>
<div class="chart-wrap">
  <canvas id="navChart"></canvas>
</div>
<div class="chart-wrap">
  <canvas id="ddChart"></canvas>
</div>

<h2>按信号类型</h2>
<div class="section-wrap">
<table class="signal-table">
  <thead><tr><th>信号</th><th>笔数</th><th>胜率</th><th>平均盈亏</th></tr></thead>
  <tbody>{by_signal_html}</tbody>
</table>
</div>

<h2>交易记录（共 {len(trade_rows)} 笔）</h2>
<div class="trade-section">
<table class="trades">
  <thead>
    <tr>
      <th>买入日</th><th>股票代码</th><th>信号</th><th class="num">买入价</th>
      <th>卖出日</th><th class="num">卖出价</th><th class="num">持仓</th>
      <th class="num">盈亏%</th><th>出场原因</th>
    </tr>
  </thead>
  <tbody>
{trade_rows_html}
  </tbody>
</table>
</div>

<script>
const labels = {labels_json};
const navData = {nav_json};
const ddData  = {dd_json};

// 净值曲线
new Chart(document.getElementById('navChart'), {{
  type: 'line',
  data: {{
    labels: labels,
    datasets: [{{
      label: '净值',
      data: navData,
      borderColor: '#60a5fa',
      backgroundColor: 'rgba(96,165,250,0.08)',
      borderWidth: 2,
      pointRadius: 0,
      fill: true,
      tension: 0.1,
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{
      legend: {{ labels: {{ color: '#aaa' }} }},
      tooltip: {{
        mode: 'index', intersect: false,
        callbacks: {{ label: ctx => '净值: ' + ctx.raw.toFixed(4) }}
      }}
    }},
    scales: {{
      x: {{ ticks: {{ color: '#666', maxTicksLimit: 10 }}, grid: {{ color: '#1e2130' }} }},
      y: {{ ticks: {{ color: '#aaa' }}, grid: {{ color: '#1e2130' }},
            title: {{ display: true, text: '净值', color: '#aaa' }} }}
    }}
  }}
}});

// 回撤曲线
new Chart(document.getElementById('ddChart'), {{
  type: 'line',
  data: {{
    labels: labels,
    datasets: [{{
      label: '回撤 %',
      data: ddData,
      borderColor: '#f87171',
      backgroundColor: 'rgba(248,113,113,0.12)',
      borderWidth: 2,
      pointRadius: 0,
      fill: true,
      tension: 0.1,
    }}]
  }},
  options: {{
    responsive: true,
    plugins: {{
      legend: {{ labels: {{ color: '#aaa' }} }},
      tooltip: {{
        mode: 'index', intersect: false,
        callbacks: {{ label: ctx => '回撤: ' + ctx.raw.toFixed(2) + '%' }}
      }}
    }},
    scales: {{
      x: {{ ticks: {{ color: '#666', maxTicksLimit: 10 }}, grid: {{ color: '#1e2130' }} }},
      y: {{ ticks: {{ color: '#aaa', callback: v => v + '%' }}, grid: {{ color: '#1e2130' }},
            title: {{ display: true, text: '回撤 %', color: '#aaa' }},
            max: 0 }}
    }}
  }}
}});
</script>
</body>
</html>
"""


def _exit_label(reason: str) -> str:
    labels = {
        "hard_exit":        "兜底清仓",
        "stop_loss":        "止损",
        "trailing":         "追踪止盈",
        "limit_down_exit":  "跌停出场",
    }
    return labels.get(reason, reason)
