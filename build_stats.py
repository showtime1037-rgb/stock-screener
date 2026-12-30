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


def normalize_archive_record(r):
    """統一台股與美股歸檔欄位格式，方便前端統計與排序"""
    entry_p = float(r.get("entryPrice") or 0)
    exit_p = float(r.get("exitPrice") if r.get("exitPrice") is not None else (r.get("lastPrice") or 0))
    if r.get("roiPct") is not None:
        roi = float(r.get("roiPct") or 0)
    elif entry_p > 0 and exit_p > 0:
        roi = round((exit_p - entry_p) / entry_p * 100, 2)
    else:
        roi = 0.0

    sector = str(r.get("sector") or "").strip()
    if not sector or sector == "-":
        sector = str(r.get("industry") or "-").strip()

    return {
        "fullTicker": str(r.get("fullTicker") or r.get("tv") or r.get("code") or "-"),
        "name": str(r.get("name") or "-"),
        "sector": sector if sector else "-",
        "startDate": str(r.get("startDate") or "-"),
        "endDate": str(r.get("endDate") or r.get("lastActiveDate") or "-"),
        "archiveDate": str(r.get("archiveDate") or "-"),
        "maintainDays": int(r.get("maintainDays") or 0),
        "initialTags": str(r.get("initialTags") or "-"),
        "allTags": str(r.get("allTags") or r.get("initialTags") or "-"),
        "entryPrice": entry_p,
        "exitPrice": exit_p,
        "roiPct": roi,
    }


