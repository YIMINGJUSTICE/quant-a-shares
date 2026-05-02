# run/ep08_holiday_effect.py
"""
第8期｜A股节假日效应实测（2010-2024，15年）

数据：沪深300 / 上证综指 / 深证成指，akshare 本地缓存
节假日：从交易日历空缺自动识别，非硬编码
输出：output/ep08-holiday/results.txt
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

OUTPUT_DIR  = Path("output/ep08-holiday")
RESULT_FILE = OUTPUT_DIR / "results.txt"
CACHE_DIR   = Path("data/cache")
WINDOWS     = [1, 3, 5]

INDICES_CONFIG = [
    ("沪深300", "index_sh_000300_*.pkl"),
    ("上证综指", "index_sh_000001_*.pkl"),
    ("深证成指", "index_sz_399001_*.pkl"),
]

HOLIDAY_ORDER = ["春节", "五一", "国庆", "清明", "端午", "中秋"]


# ── 节假日识别 ────────────────────────────────────────────────────────────────

def infer_holiday_name(gap_dates: list[date]) -> str:
    if any(d.month == 1 and d.day == 1 for d in gap_dates) and len(gap_dates) <= 4:
        return "元旦"
    non_weekend = [d for d in gap_dates if d.weekday() < 5]
    from collections import Counter
    counts = Counter(d.month for d in (non_weekend or gap_dates))
    month  = counts.most_common(1)[0][0]
    if month in (1, 2):   return "春节"
    elif month == 4:       return "清明"
    elif month == 5:       return "五一"
    elif month == 6:       return "端午"
    elif month == 10:      return "国庆"
    elif month == 9:
        return "国庆" if any(d.month == 10 for d in gap_dates) else "中秋"
    return "其他"


def detect_holidays(trading_days: list[date]) -> list[dict]:
    holidays = []
    for i in range(len(trading_days) - 1):
        curr, nxt = trading_days[i], trading_days[i + 1]
        gap = (nxt - curr).days - 1
        if gap < 3:
            continue
        gap_dates   = [curr + timedelta(days=d) for d in range(1, gap + 1)]
        non_weekend = [d for d in gap_dates if d.weekday() < 5]
        if not non_weekend:
            continue
        holidays.append({
            "name":             infer_holiday_name(gap_dates),
            "year":             nxt.year,
            "start_td":         curr,
            "end_td":           nxt,
            "gap_days":         gap,
            "non_weekend_days": len(non_weekend),
        })
    return holidays


# ── 收益率计算 ────────────────────────────────────────────────────────────────

def window_return(closes, td_list, td_idx, anchor, window, direction) -> float | None:
    idx = td_idx.get(anchor)
    if idx is None:
        return None
    si = idx - window if direction == "before" else idx
    ei = idx          if direction == "before" else idx + window
    if si < 0 or ei >= len(td_list):
        return None
    try:
        p0 = float(closes[pd.Timestamp(td_list[si])])
        p1 = float(closes[pd.Timestamp(td_list[ei])])
    except KeyError:
        return None
    return (p1 - p0) / p0 if p0 else None


def compute_baseline(closes, td_list, td_idx, exclude, window, n=2000) -> float:
    rng   = np.random.default_rng(42)
    valid = [d for d in td_list
             if d not in exclude and td_idx[d] >= window and td_idx[d] + window < len(td_list)]
    if not valid:
        return 0.0
    idx_s   = rng.choice(len(valid), size=min(n, len(valid)), replace=False)
    returns = [r for i in idx_s
               if (r := window_return(closes, td_list, td_idx, valid[i], window, "after")) is not None]
    return float(np.mean(returns)) if returns else 0.0


# ── 数据加载 ──────────────────────────────────────────────────────────────────

def load_cache() -> tuple[list[date], dict[str, pd.Series]]:
    # 最长日历
    cal_files = list(CACHE_DIR.glob("calendar_*.json"))
    if not cal_files:
        raise FileNotFoundError("找不到交易日历缓存，请先运行 fetch_holiday_data.py")
    best_cal: list[date] = []
    for f in cal_files:
        days = [date.fromisoformat(d) for d in json.loads(f.read_text())]
        if len(days) > len(best_cal):
            best_cal = days
    print(f"  交易日历：{best_cal[0]} ~ {best_cal[-1]}，{len(best_cal)} 个交易日")

    # 三个指数
    indices: dict[str, pd.Series] = {}
    for name, pattern in INDICES_CONFIG:
        files = list(CACHE_DIR.glob(pattern))
        if not files:
            print(f"  [跳过] {name} 缓存不存在")
            continue
        best = max(files, key=lambda p: len(pd.read_pickle(p)))
        df   = pd.read_pickle(best)
        s    = df["close"] if isinstance(df, pd.DataFrame) else df
        print(f"  {name}：{s.index.min().date()} ~ {s.index.max().date()}，{len(s)} 行")
        indices[name] = s

    return best_cal, indices


# ── 单指数分析 ────────────────────────────────────────────────────────────────

def analyze_one(closes: pd.Series, trading_days: list[date], holidays: list[dict]) -> dict:
    data_start = closes.index.min().date()
    data_end   = closes.index.max().date()
    td_list    = [d for d in trading_days if data_start <= d <= data_end]
    td_idx     = {d: i for i, d in enumerate(td_list)}

    valid_hols = [h for h in holidays
                  if data_start <= h["start_td"] <= data_end
                  and data_start <= h["end_td"] <= data_end
                  and h["name"] != "元旦"]  # 元旦不在研究范围内

    # 排除窗口（供基线采样）
    exclude: set[date] = set()
    for h in valid_hols:
        for anchor in (h["start_td"], h["end_td"]):
            idx = td_idx.get(anchor)
            if idx is not None:
                for j in range(max(0, idx - 7), min(len(td_list), idx + 7)):
                    exclude.add(td_list[j])

    records = []
    for h in valid_hols:
        row: dict = {"name": h["name"], "year": h["year"]}
        for w in WINDOWS:
            row[f"pre_{w}d"]  = window_return(closes, td_list, td_idx, h["start_td"], w, "before")
            row[f"post_{w}d"] = window_return(closes, td_list, td_idx, h["end_td"],   w, "after")
        records.append(row)

    df       = pd.DataFrame(records)
    baselines = {w: compute_baseline(closes, td_list, td_idx, exclude, w) for w in WINDOWS}

    return {"df": df, "baselines": baselines, "data_start": data_start, "data_end": data_end}


# ── 报告格式化 ────────────────────────────────────────────────────────────────

def _f(v) -> str:
    return "   N/A" if (v is None or (isinstance(v, float) and np.isnan(v))) else f"{v:+.2%}"


def _format_report(results: dict[str, dict]) -> str:
    lines: list[str] = []

    # ── 各指数×各节假日汇总 ──────────────────────────────────────────────────
    lines += ["=" * 70, "  A股节假日效应实测  |  2010-2024（15年）", "=" * 70, ""]

    for idx_name, res in results.items():
        df        = res["df"]
        baselines = res["baselines"]
        d0, d1    = res["data_start"], res["data_end"]
        n_total   = len(df)
        lines += [
            f"▌ {idx_name}  ({d0} ~ {d1}，{n_total} 个节假日样本)",
            f"  基线：1日{baselines[1]:+.2%}  3日{baselines[3]:+.2%}  5日{baselines[5]:+.2%}",
            "",
            f"  {'节日':<6}  {'n':>3}  {'节前3日':>8}  {'节后1日':>8}  {'节后3日':>8}  {'节后5日':>8}  {'后5日胜率':>8}",
            "  " + "-" * 60,
        ]
        for hname in HOLIDAY_ORDER:
            sub = df[df["name"] == hname]
            if sub.empty:
                continue
            n    = len(sub)
            pre3 = sub["pre_3d"].dropna()
            p1   = sub["post_1d"].dropna()
            p3   = sub["post_3d"].dropna()
            p5   = sub["post_5d"].dropna()
            lines.append(
                f"  {hname:<6}  {n:>3}"
                f"  {pre3.mean():+8.2%}  {p1.mean():+8.2%}  {p3.mean():+8.2%}"
                f"  {p5.mean():+8.2%}  {(p5>0).mean():>8.1%}"
            )
        lines.append("")

    # ── 五一逐年明细（三个指数对比）────────────────────────────────────────
    lines += ["=" * 70, "  五一节逐年原始数据（节前5日 / 节后5日）", "=" * 70, ""]

    # 收集所有年份
    all_years = set()
    for res in results.values():
        sub = res["df"][res["df"]["name"] == "五一"]
        all_years.update(sub["year"].tolist())
    all_years = sorted(all_years)

    # 表头
    idx_names = list(results.keys())
    header = f"  {'年份':<6}"
    for iname in idx_names:
        header += f"  {iname+'节前5日':>10}  {iname+'节后5日':>10}"
    lines.append(header)
    lines.append("  " + "-" * (6 + len(idx_names) * 24))

    for year in all_years:
        row_str = f"  {year:<6}"
        for iname in idx_names:
            sub = results[iname]["df"]
            sub = sub[(sub["name"] == "五一") & (sub["year"] == year)]
            if sub.empty:
                row_str += f"  {'  N/A':>10}  {'  N/A':>10}"
            else:
                row_str += f"  {_f(sub.iloc[0].get('pre_5d')):>10}  {_f(sub.iloc[0].get('post_5d')):>10}"
        lines.append(row_str)

    lines.append("  " + "-" * (6 + len(idx_names) * 24))
    # 汇总行
    for col, label in [("pre_5d", "节前5日均值"), ("post_5d", "节后5日均值")]:
        row_str = f"  {label}"
        for iname in idx_names:
            sub  = results[iname]["df"]
            sub  = sub[sub["name"] == "五一"][col].dropna()
            winr = (sub > 0).mean() if not sub.empty else float("nan")
            row_str += f"  {_f(sub.mean()) if not sub.empty else '  N/A':>10}  胜率{winr:.0%}" if not sub.empty else "            N/A"
        lines.append(row_str)
    lines.append("")

    # ── 三指数综合排名（节后5日）────────────────────────────────────────────
    lines += ["=" * 70, "  节假日效应排名（节后5日，三指数一致性验证）", "=" * 70, ""]
    lines.append(f"  {'节日':<6}  {'沪深300':>10}  {'上证综指':>10}  {'深证成指':>10}  {'一致?':>6}")
    lines.append("  " + "-" * 52)

    for hname in HOLIDAY_ORDER:
        vals_by_idx = {}
        for iname in idx_names:
            sub = results[iname]["df"]
            sub = sub[sub["name"] == hname]["post_5d"].dropna()
            vals_by_idx[iname] = sub.mean() if not sub.empty else float("nan")

        v_list = [v for v in vals_by_idx.values() if not np.isnan(v)]
        consistent = "✓" if (len(v_list) >= 2 and (all(v > 0 for v in v_list) or all(v < 0 for v in v_list))) else "✗"

        row = f"  {hname:<6}"
        for iname in idx_names:
            v = vals_by_idx.get(iname, float("nan"))
            row += f"  {_f(v):>10}"
        row += f"  {consistent:>6}"
        lines.append(row)
    lines.append("")
    lines.append("  ✓ = 三指数方向一致  ✗ = 方向不一致（结论存疑）")
    lines.append("")

    # ── 数据说明 ─────────────────────────────────────────────────────────────
    lines += [
        "=" * 70,
        "  数据说明",
        "=" * 70,
        "  数据来源：akshare（上交所/深交所官方行情）",
        "  时间范围：2010-2024（15年，每类节假日约13-17次样本）",
        "  注意：节假日效应受当年宏观环境影响，样本量仍偏小，不构成交易信号",
        "",
    ]

    return "\n".join(lines)


# ── 主函数 ────────────────────────────────────────────────────────────────────

def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    print("加载本地缓存数据...")
    trading_days, indices = load_cache()

    holidays = detect_holidays(trading_days)
    print(f"\n识别到节假日（排除元旦）：")
    for h in holidays:
        if h["name"] != "元旦":
            print(f"  {h['year']} {h['name']:<4}  {h['start_td']} → {h['end_td']}")

    print("\n开始计算...")
    results: dict[str, dict] = {}
    for name, closes in indices.items():
        results[name] = analyze_one(closes, trading_days, holidays)
        print(f"  {name} 完成，{len(results[name]['df'])} 个有效节假日")

    report = _format_report(results)
    RESULT_FILE.write_text(report, encoding="utf-8")
    print(f"\n结果已保存 → {RESULT_FILE}\n")
    print(report)


if __name__ == "__main__":
    main()
