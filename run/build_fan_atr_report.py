"""把 5 张专业分析图 + 汇总表整合成单页 HTML 研究报告。

图片 base64 嵌入，HTML 自包含，可直接发邮件或在浏览器打开。
"""
from __future__ import annotations

import base64
from pathlib import Path

import pandas as pd


ANALYSIS_DIR = Path("output/ep18-fan_atr/analysis")
OUT = ANALYSIS_DIR / "report.html"

FIGS = [
    ("01_exit_curve.png", "Fig 1 · 卖点诊断（核心）",
     "粉丝默认的 T+1 开盘卖出在均值和胜率上都是最差选择；T+1 收盘是唯一三年都站稳的卖点。"
     "T+5 之后均值看似抬升，但完全靠 2024 牛市贡献，2022 / 2023 普遍熄火。"),
    ("02_return_dist.png", "Fig 2 · 收益分布",
     "T+1 开盘：分布极尖锐，均值贴近 0；T+1 收盘：略向右偏移，均值 +0.28%；"
     "T+5 / T+10：肥尾扩散，标准差从 2.65% → 9.46%，**风险翻 3.5 倍但均值只增加 3 倍**——"
     "Sharpe 反而是 T+1 收盘最优雅（0.107）。"),
    ("03_pnl_accumulation.png", "Fig 3 · 平均收益累积过程",
     "T+1 收盘（橙）从 2022 末到 2024 末稳定向上累积，没有明显的环境依赖。"
     "T+5 / T+10（蓝 / 灰）2022-2023 横盘，2024-03 之后陡升 —— **这是 beta 不是 alpha**。"
     "T+1 开盘（红虚）3 年原地踏步。"),
    ("04_yearly_heatmap.png", "Fig 4 · 年度 × 卖点 矩阵",
     "色块直观看出：T+1 收盘是唯一三年都为正的卖点（+0.20% / +0.14% / +0.44%）。"
     "T+5 ~ T+10 在 2022 熊市要么收益接近 0、要么转负；2024 牛市冲到 +2% 一档。"
     "胜率上 2022 / 2023 长持有期都跌破 50%。"),
    ("05_market_regime.png", "Fig 5 · 大盘环境分层（反直觉）",
     "**大盘大涨日（>+1.5%）反而是策略最差环境**，胜率 30~40%。"
     "原因：弱势股在强势日被甩开，策略筛的是落难股，资金分化时落难股更弱。"
     "**震荡日（±0.5%）才是最佳环境** —— 没有强板块吸资金，弱股有反弹空间。"),
]

EXECUTIVE_SUMMARY = [
    ("粉丝默认卖点（T+1 开盘）= 0 alpha",
     "均值 +0.02%，胜率 43.5%，三年都没站上 50%。"),
    ("改卖点到 T+1 收盘 = 唯一能救",
     "均值 +0.28%，胜率 53.6%，三年都为正，Sharpe(trade) 0.107。"),
    ("T+5~T+10 看着好，全靠 2024 牛市",
     "2024 牛市贡献 +1.45% ~ +2.23%；2022 / 2023 均值 < 0.5%。"),
    ("大盘大涨日策略反而最差",
     "胜率仅 30~40%。震荡日反而最佳（+0.3% 均值、50%+ 胜率）。"),
]


def img_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def render_summary_table(df: pd.DataFrame) -> str:
    """渲染全体行汇总，按卖点升序。"""
    sub = df[df["年度"] == "全体"].copy()
    rows = []
    for _, r in sub.iterrows():
        is_default = r["卖点"] == "T+1 开盘"
        is_best = r["卖点"] == "T+1 收盘"
        tag = ""
        cls = ""
        if is_default:
            tag = '<span class="tag tag-bad">粉丝默认</span>'
            cls = " row-bad"
        elif is_best:
            tag = '<span class="tag tag-good">实操最优</span>'
            cls = " row-good"
        wr_cls = "pos" if r["胜率(%)"] >= 50 else "neg"
        mean_cls = "pos" if r["均值(%)"] > 0 else "neg"
        rows.append(f"""
        <tr class="data-row{cls}">
          <td class="label">{r['卖点']} {tag}</td>
          <td>{int(r['样本'])}</td>
          <td class="{mean_cls}">{r['均值(%)']:+.3f}%</td>
          <td>{r['中位数(%)']:+.3f}%</td>
          <td class="{wr_cls}">{r['胜率(%)']:.1f}%</td>
          <td>{r['标准差(%)']:.2f}%</td>
          <td>{r['Sharpe(trade)']:.3f}</td>
          <td>{r['P25(%)']:+.2f}%</td>
          <td>{r['P75(%)']:+.2f}%</td>
        </tr>
        """)
    return f"""
    <table class="summary">
      <thead>
        <tr>
          <th>卖点</th><th>样本</th><th>均值</th><th>中位数</th>
          <th>胜率</th><th>标准差</th><th>Sharpe</th><th>P25</th><th>P75</th>
        </tr>
      </thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    """


