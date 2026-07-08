"""
Meta 광고비 ETL
- 자사몰 계정 3개 → ad_cost 시트 '메타_자사몰' 컬럼
- 올리브영 계정 1개 → ad_cost 시트 '메타_올리브영' 컬럼
- 통화 자동 감지: KRW → 그대로, USD → 환율 적용해 KRW 변환

사용법:
  python meta.py                         # 최근 30일
  python meta.py 2024-05-01 2026-06-29   # 특정 기간
"""
import os
import sys
import requests
from datetime import datetime, timedelta, date
from dotenv import load_dotenv
from sheets import get_sheet

load_dotenv()

ACCESS_TOKEN      = os.environ["META_ACCESS_TOKEN"]
ACCOUNTS_JASAMOL  = os.environ["META_ACCOUNTS_JASAMOL"].split(",")
ACCOUNTS_OLIVE    = [os.environ["META_ACCOUNTS_OLIVEYOUNG"]]

API_VERSION = "v25.0"
BASE_URL    = f"https://graph.facebook.com/{API_VERSION}"


def get_daily_rates() -> dict[str, float]:
    """exchange_rates 시트에서 날짜별 환율 로드 {date_str: rate}"""
    try:
        sheet = get_sheet("exchange_rates")
        rows  = sheet.get_all_records()
        rates = {}
        for r in rows:
            d = str(r.get("date") or r.get("날짜") or "").strip()
            rate = r.get("USD_KRW") or r.get("rate") or r.get("환율")
            if d and rate:
                try:
                    rates[d] = float(rate)
                except (ValueError, TypeError):
                    pass
        return rates
    except Exception:
        return {}

def get_rate_for_date(rates: dict[str, float], d: str, fallback: float = 1380.0) -> float:
    """해당 날짜 환율, 없으면 가장 가까운 이전 날짜 환율 사용"""
    if d in rates:
        return rates[d]
    past = [k for k in sorted(rates.keys()) if k <= d]
    return rates[past[-1]] if past else fallback


def get_account_currency(account_id: str) -> str:
    """광고 계정의 통화 코드 조회 (KRW / USD 등)"""
    url  = f"{BASE_URL}/act_{account_id}"
    resp = requests.get(url, params={"access_token": ACCESS_TOKEN, "fields": "currency"})
    resp.raise_for_status()
    return resp.json().get("currency", "KRW").upper()


def fetch_daily_spend(account_id: str, start: str, end: str, daily_rates: dict[str, float]) -> dict[str, float]:
    """계정 1개의 일별 광고비 반환 {date_str: KRW금액}"""
    currency = get_account_currency(account_id)
    print(f"    통화: {currency}")

    url    = f"{BASE_URL}/act_{account_id}/insights"
    params = {
        "access_token":   ACCESS_TOKEN,
        "level":          "account",
        "fields":         "spend",
        "time_increment": 1,
        "time_range":     f'{{"since":"{start}","until":"{end}"}}',
        "limit":          500,
    }
    result = {}
    while url:
        resp = requests.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
        for row in data.get("data", []):
            d     = row.get("date_start")
            spend = float(row.get("spend", 0))
            if d and spend:
                rate = get_rate_for_date(daily_rates, d) if currency == "USD" else 1.0
                krw  = round(spend * rate)
                result[d] = result.get(d, 0) + krw
        paging = data.get("paging", {})
        url    = paging.get("next")
        params = {}
    return result


