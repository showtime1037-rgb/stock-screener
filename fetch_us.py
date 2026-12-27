import datetime
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

# ==========================================
# 設定區：美股時區與合併總表參數
# ==========================================
US_TZ = ZoneInfo("America/New_York")
TV_AMERICA_ENDPOINT = "https://scanner.tradingview.com/america/scan"

DATA_DIR = "data/us"
HTML_PATH = "docs/us.html"

LARGE_CAP_THRESHOLD = 4_500_000_000  # 45 億 USD：區分大型 / 小型
MAX_BREAK_DAYS = 20

# 基礎濾網：合併大型與小型（市值 >= 3億 USD、股價 >= 10 USD）
BASE_FILTERS = [
    {"left": "exchange", "operation": "in_range", "right": ["NYSE", "NASDAQ", "AMEX"]},
    {"left": "type", "operation": "equal", "right": "stock"},
    {"left": "subtype", "operation": "in_range", "right": ["common", "foreign-issuer"]},
    {"left": "market_cap_basic", "operation": "egreater", "right": 300_000_000},
    {"left": "close", "operation": "egreater", "right": 10},
]

# 4大選股策略條件
STRATEGIES = {
    "STRONG": {
        "label": "強勢股",
        "extra_filters": [
            {"left": "Value.Traded", "operation": "egreater", "right": 15_000_000},
            {"left": "close", "operation": "greater", "right": "SMA50"},
            {"left": "SMA50", "operation": "greater", "right": "SMA150"},
            {"left": "SMA150", "operation": "greater", "right": "SMA200"},
            {"left": "Perf.6M", "operation": "egreater", "right": 20},
        ],
        "sort_by": "Perf.1M",
    },
    "NEW_HIGH": {
        "label": "創新高",
        "extra_filters": [
            {"left": "Value.Traded", "operation": "egreater", "right": 15_000_000},
            {"left": "high", "operation": "egreater", "right": "price_52_week_high"},
            {"left": "Perf.1M", "operation": "nempty"},
        ],
        "sort_by": "Perf.1M",
    },
    "TRIPLE_LINE": {
        "label": "三線開花",
        "extra_filters": [
            {"left": "Value.Traded", "operation": "egreater", "right": 15_000_000},
            {"left": "close", "operation": "greater", "right": "SMA9"},
            {"left": "SMA9", "operation": "greater", "right": "SMA20"},
            {"left": "SMA20", "operation": "greater", "right": "SMA50"},
            {"left": "high", "operation": "egreater", "right": "High.3M"},
            {"left": "Perf.1M", "operation": "nempty"},
        ],
        "sort_by": "Perf.1M",
    },
    "HIGH_VOL": {
        "label": "量大強漲",
        "extra_filters": [
            {"left": "Value.Traded", "operation": "egreater", "right": 15_000_000},
            {"left": "relative_volume_10d_calc", "operation": "egreater", "right": 2.5},
            {"left": "change", "operation": "egreater", "right": 3.5},
            {"left": "high", "operation": "egreater", "right": "High.1M"},
            {"left": "Perf.1M", "operation": "nempty"},
        ],
        "sort_by": "relative_volume_10d_calc",
    },
}


def tv_post(payload, retries=3):
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                TV_AMERICA_ENDPOINT,
                data=data,
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            wait = 5 * (attempt + 1)
            print(f"⚠️ TradingView 請求失敗 (第 {attempt+1} 次)：{e}，等待 {wait} 秒後重試...")
            time.sleep(wait)
    return None


def get_us_latest_trade_date():
    """以 SPY 官方時間戳記驗證最新美股交易日"""
    payload = {
        "symbols": {"tickers": ["AMEX:SPY"]},
        "columns": ["name", "close", "Perf.1M", "time"],
    }
    res = tv_post(payload)
    if not res or not res.get("data"):
        print("❌ 無法取得 SPY 交易日期，觸發熔斷停止執行！")
        sys.exit(1)
    ts = res["data"][0]["d"][3]
    if not ts:
        sys.exit(1)
    dt_ny = datetime.datetime.fromtimestamp(ts, tz=US_TZ)
    return dt_ny.strftime("%Y%m%d")


