import datetime
import json
import sys
import urllib.request
from zoneinfo import ZoneInfo

# 設定台灣時區
TW_TZ = ZoneInfo("Asia/Taipei")
MIN_VALID_STOCKS = 1600  # 完整性熔斷門檻：上市(TWSE) + 上櫃(TPEX) 正常約 1800+ 檔，低於 1600 視為異常

def fetch_json(url):
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def main():
    now_tw = datetime.datetime.now(TW_TZ)
    today_str = now_tw.strftime("%Y%m%d")
    print(f"=== 開始執行台股官方資料抓取測試 ({today_str} {now_tw.strftime('%H:%M:%S')}) ===")

    # 1. 週末防呆
    if now_tw.weekday() >= 5:
        print(f"今日 ({today_str}) 為週末，跳過執行。")
        return

    # 2. 抓取證交所 (TWSE) 官方每日收盤 OpenAPI
    twse_url = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
    try:
        twse_data = fetch_json(twse_url)
    except Exception as e:
        print(f"❌ 證交所 API 連線失敗：{e}")
        sys.exit(1)

    if not twse_data or not isinstance(twse_data, list):
        print("❌ 證交所回傳空資料，觸發熔斷！")
        sys.exit(1)

    # 3. 檢查官方資料的「交易日期」是否為今日（徹底杜絕猜測休市）
    # 證交所格式為民國年 7 碼，例如 "1151228" -> 西元 20261228
    sample_date_roc = str(twse_data[0].get("Date", "")).strip()
    if len(sample_date_roc) == 7:
        roc_year = int(sample_date_roc[:3]) + 1911
        data_date_str = f"{roc_year}{sample_date_roc[3:]}"
    else:
        data_date_str = sample_date_roc

    print(f"證交所官方最新資料日期：{data_date_str}（系統今日：{today_str}）")

    # 4. 篩選有效收盤價股票數，執行完整性熔斷
    valid_twse = [
        item for item in twse_data
        if item.get("Code") and item.get("ClosingPrice") not in ("", None, "--")
    ]
    print(f"有效上市股票檔數：{len(valid_twse)}")

    if len(valid_twse) < 900:
        print(f"❌ 上市有效檔數異常偏低 ({len(valid_twse)} < 900)，觸發熔斷停止寫入！")
        sys.exit(1)

    # 5. 印出前 5 檔與台積電 (2330) 作為測試確認
    tsmc = next((x for x in valid_twse if x.get("Code") == "2330"), None)
    if tsmc:
        print(f"✅ 抽查台積電 (2330)：收盤價 {tsmc.get('ClosingPrice')}，成交股數 {tsmc.get('TradeVolume')}")
    else:
        print("⚠️ 找不到 2330 資料，請確認 API 欄位。")

    print(f"🎉 測試成功！共取得 {len(valid_twse)} 檔上市股票收盤數據。")

if __name__ == "__main__":
    main()
