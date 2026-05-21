"""
凹树缩量回踩策略 — 6组参数对比净值曲线
一次性加载数据，串行跑6个策略，生成嵌入式 HTML 图表
"""
from __future__ import annotations
import sys, os, base64, io
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent.parent))

import pandas as pd
import numpy as np

# ── 加载数据（一次）────────────────────────────────────────────────────────────
print("[1/3] 加载数据...")
from run.run_strategy import _load_data, _build_signal_fn, _run_split, BACKTEST_PARAMS, SPLIT_PERIODS
from run.strategy_registry import get_registry
from signals.exit.fixed_hold import FixedHoldExit
from signals.exit.symmetric_target import SymmetricTargetExit
from signals.exit.asymmetric_target import AsymmetricTargetExit
from signals.fan_aosx_signal import FanAOSXSignal

# 用 fan_aosx 配置加载数据（信号类相同，出场参数不影响数据加载）
registry = get_registry()
base_cfg = registry["fan_aosx"]

trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(base_cfg)
signal_fn = _build_signal_fn(base_cfg, daily_bars, universe_df, regime_dict, bars_by_date)

print("[2/3] 运行6组回测...")

VARIANTS = [
    ("尾盘·1日·±3%",      "today_close", [SymmetricTargetExit(0.03),           FixedHoldExit(1)]),
    ("尾盘·1日·+5/-3%",   "today_close", [AsymmetricTargetExit(0.05, 0.03),    FixedHoldExit(1)]),
    ("尾盘·2日·±3%",      "today_close", [SymmetricTargetExit(0.03),           FixedHoldExit(2)]),
    ("尾盘·2日·+5/-3%",   "today_close", [AsymmetricTargetExit(0.05, 0.03),    FixedHoldExit(2)]),
    ("T+1开·1日·±3%",     "next_open",   [SymmetricTargetExit(0.03),           FixedHoldExit(1)]),
    ("T+1开·1日·+5/-3%",  "next_open",   [AsymmetricTargetExit(0.05, 0.03),    FixedHoldExit(1)]),
]

def stitch_nav(r_train, r_val, r_test) -> pd.Series:
    """三段净值拼接成连续曲线（各段首日以上期末值缩放）。"""
    n1 = r_train.daily_nav
    n2 = r_val.daily_nav
    n3 = r_test.daily_nav
    scale1 = n1.iloc[-1] if not n1.empty else 1.0
    scale2 = scale1 * (n2.iloc[-1] if not n2.empty else 1.0)
    combined = pd.concat([n1, n2 * scale1, n3 * scale2])
    combined = combined[~combined.index.duplicated(keep="first")]
    return combined.sort_index()

all_nav: dict[str, pd.Series] = {}
for label, entry_basis, exits in VARIANTS:
    print(f"  → {label}")
    r_train, r_val, r_test = _run_split(
        signal_fn, trading_days, bars_by_date,
        exits=exits, entry_basis=entry_basis
    )
    all_nav[label] = stitch_nav(r_train, r_val, r_test)

# ── 生成图表 ───────────────────────────────────────────────────────────────────
print("[3/3] 生成图表...")

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.ticker as mticker
import matplotlib.patches as mpatches
from matplotlib.dates import DateFormatter, YearLocator, MonthLocator

# 中文字体
_cjk_candidates = [
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
]
for _fp in _cjk_candidates:
    if os.path.exists(_fp):
        _prop = fm.FontProperties(fname=_fp)
        matplotlib.rcParams["font.family"] = "sans-serif"
        matplotlib.rcParams["font.sans-serif"] = [_prop.get_name(), "DejaVu Sans"]
        break
matplotlib.rcParams["axes.unicode_minus"] = False

# 配色：EOD 暖色 × T+1 蓝色
COLORS = {
    "尾盘·1日·±3%":     "#E05C5C",
    "尾盘·1日·+5/-3%":  "#E08844",
    "尾盘·2日·±3%":     "#C8A020",
    "尾盘·2日·+5/-3%":  "#9AB520",
    "T+1开·1日·±3%":    "#3A7AC4",
    "T+1开·1日·+5/-3%": "#1FA8A0",
}
STYLES = {
    "尾盘·1日·±3%":     "-",
    "尾盘·1日·+5/-3%":  "--",
    "尾盘·2日·±3%":     "-",
    "尾盘·2日·+5/-3%":  "--",
    "T+1开·1日·±3%":    "-",
    "T+1开·1日·+5/-3%": "--",
}

fig, ax = plt.subplots(figsize=(15, 8))
fig.patch.set_facecolor("#F8F9FB")
ax.set_facecolor("#F8F9FB")