def collect_market_data():
    payload = {}
    for m in MARKETS:
        raw_arch = load_json(m.get("archive_path"), None)
        if raw_arch is None and m.get("fallback_archive_path"):
            raw_arch = load_json(m.get("fallback_archive_path"), [])
        if raw_arch is None:
            raw_arch = []

        arch = [normalize_archive_record(r) for r in raw_arch if isinstance(r, dict)]

        cache = load_json(m.get("cache_path"), None)
        if cache is None and m.get("fallback_cache_path"):
            cache = load_json(m.get("fallback_cache_path"), {})
        if cache is None:
            cache = {}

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
  .header-card {{ background: #fff; border-radius: 12px; padding: 18px 22px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 12px; }}
  .header-title {{ font-size: 22px; font-weight: 800; margin: 0; }}
  .meta-line {{ font-size: 13px; color: #5f6368; margin-top: 6px; }}

  /* 第二層：全域篩選控制列 */
  .filter-bar {{
    background: #fff; border-radius: 12px; padding: 12px 18px;
    box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 14px;
    display: flex; flex-wrap: wrap; align-items: center; gap: 16px;
  }}
  .filter-group {{ display: flex; align-items: center; gap: 8px; position: relative; flex-wrap: wrap; }}
  .filter-label {{ font-size: 13px; color: #5f6368; font-weight: 700; white-space: nowrap; }}
  .filter-select {{
    padding: 8px 12px; border: 1px solid #dadce0; border-radius: 8px;
    font-size: 13.5px; font-weight: 600; background: #fff; color: #202124; cursor: pointer; min-width: 170px;
  }}
  .btn-clear-date {{
    padding: 7px 11px; border: 1px solid #dadce0; border-radius: 8px;
    background: #f8f9fa; color: #3c4043; font-size: 12.5px; font-weight: 600; cursor: pointer;
  }}
  .btn-clear-date:hover {{ background: #e8f0fe; border-color: #1a73e8; color: #1a73e8; }}

  /* 多選下拉選單 (部門別) */
  .multi-select {{ position: relative; min-width: 200px; }}
  .multi-btn {{
    width: 100%; padding: 8px 12px; border: 1px solid #dadce0; border-radius: 8px;
    background: #fff; font-size: 13.5px; font-weight: 600; color: #202124;
    cursor: pointer; display: flex; justify-content: space-between; align-items: center; gap: 8px;
    text-align: left;
  }}
  .multi-btn:hover {{ border-color: #1a73e8; }}
  .multi-panel {{
    display: none; position: absolute; top: calc(100% + 4px); left: 0; min-width: 240px; max-height: 280px;
    background: #fff; border: 1px solid #dadce0; border-radius: 10px;
    box-shadow: 0 6px 20px rgba(0,0,0,0.12); z-index: 100; padding: 8px; overflow-y: auto;
  }}
  .multi-panel.open {{ display: block; }}
  .multi-actions {{
    display: flex; justify-content: space-between; gap: 6px;
    padding-bottom: 6px; margin-bottom: 6px; border-bottom: 1px solid #eaecef;
  }}
  .multi-actions button {{
    flex: 1; padding: 4px 8px; border: 1px solid #dadce0; border-radius: 6px;
    background: #f8f9fa; font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  .multi-actions button:hover {{ background: #e8f0fe; border-color: #1a73e8; color: #1a73e8; }}
  .multi-item {{
    display: flex; align-items: center; gap: 8px; padding: 6px 8px;
    border-radius: 6px; font-size: 13px; cursor: pointer;
  }}
  .multi-item:hover {{ background: #f1f3f4; }}
  .multi-item input {{ cursor: pointer; }}
  .multi-empty {{ font-size: 12.5px; color: #80868b; text-align: center; padding: 10px 4px; }}

  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 12px; margin-bottom: 14px; }}
  .kpi-card {{ background: #fff; border-radius: 10px; padding: 14px 16px; box-shadow: 0 1px 4px rgba(0,0,0,0.05); }}
  .kpi-label {{ font-size: 12.5px; color: #5f6368; font-weight: 600; }}
  .kpi-val {{ font-size: 24px; font-weight: 800; margin-top: 6px; color: #202124; }}
  .kpi-sub {{ font-size: 12px; color: #6b7280; margin-top: 4px; font-weight: 600; }}
  .section-card {{ background: #fff; border-radius: 12px; padding: 16px 20px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 14px; }}
  .section-title {{ font-size: 16px; font-weight: 800; margin: 0 0 10px 0; }}
  .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; align-items: center; }}
  .toolbar input, .toolbar select {{ padding: 8px 12px; border: 1px solid #dadce0; border-radius: 8px; font-size: 13px; }}
  .toolbar input {{ flex: 1; min-width: 220px; }}
  .table-wrap {{ overflow-x: auto; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ padding: 9px 8px; border-bottom: 1px solid #eaecef; text-align: center; white-space: nowrap; }}
  th {{ background: #1f2328; color: #fff; font-weight: 700; position: sticky; top: 0; }}
  th.sortable {{ cursor: pointer; user-select: none; }}
  th.sortable:hover {{ background: #374151; }}
  th.sort-active {{ background: #3367d6; }}
  .pos {{ color: #d93025; font-weight: 700; }}
  .neg {{ color: #137333; font-weight: 700; }}
  .empty-tip {{ text-align: center; color: #6b7280; padding: 28px 12px; font-size: 14px; }}
</style>
</head>
<body>
  <!-- 第一層：標題與更新時間 -->
  <div class="header-card">
    <h1 class="header-title">📊 股價生命週期數據統計中心</h1>
    <div class="meta-line">彙整各市場「中斷滿 20 天」歸檔之波段紀錄 ｜ 以「中位數報酬」為基準、搭配「平均數」與「標準差 (σ)」評估爆發力與波動性 ｜ 系統更新：{updated_at}</div>
  </div>

  <!-- 第二層：市場別 / 歸檔日區間 / 部門別(多選) 全域篩選列 -->
  <div class="filter-bar">
    <div class="filter-group">
      <span class="filter-label">市場別：</span>
      <select id="marketSelect" class="filter-select" onchange="onMarketChange()"></select>
    </div>

    <div class="filter-group">
      <span class="filter-label">歸檔日：</span>
      <input type="date" id="archiveStartDate" class="filter-select" style="min-width:145px;" onchange="renderAll()" />
      <span style="font-size:13px; color:#5f6368;">～</span>
      <input type="date" id="archiveEndDate" class="filter-select" style="min-width:145px;" onchange="renderAll()" />
      <button type="button" class="btn-clear-date" onclick="clearArchiveDates()">清除</button>
    </div>

    <div class="filter-group">
      <span class="filter-label">部門別：</span>
      <div class="multi-select" id="sectorMulti">
        <button type="button" class="multi-btn" onclick="toggleSectorPanel(event)">
          <span id="sectorBtnText">全部部門</span>
          <span style="font-size:11px; color:#5f6368;">▼</span>
        </button>
        <div class="multi-panel" id="sectorPanel" onclick="event.stopPropagation()">
          <div class="multi-actions">
            <button type="button" onclick="selectAllSectors(true)">全選</button>
            <button type="button" onclick="selectAllSectors(false)">清除</button>
          </div>
          <div id="sectorOptions"></div>
        </div>
      </div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi-card"><div class="kpi-label">已歸檔波段總筆數</div><div class="kpi-val" id="kpiTotal">0</div></div>
    <div class="kpi-card"><div class="kpi-label">整體波段勝率</div><div class="kpi-val" id="kpiWinRate">-</div></div>
    <div class="kpi-card">
      <div class="kpi-label">中位數波段報酬率</div>
      <div class="kpi-val" id="kpiMedianRoi">-</div>
      <div class="kpi-sub" id="kpiAvgStdSub">平均：- ｜ 標準差：-</div>
    </div>
    <div class="kpi-card"><div class="kpi-label">平均維持天數</div><div class="kpi-val" id="kpiAvgDays">-</div></div>
    <div class="kpi-card"><div class="kpi-label">目前在榜中（未歸檔）</div><div class="kpi-val" id="kpiActive">0</div></div>
    <div class="kpi-card"><div class="kpi-label">中斷觀察中（1~20天）</div><div class="kpi-val" id="kpiBreak">0</div></div>
  </div>

  <div class="section-card">
    <h2 class="section-title">🎯 依「初始進榜策略」績效統計（拆解每筆歸檔的初始標籤）</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>策略標籤</th>
            <th>歸檔筆數</th>
            <th>獲利筆數</th>
            <th>勝率 (%)</th>
            <th>中位數報酬 (%)</th>
            <th>平均報酬 (%)</th>
            <th>標準差 (%)</th>
            <th>平均維持天數</th>
          </tr>
        </thead>
        <tbody id="strategyBody"></tbody>
      </table>
    </div>
  </div>

  <div class="section-card">
    <h2 class="section-title">📋 歸檔明細總表</h2>
    <div class="toolbar">
      <input type="text" id="searchInput" placeholder="搜尋代號、名稱、部門或標籤..." oninput="renderArchiveTable()">
      <select id="stratFilter" onchange="renderArchiveTable()">
        <option value="ALL">全部策略</option>
        <option value="強勢股">強勢股</option>
        <option value="創新高">創新高</option>
        <option value="三線開花">三線開花</option>
        <option value="量大強漲">量大強漲</option>
      </select>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>代碼</th><th>名稱</th><th>部門</th>
            <th class="sortable" id="th-startDate" onclick="setSort('startDate')">進榜日 ↕</th>
            <th>最後在榜日</th>
            <th class="sortable sort-active" id="th-archiveDate" onclick="setSort('archiveDate')">歸檔日 ↓</th>
            <th class="sortable" id="th-maintainDays" onclick="setSort('maintainDays')">維持天數 ↕</th>
            <th>初始標籤</th><th>歷程所有標籤</th>
            <th>進榜價</th><th>歸檔價</th>
            <th class="sortable" id="th-roiPct" onclick="setSort('roiPct')">波段報酬% ↕</th>
          </tr>
        </thead>
        <tbody id="archiveBody"></tbody>
      </table>
    </div>
  </div>

<script>
const MARKET_DATA = {data_json};
let sortKey = 'archiveDate';
let sortDesc = true;
let selectedSectors = new Set(); // 空集合代表不限（全部部門）

const marketSelect = document.getElementById('marketSelect');
Object.keys(MARKET_DATA).forEach(k => {{
  const opt = document.createElement('option');
  opt.value = k;
  opt.textContent = MARKET_DATA[k].label;
  marketSelect.appendChild(opt);
}});

// 點擊頁面其他地方自動關閉部門多選面板
document.addEventListener('click', () => {{
  document.getElementById('sectorPanel').classList.remove('open');
}});

function toggleSectorPanel(e) {{
  e.stopPropagation();
  document.getElementById('sectorPanel').classList.toggle('open');
}}

function clearArchiveDates() {{
  document.getElementById('archiveStartDate').value = '';
  document.getElementById('archiveEndDate').value = '';
  renderAll();
}}

function onMarketChange() {{
  selectedSectors.clear();
  populateGlobalFilters();
  renderAll();
}}

function populateGlobalFilters() {{
  const key = marketSelect.value;
  const rows = MARKET_DATA[key]?.archive || [];

  // 切換市場時清空日期區間
  document.getElementById('archiveStartDate').value = '';
  document.getElementById('archiveEndDate').value = '';

  // 部門別多選清單
  const secBox = document.getElementById('sectorOptions');
  const sectors = Array.from(new Set(rows.map(r => r.sector).filter(s => s && s !== '-'))).sort();
  if (sectors.length === 0) {{
    secBox.innerHTML = `<div class="multi-empty">目前尚無部門歸檔資料</div>`;
  }} else {{
    secBox.innerHTML = sectors.map(sec => {{
      const safeId = sec.replace(/"/g, '&quot;');
      const checked = selectedSectors.has(sec) ? 'checked' : '';
      return `<label class="multi-item">
        <input type="checkbox" value="${{safeId}}" ${{checked}} onchange="onSectorToggle(this)">
        <span>${{sec}}</span>
      </label>`;
    }}).join('');
  }}
  updateSectorBtnText(sectors.length);
}}

function onSectorToggle(cb) {{
  if (cb.checked) selectedSectors.add(cb.value);
  else selectedSectors.delete(cb.value);
  const totalSectors = document.querySelectorAll('#sectorOptions input[type="checkbox"]').length;
  updateSectorBtnText(totalSectors);
  renderAll();
}}

function selectAllSectors(selectAll) {{
  const cbs = document.querySelectorAll('#sectorOptions input[type="checkbox"]');
  selectedSectors.clear();
  cbs.forEach(cb => {{
    cb.checked = selectAll;
    if (selectAll) selectedSectors.add(cb.value);
  }});
  updateSectorBtnText(cbs.length);
  renderAll();
}}

function updateSectorBtnText(totalCount) {{
  const btn = document.getElementById('sectorBtnText');
  if (selectedSectors.size === 0 || (totalCount > 0 && selectedSectors.size === totalCount)) {{
    btn.textContent = '全部部門';
  }} else if (selectedSectors.size === 1) {{
    btn.textContent = Array.from(selectedSectors)[0];
  }} else {{
    btn.textContent = `已選 ${{selectedSectors.size}} 個部門`;
  }}
}}

function getGlobalFilteredArchive() {{
  const key = marketSelect.value;
  const rows = MARKET_DATA[key]?.archive || [];
  const startRaw = document.getElementById('archiveStartDate').value; // 格式 YYYY-MM-DD
  const endRaw = document.getElementById('archiveEndDate').value;
  const startDate = startRaw ? startRaw.replace(/-/g, '') : '';
  const endDate = endRaw ? endRaw.replace(/-/g, '') : '';

  return rows.filter(r => {{
    const d = String(r.archiveDate || '');
    if (startDate && (!d || d === '-' || d < startDate)) return false;
    if (endDate && (!d || d === '-' || d > endDate)) return false;
    if (selectedSectors.size > 0 && !selectedSectors.has(r.sector)) return false;
    return true;
  }});
}}

function updateSortHeaders() {{
  const labels = {{
    startDate: '進榜日',
    archiveDate: '歸檔日',
    maintainDays: '維持天數',
    roiPct: '波段報酬%'
  }};
  Object.keys(labels).forEach(k => {{
    const el = document.getElementById(`th-${{k}}`);
    if (!el) return;
    if (sortKey === k) {{
      el.classList.add('sort-active');
      el.textContent = `${{labels[k]}} ${{sortDesc ? '↓' : '↑'}}`;
    }} else {{
      el.classList.remove('sort-active');
      el.textContent = `${{labels[k]}} ↕`;
    }}
  }});
}}

function setSort(key) {{
  if (sortKey === key) sortDesc = !sortDesc;
  else {{ sortKey = key; sortDesc = true; }}
  updateSortHeaders();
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

function calcStdDev(arr) {{
  // 樣本標準差 (n - 1)；若筆數小於 2 則回傳 null
  if (!arr || arr.length < 2) return null;
  const nums = arr.map(Number);
  const mean = nums.reduce((s, v) => s + v, 0) / nums.length;
  const variance = nums.reduce((s, v) => s + Math.pow(v - mean, 2), 0) / (nums.length - 1);
  return Math.sqrt(variance);
}}

function renderAll() {{
  const key = marketSelect.value;
  const m = MARKET_DATA[key] || {{ archive: [], activeCount: 0, breakCount: 0 }};
  const rows = getGlobalFilteredArchive();

  document.getElementById('kpiTotal').textContent = rows.length;
  document.getElementById('kpiActive').textContent = m.activeCount || 0;
  document.getElementById('kpiBreak').textContent = m.breakCount || 0;

  if (rows.length === 0) {{
    document.getElementById('kpiWinRate').textContent = '-';
    document.getElementById('kpiMedianRoi').textContent = '-';
    document.getElementById('kpiAvgStdSub').textContent = '平均：- ｜ 標準差：-';
    document.getElementById('kpiAvgDays').textContent = '-';
  }} else {{
    const wins = rows.filter(r => Number(r.roiPct || 0) > 0).length;
    const rois = rows.map(r => Number(r.roiPct || 0));
    const medRoi = calcMedian(rois);
    const avgRoi = rois.reduce((s, v) => s + v, 0) / rows.length;
    const stdRoi = calcStdDev(rois);
    const avgDays = rows.reduce((s, r) => s + Number(r.maintainDays || 0), 0) / rows.length;
    const stdText = stdRoi !== null ? `${{stdRoi.toFixed(2)}}%` : '-';

    document.getElementById('kpiWinRate').textContent = `${{(wins / rows.length * 100).toFixed(1)}}%`;
    document.getElementById('kpiMedianRoi').innerHTML = `<span class="${{medRoi >= 0 ? 'pos' : 'neg'}}">${{fmtPct(medRoi)}}</span>`;
    document.getElementById('kpiAvgStdSub').innerHTML = `平均：<span class="${{avgRoi >= 0 ? 'pos' : 'neg'}}">${{fmtPct(avgRoi)}}</span> ｜ 標準差：${{stdText}}`;
    document.getElementById('kpiAvgDays').textContent = `${{avgDays.toFixed(1)}} 天`;
  }}

  // 策略拆解統計（中位數為主、平均數與標準差為輔）
  const sBody = document.getElementById('strategyBody');
  const strats = ['強勢股', '創新高', '三線開花', '量大強漲'];
  sBody.innerHTML = strats.map(st => {{
    const hit = rows.filter(r => String(r.initialTags || r.allTags || '').includes(st));
    if (hit.length === 0) {{
      return `<tr><td><b>${{st}}</b></td><td>0</td><td>0</td><td>-</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>`;
    }}
    const w = hit.filter(r => Number(r.roiPct || 0) > 0).length;
    const hitRois = hit.map(r => Number(r.roiPct || 0));
    const med = calcMedian(hitRois);
    const ar = hitRois.reduce((s, v) => s + v, 0) / hit.length;
    const sd = calcStdDev(hitRois);
    const ad = hit.reduce((s, r) => s + Number(r.maintainDays || 0), 0) / hit.length;
    return `<tr>
      <td><b>${{st}}</b></td>
      <td>${{hit.length}}</td>
      <td>${{w}}</td>
      <td>${{(w / hit.length * 100).toFixed(1)}}%</td>
      <td class="${{med >= 0 ? 'pos' : 'neg'}}">${{fmtPct(med)}}</td>
      <td class="${{ar >= 0 ? 'pos' : 'neg'}}">${{fmtPct(ar)}}</td>
      <td>${{sd !== null ? sd.toFixed(2) + '%' : '-'}}</td>
      <td>${{ad.toFixed(1)}} 天</td>
    </tr>`;
  }}).join('');

  renderArchiveTable();
}}

function renderArchiveTable() {{
  const rows = getGlobalFilteredArchive().slice();
  const q = (document.getElementById('searchInput').value || '').trim().toUpperCase();
  const st = document.getElementById('stratFilter').value;

  let filtered = rows.filter(r => {{
    if (st !== 'ALL' && !String(r.initialTags || r.allTags || '').includes(st)) return false;
    if (q) {{
      const txt = `${{r.fullTicker || ''}} ${{r.name || ''}} ${{r.sector || ''}} ${{r.allTags || ''}}`.toUpperCase();
      if (!txt.includes(q)) return false;
    }}
    return true;
  }});

  filtered.sort((a, b) => {{
    const isStrKey = (sortKey === 'archiveDate' || sortKey === 'startDate');
    const va = isStrKey ? String(a[sortKey] || '') : Number(a[sortKey] || 0);
    const vb = isStrKey ? String(b[sortKey] || '') : Number(b[sortKey] || 0);
    if (va < vb) return sortDesc ? 1 : -1;
    if (va > vb) return sortDesc ? -1 : 1;
    return 0;
  }});

  const tbody = document.getElementById('archiveBody');
  if (filtered.length === 0) {{
    tbody.innerHTML = `<tr><td colspan="12" class="empty-tip">目前篩選條件下尚無已歸檔紀錄（需等待標的連續中斷滿 20 個交易日後自動寫入）。</td></tr>`;
    return;
  }}

  tbody.innerHTML = filtered.map(r => {{
    const roi = Number(r.roiPct || 0);
    return `<tr>
      <td><b>${{r.fullTicker || '-'}}</b></td>
      <td style="text-align:left">${{r.name || '-'}}</td>
      <td>${{r.sector || '-'}}</td>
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

populateGlobalFilters();
updateSortHeaders();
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