def month_chunks(start: str, end: str) -> list[tuple[str, str]]:
    """기간을 월별로 분할"""
    chunks = []
    cur = datetime.strptime(start, "%Y-%m-%d")
    e   = datetime.strptime(end,   "%Y-%m-%d")
    while cur <= e:
        month_end = (cur.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        chunk_end = min(month_end, e)
        chunks.append((cur.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d")))
        cur = chunk_end + timedelta(days=1)
    return chunks

def fetch_group_spend(accounts: list[str], start: str, end: str, daily_rates: dict[str, float]) -> dict[str, float]:
    """여러 계정 합산 일별 광고비 (KRW) - 월별 청크로 안정적으로 조회"""
    import time
    total: dict[str, float] = {}
    chunks = month_chunks(start, end)
    for acc in accounts:
        acc = acc.strip()
        print(f"  계정 {acc} 조회 중... ({len(chunks)}개월)")
        for s, e in chunks:
            print(f"    {s} ~ {e}", end=" ")
            try:
                daily = fetch_daily_spend(acc, s, e, daily_rates)
                for d, spend in daily.items():
                    total[d] = total.get(d, 0) + spend
                print(f"✓ ({len(daily)}일)")
            except Exception as ex:
                print(f"✗ 오류: {ex}")
            time.sleep(0.3)
    return total


def run(start: str, end: str):
    print(f"[Meta ETL] {start} ~ {end}")

    daily_rates = get_daily_rates()
    print(f"  환율 데이터: {len(daily_rates)}일치 로드")

    print("\n[1/3] 자사몰 광고비 조회...")
    jasamol = fetch_group_spend(ACCOUNTS_JASAMOL, start, end, daily_rates)

    print("\n[2/3] 올리브영 광고비 조회...")
    olive = fetch_group_spend(ACCOUNTS_OLIVE, start, end, daily_rates)

    # 전 계정이 0건이면 토큰 만료 가능성 → 실패로 처리 (daily_etl에서 감지)
    if not jasamol and not olive:
        print("\n❌ 모든 계정에서 데이터 0건 — 토큰 만료 가능성. python meta_token.py <새토큰> 으로 갱신하세요.")
        sys.exit(1)

    print("\n[3/3] ad_cost 시트 업데이트 중...")
    sheet   = get_sheet("ad_cost")
    records = sheet.get_all_values()
    if not records:
        print("  ad_cost 시트가 비어 있습니다. fill_ad_cost.py를 먼저 실행하세요.")
        return

    header = records[0]
    try:
        col_jasamol = header.index("메타_자사몰") + 1
        col_olive   = header.index("메타_올리브영") + 1
    except ValueError as e:
        print(f"  컬럼 없음: {e}")
        return

    # 날짜 → 행번호 매핑
    date_to_row = {}
    for i, row in enumerate(records[1:], start=2):
        if row and row[0]:
            date_to_row[row[0]] = i

    all_dates = sorted(set(list(jasamol.keys()) + list(olive.keys())))
    updates = []
    missing = []
    for d in all_dates:
        if d not in date_to_row:
            missing.append(d)
            continue
        row_num = date_to_row[d]
        js = jasamol.get(d, 0)
        ol = olive.get(d, 0)
        if js:
            updates.append({"range": f"ad_cost!{chr(64+col_jasamol)}{row_num}", "values": [[int(js)]]})
        if ol:
            updates.append({"range": f"ad_cost!{chr(64+col_olive)}{row_num}",   "values": [[int(ol)]]})

    # 배치 업데이트 (500개씩)
    import time
    batch_size = 500
    updated = 0
    for i in range(0, len(updates), batch_size):
        batch = updates[i:i+batch_size]
        sheet.spreadsheet.values_batch_update({"valueInputOption": "USER_ENTERED", "data": batch})
        updated += len(batch)
        print(f"  {updated}/{len(updates)} 업데이트 중...")
        if i + batch_size < len(updates):
            time.sleep(1)

    print(f"  {updated}일 업데이트 완료")
    if missing:
        print(f"  ⚠️  시트에 없는 날짜 {len(missing)}개 (fill_ad_cost.py 재실행 필요): {missing[:5]}...")
    print(f"\n  자사몰 합계: {sum(jasamol.values()):,.0f}원")
    print(f"  올리브영 합계: {sum(olive.values()):,.0f}원")
    print("\n✅ 완료!")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        s, e = sys.argv[1], sys.argv[2]
    else:
        today = date.today()
        s = (today - timedelta(days=29)).strftime("%Y-%m-%d")
        e = today.strftime("%Y-%m-%d")
    run(s, e)