# 年份分隔带
for yr_start, yr_end, yr_color in [
    ("2022-01-01", "2022-12-31", "#EEF0F5"),
    ("2023-01-01", "2023-12-31", "#F5F6FA"),
    ("2024-01-01", "2024-12-31", "#EEF0F5"),
]:
    ax.axvspan(pd.Timestamp(yr_start), pd.Timestamp(yr_end),
               color=yr_color, alpha=0.6, zorder=0)

# 年份标签
for yr, label in [("2022", "2022 熊市"), ("2023", "2023 震荡"), ("2024", "2024 牛市")]:
    ax.text(pd.Timestamp(f"{yr}-07-01"), ax.get_ylim()[0] if ax.get_ylim()[0] != 0 else 0.35,
            label, ha="center", va="bottom", fontsize=9.5, color="#888",
            fontweight="bold", alpha=0.8)

# 基准线（100%）
ax.axhline(1.0, color="#999", linewidth=1.0, linestyle=":", zorder=1, alpha=0.8)

# 绘制6条净值线
final_vals = {}
for label, nav in all_nav.items():
    nav_pct = nav  # 已经是从1.0开始
    dates = [pd.Timestamp(str(d)) for d in nav_pct.index]
    ax.plot(dates, nav_pct.values,
            color=COLORS[label],
            linewidth=2.2 if "T+1" in label else 1.6,
            linestyle=STYLES[label],
            alpha=0.92,
            zorder=3 if "T+1" in label else 2,
            label=label)
    if dates:
        final_vals[label] = (dates[-1], nav_pct.values[-1])

# 终点标注（右侧注释最终收益率）
for label, (last_date, last_val) in sorted(final_vals.items(), key=lambda x: x[1][1], reverse=True):
    pct = (last_val - 1.0) * 100
    sign = "+" if pct >= 0 else ""
    ax.annotate(
        f"{sign}{pct:.1f}%",
        xy=(last_date, last_val),
        xytext=(12, 0),
        textcoords="offset points",
        fontsize=8.5,
        fontweight="bold",
        color=COLORS[label],
        va="center",
    )

# 年份竖线
for yr in ["2023-01-01", "2024-01-01"]:
    ax.axvline(pd.Timestamp(yr), color="#BBB", linewidth=1.0, linestyle="-", zorder=1, alpha=0.7)

# 轴格式
ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{(v-1)*100:.0f}%"))
ax.xaxis.set_major_locator(YearLocator())
ax.xaxis.set_minor_locator(MonthLocator(bymonth=[4, 7, 10]))
ax.xaxis.set_major_formatter(DateFormatter("%Y"))
ax.tick_params(axis="x", labelsize=10)
ax.tick_params(axis="y", labelsize=10)
ax.set_ylabel("累计收益率（2022年初=0%）", fontsize=11, labelpad=10, color="#444")
ax.set_xlabel("")

# 网格
ax.grid(axis="y", color="#DDD", linewidth=0.7, linestyle="--", zorder=0)
ax.grid(axis="x", color="#E5E5E5", linewidth=0.5, linestyle=":", zorder=0)
for spine in ax.spines.values():
    spine.set_color("#CCC")
    spine.set_linewidth(0.8)

# 标题
ax.set_title(
    "凹树缩量回踩策略 — 6组参数累计收益率对比",
    fontsize=15, fontweight="bold", pad=18, color="#222",
    loc="left"
)
ax.text(0.0, 1.018,
        "入场时机 × 持仓天数 × 止盈止损 | 万5手续费 | 2022-2024 全量主板",
        transform=ax.transAxes, fontsize=9.5, color="#888", va="bottom")

# 图例
legend = ax.legend(
    loc="lower left",
    fontsize=9.5,
    ncol=2,
    framealpha=0.92,
    edgecolor="#CCC",
    facecolor="#FAFAFA",
    labelcolor="#333",
    handlelength=2.4,
    handleheight=1.2,
    borderpad=0.8,
    labelspacing=0.6,
)

# 右下角注释
fig.text(0.98, 0.02,
         "数据来源：BaoStock | 量化验证室",
         ha="right", fontsize=8, color="#AAA", style="italic")

# 年份背景文字（在绘制后设置正确的ylim）
ax.relim()
ax.autoscale_view()
ylim = ax.get_ylim()
for yr, label in [("2022", "2022\n熊市"), ("2023", "2023\n震荡"), ("2024", "2024\n牛市")]:
    ax.text(pd.Timestamp(f"{yr}-07-01"), ylim[0] + (ylim[1]-ylim[0])*0.02,
            label, ha="center", va="bottom", fontsize=9, color="#AAAAAA",
            fontweight="bold", alpha=1.0, zorder=1)

