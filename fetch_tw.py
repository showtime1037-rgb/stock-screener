import datetime
import glob
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

TW_TZ = ZoneInfo("Asia/Taipei")
FORCE_RUN = os.environ.get("FORCE_RUN", "false").lower() == "true"
HISTORY_DIR = "data/history"
MAX_HISTORY_DAYS = 60

TRANSLATION_MAP = {
    "Electronic Technology": "電子科技", "Technology Services": "資訊服務",
    "Producer Manufacturing": "生產製造", "Process Industries": "加工工業",
    "Consumer Durables": "耐用消費品", "Non-Energy Minerals": "非能源礦產",
    "Finance": "金融業", "Retail Trade": "零售業", "Commercial Services": "商業服務",
    "Transportation": "運輸業", "Health Technology": "醫療科技",
    "Health Services": "醫療保健服務", "Consumer Non-Durables": "非耐用消費品",
    "Consumer Services": "消費者服務", "Communications": "通訊傳播",
    "Utilities": "公用事業", "Distribution Services": "配銷通路",
    "Industrial Services": "工業服務", "Energy Minerals": "能源礦產",
    "Miscellaneous": "其他綜合", "Semiconductors": "半導體",
    "Electronic Components": "電子零組件", "Computer Processing Hardware": "電腦週邊硬體",
    "Electronic Equipment/Instruments": "電子設備儀器", "Telecommunications Equipment": "電信通信設備",
    "Electrical Products": "電子電工產品", "Industrial Machinery": "工業機械",
    "Auto Parts: OEM": "汽車零組件", "Motor Vehicles": "汽車車輛",
    "Packaged Software": "套裝軟體", "Information Technology Services": "資訊技術服務",
    "Data Processing Services": "數據處理服務", "Major Banks": "金控與主要銀行",
    "Regional Banks": "商業銀行", "Investment Managers": "投資管理/租賃",
    "Finance/Rental/Leasing": "租賃金融", "Life/Health Insurance": "人壽保險",
    "Property/Casualty Insurance": "產物保險", "Medical Specialties": "醫療特殊材料/器材",
    "Biotechnology": "生物科技", "Pharmaceuticals: Major": "製藥",
    "Pharmaceuticals: Other": "生技製藥", "Chemicals: Major Diversified": "綜合化學",
    "Chemicals: Specialty": "特用化學品", "Steel": "鋼鐵工業",
    "Metal Fabrication": "金屬製品", "Textiles": "紡織工業",
    "Apparel/Footwear": "製鞋成衣", "Air Freight/Couriers": "航空航運",
    "Marine Shipping": "航運海運", "Real Estate Development": "營建建材",
    "Construction Materials": "水泥水泥製品", "Food: Meat/Poultry/Fish": "食品肉品",
    "Beverages: Non-Alcoholic": "非酒精飲料", "General Merchandise Stores": "綜合零售百貨",
    "Wholesale Distributors": "貿易百貨通路"
}

def translate_text(val):
    if not val or val == "-":
        return "-"
    s = str(val).strip()
    return TRANSLATION_MAP.get(s, s)