def get_benchmark_perfs():
    """同時取得 SPY (大型股基準) 與 IWM (小型股基準) 近1月表現"""
    payload = {"symbols": {"tickers": ["AMEX:SPY", "AMEX:IWM"]}, "columns": ["Perf.1M"]}
    res = tv_post(payload)
    perfs = {"LARGE": 0.0, "SMALL": 0.0}
    if res and res.get("data"):
        for item in res["data"]:
            sym = item.get("s", "")
            val = item["d"][0]
            if val is not None:
                if "SPY" in sym:
                    perfs["LARGE"] = round(float(val), 2)
                elif "IWM" in sym:
                    perfs["SMALL"] = round(float(val), 2)
    return perfs


def fetch_strategy_hits(strat_cfg, bench_perfs):
    payload = {
        "filter": BASE_FILTERS + strat_cfg["extra_filters"],
        "options": {"lang": "en"},
        "symbols": {"query": {"types": []}, "tickers": []},
        "columns": [
            "name",               # 0
            "description",        # 1
            "sector",             # 2
            "industry",           # 3
            "Perf.1M",            # 4
            "close",              # 5
            "exchange",           # 6
            "market_cap_basic",   # 7
        ],
        "sort": {"sortBy": strat_cfg["sort_by"], "sortOrder": "desc"},
        "range": [0, 500],
    }
    res = tv_post(payload)
    hits = {}
    if not res or not res.get("data"):
        return hits

    for item in res["data"]:
        full_ticker = item.get("s", "")
        d = item.get("d", [])
        if not full_ticker or len(d) < 8:
            continue
        code = str(d[0] or "")
        name = str(d[1] or "")
        sector = str(d[2] or "-")
        industry = str(d[3] or "-")
        perf_1m = round(float(d[4] or 0.0), 2)
        close = round(float(d[5] or 0.0), 2)
        mkt_cap = float(d[7] or 0.0)

        cap_tier = "LARGE" if mkt_cap >= LARGE_CAP_THRESHOLD else "SMALL"
        cap_label = "大型" if cap_tier == "LARGE" else "小型"
        bench_perf = bench_perfs[cap_tier]
        rs_1m = round(perf_1m - bench_perf, 2)

        hits[full_ticker] = {
            "fullTicker": full_ticker,
            "code": code,
            "name": name,
            "sector": sector,
            "industry": industry,
            "perf1M": perf_1m,
            "rs1M": rs_1m,
            "close": close,
            "marketCapB": round(mkt_cap / 1e9, 2),
            "capTier": cap_tier,
            "capLabel": cap_label,
            "tag": strat_cfg["label"],
        }
    return hits


