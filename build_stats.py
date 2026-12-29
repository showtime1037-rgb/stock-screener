import datetime
import json
import os
from zoneinfo import ZoneInfo

TW_TZ = ZoneInfo("Asia/Taipei")

# 未來新增其他市場（如 jp、eu），只要在這個清單多加一筆即可
MARKETS = [
    {
        "key": "TW",
        "label": "台股 (TWSE/TPEX)",
        "archive_path": "data/lifecycle_archive.json",
        "fallback_archive_path": "data/tw/lifecycle_archive.json",
        "cache_path": "data/lifecycle_cache.json",
        "fallback_cache_path": "data/tw/lifecycle_cache.json",
    },
    {
        "key": "US",
        "label": "美股 (NYSE/NASDAQ/AMEX)",
        "archive_path": "data/us/lifecycle_archive.json",
        "cache_path": "data/us/lifecycle_cache.json",
    },
]

OUTPUT_HTML = "docs/stats.html"


def load_json(path, default):
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default
    return default


def collect_market_data():
    payload = {}
    for m in MARKETS:
        arch = load_json(m.get("archive_path"), None)
        if arch is None and m.get("fallback_archive_path"):
            arch = load_json(m.get("fallback_archive_path"), [])
        if arch is None:
            arch = []

        cache = load_json(m.get("cache_path"), None)
        if cache is None and m.get("fallback_cache_path"):
            cache = load_json(m.get("fallback_cache_path"), {})
        if cache is None:
            cache = {}

        # 將目前還在榜內 / 中斷觀察中的數量也帶入摘要
        active_cnt = sum(1 for v in cache.values() if isinstance(v, dict) and v.get("inCycle", False))
        break_cnt = sum(1 for v in cache.values() if isinstance(v, dict) and not v.get("inCycle", False))

        payload[m["key"]] = {
            "label": m["label"],
            "archive": arch,
            "activeCount": active_cnt,
            "breakCount": break_cnt,
        }
    return payload