def render_yearly_table(df: pd.DataFrame) -> str:
    """T+1 收盘 vs T+1 开盘 的年度对比（聚焦最重要的反转）。"""
    sub = df[df["卖点"].isin(["T+1 开盘", "T+1 收盘"]) & (df["年度"] != "全体")].copy()
    pivot_mean = sub.pivot(index="卖点", columns="年度", values="均值(%)")
    pivot_wr = sub.pivot(index="卖点", columns="年度", values="胜率(%)")
    years = sorted(pivot_mean.columns)

    rows = []
    for kind, pivot, fmt in [("均值", pivot_mean, "{:+.3f}%"), ("胜率", pivot_wr, "{:.1f}%")]:
        for sell_point in ["T+1 开盘", "T+1 收盘"]:
            cells = []
            tag = "粉丝默认" if sell_point == "T+1 开盘" else "实操最优"
            cls = "tag-bad" if sell_point == "T+1 开盘" else "tag-good"
            for y in years:
                v = pivot.loc[sell_point, y]
                val_cls = ""
                if kind == "胜率":
                    val_cls = "pos" if v >= 50 else "neg"
                else:
                    val_cls = "pos" if v > 0 else "neg"
                cells.append(f'<td class="{val_cls}">{fmt.format(v)}</td>')
            rows.append(f"""
            <tr>
              <td class="label">{kind}</td>
              <td class="label">{sell_point} <span class="tag {cls}">{tag}</span></td>
              {''.join(cells)}
            </tr>
            """)

    return f"""
    <table class="yearly">
      <thead>
        <tr>
          <th></th><th>卖点</th>{''.join(f'<th>{y}</th>' for y in years)}
        </tr>
      </thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    """


