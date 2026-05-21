"""凹树缩量回踩（FanAOSX）— 买入后5日前向收益事件研究图。

以 T+1 开盘价为基准买入，追踪随后5个交易日的累计收益（不设任何止盈止损），
直观展示信号前向 alpha 的形态和最优卖点。
"""
import sys
sys.path.insert(0, "/Users/zhouyiming/PycharmProjects/quant-a-shares")

import base64
import io
from datetime import date
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import matplotlib.gridspec as gridspec
import numpy as np

# ── 中文字体 ──────────────────────────────────────────────────────────────────
_cjk_path = "/System/Library/Fonts/STHeiti Medium.ttc"
try:
    _prop = fm.FontProperties(fname=_cjk_path)
    _cjk_name = _prop.get_name()
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = [_cjk_name, "DejaVu Sans"]
    matplotlib.rcParams["axes.unicode_minus"] = False
except Exception:
    pass

# ── 加载数据 ──────────────────────────────────────────────────────────────────
from run.strategy_registry import get_registry
from run.run_strategy import _load_data, _build_signal_fn

registry = get_registry()
cfg = registry["fan_aosx"]

print("正在加载数据...")
trading_days, universe_df, daily_bars, bars_by_date, regime_dict, szzz_bars = _load_data(cfg)
print(f"交易日数量：{len(trading_days)}")

print("正在构建信号函数...")
signal_fn = _build_signal_fn(cfg, daily_bars, universe_df, regime_dict, bars_by_date)

# ── 扫描所有信号，收集前向收益 ────────────────────────────────────────────────
print("正在扫描信号并计算前向收益...")
MAX_DAYS = 5
TARGET_YEARS = {"2022", "2023", "2024"}

day_index = {d: i for i, d in enumerate(trading_days)}

def _bar(day: date, code: str):
    """取 bars_by_date 中某日某股的价格行，返回 None 表示无数据。"""
    df = bars_by_date.get(day.strftime("%Y-%m-%d"))
    if df is None or code not in df.index:
        return None
    row = df.loc[code]
    return row

all_fwd = []  # [{"year": "2022", "returns": [r1, r2, r3, r4, r5]}]

for day in trading_days:
    if str(day.year) not in TARGET_YEARS:
        continue

    sigs = signal_fn(day)
    if not sigs:
        continue

    idx = day_index[day]
    if idx + MAX_DAYS + 1 >= len(trading_days):
        continue

    for sig in sigs:
        code = sig.code

        # 入场：T+1 开盘
        entry_day = trading_days[idx + 1]
        entry_row = _bar(entry_day, code)
        if entry_row is None:
            continue
        try:
            entry_price = float(entry_row["open"])
            if entry_price <= 0:
                continue
        except (TypeError, KeyError, ValueError):
            continue

        # 第 1-5 日收盘价 → 累计收益率
        rets = []
        valid = True
        for d in range(1, MAX_DAYS + 1):
            future_day = trading_days[idx + 1 + d]
            future_row = _bar(future_day, code)
            if future_row is None:
                valid = False
                break
            try:
                close = float(future_row["close"])
                rets.append((close / entry_price - 1) * 100)
            except (TypeError, KeyError, ValueError):
                valid = False
                break

        if valid and len(rets) == MAX_DAYS:
            all_fwd.append({"year": str(day.year), "returns": rets})

print(f"有效信号总计：{len(all_fwd)}")
for yr in ("2022", "2023", "2024"):
    n = sum(1 for r in all_fwd if r["year"] == yr)
    print(f"  {yr}: {n}")

# ── 计算统计量 ────────────────────────────────────────────────────────────────
def compute_stats(records):
    if not records:
        return None
    arr = np.array([r["returns"] for r in records])
    n = len(arr)
    return {
        "n": n,
        "mean": arr.mean(axis=0),
        "std": arr.std(axis=0),
        "sem": arr.std(axis=0) / np.sqrt(n),
        "p25": np.percentile(arr, 25, axis=0),
        "p75": np.percentile(arr, 75, axis=0),
        "win_rate": (arr > 0).mean(axis=0) * 100,
        "arr": arr,
    }

stat_all = compute_stats(all_fwd)
stat_yr = {yr: compute_stats([r for r in all_fwd if r["year"] == yr])
           for yr in ("2022", "2023", "2024")}

