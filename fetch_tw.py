import datetime
import glob
import json
import os
import shutil
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

TW_TZ = ZoneInfo("Asia/Taipei")
FORCE_RUN = os.environ.get("FORCE_RUN", "false").lower() == "true"

DATA_DIR = "data"
HISTORY_DIR = "data/history"
CACHE_PATH = "data/lifecycle_cache.json"
ARCHIVE_PATH = "data/lifecycle_archive.json"
MAX_HISTORY_DAYS = 250  # 保留約 1 年交易日歷史快照
MAX_BREAK_DAYS_LIMIT = 20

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
    "Computer Peripherals": "電腦週邊設備", "Electronics Distributors": "電子元件通路",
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

def load_json_file(path, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fp:
                return json.load(fp)
        except Exception as e:
            print(f"⚠️ 讀取 {path} 失敗：{e}")
    return default

def save_json_file(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        json.dump(obj, fp, ensure_ascii=False, indent=2)

def load_historical_sets(current_date_str):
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
        snap = load_json_file(f, {})
        strategies = snap.get("strategies", {})
        for k in STRATEGY_META.keys():
            for item in strategies.get(k, []):
                hist_sets[k].add(item["tv"])
                hist_sets[k].add(item["code"])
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

def sync_docs_history():
    """將最近 250 個交易日的快照複製到 docs/history/ 並產生 docs/dates.json 索引"""
    docs_hist_dir = "docs/history"
    os.makedirs(docs_hist_dir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(HISTORY_DIR, "*.json")), reverse=True)[:MAX_HISTORY_DAYS]
    dates = []
    valid_fnames = set()
    for f in files:
        fname = os.path.basename(f)
        date_str = fname.replace(".json", "")
        if date_str.isdigit() and len(date_str) == 8:
            dates.append(date_str)
            valid_fnames.add(fname)
            shutil.copy2(f, os.path.join(docs_hist_dir, fname))

    for existing_f in glob.glob(os.path.join(docs_hist_dir, "*.json")):
        if os.path.basename(existing_f) not in valid_fnames:
            try:
                os.remove(existing_f)
            except Exception:
                pass

    with open("docs/dates.json", "w", encoding="utf-8") as fp:
        json.dump(dates, fp, ensure_ascii=False)
    print(f"📅 已同步 {len(dates)} 天的歷史快照至 docs/history/ 供網頁切換與搜尋。")

def update_master_lifecycle(data_date, results, prev_cache, archive_list):
    """
    合併 4 大策略並執行生命週期狀態機（內建同日重複執行鎖）：
    - 全新 (NEW, 橘色 #ff9900)：首次進榜或中斷後重新進榜
    - 新增 (NEW_TAG, 青色 #00ffff)：維持期內出現新策略標籤（量大強漲每次可觸發，其餘本輪限一次）
    - 維持 N 天 (MAINTAIN, 白色)
    - 中斷 N 天 (BREAK, 淡灰 #f3f3f3)：超過 MAX_BREAK_DAYS_LIMIT (20) 天歸檔至 archive_list
    """
    today_hit_map = {}
    for key, meta in STRATEGY_META.items():
        tag_name = meta["title"]
        for item in results.get(key, []):
            tv = item["tv"]
            if tv not in today_hit_map:
                today_hit_map[tv] = {
                    "tv": tv,
                    "code": item["code"],
                    "name": item["name"],
                    "sector": item["sector"],
                    "industry": item["industry"],
                    "tags": [tag_name],
                    "perf1M": item["perf1M"],
                    "rs1M": item["rs1M"],
                    "close": item.get("close", 0.0)
                }
            else:
                if tag_name not in today_hit_map[tv]["tags"]:
                    today_hit_map[tv]["tags"].append(tag_name)

    master_list = []
    next_cache = {}
    archived_today = 0

    for tv, today_item in today_hit_map.items():
        prev = prev_cache.get(tv)
        if not prev or not prev.get("inCycle", False):
            maintain_days = 1
            start_date = data_date
            entry_price = today_item["close"]
            initial_tags = ", ".join(today_item["tags"])
            cycle_seen_tags = list(today_item["tags"])
            brand_new_tags = []
            raw_status = "NEW"
            status_text = "全新"
        else:
            is_same_day = (prev.get("lastActiveDate") == data_date)
            if is_same_day:
                maintain_days = prev.get("maintainDays", 1)
                start_date = prev.get("startDate") or data_date
                entry_price = prev.get("entryPrice") or today_item["close"]
                initial_tags = prev.get("initialTags") or ", ".join(today_item["tags"])
                cycle_seen_tags = prev.get("cycleSeenTags", list(today_item["tags"]))
                brand_new_tags = prev.get("brandNewTags", [])
                raw_status = prev.get("rawStatus", "NEW")
                status_text = prev.get("statusText", "全新")
            else:
                maintain_days = prev.get("maintainDays", 1) + 1
                start_date = prev.get("startDate") or data_date
                entry_price = prev.get("entryPrice") or today_item["close"]
                initial_tags = prev.get("initialTags") or ", ".join(today_item["tags"])

                non_repeatable_seen = {t for t in prev.get("cycleSeenTags", []) if t != "量大強漲"}
                brand_new_tags = []
                for t in today_item["tags"]:
                    if t == "量大強漲":
                        brand_new_tags.append(t)
                    elif t not in non_repeatable_seen:
                        brand_new_tags.append(t)
                        non_repeatable_seen.add(t)

                cycle_seen_tags = sorted(non_repeatable_seen.union(today_item["tags"]))
                if brand_new_tags:
                    raw_status = "NEW_TAG"
                    status_text = "新增"
                else:
                    raw_status = "MAINTAIN"
                    status_text = f"維持 {maintain_days} 天"

        rec = {
            "tv": tv,
            "code": today_item["code"],
            "name": today_item["name"],
            "sector": today_item["sector"],
            "industry": today_item["industry"],
            "tags": today_item["tags"],
            "brandNewTags": brand_new_tags,
            "perf1M": today_item["perf1M"],
            "rs1M": today_item["rs1M"],
            "close": today_item["close"],
            "statusText": status_text,
            "rawStatus": raw_status,
            "maintainDays": maintain_days,
            "breakDays": 0,
            "inCycle": True,
            "cycleSeenTags": cycle_seen_tags,
            "startDate": start_date,
            "lastActiveDate": data_date,
            "entryPrice": entry_price,
            "initialTags": initial_tags
        }
        master_list.append(rec)
        next_cache[tv] = rec

    for tv, prev in prev_cache.items():
        if tv in today_hit_map:
            continue
        is_same_day = (prev.get("lastProcessedDate") == data_date)
        if prev.get("inCycle", False):
            break_days = 1
        else:
            break_days = prev.get("breakDays", 1) if is_same_day else (prev.get("breakDays", 1) + 1)

        if break_days > MAX_BREAK_DAYS_LIMIT:
            archive_list.append({
                "tv": tv,
                "code": prev.get("code"),
                "name": prev.get("name"),
                "sector": prev.get("sector", "-"),
                "industry": prev.get("industry", "-"),
                "startDate": prev.get("startDate", ""),
                "lastActiveDate": prev.get("lastActiveDate", ""),
                "archiveDate": data_date,
                "maintainDays": prev.get("maintainDays", 0),
                "entryPrice": prev.get("entryPrice", 0),
                "lastPrice": prev.get("close", 0),
                "initialTags": prev.get("initialTags", "")
            })
            archived_today += 1
        else:
            broken_rec = {
                "tv": tv,
                "code": prev.get("code"),
                "name": prev.get("name"),
                "sector": prev.get("sector", "-"),
                "industry": prev.get("industry", "-"),
                "tags": [],
                "brandNewTags": [],
                "perf1M": prev.get("perf1M", 0.0),
                "rs1M": prev.get("rs1M", 0.0),
                "close": prev.get("close", 0.0),
                "statusText": f"中斷 {break_days} 天",
                "rawStatus": "BREAK",
                "maintainDays": prev.get("maintainDays", 0),
                "breakDays": break_days,
                "inCycle": False,
                "cycleSeenTags": prev.get("cycleSeenTags", []),
                "startDate": prev.get("startDate", ""),
                "lastActiveDate": prev.get("lastActiveDate", ""),
                "lastProcessedDate": data_date,
                "entryPrice": prev.get("entryPrice", 0.0),
                "initialTags": prev.get("initialTags", "")
            }
            master_list.append(broken_rec)
            next_cache[tv] = broken_rec

    order_map = {"NEW": 0, "NEW_TAG": 1, "MAINTAIN": 2, "BREAK": 3}
    master_list.sort(key=lambda x: (order_map.get(x["rawStatus"], 9), -x["rs1M"], -x["perf1M"]))
    print(f"📊 總戰情更新完成：活躍/中斷共 {len(master_list)} 檔，今日歸檔 {archived_today} 檔。")
    return master_list, next_cache, archive_list

def generate_html(data_date, index_perf_1m, master_list, results, hist_count, update_time_str):
    os.makedirs("docs", exist_ok=True)
    payload_json = json.dumps({
        "date": data_date,
        "indexPerf1M": index_perf_1m,
        "histCount": hist_count,
        "updateTime": update_time_str,
        "meta": {k: {"title": v["title"], "desc": v["desc"], "hasTurnover": v["hasTurnover"]} for k, v in STRATEGY_META.items()},
        "master": master_list,
        "strategies": results
    }, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>台股多策略總戰情 | {data_date}</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --card: #ffffff;
      --primary: #1a73e8;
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
    .container {{ max-width: 1240px; margin: 0 auto; }}
    .header {{
      background: var(--card);
      padding: 18px 24px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      margin-bottom: 14px;
    }}
    .header-top {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      margin-bottom: 6px;
    }}
    .header h1 {{ margin: 0; font-size: 22px; }}
    .header-actions {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
    }}
    .date-picker {{
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 13px;
      color: var(--muted);
    }}
    .date-picker select {{
      padding: 6px 10px;
      border: 1px solid var(--border);
      border-radius: 6px;
      font-size: 13.5px;
      font-weight: 600;
      color: var(--text);
      background: #fff;
    }}
    .meta {{ color: var(--muted); font-size: 13px; }}
    .legend {{ margin-top: 8px; font-size: 12.5px; color: #444; display: flex; flex-wrap: wrap; gap: 12px; }}
    .dot {{ display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: middle; margin-right: 4px; border: 1px solid #ccc; }}
    .tabs {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; }}
    .tab-btn {{
      padding: 10px 16px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--card);
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      color: var(--text);
    }}
    .tab-btn.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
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
    .btn-orange {{ background: #e65100; }}
    .btn-cyan {{ background: #00838f; }}
    .btn-gray {{ background: #5f6368; }}
    .btn-dark {{ background: #202124; }}
    .strategy-desc {{ font-size: 13px; color: var(--muted); margin: 0 0 8px 4px; }}
    .table-wrap {{
      background: var(--card);
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      overflow-x: auto;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid #eceff1; text-align: center; white-space: nowrap; }}
    th {{ background: #202124; color: white; position: sticky; top: 0; font-weight: 600; }}
    tr.row-NEW {{ background: #ff990033; }}
    tr.row-NEW_TAG {{ background: #00ffff33; }}
    tr.row-BREAK {{ background: #f3f3f3; color: #777; }}
    tr.row-is-new {{ background: #ffffcc; }}
    tr:hover {{ filter: brightness(0.96); }}
    .status-pill {{
      display: inline-block;
      padding: 3px 8px;
      border-radius: 99px;
      font-size: 12px;
      font-weight: 700;
    }}
    .pill-NEW {{ background: #ff9900; color: #fff; }}
    .pill-NEW_TAG {{ background: #00ffff; color: #000; }}
    .pill-MAINTAIN {{ background: #e8eaed; color: #333; }}
    .pill-BREAK {{ background: #dadce0; color: #666; }}
    .tag-new {{ color: #d93025; font-weight: 700; }}
    .pos {{ color: #d93025; font-weight: 600; }}
    .neg {{ color: #188038; font-weight: 600; }}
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
    /* 歷史搜尋彈窗樣式 */
    .modal-backdrop {{
      position: fixed;
      inset: 0;
      background: rgba(0,0,0,0.45);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 999;
      padding: 16px;
    }}
    .modal-card {{
      background: #fff;
      width: 100%;
      max-width: 720px;
      max-height: 85vh;
      border-radius: 12px;
      box-shadow: 0 8px 30px rgba(0,0,0,0.2);
      display: flex;
      flex-direction: column;
      overflow: hidden;
    }}
    .modal-header {{
      padding: 16px 20px;
      border-bottom: 1px solid #e0e0e0;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .modal-header h2 {{ margin: 0; font-size: 18px; color: var(--primary); }}
    .modal-close {{
      background: none;
      border: none;
      font-size: 22px;
      cursor: pointer;
      color: #5f6368;
    }}
    .modal-body {{
      padding: 16px 20px;
      overflow-y: auto;
    }}
    .modal-search-bar {{
      display: flex;
      gap: 8px;
      margin-bottom: 12px;
    }}
    .date-link {{
      color: var(--primary);
      font-weight: 700;
      text-decoration: none;
      cursor: pointer;
    }}
    .date-link:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div class="header-top">
        <h1>📈 台股多策略總戰情與 4 合 1 選股室</h1>
        <div class="header-actions">
          <button class="btn btn-dark" onclick="openHistoryModal()">🔍 個股歷史查詢</button>
          <div class="date-picker">
            <span>📅 交易日期：</span>
            <select id="dateSelect" onchange="loadHistoryDate(this.value)">
              <option value="{data_date}">{data_date}（最新）</option>
            </select>
          </div>
        </div>
      </div>
      <div class="meta" id="metaLine">
        官方資料日期：<strong>{data_date}</strong> ｜
        加權指數近 1 月：<strong>{index_perf_1m:+.2f}%</strong> ｜
        歷史上限：<strong>{MAX_HISTORY_DAYS}</strong> 交易日 ｜
        系統更新：{update_time_str}
      </div>
      <div class="legend">
        <span><i class="dot" style="background:#ff9900;"></i>全新（進榜首日）</span>
        <span><i class="dot" style="background:#00ffff;"></i>新增（量大強漲每次可觸發，其餘維持期首見，紅字粗體）</span>
        <span><i class="dot" style="background:#ffffff;"></i>維持 N 天</span>
        <span><i class="dot" style="background:#f3f3f3;"></i>中斷 N 天（滿 20 天歸檔）</span>
      </div>
    </div>

    <div class="tabs" id="tabs"></div>

    <div class="toolbar">
      <div class="toolbar-left">
        <input type="text" id="searchInput" placeholder="搜尋當日代號、名稱、產業或標籤..." oninput="renderTable()" />
        <select id="statusFilter" onchange="renderTable()">
          <option value="ALL">全部狀態</option>
          <option value="NEW">僅全新 (橘色)</option>
          <option value="HIGHLIGHTS">全新 + 新增 (橘+青)</option>
          <option value="ACTIVE">全部在榜 (含維持)</option>
          <option value="BREAK">僅中斷</option>
        </select>
      </div>
      <div class="toolbar-right" id="copyButtons"></div>
    </div>

    <div class="strategy-desc" id="strategyDesc"></div>
    <div class="table-wrap">
      <table>
        <thead id="thead"></thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </div>

  <!-- 🔍 個股歷史查詢彈窗 -->
  <div class="modal-backdrop" id="historyModal" onclick="if(event.target===this) closeHistoryModal()">
    <div class="modal-card">
      <div class="modal-header">
        <h2>🔍 個股歷史上榜紀錄查詢</h2>
        <button class="modal-close" onclick="closeHistoryModal()">&times;</button>
      </div>
      <div class="modal-body">
        <div class="modal-search-bar">
          <input type="text" id="historySearchInput" placeholder="輸入股票代號或名稱（例如：2330、TWSE:2330、台積電）" onkeydown="if(event.key==='Enter') runHistorySearch()" />
          <button class="btn" onclick="runHistorySearch()">查詢</button>
        </div>
        <div id="historyResultInfo" style="font-size:13px; color:#5f6368; margin-bottom:10px;">
          輸入代號後，系統將自動掃描所有已保留的歷史交易日快照，並條列出相關日期資訊。
        </div>
        <div class="table-wrap" id="historyResultWrap" style="display:none; max-height:420px; overflow-y:auto;">
          <table>
            <thead>
              <tr>
                <th>交易日期</th>
                <th>當日狀態</th>
                <th>策略標籤</th>
                <th>近1月漲跌%</th>
                <th>RS 超額</th>
              </tr>
            </thead>
            <tbody id="historyResultBody"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const DATA = {payload_json};
    const SUB_KEYS = ["STRONG", "NEW_HIGH", "TRIPLE_LINE", "HIGH_VOL"];
    let activeTab = "MASTER";
    let currentFiltered = [];
    let AVAILABLE_DATES = [DATA.date];
    const SNAPSHOT_CACHE = {{}};

    function showToast(msg) {{
      const t = document.getElementById("toast");
      t.innerText = msg;
      t.style.display = "block";
      setTimeout(() => t.style.display = "none", 2600);
    }}

    function updateMetaLine() {{
      const idx = Number(DATA.indexPerf1M || 0);
      const sign = idx >= 0 ? "+" : "";
      document.getElementById("metaLine").innerHTML =
        `官方資料日期：<strong>${{DATA.date}}</strong> ｜ 加權指數近 1 月：<strong>${{sign}}${{idx.toFixed(2)}}%</strong> ｜ 歷史上限：<strong>{MAX_HISTORY_DAYS}</strong> 交易日 ｜ 系統更新：${{DATA.updateTime}}`;
    }}

    function renderTabs() {{
      const mList = DATA.master || [];
      const newCnt = mList.filter(x => x.rawStatus === "NEW").length;
      const addCnt = mList.filter(x => x.rawStatus === "NEW_TAG").length;
      let html = `<button class="tab-btn ${{activeTab === 'MASTER' ? 'active' : ''}}" onclick="switchTab('MASTER')">
        🔥 多策略總戰情 · ${{mList.length}} (全新${{newCnt}}/新增${{addCnt}})
      </button>`;
      html += SUB_KEYS.map(k => {{
        const list = DATA.strategies[k] || [];
        return `<button class="tab-btn ${{activeTab === k ? 'active' : ''}}" onclick="switchTab('${{k}}')">
          ${{DATA.meta[k].title}} · ${{list.length}}
        </button>`;
      }}).join("");
      document.getElementById("tabs").innerHTML = html;
    }}

    function switchTab(t) {{
      activeTab = t;
      renderTabs();
      renderControls();
      renderTable();
    }}

    function renderControls() {{
      const statusSel = document.getElementById("statusFilter");
      const btnBox = document.getElementById("copyButtons");
      if (activeTab === "MASTER") {{
        statusSel.style.display = "inline-block";
        btnBox.innerHTML = `
          <button class="btn btn-orange" onclick="copyMaster('NEW')">🟧 複製全新</button>
          <button class="btn btn-cyan" onclick="copyMaster('HIGHLIGHTS')">🟦 複製全新+新增</button>
          <button class="btn" onclick="copyMaster('ACTIVE')">📋 複製在榜全部</button>
        `;
      }} else {{
        statusSel.style.display = "none";
        btnBox.innerHTML = `
          <button class="btn btn-orange" onclick="copySub(true)">⭐ 複製新進榜 (TV)</button>
          <button class="btn" onclick="copySub(false)">📋 複製全部 (TV)</button>
          <button class="btn btn-gray" onclick="copySub(false, false)">🔢 純數字</button>
        `;
      }}
    }}

    function renderTable() {{
      const q = document.getElementById("searchInput").value.trim().toUpperCase();
      const thead = document.getElementById("thead");
      const tbody = document.getElementById("tbody");

      if (activeTab === "MASTER") {{
        const stFilter = document.getElementById("statusFilter").value;
        currentFiltered = (DATA.master || []).filter(s => {{
          if (stFilter === "NEW" && s.rawStatus !== "NEW") return false;
          if (stFilter === "HIGHLIGHTS" && s.rawStatus !== "NEW" && s.rawStatus !== "NEW_TAG") return false;
          if (stFilter === "ACTIVE" && s.rawStatus === "BREAK") return false;
          if (stFilter === "BREAK" && s.rawStatus !== "BREAK") return false;
          if (q) {{
            const tagStr = (s.tags || []).join(" ");
            if (!s.code.includes(q) && !s.name.toUpperCase().includes(q) && !s.industry.includes(q) && !s.sector.includes(q) && !tagStr.includes(q)) return false;
          }}
          return true;
        }});

        document.getElementById("strategyDesc").innerText = `總戰情顯示 ${{currentFiltered.length}} 檔｜進榜股價鎖定首次進榜收盤價`;
        thead.innerHTML = `<tr>
          <th>狀態</th><th>完整代碼</th><th>名稱</th><th>策略標籤</th>
          <th>部門</th><th>產業</th><th>進榜日</th><th>進榜價</th><th>近1月漲跌%</th><th>近1月 RS</th>
        </tr>`;

        tbody.innerHTML = currentFiltered.map(s => {{
          const tagsHtml = (s.tags || []).map(t => {{
            const isBrandNew = (s.brandNewTags || []).includes(t);
            return isBrandNew ? `<span class="tag-new">${{t}}</span>` : t;
          }}).join("、") || "-";
          const pCls = s.perf1M > 0 ? "pos" : (s.perf1M < 0 ? "neg" : "");
          const rCls = s.rs1M > 0 ? "pos" : (s.rs1M < 0 ? "neg" : "");
          return `<tr class="row-${{s.rawStatus}}">
            <td><span class="status-pill pill-${{s.rawStatus}}">${{s.statusText}}</span></td>
            <td><strong>${{s.tv}}</strong></td>
            <td>${{s.name}}</td>
            <td>${{tagsHtml}}</td>
            <td>${{s.sector}}</td>
            <td>${{s.industry}}</td>
            <td>${{s.startDate || '-'}}</td>
            <td>${{s.entryPrice ? Number(s.entryPrice).toFixed(2) : '-'}}</td>
            <td class="${{pCls}}">${{s.perf1M >= 0 ? '+' : ''}}${{s.perf1M.toFixed(2)}}%</td>
            <td class="${{rCls}}">${{s.rs1M >= 0 ? '+' : ''}}${{s.rs1M.toFixed(2)}}</td>
          </tr>`;
        }}).join("");
      }} else {{
        const meta = DATA.meta[activeTab];
        currentFiltered = (DATA.strategies[activeTab] || []).filter(s => {{
          if (!q) return true;
          return s.code.includes(q) || s.name.toUpperCase().includes(q) || s.industry.includes(q) || s.sector.includes(q);
        }});
        document.getElementById("strategyDesc").innerText = `${{meta.desc}} ｜ 顯示 ${{currentFiltered.length}} 檔（黃底為前 ${{DATA.histCount}} 交易日未出現的新進榜標的）`;
        thead.innerHTML = `<tr>
          <th>完整代碼</th><th>名稱</th><th>部門</th><th>產業</th>
          <th>近1月漲跌%</th><th>近1月 RS</th>${{meta.hasTurnover ? "<th>成交金額(億)</th>" : ""}}
        </tr>`;
        tbody.innerHTML = currentFiltered.map(s => {{
          const pCls = s.perf1M > 0 ? "pos" : (s.perf1M < 0 ? "neg" : "");
          const rCls = s.rs1M > 0 ? "pos" : (s.rs1M < 0 ? "neg" : "");
          return `<tr class="${{s.isNew ? 'row-is-new' : ''}}">
            <td><strong>${{s.tv}}</strong></td>
            <td>${{s.name}}</td>
            <td>${{s.sector}}</td>
            <td>${{s.industry}}</td>
            <td class="${{pCls}}">${{s.perf1M >= 0 ? '+' : ''}}${{s.perf1M.toFixed(2)}}%</td>
            <td class="${{rCls}}">${{s.rs1M >= 0 ? '+' : ''}}${{s.rs1M.toFixed(2)}}</td>
            ${{meta.hasTurnover ? `<td>${{s.turnoverYi.toFixed(2)}}</td>` : ""}}
          </tr>`;
        }}).join("");
      }}
    }}

    function copyText(text, msg) {{
      navigator.clipboard.writeText(text).then(() => showToast(msg)).catch(() => {{
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        showToast(msg);
      }});
    }}

    function copyMaster(mode) {{
      let target = [];
      if (mode === "NEW") target = currentFiltered.filter(s => s.rawStatus === "NEW");
      else if (mode === "HIGHLIGHTS") target = currentFiltered.filter(s => s.rawStatus === "NEW" || s.rawStatus === "NEW_TAG");
      else target = currentFiltered.filter(s => s.rawStatus !== "BREAK");

      if (!target.length) {{ showToast("目前篩選條件下沒有符合的標的！"); return; }}
      copyText(target.map(s => s.tv).join(","), `✅ 已複製 ${{target.length}} 檔 TradingView 代號！`);
    }}

    function copySub(onlyNew, withPrefix = true) {{
      const target = onlyNew ? currentFiltered.filter(s => s.isNew) : currentFiltered;
      if (!target.length) {{ showToast("沒有符合條件的標的！"); return; }}
      copyText(target.map(s => withPrefix ? s.tv : s.code).join(","), `✅ 已複製 ${{target.length}} 檔代號！`);
    }}

    async function fetchSnapshotCached(dateStr) {{
      if (SNAPSHOT_CACHE[dateStr]) return SNAPSHOT_CACHE[dateStr];
      const resp = await fetch(`history/${{dateStr}}.json?t=` + Date.now());
      if (!resp.ok) return null;
      const snap = await resp.json();
      SNAPSHOT_CACHE[dateStr] = snap;
      return snap;
    }}

    async function initDateMenu() {{
      try {{
        const resp = await fetch("dates.json?t=" + Date.now());
        if (!resp.ok) return;
        const dates = await resp.json();
        AVAILABLE_DATES = dates;
        const sel = document.getElementById("dateSelect");
        sel.innerHTML = dates.map((d, idx) =>
          `<option value="${{d}}">${{d}}${{idx === 0 ? "（最新）" : ""}}</option>`
        ).join("");
        sel.value = DATA.date;
      }} catch (e) {{}}
    }}

    async function loadHistoryDate(dateStr) {{
      try {{
        const snap = await fetchSnapshotCached(dateStr);
        if (!snap) {{ showToast("讀取該日期資料失敗！"); return; }}
        DATA.date = snap.date;
        DATA.indexPerf1M = snap.indexPerf1M || 0;
        DATA.master = snap.master || [];
        DATA.strategies = snap.strategies || {{}};
        document.getElementById("dateSelect").value = dateStr;
        updateMetaLine();
        renderTabs();
        renderControls();
        renderTable();
        showToast(`已切換至 ${{snap.date}} 歷史快照`);
      }} catch (e) {{
        showToast("載入歷史資料發生錯誤！");
      }}
    }}

    function openHistoryModal() {{
      document.getElementById("historyModal").style.display = "flex";
      document.getElementById("historySearchInput").focus();
    }}

    function closeHistoryModal() {{
      document.getElementById("historyModal").style.display = "none";
    }}

    function jumpToDate(dateStr) {{
      closeHistoryModal();
      activeTab = "MASTER";
      loadHistoryDate(dateStr);
    }}

    async function runHistorySearch() {{
      const q = document.getElementById("historySearchInput").value.trim().toUpperCase();
      const infoEl = document.getElementById("historyResultInfo");
      const wrapEl = document.getElementById("historyResultWrap");
      const tbody = document.getElementById("historyResultBody");

      if (!q) {{
        infoEl.innerText = "請先輸入股票代號或名稱！";
        return;
      }}

      infoEl.innerText = `正在搜尋過去 ${{AVAILABLE_DATES.length}} 個交易日快照，請稍候...`;
      wrapEl.style.display = "none";
      tbody.innerHTML = "";

      const records = [];
      let detectedName = "";
      let detectedTicker = "";

      await Promise.all(AVAILABLE_DATES.map(async (d) => {{
        const snap = await fetchSnapshotCached(d);
        if (!snap || !snap.master) return;
        const hit = snap.master.find(s =>
          s.code.toUpperCase() === q ||
          s.tv.toUpperCase() === q ||
          s.tv.toUpperCase().endsWith(":" + q) ||
          s.name.toUpperCase().includes(q)
        );
        if (hit) {{
          if (!detectedName && hit.name) detectedName = hit.name;
          if (!detectedTicker && hit.tv) detectedTicker = hit.tv;
          records.push({{
            date: snap.date,
            tv: hit.tv,
            name: hit.name,
            statusText: hit.statusText,
            rawStatus: hit.rawStatus,
            tags: (hit.tags || []).join("、") || "-",
            perf1M: Number(hit.perf1M || 0),
            rs1M: Number(hit.rs1M || 0)
          }});
        }}
      }}));

      records.sort((a, b) => b.date.localeCompare(a.date));

      if (records.length === 0) {{
        infoEl.innerHTML = `查無紀錄！在目前保留的 <strong>${{AVAILABLE_DATES.length}}</strong> 個交易日中，找不到符合「<strong>${{q}}</strong>」的上榜紀錄。`;
        return;
      }}

      const titleLabel = detectedName ? `${{detectedName}} (${{detectedTicker}})` : q;
      infoEl.innerHTML = `🔎 <strong>${{titleLabel}}</strong> 共出現在 <strong>${{records.length}}</strong> 個交易日中（點擊日期可跳轉至當日總戰情）：`;

      tbody.innerHTML = records.map(r => {{
        const pCls = r.perf1M > 0 ? "pos" : (r.perf1M < 0 ? "neg" : "");
        const rCls = r.rs1M > 0 ? "pos" : (r.rs1M < 0 ? "neg" : "");
        return `<tr class="row-${{r.rawStatus}}">
          <td><a class="date-link" onclick="jumpToDate('${{r.date}}')">${{r.date}} ↗</a></td>
          <td><span class="status-pill pill-${{r.rawStatus}}">${{r.statusText}}</span></td>
          <td>${{r.tags}}</td>
          <td class="${{pCls}}">${{r.perf1M >= 0 ? '+' : ''}}${{r.perf1M.toFixed(2)}}%</td>
          <td class="${{rCls}}">${{r.rs1M >= 0 ? '+' : ''}}${{r.rs1M.toFixed(2)}}</td>
        </tr>`;
      }}).join("");

      wrapEl.style.display = "block";
    }}

    SNAPSHOT_CACHE[DATA.date] = DATA;
    renderTabs();
    renderControls();
    renderTable();
    initDateMenu();
  </script>
</body>
</html>
"""
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print("✅ 已更新靜態網頁 docs/index.html")

def main():
    now_tw = datetime.datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y%m%d")
    update_time_str = now_tw.strftime("%Y-%m-%d %H:%M")
    print(f"=== 開始執行台股多策略總戰情 ({today_str} {now_tw.strftime('%H:%M:%S')}) | 強制測試={FORCE_RUN} ===")

    if now_tw.weekday() >= 5 and not FORCE_RUN:
        print(f"今日 ({today_str}) 為週末，跳過執行。")
        return

    twse_raw = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
    data_date = parse_roc_date(twse_raw[0].get("Date", "")) if twse_raw else "UNKNOWN"
    print(f"證交所官方最新資料日期：{data_date}（系統今日：{today_str}）")

    if not FORCE_RUN and data_date != today_str:
        print(f"今日 ({today_str}) 台股休市或尚未結算，安全跳過。")
        return

    endpoint = "https://scanner.tradingview.com/taiwan/scan"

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

    hist_sets, hist_count = load_historical_sets(data_date)

    results = {}
    for key, meta in STRATEGY_META.items():
        time.sleep(2)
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
        close_idx = len(meta["columns"]) - 1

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
            close_price = float(d[close_idx] or 0.0)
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
                "close": close_price,
                "isNew": is_new
            })

        parsed_list.sort(key=lambda x: (0 if x["isNew"] else 1, -x["rs1M"], -x["perf1M"]))
        results[key] = parsed_list
        print(f"  -> [{meta['title']}] 共 {len(parsed_list)} 檔")

    prev_cache = load_json_file(CACHE_PATH, {})
    archive_list = load_json_file(ARCHIVE_PATH, [])
    master_list, next_cache, next_archive = update_master_lifecycle(data_date, results, prev_cache, archive_list)

    save_json_file(CACHE_PATH, next_cache)
    save_json_file(ARCHIVE_PATH, next_archive)
    save_json_file(os.path.join(HISTORY_DIR, f"{data_date}.json"), {
        "date": data_date,
        "indexPerf1M": index_perf_1m,
        "master": master_list,
        "strategies": results
    })
    prune_old_history()
    sync_docs_history()
    generate_html(data_date, index_perf_1m, master_list, results, hist_count, update_time_str)

if __name__ == "__main__":
    main()
