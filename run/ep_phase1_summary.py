"""Phase 1 总结卡片生成器。设计基准：MACD那期封面风格。"""
import re, json, time
from pathlib import Path

BASE   = Path(__file__).parent.parent
OUTPUT = BASE / "output" / "phase1-summary"
OUTPUT.mkdir(parents=True, exist_ok=True)

# ── 已发布数据（用户确认使用发布版本） ───────────────────────────────
STRATEGIES = [
    {"ep":"01","key":"ep01-eod",      "name":"EOD尾盘",  "short":"尾盘",  "y2022":-6.4,  "y2023":-2.5,  "y2024":-1.8 },
    {"ep":"02","key":"ep02-limitup",  "name":"打板涨停", "short":"打板",  "y2022":-67.6, "y2023":-54.9, "y2024":-67.2},
    {"ep":"03","key":"ep03-macd",     "name":"MACD金叉", "short":"MACD", "y2022":-37.8, "y2023":-25.3, "y2024": 5.0 },
    {"ep":"04","key":"ep04-macross",  "name":"均线金叉", "short":"均线",  "y2022":-43.9, "y2023":-43.7, "y2024":-25.4},
    {"ep":"05","key":"ep05-breakout", "name":"量价突破", "short":"突破",  "y2022": 2.1,  "y2023": -9.7, "y2024":-10.9},
    {"ep":"06","key":"ep06-oversold", "name":"超跌反弹", "short":"超跌",  "y2022":-38.4, "y2023":-32.7, "y2024":-27.8},
    {"ep":"09","key":"ep09-kdj",      "name":"KDJ超卖",  "short":"KDJ",  "y2022":-34.4, "y2023":-10.6, "y2024": 3.8 },
    {"ep":"10","key":"ep10-pullback", "name":"缩量回调", "short":"缩量",  "y2022":-62.1, "y2023":-64.0, "y2024":-92.1},
    {"ep":"11","key":"ep11-rsi",      "name":"RSI超卖",  "short":"RSI",  "y2022":-32.0, "y2023":-66.8, "y2024":-66.1},
]

NAV_COLORS = [
    "#FF6500","#FF3B30","#30D158","#5E5CE6","#FFD60A",
    "#FF9F0A","#64D2FF","#FF2D55","#BF5AF2",
]

ALL_EPS = [
    ("01","EOD尾盘选股"),("02","打板涨停策略"),("03","MACD金叉"),
    ("04","均线金叉"),   ("05","量价突破"),    ("06","连跌超跌反弹"),
    ("07","MACD深度拆解★"),("08","节假日效应★"),
    ("09","KDJ超卖金叉"),("10","缩量回调"),   ("11","RSI超卖反弹"),
]

def fmt(v):
    return ("+" if v >= 0 else "") + f"{v:.1f}%"

def cc(v):
    return "pos" if v >= 0 else "neg"

# ── NAV 提取 ─────────────────────────────────────────────────────────
def extract_nav(ep_key):
    path = BASE / "output" / ep_key / "cards.html"
    if not path.exists():
        return None
    content = path.read_text(encoding="utf-8")
    matches = re.findall(r"const data\s*=\s*\[([0-9.,\s]+)\]", content)
    if not matches:
        return None
    longest = max(matches, key=len)
    raw = [float(x.strip()) for x in longest.split(",") if x.strip()]
    return [(v - 1.0) * 100 for v in raw]