def main() -> None:
    summary = pd.read_csv(ANALYSIS_DIR / "summary.csv")

    fig_blocks = []
    for fname, title, blurb in FIGS:
        b64 = img_b64(ANALYSIS_DIR / fname)
        fig_blocks.append(f"""
        <section class="fig-block">
          <h2>{title}</h2>
          <img src="data:image/png;base64,{b64}" alt="{title}">
          <p class="blurb">{blurb}</p>
        </section>
        """)

    exec_items = "".join(
        f'<li><strong>{title}</strong><span>{body}</span></li>'
        for title, body in EXECUTIVE_SUMMARY
    )

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>ATR 通道下影阴线策略 · 卖点研究报告</title>
<style>
  :root {{
    --c-text: #111;
    --c-muted: #6a6a6a;
    --c-border: #e1e1e3;
    --c-bg: #ffffff;
    --c-bg-soft: #f8f8fa;
    --c-good: #2E5BFF;
    --c-bad: #C0392B;
    --c-highlight: #FF6500;
    --c-pos: #1C7C3C;
    --c-neg: #C0392B;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC",
                 "STHeiti", "Microsoft YaHei", sans-serif;
    color: var(--c-text);
    background: var(--c-bg-soft);
    font-feature-settings: "tnum";
    line-height: 1.5;
  }}
  .container {{
    max-width: 920px; margin: 0 auto; padding: 32px 36px 60px;
    background: var(--c-bg);
    box-shadow: 0 2px 24px rgba(0,0,0,0.04);
  }}
  header {{ border-bottom: 2px solid var(--c-text); padding-bottom: 16px; margin-bottom: 24px; }}
  .eyebrow {{
    text-transform: uppercase; letter-spacing: 0.12em;
    font-size: 11px; font-weight: 700; color: var(--c-highlight);
    margin-bottom: 6px;
  }}
  h1 {{ font-size: 26px; margin: 0 0 6px 0; letter-spacing: -0.01em; }}
  .meta {{ color: var(--c-muted); font-size: 12.5px; }}
  .meta span + span::before {{ content: " · "; margin: 0 6px; opacity: 0.5; }}

  h2 {{
    font-size: 17px; margin: 0 0 12px 0;
    padding-bottom: 6px; border-bottom: 1px solid var(--c-border);
  }}
  h3 {{ font-size: 14px; margin: 24px 0 10px 0; color: var(--c-muted); font-weight: 700;
        text-transform: uppercase; letter-spacing: 0.08em; }}

  .exec {{
    background: linear-gradient(180deg, #fff6ef 0%, #fff 100%);
    border-left: 3px solid var(--c-highlight);
    padding: 16px 20px; margin: 18px 0 28px;
  }}
  .exec h3 {{ margin-top: 0; color: var(--c-highlight); }}
  .exec ol {{ margin: 0; padding-left: 18px; }}
  .exec li {{ margin-bottom: 8px; }}
  .exec li strong {{ display: block; font-size: 13.5px; }}
  .exec li span {{ color: var(--c-muted); font-size: 12.5px; }}

  .fig-block {{ margin: 28px 0 36px; }}
  .fig-block img {{ width: 100%; display: block; margin: 6px 0 10px;
                    border: 1px solid var(--c-border); border-radius: 2px; }}
  .blurb {{
    color: var(--c-text); font-size: 13px; margin: 0;
    background: var(--c-bg-soft); padding: 10px 12px; border-radius: 2px;
    border-left: 2px solid var(--c-border);
  }}
  .blurb strong {{ color: var(--c-highlight); }}

  table {{
    width: 100%; border-collapse: collapse; margin: 10px 0 16px;
    font-size: 12.5px; font-variant-numeric: tabular-nums;
  }}
  table th, table td {{
    padding: 6px 8px; text-align: right;
    border-bottom: 1px solid var(--c-border);
  }}
  table th {{
    text-align: right; background: var(--c-bg-soft);
    font-weight: 700; color: var(--c-muted);
    text-transform: uppercase; letter-spacing: 0.04em; font-size: 11px;
  }}
  table td.label, table th:first-child {{ text-align: left; }}
  .data-row.row-bad {{ background: #fff5f3; }}
  .data-row.row-good {{ background: #fff6ec; }}
  .pos {{ color: var(--c-pos); font-weight: 600; }}
  .neg {{ color: var(--c-neg); font-weight: 600; }}
  .tag {{
    display: inline-block; padding: 1px 7px; border-radius: 10px;
    font-size: 10px; font-weight: 700; margin-left: 6px;
    vertical-align: middle;
  }}
  .tag-bad {{ background: #fce0db; color: var(--c-bad); }}
  .tag-good {{ background: #ffe7d3; color: var(--c-highlight); }}

  footer {{
    margin-top: 36px; padding-top: 16px;
    border-top: 1px solid var(--c-border);
    color: var(--c-muted); font-size: 11px; text-align: center;
  }}

  .conclusion {{
    background: var(--c-bg-soft); padding: 18px 22px; margin: 32px 0;
    border-radius: 2px; border-left: 3px solid var(--c-text);
  }}
  .conclusion h3 {{ margin-top: 0; color: var(--c-text); }}
  .conclusion p {{ margin: 6px 0; font-size: 13.5px; }}
</style>
</head>
<body>
<div class="container">

  <header>
    <div class="eyebrow">Strategy Research · Reader Submission</div>
    <h1>ATR 通道下影阴线策略 · 卖点诊断</h1>
    <div class="meta">
      <span>样本 9,175 个信号</span>
      <span>2022 – 2024 全 A 股主板</span>
      <span>入场：T 日尾盘买入</span>
      <span>无止盈止损 · 万五费率</span>
    </div>
  </header>

  <section class="exec">
    <h3>Executive Summary · 核心 4 条结论</h3>
    <ol>{exec_items}</ol>
  </section>

  <h3>关键反转 · T+1 开盘 vs T+1 收盘 · 年度对比</h3>
  {render_yearly_table(summary)}

  <h3>全体卖点汇总</h3>
  {render_summary_table(summary)}

  {''.join(fig_blocks)}

  <section class="conclusion">
    <h3>结论 · 写给 ep18</h3>
    <p><strong>1. 粉丝原版策略并未真正失败 —— 是被卖点拖死。</strong>
       同样的入场规则，T+1 开盘卖出三年随机基准、T+1 收盘卖出胜率站上 53.6%，差 10 个百分点。</p>
    <p><strong>2. 长持有期的"高均值"是 2024 牛市的副产物。</strong>
       T+5 ~ T+10 看似收益更高，分解到年度后熊市熄火、震荡市平庸，本质是借了 beta。</p>
    <p><strong>3. 大盘环境分层揭示策略本质：弱势股做翻身。</strong>
       震荡日表现最佳，大涨日反而表现最差 —— 这条策略在分化日（资金跑向龙头）会被埋。</p>
    <p><strong>4. ep18 内容钩子建议</strong>：「粉丝最坚信的卖点，恰好是策略最大的敌人。」</p>
  </section>

  <footer>
    量化验证室 · ep18 · 粉丝投稿（凹树缩量回踩 同期）·
    数据：2022-01-04 至 2024-12-31 · trade-level 等权统计
  </footer>

</div>
</body>
</html>
"""

    OUT.write_text(html, encoding="utf-8")
    size_kb = OUT.stat().st_size / 1024
    print(f"✓ 报告已生成: {OUT.resolve()}")
    print(f"  文件大小: {size_kb:.1f} KB")


if __name__ == "__main__":
    main()
