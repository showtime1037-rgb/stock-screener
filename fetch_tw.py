import datetime
import json
import os
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

TW_TZ = ZoneInfo("Asia/Taipei")
FORCE_RUN = os.environ.get("FORCE_RUN", "false").lower() == "true"

def fetch_json(url, retries=3, timeout=60):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            print(f"⚠️ 抓取 {url} 第 {attempt} 次失敗 ({e})，等待 {attempt * 5} 秒後重試...")
            time.sleep(attempt * 5)
    raise last_err

def parse_roc_date(roc_str):
    s = str(roc_str).strip()
    if len(s) == 7 and s.isdigit():
        return f"{int(s[:3]) + 1911}{s[3:]}"
    return s

def to_float(val):
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:
        return 0.0

def generate_html(data_date, stocks, update_time_str):
    os.makedirs("docs", exist_ok=True)
    stocks_json = json.dumps(stocks, ensure_ascii=False)

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>台股選股戰情室 | {data_date}</title>
  <style>
    :root {{
      --bg: #f4f6f9;
      --card: #ffffff;
      --primary: #1a73e8;
      --primary-hover: #1557b0;
      --success: #0f9d58;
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
    .container {{ max-width: 1100px; margin: 0 auto; }}
    .header {{
      background: var(--card);
      padding: 20px 24px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      margin-bottom: 16px;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
    }}
    .header h1 {{ margin: 0 0 6px 0; font-size: 22px; }}
    .meta {{ color: var(--muted); font-size: 13px; }}
    .toolbar {{
      background: var(--card);
      padding: 16px 20px;
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      margin-bottom: 16px;
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }}
    input[type="text"], select {{
      padding: 9px 12px;
      border: 1px solid var(--border);
      border-radius: 6px;
      font-size: 14px;
    }}
    input[type="text"] {{ flex: 1; min-width: 180px; }}
    .btn {{
      padding: 9px 16px;
      border: none;
      border-radius: 6px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      color: white;
      background: var(--primary);
      transition: background 0.15s;
    }}
    .btn:hover {{ background: var(--primary-hover); }}
    .btn-green {{ background: var(--success); }}
    .btn-green:hover {{ background: #0b8043; }}
    .table-wrap {{
      background: var(--card);
      border-radius: 12px;
      box-shadow: 0 2px 8px rgba(0,0,0,0.06);
      overflow-x: auto;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
    th, td {{ padding: 11px 14px; border-bottom: 1px solid #eceff1; text-align: center; }}
    th {{ background: #202124; color: white; position: sticky; top: 0; font-weight: 600; }}
    tr:hover {{ background: #f8f9fa; }}
    .badge {{
      display: inline-block;
      padding: 2px 8px;
      border-radius: 99px;
      font-size: 12px;
      font-weight: 600;
    }}
    .badge-twse {{ background: #e8f0fe; color: #1967d2; }}
    .badge-tpex {{ background: #fce8e6; color: #c5221f; }}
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
    .count-info {{ font-size: 13px; color: var(--muted); margin-bottom: 8px; padding-left: 4px; }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div>
        <h1>📈 台股選股戰情室（官方收盤版）</h1>
        <div class="meta">官方資料日期：<strong>{data_date}</strong> ｜ 共 <strong>{len(stocks)}</strong> 檔有效標的 ｜ 系統更新：{update_time_str}</div>
      </div>
      <div style="display:flex; gap:8px; flex-wrap:wrap;">
        <button class="btn" onclick="copyTickers(true)">📋 複製目前篩選結果 (TV格式)</button>
        <button class="btn btn-green" onclick="copyTickers(false)">🔢 複製純數字代號</button>
      </div>
    </div>

    <div class="toolbar">
      <input type="text" id="searchInput" placeholder="搜尋代號或股票名稱（例如：2330、台積電）..." oninput="renderTable()" />
      <select id="marketFilter" onchange="renderTable()">
        <option value="ALL">全部市場 (上市+上櫃)</option>
        <option value="TWSE">僅上市 (TWSE)</option>
        <option value="TPEX">僅上櫃 (TPEX)</option>
      </select>
      <select id="volFilter" onchange="renderTable()">
        <option value="0">不限成交量</option>
        <option value="1000">成交量 ≥ 1,000 張</option>
        <option value="3000">成交量 ≥ 3,000 張</option>
        <option value="10000">成交量 ≥ 10,000 張</option>
      </select>
    </div>

    <div class="count-info" id="countInfo"></div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>市場</th>
            <th>TV 代碼</th>
            <th>名稱</th>
            <th>收盤價</th>
            <th>成交張數</th>
          </tr>
        </thead>
        <tbody id="tbody"></tbody>
      </table>
    </div>
  </div>

  <div class="toast" id="toast"></div>

  <script>
    const ALL_STOCKS = {stocks_json};
    let filteredStocks = [];

    function showToast(msg) {{
      const t = document.getElementById("toast");
      t.innerText = msg;
      t.style.display = "block";
      setTimeout(() => t.style.display = "none", 2600);
    }}

    function renderTable() {{
      const q = document.getElementById("searchInput").value.trim().toUpperCase();
      const market = document.getElementById("marketFilter").value;
      const minVol = Number(document.getElementById("volFilter").value) || 0;

      filteredStocks = ALL_STOCKS.filter(s => {{
        if (market !== "ALL" && s.market !== market) return false;
        if (s.vol_lots < minVol) return false;
        if (q && !s.code.includes(q) && !s.name.toUpperCase().includes(q) && !s.tv.includes(q)) return false;
        return true;
      }});

      document.getElementById("countInfo").innerText = `目前顯示 ${{filteredStocks.length}} 檔（網頁僅預覽前 200 檔，點擊上方按鈕可複製全部篩選結果）`;
      const tbody = document.getElementById("tbody");
      tbody.innerHTML = filteredStocks.slice(0, 200).map(s => `
        <tr>
          <td><span class="badge ${{s.market === 'TWSE' ? 'badge-twse' : 'badge-tpex'}}">${{s.market}}</span></td>
          <td><strong>${{s.tv}}</strong></td>
          <td>${{s.name}}</td>
          <td>${{s.close.toFixed(2)}}</td>
          <td>${{s.vol_lots.toLocaleString()}}</td>
        </tr>
      `).join("");
    }}

    function copyTickers(withPrefix) {{
      if (filteredStocks.length === 0) {{
        showToast("目前沒有符合條件的標的！");
        return;
      }}
      const text = filteredStocks.map(s => withPrefix ? s.tv : s.code).join(",");
      navigator.clipboard.writeText(text).then(() => {{
        showToast(`✅ 已複製 ${{filteredStocks.length}} 檔${{withPrefix ? ' TradingView 格式' : '純代號'}}！可直接貼入觀察清單。`);
      }}).catch(() => {{
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        showToast(`✅ 已複製 ${{filteredStocks.length}} 檔代號！`);
      }});
    }}

    renderTable();
  </script>
</body>
</html>
"""
    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 已產生靜態網頁 docs/index.html（收錄 {len(stocks)} 檔標的）")

def main():
    now_tw = datetime.datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y%m%d")
    update_time_str = now_tw.strftime("%Y-%m-%d %H:%M")
    print(f"=== 開始執行台股官方資料抓取 ({today_str} {now_tw.strftime('%H:%M:%S')}) | 強制測試={FORCE_RUN} ===")

    if now_tw.weekday() >= 5 and not FORCE_RUN:
        print(f"今日 ({today_str}) 為週末，跳過執行。")
        return

    twse_raw = fetch_json("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL")
    tpex_raw = fetch_json("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes")

    twse_date = parse_roc_date(twse_raw[0].get("Date", "")) if twse_raw else "UNKNOWN"
    tpex_date = parse_roc_date(tpex_raw[0].get("Date", "")) if tpex_raw else "UNKNOWN"
    print(f"官方最新資料日期：上市(TWSE)={twse_date} | 上櫃(TPEX)={tpex_date}")

    if not FORCE_RUN and twse_date != today_str:
        print(f"今日 ({today_str}) 證交所資料尚未更新，安全跳過不寫入。")
        return

    stocks = []
    for x in twse_raw:
        code = str(x.get("Code", "")).strip()
        close_raw = x.get("ClosingPrice")
        if code and close_raw not in ("", None, "--"):
            vol_lots = int(to_float(x.get("TradeVolume", 0)) // 1000)
            stocks.append({
                "market": "TWSE",
                "code": code,
                "tv": f"TWSE:{code}",
                "name": str(x.get("Name", "")).strip(),
                "close": to_float(close_raw),
                "vol_lots": vol_lots
            })

    for x in tpex_raw:
        code = str(x.get("SecuritiesCompanyCode", "")).strip()
        close_raw = x.get("Close")
        if code and close_raw not in ("", None, "--"):
            vol_lots = int(to_float(x.get("TradingShares", 0)) // 1000)
            stocks.append({
                "market": "TPEX",
                "code": code,
                "tv": f"TPEX:{code}",
                "name": str(x.get("CompanyName", "")).strip(),
                "close": to_float(close_raw),
                "vol_lots": vol_lots
            })

    print(f"有效檔數合計：{len(stocks)} 檔")
    if len(stocks) < 1600:
        print("❌ 有效檔數異常偏低，觸發完整性熔斷！")
        sys.exit(1)

    stocks.sort(key=lambda s: s["vol_lots"], reverse=True)
    generate_html(twse_date, stocks, update_time_str)

if __name__ == "__main__":
    main()
