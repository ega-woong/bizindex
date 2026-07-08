"""
ad_cost 시트 일일 유지보수 (스케줄용)
- 마지막 날짜 다음날 ~ 어제까지 누락된 날짜 행을 추가
- 고정 광고비 자동 입력:
    네이버_브랜드검색: 일 30,000원
    네이버_리워드랭킹: ~2026-06-22 30,000 / 2026-06-23~07-22 40,000 / 이후 30,000
- 메타/네이버 실비는 meta.py, naver_ad.py가 해당 행을 업데이트

사용법:
  python update_ad_cost.py              → 어제까지 누락 행 추가
  python update_ad_cost.py 2026-07-10   → 지정일까지 행 추가
"""
from datetime import datetime, timedelta
import sys
from sheets import get_sheet

SHEET_AD_COST = "ad_cost"


def brand_search_cost(d: str) -> int:
    return 30000


def reward_ranking_cost(d: str) -> int:
    if d < "2026-01-01":
        return 0
    if d < "2026-06-23":
        return 30000
    if d < "2026-07-23":
        return 40000
    return 30000


def run(until: str = None):
    if not until:
        until = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    sheet = get_sheet(SHEET_AD_COST)
    values = sheet.get_all_values()
    if not values:
        print("[ad_cost] 시트가 비어 있습니다. fill_ad_cost.py를 먼저 실행하세요.")
        return

    header = values[0]
    col_brand  = header.index("네이버_브랜드검색") if "네이버_브랜드검색" in header else None
    col_reward = header.index("네이버_리워드랭킹") if "네이버_리워드랭킹" in header else None

    existing_dates = {r[0] for r in values[1:] if r and r[0]}
    date_rows = sorted(d for d in existing_dates if d.startswith("20"))
    if not date_rows:
        print("[ad_cost] 날짜 행이 없습니다.")
        return

    last = date_rows[-1]
    if last >= until:
        print(f"[ad_cost] 이미 최신 ({last})")
        return

    new_rows = []
    cur = datetime.strptime(last, "%Y-%m-%d") + timedelta(days=1)
    end = datetime.strptime(until, "%Y-%m-%d")
    while cur <= end:
        d = cur.strftime("%Y-%m-%d")
        if d not in existing_dates:
            row = [""] * len(header)
            row[0] = d
            if col_brand is not None:
                row[col_brand] = brand_search_cost(d) or ""
            if col_reward is not None:
                row[col_reward] = reward_ranking_cost(d) or ""
            new_rows.append(row)
        cur += timedelta(days=1)

    if not new_rows:
        print(f"[ad_cost] 추가할 행 없음")
        return

    sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
    print(f"[ad_cost] {new_rows[0][0]} ~ {new_rows[-1][0]} ({len(new_rows)}행) 추가 완료")
    print(f"  고정비: 브랜드검색 30,000/일 · 리워드랭킹 {reward_ranking_cost(new_rows[-1][0]):,}/일")


if __name__ == "__main__":
    args = sys.argv[1:]
    run(args[0] if args else None)