# ── 统一 HTML 骨架 ───────────────────────────────────────────────────
FONTS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
"""

BASE_CSS = """
* { box-sizing:border-box; margin:0; padding:0; }
body {
  font-family:"SF Pro Display","Inter",-apple-system,BlinkMacSystemFont,
              "PingFang SC","Noto Sans SC","Microsoft YaHei",sans-serif;
  -webkit-font-smoothing:antialiased;
  font-variant-numeric:tabular-nums;
}
.card {
  width:390px; height:520px; background:#FFFFFF;
  overflow:hidden; display:flex; flex-direction:column;
}
.top-bar { height:4px; background:#FF6500; flex-shrink:0; }
.brand   { font-size:11px; font-weight:800; color:#E85D00; }
.page-tag{ font-size:10px; font-weight:500; color:#AEAEB2; }
.meta-row{ display:flex; justify-content:space-between; align-items:center; }
"""

def page(css, body, scripts=""):
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">{FONTS}
<style>{BASE_CSS}{css}</style></head><body>{body}{scripts}</body></html>"""


# ════════════════════════════════════════════════════════════════════
# 封面 A：「11种A股选股法全测完了，左滑看排名」
# ════════════════════════════════════════════════════════════════════
def gen_cover_a():
    css = """
.card { background:#FFFBF5; }
.body {
  flex:1; display:flex; flex-direction:column;
  justify-content:space-between; padding:22px 28px 20px;
}
.eyebrow {
  font-size:10px; font-weight:700; color:#C2773A;
  letter-spacing:.12em; text-transform:uppercase;
}
.hook { flex:1; display:flex; flex-direction:column; justify-content:center; }
.hook-line {
  font-size:46px; font-weight:900; color:#1A1008;
  line-height:1.1; letter-spacing:-.03em;
}
/* 橙色色块高亮行 */
.cta-block {
  display:inline-block;
  background:#FF6500;
  border-radius:12px;
  padding:4px 18px 6px;
  margin-top:6px;
}
.cta-block span {
  font-size:46px; font-weight:900; color:#FFFFFF;
  line-height:1.1; letter-spacing:-.03em;
}
.hook-context {
  font-size:14px; color:#92714A; line-height:1.65; margin-top:18px;
}
/* 数字徽章行 */
.stats-row { display:flex; gap:10px; margin-top:18px; }
.stat-pill {
  flex:1; background:#FF6500; border-radius:10px;
  padding:10px 8px; text-align:center;
}
.stat-pill.light { background:#FFE8CC; }
.sp-num   { font-size:22px; font-weight:900; color:#fff; line-height:1; }
.sp-label { font-size:9px;  font-weight:700; color:rgba(255,255,255,.8); margin-top:3px; }
.stat-pill.light .sp-num   { color:#C25000; }
.stat-pill.light .sp-label { color:#C25000; }
.footer {
  display:flex; justify-content:space-between; align-items:center;
  padding-top:14px; border-top:1.5px solid #FDE68A;
}
.footer-meta { font-size:10px; color:#C2773A; }
.footer-cta  { font-size:12px; font-weight:800; color:#FF6500; }
"""
    body = """
<div class="card">
  <div class="top-bar" style="background:linear-gradient(90deg,#ea580c,#f97316,#fbbf24);height:5px;"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 总结</span>
    </div>
    <div class="hook">
      <div class="eyebrow" style="margin-bottom:16px;">策略实测 · 数据说话</div>
      <div class="hook-line">11种选股法</div>
      <div class="hook-line">全测完了</div>
      <div class="cta-block"><span>左滑看排名</span></div>
      <div class="hook-context">9个技术指标 · 3年全量A股<br>哪个最能打？哪个最惨？</div>
      <div class="stats-row">
        <div class="stat-pill">
          <div class="sp-num">11</div>
          <div class="sp-label">种策略</div>
        </div>
        <div class="stat-pill">
          <div class="sp-num">3</div>
          <div class="sp-label">年数据</div>
        </div>
        <div class="stat-pill light">
          <div class="sp-num">27</div>
          <div class="sp-label">次验证</div>
        </div>
      </div>
    </div>
    <div class="footer">
      <div class="footer-meta">2022–2024 · BaoStock全量A股</div>
      <div class="footer-cta">左滑查看结果 →</div>
    </div>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 封面 B：「我花了3个月测11种选股法，我悟道了」
# ════════════════════════════════════════════════════════════════════
def gen_cover_b():
    css = """
.card { background:#FFFBF5; }
.body {
  flex:1; display:flex; flex-direction:column;
  justify-content:space-between; padding:22px 28px 20px;
}
.eyebrow {
  font-size:10px; font-weight:700; color:#C2773A;
  letter-spacing:.12em; text-transform:uppercase;
}
.hook { flex:1; display:flex; flex-direction:column; justify-content:center; }
.hook-line {
  font-size:44px; font-weight:900; color:#1A1008;
  line-height:1.1; letter-spacing:-.03em;
}
/* 悟道 大色块 */
.wudao-block {
  background:#FF6500;
  border-radius:14px;
  padding:8px 22px 10px;
  margin-top:8px;
  display:inline-block;
}
.wudao-block span {
  font-size:52px; font-weight:900; color:#FFFFFF;
  line-height:1; letter-spacing:-.04em;
}
.hook-context {
  font-size:14px; color:#92714A; line-height:1.65; margin-top:18px;
}
/* 橙色引导箭头 */
.swipe-hint {
  display:flex; align-items:center; gap:8px; margin-top:14px;
}
.swipe-dot {
  width:8px; height:8px; border-radius:50%; background:#FF6500;
  flex-shrink:0;
}
.swipe-text { font-size:13px; font-weight:700; color:#FF6500; }
.footer {
  display:flex; justify-content:space-between; align-items:center;
  padding-top:14px; border-top:1.5px solid #FDE68A;
}
.footer-meta { font-size:10px; color:#C2773A; }
.footer-cta  { font-size:12px; font-weight:800; color:#FF6500; }
"""
    body = """
<div class="card">
  <div class="top-bar" style="background:linear-gradient(90deg,#ea580c,#f97316,#fbbf24);height:5px;"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 总结</span>
    </div>
    <div class="hook">
      <div class="eyebrow" style="margin-bottom:16px;">策略实测 · 数据说话</div>
      <div class="hook-line">我花3个月</div>
      <div class="hook-line">测了11种选股法</div>
      <div class="wudao-block"><span>我悟道了</span></div>
      <div class="hook-context">结论在最后一张卡<br>你敢看吗？</div>
      <div class="swipe-hint">
        <div class="swipe-dot"></div>
        <div class="swipe-dot" style="opacity:.5;"></div>
        <div class="swipe-dot" style="opacity:.25;"></div>
        <span class="swipe-text">左滑揭晓 →</span>
      </div>
    </div>
    <div class="footer">
      <div class="footer-meta">2022–2024 · BaoStock全量A股</div>
      <div class="footer-cta">左滑查看 →</div>
    </div>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 回顾卡：11期都测了什么
# ════════════════════════════════════════════════════════════════════
def gen_review_card():
    css = """
.body { flex:1; display:flex; flex-direction:column; padding:20px 24px 0; overflow:hidden; }
.ep-list { flex:1; display:flex; flex-direction:column; gap:4px; min-height:0; margin-top:12px; }
.ep-row {
  display:flex; align-items:center; gap:10px;
  padding:8px 12px; border-radius:10px; background:#F8F8FA;
  border-left:3px solid #E5E5EA; flex-shrink:0;
}
.ep-row.special { border-left-color:#FF9F0A; background:#FFFBF2; }
.ep-num {
  font-size:10px; font-weight:800; color:#AEAEB2;
  min-width:30px; flex-shrink:0;
}
.ep-name { font-size:13px; font-weight:700; color:#1D1D1F; flex:1; }
.ep-badge {
  font-size:9px; font-weight:700; padding:2px 8px;
  border-radius:10px; flex-shrink:0;
}
.done    { background:#E8F8EE; color:#1C7C3C; }
.special { background:#FFF3DC; color:#B07800; }
.footer {
  display:flex; justify-content:space-between; align-items:center;
  padding:10px 0 12px; border-top:1px solid #F2F2F2; flex-shrink:0; margin-top:8px;
}
"""
    rows = ""
    for ep_num, ep_name in ALL_EPS:
        is_sp = ep_num in ("07","08")
        rc = "special" if is_sp else ""
        bc = "special" if is_sp else "done"
        bt = "特别篇" if is_sp else "✓"
        rows += f'<div class="ep-row {rc}"><div class="ep-num">EP{ep_num}</div><div class="ep-name">{ep_name}</div><span class="ep-badge {bc}">{bt}</span></div>\n'

    body = f"""
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 回顾</span>
    </div>
    <div style="font-size:22px;font-weight:900;color:#1D1D1F;letter-spacing:-.02em;margin-top:10px;">
      我测了这<span style="color:#FF6500;">11</span>个策略
    </div>
    <div style="font-size:11px;color:#AEAEB2;margin-top:4px;">★特别篇格式不同，不计入三年对比数据</div>
    <div class="ep-list">{rows}</div>
  </div>
  <div style="padding:10px 24px 12px;border-top:1px solid #F2F2F2;display:flex;justify-content:space-between;">
    <span style="font-size:9px;color:#AEAEB2;">BaoStock · 全量A股 · 2022–2024</span>
    <span style="font-size:11px;font-weight:800;color:#E85D00;">量化验证室</span>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 亮点卡：饱满的数据冲击版
# ════════════════════════════════════════════════════════════════════
def gen_highlight_card():
    pos_count = sum(1 for s in STRATEGIES for v in (s["y2022"],s["y2023"],s["y2024"]) if v>0)
    best_2022 = max(STRATEGIES, key=lambda s:s["y2022"])
    best_2024 = max(STRATEGIES, key=lambda s:s["y2024"])
    worst = min(STRATEGIES, key=lambda s:s["y2022"]+s["y2023"]+s["y2024"])
    worst_sum = worst["y2022"]+worst["y2023"]+worst["y2024"]

    css = """
.body { flex:1; display:flex; flex-direction:column; padding:20px 24px 0; overflow:hidden; }
.section-label {
  font-size:9px; font-weight:800; color:#FF6500;
  letter-spacing:.1em; text-transform:uppercase; margin-bottom:6px;
}
.big-stat {
  display:flex; align-items:baseline; gap:8px;
  background:#FFF8F2; border:1.5px solid #FFD4B2; border-radius:14px;
  padding:14px 18px; margin-bottom:12px;
}
.big-num  { font-size:48px; font-weight:900; letter-spacing:-.04em; line-height:1; }
.big-unit { font-size:16px; font-weight:700; color:#6E6E73; }
.big-desc { font-size:12px; color:#6E6E73; line-height:1.5; margin-left:4px; }
.year-row {
  display:flex; gap:8px; margin-bottom:12px;
}
.year-box {
  flex:1; border-radius:12px; padding:10px 10px;
  display:flex; flex-direction:column; gap:3px;
}
.year-box.pos { background:#FFF2F1; border:1px solid #FFBBBA; }
.year-box.neg { background:#EFF9F3; border:1px solid #A8E6BE; }
.yb-yr   { font-size:9px; font-weight:700; color:#6E6E73; }
.yb-name { font-size:11px; font-weight:800; color:#1D1D1F; }
.yb-val  { font-size:18px; font-weight:900; line-height:1.1; }
.yb-val.pos { color:#C0392B; }
.yb-val.neg { color:#1C7C3C; }
.worst-box {
  background:#EFF9F3; border:1px solid #A8E6BE; border-radius:12px;
  padding:12px 14px; display:flex; justify-content:space-between; align-items:center;
}
.worst-name { font-size:13px; font-weight:800; color:#1D1D1F; }
.worst-sub  { font-size:10px; color:#8E8E93; margin-top:2px; }
.worst-num  { font-size:22px; font-weight:900; color:#1C7C3C; }
"""
    body = f"""
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 亮点</span>
    </div>

    <div style="font-size:22px;font-weight:900;color:#1D1D1F;letter-spacing:-.02em;margin:10px 0 12px;">
      三年里，谁最能打？
    </div>

    <div class="section-label">整体战绩</div>
    <div class="big-stat">
      <div>
        <div class="big-num" style="color:#FF6500;">{pos_count}</div>
      </div>
      <div class="big-desc">
        <span style="font-weight:800;color:#1D1D1F;">次正收益</span><br>
        共27次年度验证<br>（9策略 × 3年）<br>
        <span style="font-weight:700;color:#FF3B30;">通过率仅 {pos_count}/27 = {pos_count/27*100:.0f}%</span>
      </div>
    </div>

    <div class="section-label">各年最佳</div>
    <div class="year-row">
      <div class="year-box pos">
        <div class="yb-yr">2022年唯一盈利</div>
        <div class="yb-name">{best_2022["name"]}</div>
        <div class="yb-val pos">{fmt(best_2022["y2022"])}</div>
      </div>
      <div class="year-box neg">
        <div class="yb-yr">2023年最小亏损</div>
        <div class="yb-name">KDJ超卖</div>
        <div class="yb-val neg">-10.6%</div>
      </div>
      <div class="year-box pos">
        <div class="yb-yr">2024年最佳</div>
        <div class="yb-name">{best_2024["name"]}</div>
        <div class="yb-val pos">{fmt(best_2024["y2024"])}</div>
      </div>
    </div>

    <div class="section-label">三年综合最惨</div>
    <div class="worst-box">
      <div>
        <div class="worst-name">{worst["name"]}</div>
        <div class="worst-sub">三年累计年化平均</div>
      </div>
      <div class="worst-num">{fmt(worst_sum/3)}/年</div>
    </div>

  </div>
  <div style="padding:10px 24px 12px;border-top:1px solid #F2F2F2;display:flex;justify-content:space-between;">
    <span style="font-size:9px;color:#AEAEB2;">持仓5日 · 含印花税+滑点</span>
    <span style="font-size:11px;font-weight:800;color:#E85D00;">量化验证室</span>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 数据总览卡
# ════════════════════════════════════════════════════════════════════
def gen_data_table_card():
    css = """
.body { flex:1; display:flex; flex-direction:column; padding:20px 20px 0; overflow:hidden; }
.tbl { width:100%; border-collapse:separate; border-spacing:0; table-layout:fixed; }
.tbl th {
  font-size:9px; font-weight:800; color:#6E6E73; letter-spacing:.06em;
  text-transform:uppercase; padding:0 0 7px; text-align:center;
}
.tbl th:first-child { text-align:left; width:62px; }
.tbl .div-row td { height:1px; background:#E5E5EA; padding:0; }
.tbl .dr td { padding:4.5px 3px; border-bottom:1px solid #F5F5F7; vertical-align:middle; }
.sname { font-size:11px; font-weight:800; color:#1D1D1F; }
.dcell { border-radius:7px; padding:5px 3px; text-align:center; }
.dcell.pos { background:#FFF2F1; }
.dcell.neg { background:#EFF9F3; }
.dval { font-size:13px; font-weight:900; }
.dval.pos { color:#C0392B; }
.dval.neg { color:#1C7C3C; }
"""
    rows = ""
    for s in STRATEGIES:
        cells = "".join(
            f'<td><div class="dcell {cc(s[y])}"><div class="dval {cc(s[y])}">{fmt(s[y])}</div></div></td>'
            for y in ("y2022","y2023","y2024")
        )
        rows += f'<tr class="dr"><td><div class="sname">{s["short"]}</div></td>{cells}</tr>'

    body = f"""
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 完整数据</span>
    </div>
    <div style="font-size:22px;font-weight:900;color:#1D1D1F;letter-spacing:-.02em;margin:10px 0 3px;">
      9策略 × 3年，完整年化
    </div>
    <div style="font-size:10px;color:#AEAEB2;margin-bottom:10px;">
      EP07/EP08特别篇格式不同，不计入 · 持仓5日含成本
    </div>
    <div style="flex:1;min-height:0;overflow:hidden;">
      <table class="tbl">
        <thead>
          <tr><th></th><th>2022</th><th>2023</th><th>2024</th></tr>
          <tr class="div-row"><td colspan="4"></td></tr>
        </thead>
        <tbody>{rows}</tbody>
      </table>
    </div>
  </div>
  <div style="padding:10px 20px 12px;border-top:1px solid #F2F2F2;display:flex;justify-content:space-between;">
    <span style="font-size:9px;color:#AEAEB2;">BaoStock全量A股 · 市值50–500亿</span>
    <span style="font-size:11px;font-weight:800;color:#E85D00;">量化验证室</span>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# NAV 叠加图（横屏 1040×585）
# ════════════════════════════════════════════════════════════════════
def gen_nav_overlay_card(nav_series):
    labels = []
    for i in range(726):
        if   i == 0:   labels.append("2022年")
        elif i == 242: labels.append("2023年")
        elif i == 484: labels.append("2024年")
        elif i % 48 == 20:
            yr = 2022 + i // 242
            mo = max(1, ((i % 242) * 12 // 242))
            labels.append(f"{mo}月")
        else:
            labels.append("")

    yb = [
        {"start":0,   "end":241, "label":"2022", "color":"rgba(255,59,48,0.05)"},
        {"start":242, "end":483, "label":"2023", "color":"rgba(142,142,147,0.05)"},
        {"start":484, "end":725, "label":"2024", "color":"rgba(48,209,88,0.05)"},
    ]
    legend = "".join(
        f'<div class="li"><div class="ll" style="background:{s["color"]}"></div>'
        f'<span class="ln">{s["label"]}</span>'
        f'<span class="lf" style="color:{"#C0392B" if s["finalVal"]>=0 else "#1C7C3C"}">{fmt(s["finalVal"])}</span></div>'
        for s in nav_series
    )
    css = """
.card { width:1040px; height:585px; background:#FFFFFF; overflow:hidden; display:flex; flex-direction:column; }
.top-bar { height:5px; background:#FF6500; flex-shrink:0; }
.body { flex:1; display:flex; flex-direction:column; padding:18px 28px 0; overflow:hidden; min-height:0; }
.meta-row { display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; }
.chart-wrap { flex:1; min-height:0; position:relative; }
.legend-row { display:flex; gap:14px; flex-wrap:wrap; background:#F8F8FA; border-radius:10px; padding:8px 14px; margin-bottom:10px; flex-shrink:0; }
.li  { display:flex; align-items:center; gap:5px; }
.ll  { width:22px; height:3px; border-radius:2px; }
.ln  { font-size:11px; font-weight:600; color:#3D3D3F; }
.lf  { font-size:11px; font-weight:800; margin-left:2px; }
"""
    body = f"""
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand" style="font-size:13px;">量化验证室</span>
      <span style="font-size:12px;font-weight:600;color:#AEAEB2;">📱 横屏看更清晰</span>
    </div>
    <div style="font-size:24px;font-weight:900;color:#1D1D1F;letter-spacing:-.02em;margin-bottom:2px;">
      9种策略，净值三年走势
    </div>
    <div style="font-size:11px;color:#AEAEB2;margin-bottom:10px;">起始净值1.0 · 持仓5日含成本 · EP07/08特别篇不计入</div>
    <div class="legend-row">{legend}</div>
    <div class="chart-wrap"><canvas id="nc"></canvas></div>
  </div>
  <div style="padding:8px 28px 12px;border-top:1px solid #F2F2F2;display:flex;justify-content:space-between;">
    <span style="font-size:10px;color:#AEAEB2;">2022–2024 · BaoStock全量A股</span>
    <span style="font-size:12px;font-weight:800;color:#E85D00;">量化验证室</span>
  </div>
</div>"""
    script = f"""
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<script>
(function(){{
const series={json.dumps(nav_series,ensure_ascii=False)};
const labels={json.dumps(labels)};
const yb={json.dumps(yb)};
const ybPlugin={{id:"yb",beforeDatasetsDraw(c){{
  const {{ctx,chartArea:ca,scales:sc}}=c;
  yb.forEach(b=>{{
    const x1=sc.x.getPixelForValue(b.start),x2=sc.x.getPixelForValue(b.end);
    ctx.save();ctx.fillStyle=b.color;ctx.fillRect(x1,ca.top,x2-x1,ca.bottom-ca.top);
    ctx.fillStyle="rgba(0,0,0,0.15)";ctx.font="bold 11px 'SF Pro Display',sans-serif";
    ctx.textAlign="center";ctx.textBaseline="top";
    ctx.fillText(b.label+"年",(x1+x2)/2,ca.top+5);ctx.restore();
  }});
}}}};
const zeroPlugin={{id:"zl",afterDatasetsDraw(c){{
  const {{ctx,chartArea:ca,scales:sc}}=c;
  const y0=sc.y.getPixelForValue(0);
  if(y0<ca.top||y0>ca.bottom)return;
  ctx.save();ctx.beginPath();ctx.moveTo(ca.left,y0);ctx.lineTo(ca.right,y0);
  ctx.strokeStyle="rgba(0,0,0,0.2)";ctx.lineWidth=1.5;ctx.setLineDash([5,4]);ctx.stroke();ctx.restore();
}}}};
new Chart(document.getElementById("nc"),{{
  type:"line",plugins:[ybPlugin,zeroPlugin],
  data:{{labels,datasets:series.map(s=>({{"data":s.data,"borderColor":s.color,"borderWidth":2,"fill":false,"tension":0.15,"pointRadius":0}}))  }},
  options:{{responsive:true,maintainAspectRatio:false,animation:false,
    plugins:{{legend:{{display:false}},tooltip:{{enabled:false}}}},
    scales:{{
      x:{{ticks:{{color:"#AEAEB2",font:{{size:10}},maxRotation:0,autoSkip:false,callback:(v,i)=>labels[i]||null}},grid:{{color:"rgba(0,0,0,0.03)"}},border:{{display:false}}}},
      y:{{ticks:{{color:"#AEAEB2",font:{{size:10}},maxTicksLimit:6,callback:v=>(v>=0?"+":"")+v.toFixed(0)+"%"}},grid:{{color:"rgba(0,0,0,0.04)"}},border:{{display:false}}}}
    }}
  }}
}});
}})();
</script>"""
    return page(css, body, script)


# ════════════════════════════════════════════════════════════════════
# 感悟卡：对标 MACD 结论卡风格
# ════════════════════════════════════════════════════════════════════
def gen_insight_card():
    css = """
.body { flex:1; display:flex; flex-direction:column; padding:24px 26px 20px; overflow:hidden; }
.insight-title {
  font-size:26px; font-weight:900; color:#1D1D1F;
  line-height:1.2; letter-spacing:-.01em; margin-bottom:18px;
}
.insight-title em { font-style:normal; color:#FF3B30; }
.findings { display:flex; flex-direction:column; gap:9px; margin-bottom:14px; flex:1; }
.finding {
  display:flex; align-items:center; gap:14px;
  background:#F8F8FA; border:1px solid #E5E5EA;
  border-radius:14px; padding:12px 16px;
}
.fnum {
  font-size:24px; font-weight:900; line-height:1;
  flex-shrink:0; min-width:60px; text-align:center; letter-spacing:-.02em;
}
.fnum.orange { color:#FF6500; }
.fnum.red    { color:#FF3B30; }
.fnum.amber  { color:#FF9F0A; }
.fnum.loss   { color:#1C7C3C; }
.flabel { font-size:10px; font-weight:700; color:#AEAEB2; margin-bottom:2px; letter-spacing:.02em; }
.fdesc  { font-size:12px; font-weight:400; color:#3D3D3F; line-height:1.5; }
.summary {
  border-left:3px solid #FF6500; padding-left:14px;
  font-size:12px; color:#6E6E73; line-height:1.7; margin-bottom:14px;
}
.summary strong { color:#1D1D1F; font-weight:700; }
.footer {
  display:flex; justify-content:space-between; align-items:center;
  padding-top:12px; border-top:1px solid #F2F2F2; flex-shrink:0;
}
"""
    body = """
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row" style="margin-bottom:16px;">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 感悟</span>
    </div>

    <div class="insight-title">
      单因子能稳定盈利吗？<em>不能。</em>
    </div>

    <div class="findings">
      <div class="finding">
        <div class="fnum orange">3/27</div>
        <div>
          <div class="flabel">整体通过率</div>
          <div class="fdesc">27次年度验证里，只有3次正收益<br>通过率仅 <strong style="color:#FF6500;">11%</strong></div>
        </div>
      </div>
      <div class="finding">
        <div class="fnum red">0个</div>
        <div>
          <div class="flabel">能穿越三年的策略</div>
          <div class="fdesc">没有一个策略在2022、2023、2024<br>三年都能盈利</div>
        </div>
      </div>
      <div class="finding">
        <div class="fnum loss">-92%</div>
        <div>
          <div class="flabel">最惨年度亏损</div>
          <div class="fdesc">缩量回调策略2024年年化-92%<br>本金接近清零</div>
        </div>
      </div>
    </div>

    <div class="summary">
      技术指标描述的是「过去发生了什么」，不是「未来会怎样」。
      <strong>单因子挡不住市场噪音——下一步，把条件叠起来。</strong>
    </div>

    <div class="footer">
      <span style="font-size:11px;font-weight:700;color:#E85D00;">↑ 关注「量化验证室」收藏备用 ⭐</span>
      <span style="font-size:10px;color:#C7C7CC;">Phase 1 完结</span>
    </div>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 深度分析卡：单因子局限性论述（纯文字）
# ════════════════════════════════════════════════════════════════════
def gen_analysis_card():
    css = """
.card { background:#FFFFFF; height:520px; }
.body {
  flex:1; display:flex; flex-direction:column;
  padding:12px 22px 10px; overflow:hidden;
}
.card-title {
  font-size:17px; font-weight:900; color:#1D1D1F;
  letter-spacing:-.01em; line-height:1.25; margin:6px 0 8px;
}
.section { margin-bottom:5px; }
.sec-label {
  display:flex; align-items:baseline; gap:6px; margin-bottom:2px;
}
.sec-num {
  font-size:10px; font-weight:900; color:#FF6500; flex-shrink:0;
}
.sec-title {
  font-size:10px; font-weight:800; color:#1D1D1F; letter-spacing:.01em;
}
.sec-body {
  font-size:10px; color:#4A4A4F; line-height:1.58;
}
.sec-body em { font-style:normal; color:#1D1D1F; font-weight:600; }
.divider { height:1px; background:#F2F2F2; margin:5px 0; }
.about-block {
  background:#FFF8F2; border-radius:10px;
  border-left:3px solid #FF6500; padding:8px 11px;
  margin-bottom:6px;
}
.footnote {
  font-size:8.5px; color:#AEAEB2; line-height:1.4;
  border-top:1px solid #F2F2F2; padding-top:5px; margin-top:auto;
}
"""
    body = """
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 1 · 深度</span>
    </div>

    <div class="card-title">为什么单因子策略<br>在A股几乎没有出路</div>

    <div class="section">
      <div class="sec-label">
        <span class="sec-num">01</span>
        <span class="sec-title">测试边界与约束条件</span>
      </div>
      <div class="sec-body">
        9策略统一设定：<em>持仓固定5日、不止损不止盈</em>、含印花税（2023.8前千1/后千0.5）加双边0.1%滑点、市值50–500亿全量A股、等权仓位。约束保证横向比较公平，同时意味着策略无法提前退出也无法按信号质量筛选。目的是验证指标本身的预测能力，不是最优参数下的收益上限。
      </div>
    </div>

    <div class="divider"></div>

    <div class="section">
      <div class="sec-label">
        <span class="sec-num">02</span>
        <span class="sec-title">单因子信号的结构性局限</span>
      </div>
      <div class="sec-body">
        27次年度验证仅3次正收益（11%），无一策略穿越2022熊市、2023震荡、2024结构牛同时盈利。技术指标只捕捉<em>价格或量能的单一历史形态</em>，市场状态切换后预测能力趋近随机。MACD金叉2024年+5.0%却在2022年-37.8%——<em>单因子无法识别当前是否处于适配环境</em>，这是结构性缺陷，不是参数问题。
      </div>
    </div>

    <div class="divider"></div>

    <div class="section">
      <div class="sec-label">
        <span class="sec-num">03</span>
        <span class="sec-title">学术与工业界的定位</span>
      </div>
      <div class="sec-body">
        López de Prado（<em>AFML</em>）和 Ernest Chan（<em>Algorithmic Trading</em>）均将单因子视为研究起点而非实盘终态。WorldQuant《101 Formulaic Alphas》用数百单因子互相对冲噪音，承认任意单因子 alpha 容量有限。A股单因子 IC 通常在 0.02–0.05，多因子的核心是叠加互补信号、提升信噪比至可稳定操作的水平。
      </div>
    </div>

    <div class="divider"></div>

    <div class="about-block">
      <div class="sec-label" style="margin-bottom:3px;">
        <span class="sec-num">04</span>
        <span class="sec-title">关于本账号</span>
      </div>
      <div class="sec-body">
        两条线并行：系统验证主流技术指标，以及把网红选股策略写成规则让历史数据来评判。不推荐任何股票，不预测市场。Phase 2 开始验证多因子组合——如果你想知道某个策略到底有没有用，这里会有答案。
      </div>
    </div>

    <div class="footnote">
      持仓5日 · 含印花税+0.1%双边滑点 · BaoStock全量A股 2022–2024 · 市值50–500亿
    </div>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 预告卡
# ════════════════════════════════════════════════════════════════════
def gen_preview_card():
    css = """
.body { flex:1; display:flex; flex-direction:column; padding:22px 26px 0; overflow:hidden; }
.phase-pill {
  display:inline-block; font-size:10px; font-weight:800; color:#FF6500;
  background:#FFF3EC; border-radius:20px; padding:4px 14px; margin-bottom:18px;
}
.preview-title {
  font-size:36px; font-weight:900; color:#1D1D1F;
  line-height:1.15; letter-spacing:-.03em; margin-bottom:20px;
}
.preview-title span { color:#FF6500; }
.combo-list { display:flex; flex-direction:column; gap:9px; flex:1; }
.combo {
  display:flex; align-items:center; gap:12px;
  background:#FFF8F2; border-radius:12px; padding:12px 16px;
  border-left:3px solid #FF6500;
}
.cn   { font-size:12px; font-weight:800; color:#FF6500; min-width:20px; }
.cname{ font-size:13px; font-weight:700; color:#1D1D1F; flex:1; }
.ctag {
  font-size:9px; font-weight:700; color:#FF6500;
  background:#FFF3EC; border-radius:8px; padding:2px 8px;
}
"""
    combos = [
        ("布林带下轨 + RSI超卖",     "均值回归"),
        ("KDJ金叉 + MACD金叉",       "趋势共振"),
        ("RSI超卖回升 + KDJ金叉",     "超跌反弹"),
        ("20日突破 + MACD零轴上方",   "突破确认"),
        ("MA金叉 + MACD金叉",         "均线共振"),
    ]
    items = "".join(
        f'<div class="combo"><div class="cn">{i+1}</div><div class="cname">{n}</div><span class="ctag">{t}</span></div>'
        for i,(n,t) in enumerate(combos)
    )
    body = f"""
<div class="card">
  <div class="top-bar"></div>
  <div class="body">
    <div class="meta-row" style="margin-bottom:16px;">
      <span class="brand">量化验证室</span>
      <span class="page-tag">Phase 2 · 预告</span>
    </div>
    <span class="phase-pill">Phase 2 即将开始</span>
    <div class="preview-title">单因子不够<br><span>叠起来</span></div>
    <div class="combo-list">{items}</div>
  </div>
  <div style="padding:10px 26px 14px;border-top:1px solid #F2F2F2;display:flex;justify-content:space-between;">
    <span style="font-size:10px;color:#AEAEB2;">每期验证一个组合策略</span>
    <span style="font-size:11px;font-weight:800;color:#E85D00;">量化验证室</span>
  </div>
</div>"""
    return page(css, body)


# ════════════════════════════════════════════════════════════════════
# 截图
# ════════════════════════════════════════════════════════════════════
def screenshot_all(html_files):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for html_path, w, h in html_files:
            pg = browser.new_page(viewport={"width":w,"height":h}, device_scale_factor=3)
            pg.goto(f"file://{html_path}")
            time.sleep(2.5)
            png = html_path.replace(".html",".png")
            pg.screenshot(path=png, clip={"x":0,"y":0,"width":w,"height":h})
            print(f"  ✓ {Path(png).name}")
        browser.close()


# ════════════════════════════════════════════════════════════════════
# 主流程
# ════════════════════════════════════════════════════════════════════
def main():
    print("── Phase 1 总结卡片生成 ──")

    print("提取 NAV 数据...")
    nav_series = []
    for i, s in enumerate(STRATEGIES):
        data = extract_nav(s["key"])
        if data is None:
            print(f"  ⚠ {s['name']} 未找到，跳过")
            continue
        nav_series.append({
            "label":    s["short"],
            "color":    NAV_COLORS[i],
            "finalVal": round(data[-1], 1),   # 实际NAV终点，不是年化相加
            "data":     data,
        })
        print(f"  ✓ {s['name']}")

    print("\n生成 HTML...")
    cards = [
        ("cover_a",    gen_cover_a(),                    390, 520),
        ("cover_b",    gen_cover_b(),                    390, 520),
        ("review",     gen_review_card(),                390, 520),
        ("highlight",  gen_highlight_card(),             390, 520),
        ("data_table", gen_data_table_card(),            390, 520),
        ("nav_overlay",gen_nav_overlay_card(nav_series), 1040, 585),
        ("insight",    gen_insight_card(),               390, 520),
        ("analysis",   gen_analysis_card(),              390, 520),
        ("preview",    gen_preview_card(),               390, 520),
    ]

    html_files = []
    for name, html, w, h in cards:
        path = OUTPUT / f"{name}.html"
        path.write_text(html, encoding="utf-8")
        html_files.append((str(path), w, h))
        print(f"  ✓ {name}.html")

    print("\n截图...")
    screenshot_all(html_files)
    print(f"\n完成 → {OUTPUT}")


if __name__ == "__main__":
    main()
