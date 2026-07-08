"""
ad_cost 시트 초기화
- 날짜별 광고비 입력 (가로: 플랫폼별)
- 빈 시트 구조만 생성, 데이터는 수기 or API로 채움
"""
from datetime import date, timedelta
from sheets import get_sheet

PLATFORMS = [
    "메타_자사몰",
    "메타_올리브영",
    "네이버_파워링크",
    "네이버_브랜드검색",
    "네이버_리워드랭킹",
    "쿠팡",
    "구글",
    "카카오",
    "CRM",
    "콘텐츠비",
]

HEADERS = ["date"] + PLATFORMS


def run():
    print("[1/2] ad_cost 시트 초기화 중...")
    sheet = get_sheet("ad_cost")
    existing = sheet.get_all_values()

    # 항상 초기화 후 재생성
    print("  시트 초기화 중...")
    sheet.clear()
    sheet.update("A1", [HEADERS], value_input_option="USER_ENTERED")
    sheet.format("A1:J1", {
        "textFormat": {"bold": True},
        "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
    })
    existing_dates = set()

    # 2026-01-01 ~ 오늘까지 날짜 행 생성 (없는 날짜만)
    print("[2/2] 날짜 행 추가 중...")
    start = date(2024, 5, 1)
    today = date.today()
    new_rows = []
    cur = start
    while cur <= today:
        ds = cur.strftime("%Y-%m-%d")
        if ds not in existing_dates:
            new_rows.append([ds] + [""] * len(PLATFORMS))
        cur += timedelta(days=1)

    if new_rows:
        sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"  {len(new_rows)}개 날짜 행 추가 완료")
    else:
        print("  추가할 날짜 없음")

    print("\n✅ 완료! ad_cost 탭에서 광고비를 입력하세요.")
    print(f"   컬럼: {', '.join(PLATFORMS)}")


if __name__ == "__main__":
    run()