def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def main():
    force_run = os.environ.get("FORCE_RUN", "false").lower() == "true"
    trade_date = get_us_latest_trade_date()
    print(f"美股官方最新交易日：{trade_date}")

    cache_path = os.path.join(DATA_DIR, "lifecycle_cache.json")
    archive_path = os.path.join(DATA_DIR, "lifecycle_archive.json")
    history_path = os.path.join(DATA_DIR, "history", f"{trade_date}.json")

    if os.path.exists(history_path) and not force_run:
        print(f"ℹ️ {trade_date} 美股快照已存在，跳過重複更新（防呆鎖生效）。")
        return

    bench_perfs = get_benchmark_perfs()
    print(f"基準表現｜SPY (大型): {bench_perfs['LARGE']:+.2f}% ｜ IWM (小型): {bench_perfs['SMALL']:+.2f}%")

    # 1. 抓取 4 大策略並合併為單一清單
    today_hits = {}
    for _, s_cfg in STRATEGIES.items():
        hits = fetch_strategy_hits(s_cfg, bench_perfs)
        print(f"  - {s_cfg['label']}: {len(hits)} 檔")
        for ticker, info in hits.items():
            if ticker in today_hits:
                if info["tag"] not in today_hits[ticker]["tags"]:
                    today_hits[ticker]["tags"].append(info["tag"])
                today_hits[ticker]["rs1M"] = max(today_hits[ticker]["rs1M"], info["rs1M"])
                today_hits[ticker]["perf1M"] = max(today_hits[ticker]["perf1M"], info["perf1M"])
            else:
                today_hits[ticker] = {**info, "tags": [info["tag"]]}
        time.sleep(1.5)

    # 2. 載入單一快取並執行生命週期狀態機
    prev_cache = load_json(cache_path, {})
    archive_list = load_json(archive_path, [])
    next_cache = {}
    display_rows = []

    all_tickers = set(today_hits.keys()) | set(prev_cache.keys())
    for ticker in all_tickers:
        t_item = today_hits.get(ticker)
        p_rec = prev_cache.get(ticker)

        if t_item:
            if not p_rec:
                status = "全新"
                raw_status = "NEW"
                maintain_days = 1
                brand_new_tags = list(t_item["tags"])
                cycle_seen = list(t_item["tags"])
                start_date = trade_date
                entry_price = t_item["close"]
                initial_tags = ", ".join(t_item["tags"])
                cap_moved = ""
            else:
                maintain_days = p_rec.get("maintainDays", 0) + 1
                start_date = p_rec.get("startDate", trade_date)
                entry_price = p_rec.get("entryPrice") or t_item["close"]
                initial_tags = p_rec.get("initialTags", ", ".join(t_item["tags"]))

                # 記錄跨規模遷移（例如 小型 -> 大型），不斷鏈
                prev_cap = p_rec.get("capTier", t_item["capTier"])
                cap_moved = f"{'小型' if prev_cap == 'SMALL' else '大型'}→{t_item['capLabel']}" if prev_cap != t_item["capTier"] else ""

                # 規則：「量大強漲」在榜內每次皆可觸發「新增」；其餘 3 個標籤同一維持期只觸發一次
                non_vol_seen = {t for t in p_rec.get("cycleSeenTags", []) if t != "量大強漲"}
                brand_new_tags = []
                for tg in t_item["tags"]:
                    if tg == "量大強漲":
                        brand_new_tags.append(tg)
                    elif tg not in non_vol_seen:
                        brand_new_tags.append(tg)
                        non_vol_seen.add(tg)

                cycle_seen = list(non_vol_seen | set(t_item["tags"]))
                if brand_new_tags:
                    status = "新增"
                    raw_status = "NEW_TAG"
                else:
                    status = f"維持 {maintain_days} 天"
                    raw_status = "MAINTAIN"

            rec = {
                "fullTicker": ticker,
                "code": t_item["code"],
                "name": t_item["name"],
                "sector": t_item["sector"],
                "industry": t_item["industry"],
                "marketCapB": t_item["marketCapB"],
                "capTier": t_item["capTier"],
                "capLabel": t_item["capLabel"],
                "capMoved": cap_moved,
                "tags": t_item["tags"],
                "brandNewTags": brand_new_tags,
                "perf1M": t_item["perf1M"],
                "rs1M": t_item["rs1M"],
                "close": t_item["close"],
                "statusText": status,
                "rawStatus": raw_status,
                "maintainDays": maintain_days,
                "breakDays": 0,
                "inCycle": True,
                "cycleSeenTags": cycle_seen,
                "startDate": start_date,
                "lastActiveDate": trade_date,
                "entryPrice": entry_price,
                "initialTags": initial_tags,
            }
            next_cache[ticker] = rec
            display_rows.append(rec)

        elif p_rec:
            break_days = 1 if p_rec.get("inCycle") else p_rec.get("breakDays", 1) + 1
            if break_days <= MAX_BREAK_DAYS:
                rec = {
                    **p_rec,
                    "tags": [],
                    "brandNewTags": [],
                    "capMoved": "",
                    "statusText": f"中斷 {break_days} 天",
                    "rawStatus": "BREAK",
                    "breakDays": break_days,
                    "inCycle": False,
                }
                next_cache[ticker] = rec
                display_rows.append(rec)
            else:
                entry_p = p_rec.get("entryPrice") or 0
                exit_p = p_rec.get("close") or 0
                roi = round((exit_p - entry_p) / entry_p * 100, 2) if entry_p > 0 and exit_p > 0 else 0
                archive_list.append({
                    "market": "US",
                    "capTierAtExit": p_rec.get("capLabel", "-"),
                    "fullTicker": ticker,
                    "name": p_rec.get("name", ""),
                    "industry": p_rec.get("industry", "-"),
                    "startDate": p_rec.get("startDate", "-"),
                    "endDate": p_rec.get("lastActiveDate", "-"),
                    "maintainDays": p_rec.get("maintainDays", 1),
                    "allTags": ", ".join(p_rec.get("cycleSeenTags", [])),
                    "archiveDate": trade_date,
                    "entryPrice": entry_p,
                    "exitPrice": exit_p,
                    "roiPct": roi,
                    "initialTags": p_rec.get("initialTags", "-"),
                })

    # 排序：全新 > 新增 > 維持 > 中斷
    order = {"NEW": 1, "NEW_TAG": 2, "MAINTAIN": 3, "BREAK": 4}
    display_rows.sort(key=lambda x: (order.get(x["rawStatus"], 9), x["breakDays"], -x["rs1M"]))

    save_json(cache_path, next_cache)
    save_json(archive_path, archive_list)
    save_json(history_path, {
        "date": trade_date,
        "benchmarks": bench_perfs,
        "count": len(display_rows),
        "rows": display_rows,
    })
    generate_html(trade_date, bench_perfs, display_rows)
    print(f"✅ 美股合併總表完成！共輸出 {len(display_rows)} 檔至 {HTML_PATH}")