if stat_all is None:
    print("无有效数据，退出")
    sys.exit(1)

# ── 绘图 ──────────────────────────────────────────────────────────────────────
DAYS = np.arange(1, MAX_DAYS + 1)
X0 = np.concatenate([[0], DAYS])  # 0 = 买入日（收益=0）

YEAR_CFG = {
    "2022": {"color": "#e05c5c", "label": "2022 熊市", "marker": "s"},
    "2023": {"color": "#d4a020", "label": "2023 震荡", "marker": "^"},
    "2024": {"color": "#4472c4", "label": "2024 牛市", "marker": "D"},
}

fig = plt.figure(figsize=(16, 11))
gs = gridspec.GridSpec(2, 3, figure=fig,
                       hspace=0.48, wspace=0.38,
                       height_ratios=[1.7, 1])

ax_main = fig.add_subplot(gs[0, :])
ax_wr   = fig.add_subplot(gs[1, 0:2])
ax_dist = fig.add_subplot(gs[1, 2])

fig.suptitle(
    "凹树缩量回踩（FanAOSX）— 买入后5日前向收益分析",
    fontsize=14, fontweight="bold", y=0.995,
)

# ── 主图：平均累计收益曲线 ────────────────────────────────────────────────────
mean0 = np.concatenate([[0.0], stat_all["mean"]])
p25_0 = np.concatenate([[0.0], stat_all["p25"]])
p75_0 = np.concatenate([[0.0], stat_all["p75"]])

ax_main.fill_between(X0, p25_0, p75_0,
                     alpha=0.10, color="#555", label="_nolegend_")
ax_main.plot(X0, mean0, "k-o", linewidth=2.5, markersize=7, zorder=6,
             label=f"全体均值（n={stat_all['n']}）")

# 数值标注（全体）
for x, y in zip(DAYS, stat_all["mean"]):
    offset = 9 if y >= 0 else -16
    ax_main.annotate(f"{y:+.2f}%", xy=(x, y),
                     xytext=(0, offset), textcoords="offset points",
                     ha="center", fontsize=9.5, fontweight="bold", color="#222")

# 分年曲线
for yr, yc in YEAR_CFG.items():
    s = stat_yr[yr]
    if s is None:
        continue
    y_line = np.concatenate([[0.0], s["mean"]])
    ax_main.plot(X0, y_line,
                 color=yc["color"], linewidth=1.8, markersize=5.5,
                 marker=yc["marker"], linestyle="--", alpha=0.85,
                 label=f"{yc['label']}（n={s['n']}）")

ax_main.axhline(0, color="#666", linewidth=1.1, linestyle="-", alpha=0.45)
ax_main.set_xticks(X0)
ax_main.set_xticklabels(
    ["买入日\n(T+1 开)", "第1日\n(T+1 收)", "第2日\n(T+2 收)",
     "第3日\n(T+3 收)", "第4日\n(T+4 收)", "第5日\n(T+5 收)"],
    fontsize=9.5,
)
ax_main.set_ylabel("平均累计收益率 (%)", fontsize=11)
ax_main.set_title(
    "T+1 开盘价买入 · 无止盈止损 · 持有 N 日后的平均累计收益",
    fontsize=10.5, pad=8,
)
ax_main.legend(loc="upper left", fontsize=9.5, framealpha=0.92, ncol=2)
ax_main.grid(axis="y", alpha=0.28, linestyle=":")
ax_main.spines["top"].set_visible(False)
ax_main.spines["right"].set_visible(False)

# ── 胜率图 ────────────────────────────────────────────────────────────────────
BAR_W = 0.22
offsets = [-1, 0, 1]
for i, (yr, yc) in enumerate(YEAR_CFG.items()):
    s = stat_yr[yr]
    if s is None:
        continue
    ax_wr.bar(DAYS + offsets[i] * BAR_W, s["win_rate"], BAR_W,
              color=yc["color"], alpha=0.78, label=yc["label"])

ax_wr.plot(DAYS, stat_all["win_rate"], "k-o", linewidth=2, markersize=5.5,
           label=f"全体（n={stat_all['n']}）", zorder=5)