STRATEGY_META = {
    "STRONG": {
        "title": "強勢股",
        "desc": "條件：成交額 ≥ 1.5億、30日均量 ≥ 300張、股價 > 150MA 與 > 200MA",
        "filters": [
            {"left": "Value.Traded", "operation": "egreater", "right": 150000000},
            {"left": "average_volume_30d_calc", "operation": "egreater", "right": 300000},
            {"left": "Perf.1M", "operation": "nempty"},
            {"left": "close", "operation": "greater", "right": "SMA150"},
            {"left": "close", "operation": "greater", "right": "SMA200"}
        ],
        "columns": ["name", "description", "sector", "industry", "Perf.1M", "exchange", "Value.Traded", "close"],
        "sortBy": "Perf.1M",
        "hasTurnover": True
    },
    "NEW_HIGH": {
        "title": "創新高",
        "desc": "條件：收盤 > 15元、成交量 > 1,000張、最高價 ≥ 52週新高",
        "filters": [
            {"left": "close", "operation": "greater", "right": 15},
            {"left": "volume", "operation": "greater", "right": 1000000},
            {"left": "Perf.1M", "operation": "nempty"},
            {"left": "high", "operation": "egreater", "right": "price_52_week_high"}
        ],
        "columns": ["name", "description", "sector", "industry", "Perf.1M", "exchange", "close"],
        "sortBy": "Perf.1M",
        "hasTurnover": False
    },
    "TRIPLE_LINE": {
        "title": "三線開花",
        "desc": "條件：收盤 > 15元、量 > 1,000張、收盤 > SMA9 > SMA20 > SMA50、最高價 ≥ 3個月新高",
        "filters": [
            {"left": "close", "operation": "greater", "right": 15},
            {"left": "volume", "operation": "greater", "right": 1000000},
            {"left": "Perf.1M", "operation": "nempty"},
            {"left": "close", "operation": "greater", "right": "SMA9"},
            {"left": "SMA9", "operation": "greater", "right": "SMA20"},
            {"left": "SMA20", "operation": "greater", "right": "SMA50"},
            {"left": "high", "operation": "egreater", "right": "High.3M"}
        ],
        "columns": ["name", "description", "sector", "industry", "Perf.1M", "exchange", "close"],
        "sortBy": "Perf.1M",
        "hasTurnover": False
    },
    "HIGH_VOL": {
        "title": "量大強漲",
        "desc": "條件：量 > 1,000張、10日相對量 ≥ 2.5、漲幅 ≥ 3.5%、最高價 ≥ 1個月新高",
        "filters": [
            {"left": "volume", "operation": "greater", "right": 1000000},
            {"left": "relative_volume_10d_calc", "operation": "egreater", "right": 2.5},
            {"left": "change", "operation": "egreater", "right": 3.5},
            {"left": "high", "operation": "egreater", "right": "High.1M"},
            {"left": "Perf.1M", "operation": "nempty"}
        ],
        "columns": ["name", "description", "sector", "industry", "Perf.1M", "exchange", "change", "relative_volume_10d_calc", "close"],
        "sortBy": "relative_volume_10d_calc",
        "hasTurnover": False
    }
}

def fetch_json(url, payload=None, retries=3, timeout=60):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"User-Agent": "Mozilla/5.0"}
    if data is not None:
        headers["Content-Type"] = "application/json"

    last_err = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            wait_sec = attempt * 6
            print(f"⚠️ 請求失敗 ({attempt}/{retries}): {e}，等待 {wait_sec} 秒重試...")
            time.sleep(wait_sec)
    raise last_err

def parse_roc_date(roc_str):
    s = str(roc_str).strip()
    if len(s) == 7 and s.isdigit():
        return f"{int(s[:3]) + 1911}{s[3:]}"
    return s

def load_historical_sets(current_date_str):
    """讀取前 20 個交易日快照，回傳各策略過去出現過的代碼集合"""
    os.makedirs(HISTORY_DIR, exist_ok=True)
    files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)
    past_files = []
    for f in files:
        fname = os.path.basename(f).replace(".json", "")
        if fname.isdigit() and len(fname) == 8 and fname < current_date_str:
            past_files.append(f)
    past_files = past_files[:20]

    hist_sets = {k: set() for k in STRATEGY_META.keys()}
    for f in past_files:
        try:
            with open(f, "r", encoding="utf-8") as fp:
                snap = json.load(fp)
                strategies = snap.get("strategies", {})
                for k in STRATEGY_META.keys():
                    for item in strategies.get(k, []):
                        hist_sets[k].add(item["tv"])
                        hist_sets[k].add(item["code"])
        except Exception as e:
            print(f"⚠️ 讀取歷史檔 {f} 失敗：{e}")
    return hist_sets, len(past_files)

def prune_old_history():
    files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)
    if len(files) > MAX_HISTORY_DAYS:
        for old_f in files[MAX_HISTORY_DAYS:]:
            try:
                os.remove(old_f)
                print(f"🧹 已清理超過 {MAX_HISTORY_DAYS} 天舊快照：{old_f}")
            except Exception:
                pass