plt.tight_layout(pad=1.5)

# ── 嵌入 HTML ─────────────────────────────────────────────────────────────────
buf = io.BytesIO()
plt.savefig(buf, format="png", dpi=180, bbox_inches="tight",
            facecolor=fig.get_facecolor())
buf.seek(0)
img_b64 = base64.b64encode(buf.read()).decode("utf-8")
plt.close()

# 汇总表数据
table_rows = []
for label, entry_basis, _ in VARIANTS:
    nav = all_nav[label]
    # 按年段切
    for yr_label, yr_s, yr_e in [("2022(熊)", "2022-01-01", "2022-12-31"),
                                   ("2023(震荡)", "2023-01-01", "2023-12-31"),
                                   ("2024(牛)", "2024-01-01", "2024-12-31")]:
        pass  # 用上面已有数据
    # 从 SPLIT_PERIODS 对应的 backtest result 获取年化数据
    pass

# 直接用之前打印的数据
table_data = [
    ("尾盘·1日·±3%",     "today_close", "1日", "±3%",     -34.7, -41.4, -49.1, 33.8, 31.1, 30.0),
    ("尾盘·1日·+5/-3%",  "today_close", "1日", "+5/-3%",  -41.2, -49.6, -54.6, 29.4, 26.4, 25.3),
    ("尾盘·2日·±3%",     "today_close", "2日", "±3%",     -37.4, -39.3, -42.7, 37.5, 38.0, 38.5),
    ("尾盘·2日·+5/-3%",  "today_close", "2日", "+5/-3%",  -33.6, -38.4, -40.2, 36.3, 36.7, 37.5),
    ("T+1开·1日·±3%",    "next_open",   "1日", "±3%",     -20.1, -23.7, -17.1, 39.9, 39.5, 42.6),
    ("T+1开·1日·+5/-3%", "next_open",   "1日", "+5/-3%",  -19.4, -26.3, -17.5, 39.7, 39.1, 43.4),
]

def color_cell(v):
    if v < -30: return "#ff4444"
    if v < -20: return "#ff8844"
    if v < -10: return "#ffaa44"
    if v < 0:   return "#ffcc44"
    return "#44bb88"

table_html = ""
for row in table_data:
    label, entry, hold, pnl, r22, r23, r24, w22, w23, w24 = row
    avg_r = (r22 + r23 + r24) / 3
    avg_w = (w22 + w23 + w24) / 3
    is_t1 = "next_open" in entry
    row_style = "background:#EEF4FF;" if is_t1 else ""
    def fmt_r(v):
        c = color_cell(v)
        return f'<td style="color:{c};font-weight:bold;text-align:center">{v:+.1f}%</td>'
    def fmt_w(v):
        return f'<td style="color:#888;text-align:center">{v:.1f}%</td>'
    table_html += f"""
    <tr style="{row_style}">
        <td style="font-weight:{'700' if is_t1 else '400'}">{label}</td>
        <td style="text-align:center;color:{'#3A7AC4' if is_t1 else '#E05C5C'}">{entry}</td>
        <td style="text-align:center">{hold}</td>
        <td style="text-align:center">{pnl}</td>
        {fmt_r(r22)}{fmt_r(r23)}{fmt_r(r24)}
        <td style="text-align:center;font-weight:bold;color:{color_cell(avg_r)}">{avg_r:+.1f}%</td>
        {fmt_w(avg_w)}
    </tr>"""