for x, y in zip(DAYS, stat_all["win_rate"]):
    ax_wr.annotate(f"{y:.0f}%", xy=(x, y), xytext=(0, 7),
                   textcoords="offset points", ha="center", fontsize=9)

ax_wr.axhline(50, color="#c00", linewidth=1.1, linestyle="--", alpha=0.55,
              label="50% 基准线")
ax_wr.set_xticks(DAYS)
ax_wr.set_xticklabels([f"第{d}日" for d in DAYS], fontsize=9.5)
ax_wr.set_ylabel("上涨概率 (%)", fontsize=10)
ax_wr.set_ylim(0, 82)
ax_wr.set_title("各持有天数上涨概率（胜率）", fontsize=10.5, pad=8)
ax_wr.legend(fontsize=8.5, framealpha=0.92, ncol=2)
ax_wr.grid(axis="y", alpha=0.28, linestyle=":")
ax_wr.spines["top"].set_visible(False)
ax_wr.spines["right"].set_visible(False)

# ── 第5日收益分布 ─────────────────────────────────────────────────────────────
d5_all = stat_all["arr"][:, 4]
mean_d5 = float(d5_all.mean())
pos_pct = float((d5_all > 0).mean() * 100)

ax_dist.hist(d5_all, bins=40, color="#4472c4", alpha=0.72,
             edgecolor="white", linewidth=0.5)
ax_dist.axvline(0, color="#e05c5c", linewidth=1.6, linestyle="--", label="0% 基准")
ax_dist.axvline(mean_d5, color="#222", linewidth=2.0, linestyle="-",
                label=f"均值 {mean_d5:+.2f}%")
ax_dist.set_xlabel("第5日累计收益率 (%)", fontsize=10)
ax_dist.set_ylabel("频次", fontsize=10)
ax_dist.set_title(f"第5日收益分布（n={len(d5_all)}）", fontsize=10.5, pad=8)
ax_dist.legend(fontsize=9, framealpha=0.92)
ax_dist.grid(axis="y", alpha=0.28, linestyle=":")
ax_dist.spines["top"].set_visible(False)
ax_dist.spines["right"].set_visible(False)

# 底部注释
d1m, d5m = stat_all["mean"][0], stat_all["mean"][4]
d1wr, d5wr = stat_all["win_rate"][0], stat_all["win_rate"][4]
best_day = int(np.argmax(stat_all["mean"])) + 1
best_ret = float(stat_all["mean"][best_day - 1])

note = (
    f"数据说明：以 T+1 开盘价买入，追踪5个交易日累计收益（无任何止盈止损干预）。\n"
    f"第1日均值 {d1m:+.2f}%（上涨概率 {d1wr:.0f}%）｜第5日均值 {d5m:+.2f}%（上涨概率 {d5wr:.0f}%）｜"
    f"理论最优卖点：第{best_day}日（均值 {best_ret:+.2f}%）｜灰色带 = 25th–75th 分位区间"
)
fig.text(0.5, -0.01, note, ha="center", fontsize=9.5, color="#555",
         bbox=dict(boxstyle="round,pad=0.4",
                   facecolor="#f8f8f8", alpha=0.92, edgecolor="#ddd"))

plt.tight_layout(rect=[0, 0.04, 1, 0.975])

# ── 输出 HTML ─────────────────────────────────────────────────────────────────
buf = io.BytesIO()
plt.savefig(buf, dpi=150, bbox_inches="tight", facecolor="white")
buf.seek(0)
img_b64 = base64.b64encode(buf.read()).decode()
plt.close()

# 统计表行
HEADERS = ["持有天数", "均值", "标准差", "上涨概率", "25%分位", "75%分位",
           "2022均值", "2023均值", "2024均值"]

