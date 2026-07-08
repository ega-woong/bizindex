"""메타 광고 데이터가 언제부터 있는지 확인"""
import os
import requests
from dotenv import load_dotenv

load_dotenv()

ACCESS_TOKEN     = os.environ["META_ACCESS_TOKEN"]
ALL_ACCOUNTS     = os.environ["META_ACCOUNTS_JASAMOL"].split(",") + [os.environ["META_ACCOUNTS_OLIVEYOUNG"]]
API_VERSION      = "v25.0"
BASE_URL         = f"https://graph.facebook.com/{API_VERSION}"

for acc in ALL_ACCOUNTS:
    acc = acc.strip()
    url = f"{BASE_URL}/act_{acc}/insights"
    params = {
        "access_token":   ACCESS_TOKEN,
        "level":          "account",
        "fields":         "spend",
        "time_increment": 1,
        "time_range":     '{"since":"2023-01-01","until":"2024-12-31"}',
        "limit":          500,
    }
    resp = requests.get(url, params=params)
    data = resp.json().get("data", [])
    dates_with_spend = [r["date_start"] for r in data if float(r.get("spend", 0)) > 0]
    if dates_with_spend:
        print(f"계정 {acc}: 최초 데이터 {min(dates_with_spend)} ~ {max(dates_with_spend)}")
    else:
        print(f"계정 {acc}: 2023~2024년 데이터 없음")