def generate_stats_html(market_data, updated_at):
    os.makedirs(os.path.dirname(OUTPUT_HTML), exist_ok=True)
    data_json = json.dumps(market_data, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>股價生命週期數據統計中心</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Microsoft JhengHei", sans-serif; margin: 18px 22px; background: #f4f6f9; color: #202124; }}
  .header-card {{ background: #fff; border-radius: 12px; padding: 18px 22px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  .header-title {{ font-size: 22px; font-weight: 800; margin: 0; }}
  .meta-line {{ font-size: 13px; color: #5f6368; margin-top: 6px; }}
  .market-select {{ padding: 9px 14px; border: 1px solid #dadce0; border-radius: 8px; font-size: 14px; font-weight: 700; background: #fff; cursor: pointer; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 14px; }}
  .kpi-card {{ background: #fff; border-radius: 10px; padding: 14px 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.05); }}
  .kpi-label {{ font-size: 12.5px; color: #5f6368; font-weight: 600; }}
  .kpi-val {{ font-size: 24px; font-weight: 800; margin-top: 6px; color: #202124; }}
  .kpi-sub {{ font-size: 12px; color: #6b7280; margin-top: 4px; font-weight: 600; }}
  .section-card {{ background: #fff; border-radius: 12px; padding: 16px 20px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 14px; }}
  .section-title {{ font-size: 16px; font-weight: 800; margin: 0 0 10px 0; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }}
  .toolbar input, .toolbar select {{ padding: 8px 12px; border: 1px solid #dadce0; border-radius: 8px; font-size: 13px; }}
  .toolbar input {{ flex: 1; min-width: 220px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 8px; border-bottom: 1px solid #eaecef; text-align: center; }}
  th {{ background: #1f2328; color: #fff; font-weight: 700; position: sticky; top: 0; }}
  th.sortable {{ cursor: pointer; }}
  th.sortable:hover {{ background: #374151; }}
  .pos {{ color: #d93025; font-weight: 700; }}
  .neg {{ color: #137333; font-weight: 700; }}
  .empty-tip {{ text-align: center; color: #6b7280; padding: 28px 12px; font-size: 14px; }}
</style>
</head>
<body>
  <div class="header-card">
    <div>
      <h1 class="header-title">📊 股價生命週期數據統計中心</h1>
      <div class="meta-line">彙整各市場「中斷滿 20 天」歸檔之波段紀錄 ｜ 以「中位數報酬」作為預設期望報酬基準 ｜ 系統更新：{updated_at}</div>
    </div>
    <div style="display:flex; align-items:center; gap:8px;">
      <span style="font-size:13px; color:#5f6368; font-weight:600;">市場別：</span>
      <select id="marketSelect" class="market-select" onchange="renderAll()"></select>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi-card"><div class="kpi-label">已歸檔波段總筆數</div><div class="kpi-val" id="kpiTotal">0</div></div>
    <div class="kpi-card"><div class="kpi-label">整體波段勝率</div><div class="kpi-val" id="kpiWinRate">-</div></div>
    <div class="kpi-card">
      <div class="kpi-label">中位數波段報酬率</div>
      <div class="kpi-val" id="kpiMedianRoi">-</div>
      <div class="kpi-sub" id="kpiAvgRoiSub">平均：-</div>
    </div>
    <div class="kpi-card"><div class="kpi-label">平均維持天數</div><div class="kpi-val" id="kpiAvgDays">-</div></div>
    <div class="kpi-card"><div class="kpi-label">目前在榜中（未歸檔）</div><div class="kpi-val" id="kpiActive">0</div></div>
    <div class="kpi-card"><div class="kpi-label">中斷觀察中（1~20天）</div><div class="kpi-val" id="kpiBreak">0</div></div>
  </div>

  <div class="section-card">
    <h2 class="section-title">🎯 依「初始進榜策略」績效統計（拆解每筆歸檔的初始標籤）</h2>
    <table>
      <thead>
        <tr>
          <th>策略標籤</th>
          <th>歸檔筆數</th>
          <th>獲利筆數</th>
          <th>勝率 (%)</th>
          <th>中位數報酬 (%)</th>
          <th>平均報酬 (%)</th>
          <th>平均維持天數</th>
        </tr>
      </thead>
      <tbody id="strategyBody"></tbody>
    </table>
  </div>

  <div class="section-card">
    <h2 class="section-title">📋 歸檔明細總表</h2>
    <div class="toolbar">
      <input type="text" id="searchInput" placeholder="搜尋代號、名稱、產業或標籤..." oninput="renderArchiveTable()">
      <select id="stratFilter" onchange="renderArchiveTable()">
        <option value="ALL">全部策略</option>
        <option value="強勢股">強勢股</option>
        <option value="創新高">創新高</option>
        <option value="三線開花">三線開花</option>
        <option value="量大強漲">量大強漲</option>
      </select>
    </div>
    <table>
      <thead>
        <tr>
          <th>代碼</th><th>名稱</th><th>產業</th><th>進榜日</th><th>最後在榜日</th><th>歸檔日</th>
          <th class="sortable" onclick="setSort('maintainDays')">維持天數 ↕</th>
          <th>初始標籤</th><th>歷程所有標籤</th>
          <th>進榜價</th><th>歸檔價</th>
          <th class="sortable" onclick="setSort('roiPct')">波段報酬% ↕</th>
        </tr>
      </thead>
      <tbody id="archiveBody"></tbody>
    </table>
  </div>

<script>
const MARKET_DATA = {data_json};
let sortKey = 'archiveDate';
let sortDesc = true;

const marketSelect = document.getElementById('marketSelect');
Object.keys(MARKET_DATA).forEach(k => {{
  const opt = document.createElement('option');
  opt.value = k;
  opt.textContent = MARKET_DATA[k].label;
  marketSelect.appendChild(opt);
}});

function setSort(key) {{
  if (sortKey === key) sortDesc = !sortDesc;
  else {{ sortKey = key; sortDesc = true; }}
  renderArchiveTable();
}}

function fmtPct(v) {{
  const n = Number(v || 0);
  return `${{n >= 0 ? '+' : ''}}${{n.toFixed(2)}}%`;
}}

function calcMedian(arr) {{
  if (!arr || arr.length === 0) return 0;
  const sorted = arr.map(Number).sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 !== 0
    ? sorted[mid]
    : (sorted[mid - 1] + sorted[mid]) / 2;
}}

function renderAll() {{
  const key = marketSelect.value;
  const m = MARKET_DATA[key] || {{ archive: [], activeCount: 0, breakCount: 0 }};
  const rows = m.archive || [];

  document.getElementById('kpiTotal').textContent = rows.length;
  document.getElementById('kpiActive').textContent = m.activeCount || 0;
  document.getElementById('kpiBreak').textContent = m.breakCount || 0;

  if (rows.length === 0) {{
    document.getElementById('kpiWinRate').textContent = '-';
    document.getElementById('kpiMedianRoi').textContent = '-';
    document.getElementById('kpiAvgRoiSub').textContent = '平均：-';
    document.getElementById('kpiAvgDays').textContent = '-';
  }} else {{
    const wins = rows.filter(r => Number(r.roiPct || 0) > 0).length;
    const rois = rows.map(r => Number(r.roiPct || 0));
    const medRoi = calcMedian(rois);
    const avgRoi = rois.reduce((s, v) => s + v, 0) / rows.length;
    const avgDays = rows.reduce((s, r) => s + Number(r.maintainDays || 0), 0) / rows.length;

    document.getElementById('kpiWinRate').textContent = `${{(wins / rows.length * 100).toFixed(1)}}%`;
    document.getElementById('kpiMedianRoi').innerHTML = `<span class="${{medRoi >= 0 ? 'pos' : 'neg'}}">${{fmtPct(medRoi)}}</span>`;
    document.getElementById('kpiAvgRoiSub').innerHTML = `平均：<span class="${{avgRoi >= 0 ? 'pos' : 'neg'}}">${{fmtPct(avgRoi)}}</span>`;
    document.getElementById('kpiAvgDays').textContent = `${{avgDays.toFixed(1)}} 天`;
  }}

  // 策略拆解統計（中位數為主、平均數為輔）
  const sBody = document.getElementById('strategyBody');
  const strats = ['強勢股', '創新高', '三線開花', '量大強漲'];
  sBody.innerHTML = strats.map(st => {{
    const hit = rows.filter(r => String(r.initialTags || r.allTags || '').includes(st));
    if (hit.length === 0) {{
      return `<tr><td><b>${{st}}</b></td><td>0</td><td>0</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>`;
    }}
    const w = hit.filter(r => Number(r.roiPct || 0) > 0).length;
    const hitRois = hit.map(r => Number(r.roiPct || 0));
    const med = calcMedian(hitRois);
    const ar = hitRois.reduce((s, v) => s + v, 0) / hit.length;
    const ad = hit.reduce((s, r) => s + Number(r.maintainDays || 0), 0) / hit.length;
    return `<tr>
      <td><b>${{st}}</b></td>
      <td>${{hit.length}}</td>
      <td>${{w}}</td>
      <td>${{(w / hit.length * 100).toFixed(1)}}%</td>
      <td class="${{med >= 0 ? 'pos' : 'neg'}}">${{fmtPct(med)}}</td>
      <td class="${{ar >= 0 ? 'pos' : 'neg'}}">${{fmtPct(ar)}}</td>
      <td>${{ad.toFixed(1)}} 天</td>
    </tr>`;
  }}).join('');

  renderArchiveTable();
}}

function renderArchiveTable() {{
  const key = marketSelect.value;
  const rows = (MARKET_DATA[key]?.archive || []).slice();
  const q = (document.getElementById('searchInput').value || '').trim().toUpperCase();
  const st = document.getElementById('stratFilter').value;

  let filtered = rows.filter(r => {{
    if (st !== 'ALL' && !String(r.initialTags || r.allTags || '').includes(st)) return false;
    if (q) {{
      const txt = `${{r.fullTicker || ''}} ${{r.name || ''}} ${{r.industry || ''}} ${{r.allTags || ''}}`.toUpperCase();
      if (!txt.includes(q)) return false;
    }}
    return true;
  }});

  filtered.sort((a, b) => {{
    const va = sortKey === 'archiveDate' ? String(a[sortKey] || '') : Number(a[sortKey] || 0);
    const vb = sortKey === 'archiveDate' ? String(b[sortKey] || '') : Number(b[sortKey] || 0);
    if (va < vb) return sortDesc ? 1 : -1;
    if (va > vb) return sortDesc ? -1 : 1;
    return 0;
  }});

  const tbody = document.getElementById('archiveBody');
  if (filtered.length === 0) {{
    tbody.innerHTML = `<tr><td colspan="12" class="empty-tip">目前尚無已歸檔紀錄（需等待標的連續中斷滿 20 個交易日後自動寫入）。</td></tr>`;
    return;
  }}

  tbody.innerHTML = filtered.map(r => {{
    const roi = Number(r.roiPct || 0);
    return `<tr>
      <td><b>${{r.fullTicker || '-'}}</b></td>
      <td style="text-align:left">${{r.name || '-'}}</td>
      <td>${{r.industry || '-'}}</td>
      <td>${{r.startDate || '-'}}</td>
      <td>${{r.endDate || '-'}}</td>
      <td>${{r.archiveDate || '-'}}</td>
      <td>${{r.maintainDays || 0}} 天</td>
      <td>${{r.initialTags || '-'}}</td>
      <td>${{r.allTags || '-'}}</td>
      <td>${{r.entryPrice ? Number(r.entryPrice).toFixed(2) : '-'}}</td>
      <td>${{r.exitPrice ? Number(r.exitPrice).toFixed(2) : '-'}}</td>
      <td class="${{roi >= 0 ? 'pos' : 'neg'}}">${{fmtPct(roi)}}</td>
    </tr>`;
  }}).join('');
}}

renderAll();
</script>
</body>
</html>"""
    with open(OUTPUT_HTML, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 統計中心網頁已產出：{OUTPUT_HTML}")


def main():
    updated_at = datetime.datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M")
    market_data = collect_market_data()
    generate_stats_html(market_data, updated_at)


if __name__ == "__main__":
    main()