table_rows = ""
for d_i, d_label in enumerate([f"第{d}日" for d in DAYS]):
    mv = stat_all["mean"][d_i]
    wr = stat_all["win_rate"][d_i]
    sd = stat_all["std"][d_i]
    p25 = stat_all["p25"][d_i]
    p75 = stat_all["p75"][d_i]
    y22 = stat_yr["2022"]["mean"][d_i] if stat_yr["2022"] else float("nan")
    y23 = stat_yr["2023"]["mean"][d_i] if stat_yr["2023"] else float("nan")
    y24 = stat_yr["2024"]["mean"][d_i] if stat_yr["2024"] else float("nan")
    bg = "#fff0f0" if mv < 0 else "#f0fff4"

    def _fmt(v: float) -> str:
        color = "#cc0000" if v < 0 else "#006600"
        return f'<span style="color:{color};font-weight:bold">{v:+.2f}%</span>'

    table_rows += f"""
    <tr style="background:{bg}">
      <td style="font-weight:bold">{d_label}</td>
      <td>{_fmt(mv)}</td>
      <td>{sd:.2f}%</td>
      <td style="color:{'#cc0000' if wr < 50 else '#006600'};font-weight:bold">{wr:.1f}%</td>
      <td>{p25:+.2f}%</td>
      <td>{p75:+.2f}%</td>
      <td>{_fmt(y22)}</td>
      <td>{_fmt(y23)}</td>
      <td>{_fmt(y24)}</td>
    </tr>"""

html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>凹树缩量回踩 — 5日前向收益分析</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: "PingFang SC","Microsoft YaHei",sans-serif;
         background: #f0f2f5; padding: 24px; }}
  .card {{ max-width: 1200px; margin: 0 auto; background: #fff;
           border-radius: 14px; padding: 32px;
           box-shadow: 0 4px 20px rgba(0,0,0,0.08); }}
  h1 {{ font-size: 22px; color: #1a1a2e; margin-bottom: 4px; }}
  .sub {{ color: #888; font-size: 13px; margin-bottom: 22px; }}
  img {{ width: 100%; border-radius: 10px; border: 1px solid #eee; }}
  h2 {{ font-size: 16px; color: #333; margin: 28px 0 12px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  thead th {{ background: #2c3e50; color: #fff; padding: 11px 14px;
              text-align: center; white-space: nowrap; }}
  tbody td {{ padding: 10px 14px; text-align: center;
              border-bottom: 1px solid #eee; white-space: nowrap; }}
  tbody tr:hover {{ filter: brightness(0.97); }}
  .insight {{ background: #fffbec; border-left: 4px solid #f5a623;
              padding: 14px 18px; margin-top: 24px; border-radius: 6px;
              font-size: 13.5px; color: #555; line-height: 1.7; }}
  .insight strong {{ color: #333; }}
</style>
</head>
<body>
<div class="card">
  <h1>凹树缩量回踩（FanAOSX）— 买入后5日前向收益分析</h1>
  <p class="sub">
    T+1 开盘价买入 · 无止盈止损 · 追踪5个交易日自然收益变化 · 数据区间：2022–2024
  </p>
  <img src="data:image/png;base64,{img_b64}" alt="前向收益图">

  <h2>详细统计表（n={stat_all['n']} 个信号，覆盖 2022–2024）</h2>
  <table>
    <thead>
      <tr>{"".join(f"<th>{h}</th>" for h in HEADERS)}</tr>
    </thead>
    <tbody>{table_rows}</tbody>
  </table>

  <div class="insight">
    <strong>如何解读这张图：</strong><br>
    • 以 T+1 开盘价为 0 基准，追踪持有1–5个交易日后的平均累计收益。<br>
    • 若某天均值最高，理论上就是平均意义上的最优卖点。<br>
    • 胜率低于 50% 代表超过一半的信号在该天仍亏损。<br>
    • 灰色置信带为 25th–75th 分位区间，越宽说明个股之间差异越大，统计均值的代表性越低。<br>
    • <strong>理论最优卖点：第 {best_day} 日（三年平均 {best_ret:+.2f}%）。</strong>
  </div>
</div>
</body>
</html>"""

out_dir = Path("output/ep18-fan_aosx")
out_dir.mkdir(parents=True, exist_ok=True)
out_path = out_dir / "fan_forward_return.html"
out_path.write_text(html, encoding="utf-8")
print(f"\nHTML 已生成：{out_path}")
print(f"\n── 核心结论 ──────────────────────────────────────")
for d_i in range(MAX_DAYS):
    mv = stat_all["mean"][d_i]
    wr = stat_all["win_rate"][d_i]
    print(f"  第{d_i+1}日：均值 {mv:+.2f}%，上涨概率 {wr:.0f}%")
print(f"  理论最优卖点：第{best_day}日（均值 {best_ret:+.2f}%）")
