"""
환율 ETL — USD/KRW 일별 수집 → Google Sheets exchange_rates 탭
API: https://open.er-api.com (무료, 인증 불필요)
한국수출입은행 API가 필요하면 KOEX_API_KEY 환경변수 설정 시 자동 전환
"""
from datetime import datetime
import os
import requests
from config import GOOGLE_SHEETS_ID, GOOGLE_SERVICE_ACCOUNT_JSON
from sheets import get_sheet, upsert_rows

SHEET_EXCHANGE_RATES = "exchange_rates"


def fetch_usd_krw_koex(api_key: str, date: str) -> float | None:
    """한국수출입은행 Open API (공식, 정확도 높음)"""
    res = requests.get(
        "https://www.koreaexim.go.kr/site/program/financial/exchangeJSON",
        params={"authkey": api_key, "searchdate": date.replace("-", ""), "data": "AP01"},
        timeout=10,
    )
    for item in res.json():
        if item.get("cur_unit") == "USD":
            rate_str = item.get("deal_bas_r", "").replace(",", "")
            try:
                return float(rate_str)
            except ValueError:
                return None
    return None


def fetch_usd_krw_free() -> float:
    """open.er-api.com 무료 API (fallback)"""
    res = requests.get("https://open.er-api.com/v6/latest/USD", timeout=10)
    data = res.json()
    if data.get("result") != "success":
        raise Exception(f"환율 API 오류: {data}")
    return float(data["rates"]["KRW"])


def fetch_usd_krw_range(start: str, end: str) -> dict[str, float]:
    """frankfurter.app 히스토리컬 API (ECB 기준, 영업일만 반환)"""
    res = requests.get(
        f"https://api.frankfurter.app/{start}..{end}",
        params={"from": "USD", "to": "KRW"},
        timeout=15,
    )
    data = res.json()
    return {d: float(v["KRW"]) for d, v in data.get("rates", {}).items()}


def _date_range(start: str, end: str) -> list[str]:
    from datetime import timedelta
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end, "%Y-%m-%d")
    return [(s + timedelta(days=i)).strftime("%Y-%m-%d") for i in range((e - s).days + 1)]


def run_range(start: str, end: str):
    """기간 백필 — 영업일 환율 + 주말/휴일은 직전 영업일 값으로 채움"""
    print(f"[ExchangeRate] 백필 {start} ~ {end}")
    rates = fetch_usd_krw_range(start, end)

    sheet = get_sheet(SHEET_EXCHANGE_RATES)
    existing = {}
    for r in sheet.get_all_records():
        d = str(r.get("date", ""))
        try:
            existing[d] = float(r.get("USD_KRW") or 0)
        except (ValueError, TypeError):
            continue

    # 시작일 이전 마지막 값 (첫날이 주말일 때 forward-fill 시드)
    prev_dates = [d for d in sorted(existing) if d < start and existing[d]]
    last_rate = existing[prev_dates[-1]] if prev_dates else None

    rows = []
    today = datetime.now().strftime("%Y-%m-%d")
    for d in _date_range(start, end):
        if d in rates:
            last_rate = rates[d]
        elif d == today and last_rate is None:
            last_rate = fetch_usd_krw_free()
        if last_rate is None:
            print(f"  {d}: 환율 없음(스킵)")
            continue
        rows.append({"date": d, "USD_KRW": round(last_rate, 2)})
        print(f"  {d}: {last_rate:,.2f}{' (이월)' if d not in rates else ''}")

    if rows:
        upsert_rows(sheet, rows, key_col="date")
    print(f"  완료! ({len(rows)}일)")


def run_fill_missing():
    """시트 마지막 날짜 다음날 ~ 오늘까지 자동 백필 (스케줄용)"""
    from datetime import timedelta
    sheet = get_sheet(SHEET_EXCHANGE_RATES)
    dates = [str(r.get("date", "")) for r in sheet.get_all_records()
             if str(r.get("date", "")).startswith("20")]
    today = datetime.now().strftime("%Y-%m-%d")
    if not dates:
        run()
        return
    last = max(dates)
    if last >= today:
        print(f"[ExchangeRate] 이미 최신 ({last})")
        return
    start = (datetime.strptime(last, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
    run_range(start, today)


def run():
    today = datetime.now().strftime("%Y-%m-%d")

    koex_key = os.environ.get("KOEX_API_KEY")
    if koex_key:
        rate = fetch_usd_krw_koex(koex_key, today)
        if not rate:
            print("  [경고] 한국수출입은행 API 실패, fallback 사용")
            rate = fetch_usd_krw_free()
        else:
            print(f"  [한국수출입은행] 환율 수신")
    else:
        rate = fetch_usd_krw_free()
        print("  [open.er-api.com] 환율 수신 (KOEX_API_KEY 없음)")

    print(f"[ExchangeRate] {today} USD/KRW = {rate:,.2f}")
    sheet = get_sheet(SHEET_EXCHANGE_RATES)
    upsert_rows(sheet, [{"date": today, "USD_KRW": round(rate, 2)}], key_col="date")
    print("  완료!")


if __name__ == "__main__":
    import sys
    # 사용법:
    #   python exchange_rate.py                        → 오늘 환율만
    #   python exchange_rate.py fill                   → 누락분 자동 백필 (스케줄용)
    #   python exchange_rate.py 2026-06-30 2026-07-06  → 기간 백필
    args = sys.argv[1:]
    if len(args) == 2:
        run_range(args[0], args[1])
    elif len(args) == 1 and args[0] == "fill":
        run_fill_missing()
    else:
        run()
