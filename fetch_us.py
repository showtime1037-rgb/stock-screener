import datetime
import json
import os
import shutil
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

# ==========================================
# 設定區：美股時區與合併總表參數
# ==========================================
US_TZ = ZoneInfo("America/New_York")
TW_TZ = ZoneInfo("Asia/Taipei")
TV_AMERICA_ENDPOINT = "https://scanner.tradingview.com/america/scan"

DATA_DIR = "data/us"
DATA_HISTORY_DIR = os.path.join(DATA_DIR, "history")
DOCS_DIR = "docs"
DOCS_HISTORY_DIR = os.path.join(DOCS_DIR, "us_history")
DOCS_DATES_PATH = os.path.join(DOCS_DIR, "us_dates.json")
HTML_PATH = os.path.join(DOCS_DIR, "us.html")

LARGE_CAP_THRESHOLD = 4_500_000_000  # 45 億 USD：區分大型 / 小型
MAX_BREAK_DAYS = 20
MAX_HISTORY_DAYS = 250  # 歷史快照保留上限（約 1 年交易日）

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
            "name", "description", "sector", "industry",
            "Perf.1M", "close", "exchange", "market_cap_basic",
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


def prune_old_history():
    os.makedirs(DATA_HISTORY_DIR, exist_ok=True)
    files = sorted(
        [f for f in os.listdir(DATA_HISTORY_DIR) if f.endswith(".json") and len(f) == 13 and f[:8].isdigit()],
        reverse=True,
    )
    for old_f in files[MAX_HISTORY_DAYS:]:
        os.remove(os.path.join(DATA_HISTORY_DIR, old_f))


def sync_history_to_docs():
    os.makedirs(DATA_HISTORY_DIR, exist_ok=True)
    os.makedirs(DOCS_HISTORY_DIR, exist_ok=True)
    dates = []
    for fname in os.listdir(DATA_HISTORY_DIR):
        if fname.endswith(".json") and len(fname) == 13 and fname[:8].isdigit():
            dates.append(fname[:8])
            shutil.copy2(os.path.join(DATA_HISTORY_DIR, fname), os.path.join(DOCS_HISTORY_DIR, fname))
    dates.sort(reverse=True)
    save_json(DOCS_DATES_PATH, dates)
    return dates


def main():
    force_run = os.environ.get("FORCE_RUN", "false").lower() == "true"
    trade_date = get_us_latest_trade_date()
    updated_at = datetime.datetime.now(TW_TZ).strftime("%Y-%m-%d %H:%M")
    print(f"美股官方最新交易日：{trade_date}")

    cache_path = os.path.join(DATA_DIR, "lifecycle_cache.json")
    archive_path = os.path.join(DATA_DIR, "lifecycle_archive.json")
    history_path = os.path.join(DATA_HISTORY_DIR, f"{trade_date}.json")

    if os.path.exists(history_path) and not force_run:
        print(f"ℹ️ {trade_date} 美股快照已存在，跳過重算，僅同步前端歷史索引與網頁介面。")
        dates = sync_history_to_docs()
        snap = load_json(history_path, {})
        generate_html(
            snap.get("date", trade_date),
            snap.get("benchmarks", {"LARGE": 0.0, "SMALL": 0.0}),
            snap.get("rows", []),
            dates,
            snap.get("updatedAt", updated_at),
        )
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

    # 2. 載入單一快取並執行生命週期狀態機（含同日重複執行防呆鎖）
    prev_cache = load_json(cache_path, {})
    archive_list = load_json(archive_path, [])
    next_cache = {}
    display_rows = []

    all_tickers = set(today_hits.keys()) | set(prev_cache.keys())
    for ticker in all_tickers:
        t_item = today_hits.get(ticker)
        p_rec = prev_cache.get(ticker)

        if t_item:
            if not p_rec or not p_rec.get("inCycle", False):
                # 全新進榜（或中斷後回歸）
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
                # 關鍵防呆：檢查是否為同一交易日重複執行
                is_same_day = (p_rec.get("lastActiveDate") == trade_date)
                if is_same_day:
                    maintain_days = p_rec.get("maintainDays", 1)
                    start_date = p_rec.get("startDate") or trade_date
                    entry_price = p_rec.get("entryPrice") or t_item["close"]
                    initial_tags = p_rec.get("initialTags") or ", ".join(t_item["tags"])
                    cycle_seen = p_rec.get("cycleSeenTags", list(t_item["tags"]))
                    brand_new_tags = p_rec.get("brandNewTags", [])
                    raw_status = p_rec.get("rawStatus", "NEW")
                    status = p_rec.get("statusText", "全新")
                    cap_moved = p_rec.get("capMoved", "")
                else:
                    maintain_days = p_rec.get("maintainDays", 1) + 1
                    start_date = p_rec.get("startDate") or trade_date
                    entry_price = p_rec.get("entryPrice") or t_item["close"]
                    initial_tags = p_rec.get("initialTags") or ", ".join(t_item["tags"])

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

                    cycle_seen = sorted(non_vol_seen.union(t_item["tags"]))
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
            is_same_day_break = (p_rec.get("lastActiveDate") == trade_date)
            if is_same_day_break:
                next_cache[ticker] = p_rec
                display_rows.append(p_rec)
                continue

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

    order = {"NEW": 1, "NEW_TAG": 2, "MAINTAIN": 3, "BREAK": 4}
    display_rows.sort(key=lambda x: (order.get(x["rawStatus"], 9), x["breakDays"], -x["rs1M"]))

    save_json(cache_path, next_cache)
    save_json(archive_path, archive_list)
    save_json(history_path, {
        "date": trade_date,
        "updatedAt": updated_at,
        "benchmarks": bench_perfs,
        "count": len(display_rows),
        "rows": display_rows,
    })

    prune_old_history()
    dates = sync_history_to_docs()
    generate_html(trade_date, bench_perfs, display_rows, dates, updated_at)
    print(f"✅ 美股合併總表完成！共輸出 {len(display_rows)} 檔至 {HTML_PATH}（歷史日期共 {len(dates)} 天）")