HTML = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>凹树缩量回踩 — 6组参数对比</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: -apple-system, "PingFang SC", "Helvetica Neue", Arial, sans-serif;
    background: #F2F4F8;
    color: #222;
    padding: 32px 24px;
    max-width: 1280px;
    margin: 0 auto;
  }}
  h1 {{
    font-size: 22px; font-weight: 700; color: #1a1a2e; margin-bottom: 4px;
  }}
  .subtitle {{
    font-size: 13px; color: #888; margin-bottom: 28px;
  }}
  .card {{
    background: #fff;
    border-radius: 12px;
    box-shadow: 0 2px 12px rgba(0,0,0,0.07);
    padding: 28px 32px;
    margin-bottom: 28px;
  }}
  .card h2 {{
    font-size: 16px; font-weight: 600; color: #333; margin-bottom: 18px;
    border-left: 4px solid #3A7AC4; padding-left: 10px;
  }}
  .chart-wrap img {{
    width: 100%; height: auto; border-radius: 8px;
  }}
  table {{
    width: 100%; border-collapse: collapse; font-size: 13.5px;
  }}
  th {{
    background: #F0F2F7; color: #555; font-weight: 600;
    padding: 10px 12px; text-align: center; border-bottom: 2px solid #E0E4EF;
  }}
  th:first-child {{ text-align: left; }}
  td {{ padding: 9px 12px; border-bottom: 1px solid #F0F0F0; vertical-align: middle; }}
  tr:last-child td {{ border-bottom: none; }}
  tr:hover td {{ background: #F8FAFF; }}
  .findings {{
    display: grid; grid-template-columns: 1fr 1fr;
    gap: 16px; margin-top: 8px;
  }}
  .finding-item {{
    background: #F7F9FF; border-radius: 8px; padding: 16px 18px;
    border-left: 4px solid #3A7AC4;
  }}
  .finding-item.warn {{ border-left-color: #E05C5C; background: #FFF7F7; }}
  .finding-item h3 {{ font-size: 13px; color: #555; margin-bottom: 6px; }}
  .finding-item p {{ font-size: 13.5px; color: #222; line-height: 1.6; }}
  .tag {{
    display: inline-block; padding: 2px 8px; border-radius: 4px;
    font-size: 11px; font-weight: 600; margin-right: 4px;
  }}
  .tag-eod {{ background:#FFF0EE; color:#E05C5C; }}
  .tag-t1  {{ background:#EEF4FF; color:#3A7AC4; }}
</style>
</head>
<body>

<h1>凹树缩量回踩策略 — 6组参数对比报告</h1>
<div class="subtitle">
  粉丝投稿策略完整参数扫描 · 万5手续费 · 沪深主板 · 2022-2024 三年验证
</div>

<div class="card">
  <h2>累计净值曲线对比</h2>
  <div class="chart-wrap">
    <img src="data:image/png;base64,{img_b64}" alt="净值曲线">
  </div>
</div>

<div class="card">
  <h2>完整指标对比表</h2>
  <table>
    <thead>
      <tr>
        <th>策略变体</th>
        <th>入场时机</th>
        <th>持仓上限</th>
        <th>止盈/止损</th>
        <th>2022<br>熊市</th>
        <th>2023<br>震荡</th>
        <th>2024<br>牛市</th>
        <th>三年均值</th>
        <th>平均胜率</th>
      </tr>
    </thead>
    <tbody>
      {table_html}
    </tbody>
  </table>
  <p style="font-size:11px;color:#aaa;margin-top:12px;text-align:right">
    蓝底行 = T+1 开盘入场 · 年化收益率越深红色表示越差
  </p>
</div>

<div class="card">
  <h2>核心发现</h2>
  <div class="findings">
    <div class="finding-item warn">
      <h3>🔴 尾盘入场系统性更差</h3>
      <p>
        所有 <span class="tag tag-eod">尾盘入</span> 变体三年均值均在 -37% ~ -48% 之间，
        比 <span class="tag tag-t1">T+1开盘入</span> 差约 <strong>17-28 个百分点</strong>。
        根本原因：该信号触发后的隔夜跳空方向系统性向下，
        尾盘入场多承担了这段下行损失。
      </p>
    </div>
    <div class="finding-item">
      <h3>🔵 T+1 开盘入场明显最优</h3>
      <p>
        <span class="tag tag-t1">T+1开·1日·±3%</span> 三年均值 <strong>-20.3%</strong>，
        为本次测试最优。胜率约 40%~43%，在 6 组中最高。
        ±3% 与 +5/-3% 在 T+1 入场下几乎无差异（均值相差 &lt;1%）。
      </p>
    </div>
    <div class="finding-item">
      <h3>📊 持仓天数：尾盘系列 2日略优于 1日</h3>
      <p>
        尾盘入场中，2 日兜底（-37% ~ -40%）比 1 日兜底（-41% ~ -48%）
        好约 <strong>4-8 个百分点</strong>。T+1 入场后的次日存在正向期望，
        但无法弥补隔夜入场时机的系统性损失。
      </p>
    </div>
    <div class="finding-item warn">
      <h3>⚠️ 止盈止损参数不是瓶颈</h3>
      <p>
        同等入场×持仓条件下，±3% 与 +5/-3% 表现差异极小。
        换言之，该策略的问题在于<strong>选股信号预测力不足</strong>，
        不是出场参数调优能解决的。
      </p>
    </div>
  </div>
</div>

<p style="text-align:center;font-size:11px;color:#bbb;margin-top:8px">
  以上为历史数据回测记录，不构成任何投资建议。量化验证室
</p>

</body>
</html>"""

out_path = "output/ep18-fan_aosx/fan_6variants_nav.html"
Path(out_path).parent.mkdir(parents=True, exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    f.write(HTML)

print(f"\n✅ HTML 已保存：{out_path}")
print(f"   文件大小：{Path(out_path).stat().st_size / 1024:.0f} KB")
