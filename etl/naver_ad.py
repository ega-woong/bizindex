"""
네이버 검색광고 ETL
- 파워링크 → ad_cost 시트 '네이버_파워링크' 컬럼
- 브랜드검색 → ad_cost 시트 '네이버_브랜드검색' 컬럼

/stats 엔드포인트는 집계만 반환하므로 날짜별로 1일씩 호출.

사용법:
  python naver_ad.py                         # 어제 하루치
  python naver_ad.py 2024-07-10 2026-06-29   # 특정 기간 (730일 제한)
"""
import os
import sys
import time
import hmac
import hashlib
import base64
import json
import requests
from datetime import date, timedelta, datetime
from dotenv import load_dotenv
from sheets import get_sheet

load_dotenv()

ACCESS_KEY  = os.environ["NAVER_AD_ACCESS_KEY"].strip()
SECRET_KEY  = os.environ["NAVER_AD_SECRET_KEY"].strip()
CUSTOMER_ID = os.environ["NAVER_AD_CUSTOMER_ID"].strip()

BASE_URL = "https://api.searchad.naver.com"

# 파워링크 / 브랜드검색 캠페인 ID
CAMPAIGN_POWERLINK    = "cmp-a001-01-000000008199141"
CAMPAIGN_BRAND_SEARCH = "cmp-a001-04-000000008630531"

FIELDS = json.dumps(["clkCnt", "salesAmt"])


def get_header(method: str, uri: str) -> dict:
    timestamp = str(round(time.time() * 1000))
    message   = f"{timestamp}.{method}.{uri}"
    sig       = base64.b64encode(
        hmac.new(bytes(SECRET_KEY, "utf-8"), bytes(message, "utf-8"), hashlib.sha256).digest()
    )
    return {
        "Content-Type": "application/json; charset=UTF-8",
        "X-Timestamp":  timestamp,
        "X-API-KEY":    ACCESS_KEY,
        "X-Customer":   str(CUSTOMER_ID),
        "X-Signature":  sig,
    }


def fetch_day(campaign_id: str, day: str) -> float:
    """특정 날짜(YYYY-MM-DD) 1일치 광고비(salesAmt) 반환"""
    uri      = "/stats"
    tr       = json.dumps({"since": day, "until": day})
    params   = f"reportTp=CAMPAIGN&ids={campaign_id}&timeUnit=DAY&timeRange={tr}&fields={FIELDS}"
    resp     = requests.get(f"{BASE_URL}{uri}?{params}", headers=get_header("GET", uri), timeout=30)

    if resp.status_code != 200:
        print(f"    [{day}] 오류 {resp.status_code}: {resp.text[:120]}")
        return 0.0

    data = resp.json().get("data", [])
    return float(data[0].get("salesAmt", 0)) if data else 0.0


def date_range(start: str, end: str):
    cur = datetime.strptime(start, "%Y-%m-%d").date()
    fin = datetime.strptime(end,   "%Y-%m-%d").date()
    while cur <= fin:
        yield cur.strftime("%Y-%m-%d")
        cur += timedelta(days=1)


def run(start: str, end: str):
    print(f"[Naver AD ETL] {start} ~ {end}")

    powerlink: dict[str, float] = {}
    brand:     dict[str, float] = {}

    days = list(date_range(start, end))
    total_days = len(days)
    print(f"  총 {total_days}일 조회 (일별 API 호출)")

    for i, day in enumerate(days, 1):
        pl = fetch_day(CAMPAIGN_POWERLINK,    day)
        br = fetch_day(CAMPAIGN_BRAND_SEARCH, day)
        if pl: powerlink[day] = pl
        if br: brand[day]     = br
        if i % 10 == 0:
            print(f"  {i}/{total_days}일 처리 중...")
        time.sleep(0.15)   # rate limit 방지

    print(f"\n  파워링크:  {sum(powerlink.values()):>12,.0f}원 ({len(powerlink)}일)")
    print(f"  브랜드검색: {sum(brand.values()):>12,.0f}원 ({len(brand)}일)")

    if not powerlink and not brand:
        print("  데이터 없음 - 종료")
        return

    print("\n  ad_cost 시트 업데이트 중...")
    sheet   = get_sheet("ad_cost")
    records = sheet.get_all_values()
    if not records:
        print("  ad_cost 시트가 비어 있습니다.")
        return

    header = records[0]
    try:
        col_pl    = header.index("네이버_파워링크") + 1
        col_brand = header.index("네이버_브랜드검색") + 1
    except ValueError as e:
        print(f"  컬럼 없음: {e}")
        return

    date_to_row = {row[0]: i + 2 for i, row in enumerate(records[1:]) if row and row[0]}

    updates = []
    for d, v in powerlink.items():
        if d in date_to_row:
            updates.append({"range": f"ad_cost!{chr(64+col_pl)}{date_to_row[d]}", "values": [[int(v)]]})
    for d, v in brand.items():
        if d in date_to_row:
            updates.append({"range": f"ad_cost!{chr(64+col_brand)}{date_to_row[d]}", "values": [[int(v)]]})

    for i in range(0, len(updates), 500):
        sheet.spreadsheet.values_batch_update({
            "valueInputOption": "USER_ENTERED",
            "data": updates[i:i+500],
        })
        if i + 500 < len(updates):
            time.sleep(1)

    print(f"  {len(updates)}개 셀 업데이트 완료")
    print("\nDone!")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        s, e = sys.argv[1], sys.argv[2]
    else:
        yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
        s = e = yesterday
    run(s, e)