def generate_html(trade_date, bench_perfs, rows):
    os.makedirs(os.path.dirname(HTML_PATH), exist_ok=True)
    rows_json = json.dumps(rows, ensure_ascii=False)
    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>美股選股總戰情 - {trade_date}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; margin: 20px; background: #f8f9fa; color: #202124; }}
  .nav {{ margin-bottom: 14px; display: flex; gap: 10px; flex-wrap: wrap; }}
  .nav a {{ padding: 8px 14px; background: #fff; border: 1px solid #dadce0; border-radius: 6px; text-decoration: none; color: #1a73e8; font-weight: 600; }}
  .toolbar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin: 12px 0; }}
  .filters {{ display: flex; gap: 6px; flex-wrap: wrap; }}
  .filter-btn {{ padding: 7px 14px; border: 1px solid #dadce0; background: #fff; color: #3c4043; border-radius: 20px; cursor: pointer; font-weight: 600; font-size: 13px; }}
  .filter-btn.active {{ background: #202124; color: #fff; border-color: #202124; }}
  button.action {{ padding: 8px 12px; border: none; border-radius: 6px; cursor: pointer; font-weight: 600; color: #fff; background: #1a73e8; font-size: 13px; }}
  button.orange {{ background: #ff9900; }}
  button.cyan {{ background: #008b8b; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
  th, td {{ padding: 8px 10px; border-bottom: 1px solid #e0e0e0; text-align: center; }}
  th {{ background: #202124; color: #fff; position: sticky; top: 0; }}
  tr.NEW {{ background: #fff3e0; }}
  tr.NEW_TAG {{ background: #e0f7fa; }}
  tr.BREAK {{ background: #f3f3f3; color: #666; }}
  .red-bold {{ color: #d93025; font-weight: bold; }}
  .badge {{ padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 600; }}
  .badge-LARGE {{ background: #e8f0fe; color: #1967d2; }}
  .badge-SMALL {{ background: #fef7e0; color: #b06000; }}
</style>
</head>
<body>
  <div class="nav">
    <a href="index.html">🇹🇼 台股選股戰情室</a>
    <a href="us.html" style="background:#e8f0fe;">🇺🇸 美股選股總戰情</a>
  </div>
  <div style="margin-bottom:8px;">
    <h2 style="margin:0 0 4px 0;">🇺🇸 美股選股總戰情 ({trade_date})</h2>
    <small>
      基準：大型股比 <b>SPY ({bench_perfs['LARGE']:+.2f}%)</b> ｜ 小型股比 <b>IWM ({bench_perfs['SMALL']:+.2f}%)</b>
      ｜ 當前顯示：<b id="countLabel">0</b> 檔
    </small>
  </div>
  <div class="toolbar">
    <div class="filters">
      <button class="filter-btn active" onclick="setFilter('ALL', this)">全部美股</button>
      <button class="filter-btn" onclick="setFilter('LARGE', this)">大型股 (≥45億USD)</button>
      <button class="filter-btn" onclick="setFilter('SMALL', this)">小型飆股 (3~45億USD)</button>
    </div>
    <div style="display:flex; gap:8px; flex-wrap:wrap;">
      <button class="action orange" onclick="copyList('NEW')">🟠 複製全新</button>
      <button class="action cyan" onclick="copyList('HIGHLIGHT')">⚡ 複製全新+新增</button>
      <button class="action" onclick="copyList('ACTIVE')">📋 複製維持中</button>
    </div>
  </div>
  <table>
    <thead>
      <tr>
        <th>狀態</th><th>規模</th><th>完整代碼</th><th>代號</th><th>名稱</th><th>部門</th><th>產業</th><th>策略標籤</th><th>市值(億USD)</th><th>收盤價</th><th>近1月%</th><th>RS超額%</th>
      </tr>
    </thead>
    <tbody id="tbody"></tbody>
  </table>
<script>
const ALL_ROWS = {rows_json};
let currentFilter = 'ALL';

function getFilteredRows() {{
  if (currentFilter === 'ALL') return ALL_ROWS;
  return ALL_ROWS.filter(r => r.capTier === currentFilter);
}}

function setFilter(mode, btn) {{
  currentFilter = mode;
  document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderTable();
}}

function renderTable() {{
  const rows = getFilteredRows();
  document.getElementById('countLabel').innerText = rows.length;
  const tbody = document.getElementById('tbody');
  tbody.innerHTML = '';
  rows.forEach(r => {{
    const tagsHtml = (r.tags || []).map(t => (r.rawStatus === 'NEW_TAG' && (r.brandNewTags || []).includes(t)) ? `<span class="red-bold">${{t}}</span>` : t).join(', ');
    const moveNote = r.capMoved ? ` <small style="color:#d93025;">(${{r.capMoved}})</small>` : '';
    const tr = document.createElement('tr');
    tr.className = r.rawStatus;
    tr.innerHTML = `
      <td>${{r.statusText}}</td>
      <td><span class="badge badge-${{r.capTier}}">${{r.capLabel}}</span>${{moveNote}}</td>
      <td>${{r.fullTicker}}</td>
      <td>${{r.code}}</td>
      <td style="text-align:left">${{r.name}}</td>
      <td>${{r.sector}}</td>
      <td>${{r.industry}}</td>
      <td>${{tagsHtml}}</td>
      <td>${{r.marketCapB ? r.marketCapB.toFixed(1) : '-'}}</td>
      <td>${{r.close}}</td>
      <td>${{r.perf1M.toFixed(2)}}%</td>
      <td><b>${{r.rs1M.toFixed(2)}}</b></td>`;
    tbody.appendChild(tr);
  }});
}}

function copyList(mode) {{
  const rows = getFilteredRows();
  let list = [];
  if (mode === 'NEW') list = rows.filter(r => r.rawStatus === 'NEW');
  else if (mode === 'HIGHLIGHT') list = rows.filter(r => r.rawStatus === 'NEW' || r.rawStatus === 'NEW_TAG');
  else list = rows.filter(r => r.rawStatus !== 'BREAK');
  const txt = list.map(r => r.fullTicker).join(',');
  navigator.clipboard.writeText(txt).then(() => alert(`已複製 ${{list.length}} 檔 TradingView 代號！（視角：${{currentFilter}}）`));
}}

renderTable();
</script>
</body>
</html>"""
    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    main()
