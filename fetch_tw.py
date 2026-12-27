import datetime
import json
import os
import sys
import urllib.request
from zoneinfo import ZoneInfo

# 設定台灣時區
TW_TZ = ZoneInfo("Asia/Taipei")
FORCE_RUN = os.environ.get("FORCE_RUN", "false").lower() == "true"

def fetch_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def parse_roc_date(roc_str):
    """將民國年 (例如 1151225) 轉為西元 (20261225)"""
    s = str(roc_str).strip()
    if len(s) == 7 and s.isdigit():
        return f"{int(s[:3]) + 1911}{s[3:]}"
    return s

def main():
    now_tw = datetime.datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y%m%d")
    print(f"=== 開始執行台股官方資料抓取 ({today_str} {now_tw.strftime('%H:%M:%S')}) | 強制測試={FORCE_RUN} ===")

    # 1. 週末防呆（若開啟 FORCE_RUN 則跳過檢查，方便週末測試）
    if now_tw.weekday() >= 5 and not FORCE_RUN:
        print(f"今日 ({today_str}) 為週末，跳過執行。")
        return

    # 2. 抓取證交所 (TWSE) 上市每日收盤 OpenAPI
    twse_url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
    try:
        twse_raw = fetch_json(twse_url)
    except Exception as e:
        print(f"❌ 證交所 API 連線失敗：{e}")
        sys.exit(1)

    # 3. 抓取櫃買中心 (TPEX) 上櫃每日收盤 OpenAPI
    tpex_url = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
    try:
        tpex_raw = fetch_json(tpex_url)
    except Exception as e:
        print(f"❌ 櫃買中心 API 連線失敗：{e}")
        sys.exit(1)

    # 4. 驗證官方資料日期
    twse_date = parse_roc_date(twse_raw[0].get("Date", "")) if twse_raw else "UNKNOWN"
    tpex_date = parse_roc_date(tpex_raw[0].get("Date", "")) if tpex_raw else "UNKNOWN"
    print(f"官方最新資料日期：上市(TWSE)={twse_date} | 上櫃(TPEX)={tpex_date}")

    # 非強制測試模式下，若資料日期不等於今日，代表休市或尚未結算，安全跳過
    if not FORCE_RUN and twse_date != today_str:
        print(f"今日 ({today_str}) 證交所資料尚未更新至今日（可能休市或結算延遲），安全跳過不寫入。")
        return

    # 5. 整理有效股票數，執行完整性熔斷
    valid_twse = [x for x in twse_raw if x.get("Code") and x.get("ClosingPrice") not in ("", None, "--")]
    valid_tpex = [x for x in tpex_raw if x.get("SecuritiesCompanyCode") and x.get("Close") not in ("", None, "--")]

    total_valid = len(valid_twse) + len(valid_tpex)
    print(f"有效檔數：上市 {len(valid_twse)} 檔 + 上櫃 {len(valid_tpex)} 檔 = 合計 {total_valid} 檔")

    # 熔斷門檻：上市上櫃合計正常約 1,800+ 檔
    if len(valid_twse) < 900 or len(valid_tpex) < 700:
        print("❌ 有效檔數異常偏低，觸發完整性熔斷！停止後續選股與寫入。")
        sys.exit(1)

    # 6. 抽查代表標的
    tsmc = next((x for x in valid_twse if x.get("Code") == "2330"), None)
    if tsmc:
        print(f"✅ 抽查上市 2330 台積電：收盤 {tsmc.get('ClosingPrice')} | 成交股數 {tsmc.get('TradeVolume')}")

    print(f"🎉 台股全市場抓取成功！共取得 {total_valid} 檔有效收盤數據。")

if __name__ == "__main__":
    main()
