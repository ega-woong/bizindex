"""
exchange_rates 시트에 일별 USD→KRW 환율 입력
- 데이터 소스: frankfurter.app (무료, API키 불필요)
- 주말/공휴일은 직전 영업일 환율 사용

사용법:
  python fill_exchange_rates.py                         # 2024-05-01 ~ 오늘
  python fill_exchange_rates.py 2024-05-01 2026-06-29   # 특정 기간
"""
import sys
import time
import requests
from datetime import date, timedelta
from sheets import get_sheet

HEADERS = ["date", "USD_KRW"]


def fetch_rates(start: str, end: str) -> dict[str, float]:
    """frankfurter.app에서 USD→KRW 일별 환율 가져오기"""
    url = f"https://api.frankfurter.app/{start}..{end}"
    params = {"from": "USD", "to": "KRW"}
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    rates = {}
    for d, v in data.get("rates", {}).items():
        rates[d] = v.get("KRW", 0)
    return rates


def fill_missing_with_prev(rates: dict[str, float], start: str, end: str) -> dict[str, float]:
    """주말/공휴일 빈 날짜는 직전 영업일 환율로 채우기"""
    s = date.fromisoformat(start)
    e = date.fromisoformat(end)
    result = {}
    last_rate = None
    cur = s
    while cur <= e:
        ds = cur.isoformat()
        if ds in rates:
            last_rate = rates[ds]
        if last_rate:
            result[ds] = last_rate
        cur += timedelta(days=1)
    return result


def run(start: str, end: str):
    print(f"[환율 ETL] {start} ~ {end}")

    # 월별 청크로 나눠서 요청 (API 안정성)
    print("[1/3] 환율 데이터 수집 중...")
    all_rates: dict[str, float] = {}
    cur = date.fromisoformat(start)
    e   = date.fromisoformat(end)
    while cur <= e:
        month_end = (cur.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        chunk_end = min(month_end, e)
        s_str = cur.isoformat()
        e_str = chunk_end.isoformat()
        print(f"  {s_str} ~ {e_str}", end=" ")
        try:
            chunk = fetch_rates(s_str, e_str)
            all_rates.update(chunk)
            print(f"✓ ({len(chunk)}일)")
        except Exception as ex:
            print(f"✗ {ex}")
        time.sleep(0.3)
        cur = chunk_end + timedelta(days=1)

    # 주말 채우기
    all_rates = fill_missing_with_prev(all_rates, start, end)
    print(f"  총 {len(all_rates)}일 환율 수집 완료")

    # 시트 읽기
    print("[2/3] 시트 기존 데이터 확인 중...")
    sheet = get_sheet("exchange_rates")
    existing = sheet.get_all_values()

    if not existing or existing[0] != HEADERS:
        sheet.clear()
        sheet.update("A1", [HEADERS], value_input_option="USER_ENTERED")
        sheet.format("A1:B1", {

            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
        })
        existing_dates = {}
    else:
        existing_dates = {row[0]: i+2 for i, row in enumerate(existing[1:]) if row and row[0]}

    # 배치 업데이트
    print("[3/3] 시트 업데이트 중...")
    updates = []
    new_rows = []
    for d in sorted(all_rates.keys()):
        rate = round(all_rates[d], 2)
        if d in existing_dates:
            row_num = existing_dates[d]
            updates.append({"range": f"exchange_rates!B{row_num}", "values": [[rate]]})
        else:
            new_rows.append([d, rate])

    if updates:
        batch_size = 500
        for i in range(0, len(updates), batch_size):
            sheet.spreadsheet.values_batch_update({
                "valueInputOption": "USER_ENTERED",
                "data": updates[i:i+batch_size]
            })
            time.sleep(1)
        print(f"  기존 {len(updates)}일 업데이트")

    if new_rows:
        sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"  신규 {len(new_rows)}일 추가")

    print(f"\n  최근 환율: {list(all_rates.items())[-1]}")
    print("\n✅ 완료!")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        s, e = sys.argv[1], sys.argv[2]
    else:
        s = "2024-05-01"
        e = date.today().isoformat()
    run(s, e)