def generate_html(data_date, index_perf_1m, results, hist_count, update_time_str):
    os.makedirs("docs", exist_ok=True)
    payload_json = json.dumps({
        "date": data_date,
        "indexPerf1M": index_perf_1m,
        "histCount": hist_count,
        "updateTime": update_time_str,
        "meta": {k: {"title": v["title"], "desc": v["desc"], "hasTurnover": v["hasTurnover"]} for k, v in STRATEGY_META.items()},
        "strategies": results
    }, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>台股 4 合 1 選股戰情室 | {data_date}</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --card: #ffffff;
      --primary: #1a73e8;
      --primary-hover: #1557b0;
      --warn: #f9ab00;
      --warn-bg: #fff8e1;
      --text: #202124;
      --muted: #5f6368;
      --border: #dadce0;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans TC", sans-serif;
      background: var(--bg);
      color: var(--text);
      margin: 0;
      padding: 20px;
    }}
    .container {{ max-width: 1180px; margin: 0 auto; }}
    .header {{
      background: var(--card);
      padding: 20px 24px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      margin-bottom: 14px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }}
    .header h1 {{ margin: 0 0 6px 0; font-size: 22px; }}
    .meta {{ color: var(--muted); font-size: 13px; }}
    .tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-bottom: 14px;
    }}
    .tab-btn {{
      padding: 10px 18px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--card);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      color: var(--text);
      transition: all 0.15s;
    }}
    .tab-btn.active {{
      background: var(--primary);
      color: #fff;
      border-color: var(--primary);
    }}
    .toolbar {{
      background: var(--card);
      padding: 14px 18px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      margin-bottom: 14px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
      justify-content: space-between;
    }}
    .toolbar-left {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; flex: 1; }}
    .toolbar-right {{ display: flex; flex-wrap: wrap; gap: 8px; }}
    input[type="text"], select {{
      padding: 8px 12px;
      border: 1px solid var(--border);
      border-radius: 6px;
      font-size: 14px;
    }}
    input[type="text"] {{ min-width: 200px; flex: 1; }}
    .btn {{
      padding: 9px 14px;
      border: none;
      border-radius: 6px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      color: white;
      background: var(--primary);
    }}
    .btn:hover {{ background: var(--primary-hover); }}
    .btn-new {{ background: #e37400; }}
    .btn-new:hover {{ background: #b06000; }}
    .strategy-desc {{
      font-size: 13px;
      color: var(--muted);
      margin: 0 0 8px 4px;
    }}
    .table-wrap {{
      background: var(--card);
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      overflow-x: auto;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #eceff1; text-align: center; white-space: nowrap; }}
    th {{ background: #202124; color: white; position: sticky; top: 0; font-weight: 600; }}
    tr.is-new {{ background: #ffffcc; }}
    tr:hover {{ background: #f1f3f4; }}
    tr.is-new:hover {{ background: #fff3a1; }}
    .pos {{ color: #d93025; font-weight: 600; }}
    .neg {{ color: #188038; font-weight: 600; }}
    .badge-new {{
      display: inline-block;
      background: #f9ab00;
      color: #202124;
      font-size: 11px;
      font-weight: 700;
      padding: 2px 6px;
      border-radius: 4px;
      margin-left: 4px;
    }}
    .toast {{
      position: fixed;
      bottom: 24px;
      left: 50%;
      transform: translateX(-50%);
      background: #202124;
      color: white;
      padding: 10px 20px;
      border-radius: 8px;
      font-size: 14px;
      display: none;
      z-index: 1000;
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>📈 台股 4 合 1 選股戰情室</h1>
        <div class="meta">
          官方資料日期：<strong>{data_date}</strong> ｜
          加權指數近 1 月：<strong>{index_perf_1m:+.2f}%</strong> ｜
          比對歷史：<strong>{hist_count}</strong> 個交易日 ｜
          更新時間：{update_time_str}
        </div>
      </div>
    </div>

    <div class="tabs" id="tabs"></div>

    <div class="toolbar">
      <div class="toolbar-left">
        <input type="text" id="searchInput" placeholder="搜尋代號、名稱或產業..." oninput="renderTable()" />
        <label style="font-size:13px; cursor:pointer; display:flex; align-items:center; gap:4px;">
          <input type="checkbox" id="onlyNewCheck" onchange="renderTable()" /> 只看新進榜
        </label>
      </div>
      <div class="toolbar-right">
        <button class="btn btn-new" onclick="copyTickers(true, true)">⭐ 複製新進榜 (TV)</button>
        <button class="btn" onclick="copyTickers(false, true)">📋 複製全部 (TV)</button>
        <button class="btn" style="background:#5f6368;" onclick="copyTickers(false, false)">🔢 純數字</button>
      </div>
    </div>

    <div class="strategy-desc" id="strategyDesc"></div>
    <div class="table-wrap">
      <table>
        <thead id="thead"></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const DATA = {payload_json};
    const KEYS = ["STRONG", "NEW_HIGH", "TRIPLE_LINE", "HIGH_VOL"];
    let activeKey = "STRONG";
    let currentFiltered = [];

    function showToast(msg) {{
      const t = document.getElementById("toast");
      t.innerText = msg;
      t.style.display = "block";
      setTimeout(() => t.style.display = "none", 2600);
    }}

    function renderTabs() {{
      const tabsEl = document.getElementById("tabs");
      tabsEl.innerHTML = KEYS.map(k => {{
        const list = DATA.strategies[k] || [];
        const newCount = list.filter(x => x.isNew).length;
        const badge = newCount > 0 ? ` (新${{newCount}})` : "";
        return `<button class="tab-btn ${{k === activeKey ? 'active' : ''}}" onclick="switchTab('${{k}}')">
          ${{DATA.meta[k].title}} · ${{list.length}}${{badge}}
        </button>`;
      }}).join("");
    }}

    function switchTab(k) {{
      activeKey = k;
      renderTabs();
      renderTable();
    }}

    function renderTable() {{
      const meta = DATA.meta[activeKey];
      const list = DATA.strategies[activeKey] || [];
      const q = document.getElementById("searchInput").value.trim().toUpperCase();
      const onlyNew = document.getElementById("onlyNewCheck").checked;

      currentFiltered = list.filter(s => {{
        if (onlyNew && !s.isNew) return false;
        if (q && !s.code.includes(q) && !s.name.toUpperCase().includes(q) && !s.industry.includes(q) && !s.sector.includes(q)) return false;
        return true;
      }});

      document.getElementById("strategyDesc").innerText = `${{meta.desc}} ｜ 顯示 ${{currentFiltered.length}} 檔（黃底代表前 ${{DATA.histCount}} 個交易日未出現的新進榜標的）`;

      document.getElementById("thead").innerHTML = `<tr>
        <th>完整代碼</th><th>名稱</th><th>部門</th><th>產業</th>
        <th>近1月漲跌%</th><th>近1月 RS</th>
        ${{meta.hasTurnover ? "<th>成交金額(億)</th>" : ""}}
      </tr>`;

      document.getElementById("tbody").innerHTML = currentFiltered.map(s => {{
        const pCls = s.perf1M > 0 ? "pos" : (s.perf1M < 0 ? "neg" : "");
        const rCls = s.rs1M > 0 ? "pos" : (s.rs1M < 0 ? "neg" : "");
        return `<tr class="${{s.isNew ? 'is-new' : ''}}">
          <td><strong>${{s.tv}}</strong>${{s.isNew ? '<span class="badge-new">新</span>' : ''}}</td>
          <td>${{s.name}}</td>
          <td>${{s.sector}}</td>
          <td>${{s.industry}}</td>
          <td class="${{pCls}}">${{s.perf1M >= 0 ? '+' : ''}}${{s.perf1M.toFixed(2)}}%</td>
          <td class="${{rCls}}">${{s.rs1M >= 0 ? '+' : ''}}${{s.rs1M.toFixed(2)}}</td>
          ${{meta.hasTurnover ? `<td>${{s.turnoverYi.toFixed(2)}}</td>` : ""}}
        </tr>`;
      }}).join("");
    }}

    function copyTickers(onlyNew, withPrefix) {{
      const target = onlyNew ? currentFiltered.filter(s => s.isNew) : currentFiltered;
      if (target.length === 0) {{
        showToast(onlyNew ? "目前沒有新進榜標的！" : "目前沒有符合條件的標的！");
        return;
      }}
      const text = target.map(s => withPrefix ? s.tv : s.code).join(",");
      navigator.clipboard.writeText(text).then(() => {{
        showToast(`✅ 已複製 ${{target.length}} 檔（${{DATA.meta[activeKey].title}}）！可直接貼入 TradingView。`);
      }}).catch(() => {{
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        showToast(`✅ 已複製 ${{target.length}} 檔代號！`);
      }});
    }}

    renderTabs();
    renderTable();
  </script>
</body>
</html>
"""
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 已更新靜態網頁 docs/index.html")

def main():
    now_tw = datetime.datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y%m%d")
    update_time_str = now_tw.strftime("%Y-%m-%d %H:%M")
    print(f"=== 開始執行台股 4 合 1 選股引擎 ({today_str} {now_tw.strftime('%H:%M:%S')}) | 強制測試={FORCE_RUN} ===")

    if now_tw.weekday() >= 5 and not FORCE_RUN:
        print(f"今日 ({today_str}) 為週末，跳過執行。")
        return

    # 1. 透過證交所官方 OpenAPI 確認最新交易日期（徹底杜絕猜測休市）
    twse_raw = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
    data_date = parse_roc_date(twse_raw[0].get("Date", "")) if twse_raw else "UNKNOWN"
    print(f"證交所官方最新資料日期：{data_date}（系統今日：{today_str}）")

    if not FORCE_RUN and data_date != today_str:
        print(f"今日 ({today_str}) 台股休市或尚未結算，安全跳過不寫入。")
        return

    endpoint = "https://scanner.tradingview.com/taiwan/scan"

    # 2. 抓取加權指數 (TWSE:IX0001) 近 1 個月表現作為 RS 基準
    index_perf_1m = 0.0
    try:
        res_idx = fetch_json(endpoint, {
            "symbols": {"tickers": ["TWSE:IX0001"]},
            "columns": ["name", "close", "Perf.1M"]
        })
        if res_idx.get("data"):
            index_perf_1m = float(res_idx["data"][0]["d"][2] or 0.0)
        print(f"加權指數 (TWSE:IX0001) 近 1 月表現：{index_perf_1m:+.2f}%")
    except Exception as e:
        print(f"⚠️ 取得加權指數失敗，預設 0.0%：{e}")

    # 3. 讀取前 20 個交易日歷史快照建立新進榜比對
    hist_sets, hist_count = load_historical_sets(data_date)
    print(f"已載入過去 {hist_count} 個交易日歷史快照用於新進榜比對。")

    # 4. 依序抓取 4 大策略（單一腳本循序執行＋間隔 2 秒避免 429 限流）
    results = {}
    for key, meta in STRATEGY_META.items():
        time.sleep(2)
        print(f"正在抓取策略 [{meta['title']}] ...")
        payload = {
            "filter": meta["filters"],
            "options": {"lang": "zh_TW"},
            "symbols": {"query": {"types": []}, "tickers": []},
            "columns": meta["columns"],
            "sort": {"sortBy": meta["sortBy"], "sortOrder": "desc"},
            "range": [0, 150]
        }
        res = fetch_json(endpoint, payload)
        raw_items = res.get("data") or []

        parsed_list = []
        for item in raw_items:
            d = item.get("d") or []
            pure_code = str(d[0]).strip()
            name = str(d[1] or "").strip()
            sector = translate_text(d[2])
            industry = translate_text(d[3])
            perf_1m = float(d[4] or 0.0)
            exchange = str(d[5] or "TWSE").strip().upper()
            full_ticker = str(item.get("s", "")).strip() if ":" in str(item.get("s", "")) else f"{exchange}:{pure_code}"
            turnover_yi = round(float(d[6] or 0.0) / 100000000, 2) if meta["hasTurnover"] else 0.0
            rs_1m = round(perf_1m - index_perf_1m, 2)
            is_new = (hist_count > 0) and (full_ticker not in hist_sets[key]) and (pure_code not in hist_sets[key])

            parsed_list.append({
                "tv": full_ticker,
                "code": pure_code,
                "name": name,
                "sector": sector,
                "industry": industry,
                "perf1M": round(perf_1m, 2),
                "rs1M": rs_1m,
                "turnoverYi": turnover_yi,
                "isNew": is_new
            })

        # 複合排序：新進榜優先 > RS 降序 > 近1月漲跌降序
        parsed_list.sort(key=lambda x: (0 if x["isNew"] else 1, -x["rs1M"], -x["perf1M"]))
        results[key] = parsed_list
        print(f"  -> [{meta['title']}] 共取得 {len(parsed_list)} 檔標的。")

    # 5. 儲存今日歷史快照並修剪超過 60 天檔案
    os.makedirs(HISTORY_DIR, exist_ok=True)
    snap_path = os.path.join(HISTORY_DIR, f"{data_date}.json")
    with open(snap_path, "w", encoding="utf-8") as fp:
        json.dump({
            "date": data_date,
            "indexPerf1M": index_perf_1m,
            "strategies": results
        }, fp, ensure_ascii=False, indent=2)
    prune_old_history()

    # 6. 產出網頁
    generate_html(data_date, index_perf_1m, results, hist_count, update_time_str)

if __name__ == "__main__":
    main()