def generate_html(trade_date, bench_perfs, rows, dates, updated_at):
    os.makedirs(os.path.dirname(HTML_PATH), exist_ok=True)
    rows_json = json.dumps(rows, ensure_ascii=False)
    bench_json = json.dumps(bench_perfs, ensure_ascii=False)
    dates_json = json.dumps(dates, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>美股多策略總戰情與 4 合 1 選股室 - {trade_date}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Microsoft JhengHei", sans-serif; margin: 18px 22px; background: #f4f6f9; color: #202124; }}
  .header-card {{ background: #fff; border-radius: 12px; padding: 18px 22px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 14px; }}
  .header-top {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }}
  .header-title {{ font-size: 22px; font-weight: 800; margin: 0; display: flex; align-items: center; gap: 8px; }}
  .header-right {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
  .btn-history-dark {{ background: #202124; color: #fff; border: none; padding: 9px 15px; border-radius: 8px; font-weight: 700; font-size: 13px; cursor: pointer; }}
  .btn-history-dark:hover {{ background: #3c4043; }}
  .date-wrap {{ display: flex; align-items: center; gap: 6px; font-size: 13px; color: #5f6368; font-weight: 600; }}
  .date-wrap select {{ padding: 8px 12px; border: 1px solid #dadce0; border-radius: 8px; background: #fff; font-size: 13px; font-weight: 700; color: #202124; cursor: pointer; }}
  .meta-line {{ margin-top: 8px; font-size: 13px; color: #4f5b66; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }}
  .meta-line b {{ color: #202124; }}
  .legend {{ margin-top: 8px; display: flex; flex-wrap: wrap; gap: 16px; font-size: 12.5px; color: #4f5b66; align-items: center; }}
  .dot {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 4px; vertical-align: middle; border: 1px solid rgba(0,0,0,0.08); }}
  .tabs {{ display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }}
  .tab-btn {{ padding: 10px 18px; border-radius: 10px; border: 1px solid #e0e3e7; background: #fff; color: #202124; font-weight: 700; font-size: 14px; cursor: pointer; box-shadow: 0 1px 2px rgba(0,0,0,0.03); }}
  .tab-btn.active {{ background: #3367d6; color: #fff; border-color: #3367d6; }}
  .toolbar-card {{ background: #fff; border-radius: 12px; padding: 12px 16px; box-shadow: 0 2px 6px rgba(0,0,0,0.05); margin-bottom: 12px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; }}
  .tool-left {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; flex: 1; }}
  .tool-left input {{ flex: 1; min-width: 220px; padding: 9px 12px; border: 1px solid #dadce0; border-radius: 8px; font-size: 13.5px; }}
  .tool-left select {{ padding: 9px 12px; border: 1px solid #dadce0; border-radius: 8px; background: #fff; font-size: 13px; font-weight: 600; color: #202124; cursor: pointer; }}
  .tool-right {{ display: flex; flex-wrap: wrap; gap: 8px; }}
  .action-btn {{ padding: 9px 14px; border: none; border-radius: 8px; font-weight: 700; font-size: 13px; color: #fff; cursor: pointer; }}
  .btn-orange {{ background: #d97706; }}
  .btn-cyan {{ background: #008b8b; }}
  .btn-blue {{ background: #3367d6; }}
  .sub-info {{ font-size: 13px; color: #5f6368; margin: 4px 4px 8px 4px; }}
  table {{ width: 100%; border-collapse: collapse; background: #fff; font-size: 13px; border-radius: 10px; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,0.06); }}
  th, td {{ padding: 10px 8px; border-bottom: 1px solid #eaecef; text-align: center; }}
  th {{ background: #1f2328; color: #fff; font-weight: 700; position: sticky; top: 0; z-index: 2; }}
  tr.NEW {{ background: #ffeed6; }}
  tr.NEW_TAG {{ background: #e0f7fa; }}
  tr.BREAK {{ background: #f3f4f6; color: #6b7280; }}
  .status-pill {{ display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; white-space: nowrap; }}
  .pill-NEW {{ background: #f59e0b; color: #fff; }}
  .pill-NEW_TAG {{ background: #06b6d4; color: #fff; }}
  .pill-MAINTAIN {{ background: #eef1f5; color: #374151; }}
  .pill-BREAK {{ background: #e5e7eb; color: #6b7280; }}
  .cap-badge {{ padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 700; white-space: nowrap; }}
  .cap-LARGE {{ background: #e8f0fe; color: #1967d2; }}
  .cap-SMALL {{ background: #fef7e0; color: #b06000; }}
  .red-bold {{ color: #d93025; font-weight: 800; }}
  .pos {{ color: #d93025; font-weight: 700; }}
  .neg {{ color: #137333; font-weight: 700; }}
  /* Modal */
  .modal-backdrop {{ display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.45); z-index: 999; justify-content: center; align-items: center; }}
  .modal {{ background: #fff; width: 92%; max-width: 760px; max-height: 82vh; border-radius: 12px; padding: 18px 22px; box-shadow: 0 10px 28px rgba(0,0,0,0.22); display: flex; flex-direction: column; }}
  .modal-header {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 2px solid #3367d6; padding-bottom: 10px; margin-bottom: 12px; }}
  .modal-body {{ overflow-y: auto; flex: 1; }}
  .modal-search {{ display: flex; gap: 8px; margin-bottom: 12px; }}
  .modal-search input {{ flex: 1; padding: 9px 12px; border: 1px solid #dadce0; border-radius: 8px; font-size: 14px; }}
  .date-link {{ color: #3367d6; text-decoration: none; font-weight: 700; cursor: pointer; }}
  .date-link:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
  <div class="header-card">
    <div class="header-top">
      <h1 class="header-title">🇺🇸 美股多策略總戰情與 4 合 1 選股室</h1>
      <div class="header-right">
        <button class="btn-history-dark" onclick="openHistoryModal()">🔍 個股歷史查詢</button>
        <div class="date-wrap">
          <span>📅 交易日期：</span>
          <select id="dateSelect" onchange="switchDate(this.value)"></select>
        </div>
      </div>
    </div>
    <div class="meta-line">
      <span>官方資料日期：<b id="metaDate">{trade_date}</b></span>
      <span>｜ 大型股基準 SPY 近 1 月：<b id="spyPerf">{bench_perfs['LARGE']:+.2f}%</b></span>
      <span>｜ 小型股基準 IWM 近 1 月：<b id="iwmPerf">{bench_perfs['SMALL']:+.2f}%</b></span>
      <span>｜ 歷史上限：<b>{MAX_HISTORY_DAYS} 交易日</b></span>
      <span>｜ 系統更新：<b id="metaUpdated">{updated_at}</b></span>
    </div>
    <div class="legend">
      <span><span class="dot" style="background:#f59e0b;"></span>全新（進榜首日）</span>
      <span><span class="dot" style="background:#06b6d4;"></span>新增（量大強漲每次可觸發，其餘維持期首見，紅字粗體）</span>
      <span><span class="dot" style="background:#eef1f5;"></span>維持 N 天</span>
      <span><span class="dot" style="background:#e5e7eb;"></span>中斷 N 天（滿 {MAX_BREAK_DAYS} 天歸檔）</span>
    </div>
  </div>

  <div class="tabs" id="strategyTabs">
    <button class="tab-btn active" onclick="setStrategy('ALL', this)" id="tab-ALL">🔥 多策略總戰情</button>
    <button class="tab-btn" onclick="setStrategy('強勢股', this)" id="tab-強勢股">強勢股</button>
    <button class="tab-btn" onclick="setStrategy('創新高', this)" id="tab-創新高">創新高</button>
    <button class="tab-btn" onclick="setStrategy('三線開花', this)" id="tab-三線開花">三線開花</button>
    <button class="tab-btn" onclick="setStrategy('量大強漲', this)" id="tab-量大強漲">量大強漲</button>
  </div>

  <div class="toolbar-card">
    <div class="tool-left">
      <input type="text" id="searchInput" placeholder="搜尋當日代號、名稱、產業或標籤..." oninput="renderTable()">
      <select id="capFilter" onchange="renderTable()">
        <option value="ALL">全部規模</option>
        <option value="LARGE">大型股 (≥45億USD)</option>
        <option value="SMALL">小型飆股 (3~45億USD)</option>
      </select>
      <select id="statusFilter" onchange="renderTable()">
        <option value="ALL">全部狀態</option>
        <option value="NEW">僅全新</option>
        <option value="NEW_TAG">僅新增</option>
        <option value="MAINTAIN">僅維持</option>
        <option value="BREAK">僅中斷</option>
      </select>
    </div>
    <div class="tool-right">
      <button class="action-btn btn-orange" onclick="copyList('NEW')">🟧 複製全新</button>
      <button class="action-btn btn-cyan" onclick="copyList('HIGHLIGHT')">🟦 複製全新+新增</button>
      <button class="action-btn btn-blue" onclick="copyList('ACTIVE')">📋 複製在榜全部</button>
    </div>
  </div>

  <div class="sub-info">總戰情顯示 <b id="countLabel">0</b> 檔 ｜ 進榜股價鎖定首次進榜收盤價</div>

  <table>
    <thead>
      <tr>
        <th>狀態</th><th>規模</th><th>完整代碼</th><th>名稱</th><th>策略標籤</th><th>部門</th><th>產業</th><th>進榜日</th><th>進榜價</th><th>市值(億USD)</th><th>近1月漲跌%</th><th>近1月 RS</th>
      </tr>
    </thead>
    <tbody id="tbody"></tbody>
  </table>

  <div class="modal-backdrop" id="historyModal" onclick="if(event.target===this) closeHistoryModal()">
    <div class="modal">
      <div class="modal-header">
        <h3 style="margin:0; color:#3367d6;">🔍 美股個股歷史查詢</h3>
        <button onclick="closeHistoryModal()" style="border:none; background:none; font-size:20px; cursor:pointer;">✕</button>
      </div>
      <div class="modal-search">
        <input type="text" id="modalQuery" placeholder="輸入代號（如 NVDA、FTNT、NASDAQ:ANT）或名稱..." onkeydown="if(event.key==='Enter') runHistorySearch()">
        <button class="action-btn btn-blue" onclick="runHistorySearch()">查詢</button>
      </div>
      <div id="modalSummary" style="font-size:13px; color:#5f6368; margin-bottom:8px;"></div>
      <div class="modal-body" id="modalBody">
        <p style="color:#888; text-align:center;">請輸入股票代號或名稱並按「查詢」，系統將掃描所有已留存的美股交易日快照。</p>
      </div>
    </div>
  </div>

<script>
let CURRENT_DATE = "{trade_date}";
let ALL_ROWS = {rows_json};
let BENCHMARKS = {bench_json};
const AVAILABLE_DATES = {dates_json};
let currentStrategy = 'ALL';

const dateSelect = document.getElementById('dateSelect');
const datesToRender = AVAILABLE_DATES.length > 0 ? AVAILABLE_DATES : [CURRENT_DATE];
datesToRender.forEach((d, idx) => {{
  const opt = document.createElement('option');
  opt.value = d;
  opt.textContent = idx === 0 ? `${{d}}（最新）` : d;
  if (d === CURRENT_DATE) opt.selected = true;
  dateSelect.appendChild(opt);
}});

async function switchDate(dateStr) {{
  try {{
    const resp = await fetch(`us_history/${{dateStr}}.json?t=${{Date.now()}}`);
    if (!resp.ok) throw new Error('讀取失敗');
    const data = await resp.json();
    CURRENT_DATE = data.date || dateStr;
    ALL_ROWS = data.rows || [];
    BENCHMARKS = data.benchmarks || {{ LARGE: 0, SMALL: 0 }};
    document.getElementById('metaDate').textContent = CURRENT_DATE;
    document.getElementById('metaUpdated').textContent = data.updatedAt || '-';
    document.getElementById('spyPerf').textContent = (BENCHMARKS.LARGE >= 0 ? '+' : '') + Number(BENCHMARKS.LARGE || 0).toFixed(2) + '%';
    document.getElementById('iwmPerf').textContent = (BENCHMARKS.SMALL >= 0 ? '+' : '') + Number(BENCHMARKS.SMALL || 0).toFixed(2) + '%';
    dateSelect.value = CURRENT_DATE;
    updateTabCounts();
    renderTable();
  }} catch (e) {{
    alert(`無法讀取 ${{dateStr}} 的歷史快照檔案。`);
  }}
}}

function setStrategy(strat, btn) {{
  currentStrategy = strat;
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderTable();
}}

function updateTabCounts() {{
  const active = ALL_ROWS.filter(r => r.rawStatus !== 'BREAK');
  const newCnt = active.filter(r => r.rawStatus === 'NEW').length;
  const tagCnt = active.filter(r => r.rawStatus === 'NEW_TAG').length;
  document.getElementById('tab-ALL').textContent = `🔥 多策略總戰情 · ${{ALL_ROWS.length}} (全新${{newCnt}}/新增${{tagCnt}})`;
  ['強勢股', '創新高', '三線開花', '量大強漲'].forEach(st => {{
    const cnt = ALL_ROWS.filter(r => (r.tags || []).includes(st)).length;
    document.getElementById(`tab-${{st}}`).textContent = `${{st}} · ${{cnt}}`;
  }});
}}

function getFilteredRows() {{
  const q = (document.getElementById('searchInput').value || '').trim().toUpperCase();
  const cap = document.getElementById('capFilter').value;
  const st = document.getElementById('statusFilter').value;
  return ALL_ROWS.filter(r => {{
    if (currentStrategy !== 'ALL' && !(r.tags || []).includes(currentStrategy)) return false;
    if (cap !== 'ALL' && r.capTier !== cap) return false;
    if (st !== 'ALL' && r.rawStatus !== st) return false;
    if (q) {{
      const hit = (r.code || '').toUpperCase().includes(q)
        || (r.fullTicker || '').toUpperCase().includes(q)
        || (r.name || '').toUpperCase().includes(q)
        || (r.industry || '').toUpperCase().includes(q)
        || (r.tags || []).join(' ').toUpperCase().includes(q);
      if (!hit) return false;
    }}
    return true;
  }});
}}

function renderTable() {{
  const rows = getFilteredRows();
  document.getElementById('countLabel').textContent = rows.length;
  const tbody = document.getElementById('tbody');
  tbody.innerHTML = '';
  rows.forEach(r => {{
    const tagsHtml = (r.tags || []).map(t => (r.rawStatus === 'NEW_TAG' && (r.brandNewTags || []).includes(t)) ? `<span class="red-bold">${{t}}</span>` : t).join('、') || '-';
    const moveNote = r.capMoved ? ` <small style="color:#d93025;">(${{r.capMoved}})</small>` : '';
    const p1m = Number(r.perf1M || 0);
    const rs = Number(r.rs1M || 0);
    const tr = document.createElement('tr');
    tr.className = r.rawStatus;
    tr.innerHTML = `
      <td><span class="status-pill pill-${{r.rawStatus}}">${{r.statusText}}</span></td>
      <td><span class="cap-badge cap-${{r.capTier}}">${{r.capLabel}}</span>${{moveNote}}</td>
      <td><b>${{r.fullTicker}}</b></td>
      <td style="text-align:left">${{r.name}}</td>
      <td>${{tagsHtml}}</td>
      <td>${{r.sector}}</td>
      <td>${{r.industry}}</td>
      <td>${{r.startDate || '-'}}</td>
      <td>${{r.entryPrice ? Number(r.entryPrice).toFixed(2) : '-'}}</td>
      <td>${{r.marketCapB ? Number(r.marketCapB).toFixed(1) : '-'}}</td>
      <td class="${{p1m >= 0 ? 'pos' : 'neg'}}">${{p1m >= 0 ? '+' : ''}}${{p1m.toFixed(2)}}%</td>
      <td class="${{rs >= 0 ? 'pos' : 'neg'}}">${{rs >= 0 ? '+' : ''}}${{rs.toFixed(2)}}</td>`;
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
  navigator.clipboard.writeText(txt).then(() => alert(`已複製 ${{list.length}} 檔 TradingView 代號！`));
}}

function openHistoryModal() {{
  document.getElementById('historyModal').style.display = 'flex';
  const curSearch = document.getElementById('searchInput').value.trim();
  if (curSearch) document.getElementById('modalQuery').value = curSearch;
  document.getElementById('modalQuery').focus();
}}

function closeHistoryModal() {{
  document.getElementById('historyModal').style.display = 'none';
}}

async function runHistorySearch() {{
  const q = (document.getElementById('modalQuery').value || '').trim().toUpperCase();
  if (!q) return;
  const body = document.getElementById('modalBody');
  const summary = document.getElementById('modalSummary');
  summary.textContent = `正在掃描 ${{datesToRender.length}} 個交易日快照...`;
  body.innerHTML = '';

  const results = [];
  let detectedName = '';
  for (const d of datesToRender) {{
    try {{
      const resp = await fetch(`us_history/${{d}}.json`);
      if (!resp.ok) continue;
      const snap = await resp.json();
      for (const r of (snap.rows || [])) {{
        const hit = (r.code || '').toUpperCase() === q
          || (r.fullTicker || '').toUpperCase() === q
          || (r.fullTicker || '').toUpperCase().endsWith(':' + q)
          || (r.name || '').toUpperCase().includes(q);
        if (hit) {{
          if (!detectedName && r.name) detectedName = `${{r.name}} (${{r.fullTicker}})`;
          results.push({{ date: d, ...r }});
        }}
      }}
    }} catch (e) {{}}
  }}

  if (results.length === 0) {{
    summary.textContent = `找不到與「${{q}}」相關的美股歷史紀錄。`;
    body.innerHTML = '<p style="color:#888; text-align:center;">查無紀錄。</p>';
    return;
  }}

  summary.innerHTML = `<b>${{detectedName || q}}</b> 共出現在 <b>${{results.length}}</b> 筆歷史紀錄中（點擊日期可跳轉畫面）`;
  let html = '<table><thead><tr><th>美東日期</th><th>狀態</th><th>規模</th><th>策略標籤</th><th>近1月%</th><th>RS超額%</th></tr></thead><tbody>';
  results.forEach(r => {{
    html += `<tr>
      <td><a class="date-link" onclick="jumpToDate('${{r.date}}', '${{r.code}}')">${{r.date}} ↗</a></td>
      <td><span class="status-pill pill-${{r.rawStatus}}">${{r.statusText}}</span></td>
      <td><span class="cap-badge cap-${{r.capTier}}">${{r.capLabel}}</span></td>
      <td>${{(r.tags || []).join('、') || '-'}}</td>
      <td>${{Number(r.perf1M || 0).toFixed(2)}}%</td>
      <td><b>${{Number(r.rs1M || 0).toFixed(2)}}</b></td>
    </tr>`;
  }});
  html += '</tbody></table>';
  body.innerHTML = html;
}}

function jumpToDate(dateStr, code) {{
  closeHistoryModal();
  document.getElementById('searchInput').value = code || '';
  switchDate(dateStr);
}}

updateTabCounts();
renderTable();
</script>
</body>
</html>"""
    with open(HTML_PATH, "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    main()
