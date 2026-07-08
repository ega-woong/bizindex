"""
ad_channel_map 시트 생성 — 광고 플랫폼 → 판매 채널 매핑
- 채널별 수익성에 광고비를 배분하는 기준
- shop이 비어 있으면 '미배분' (전체 합계에는 포함, 채널 행에는 미포함)
- 매핑 변경은 이 시트에서 직접 수정 (코드 수정 불필요)
"""
from sheets import get_sheet

DEFAULT_MAP = [
    # (platform, shop, memo)
    ("메타_자사몰",       "cafe24",     "자사몰 유입 메타 광고"),
    ("카카오",            "cafe24",     "자사몰 CRM/카카오"),
    ("CRM",               "cafe24",     "자사몰 CRM"),
    ("콘텐츠비",          "cafe24",     "자사몰 콘텐츠 제작비"),
    ("네이버_파워링크",   "smartstore", "네이버 검색 → 스마트스토어"),
    ("네이버_브랜드검색", "smartstore", "네이버 검색 → 스마트스토어"),
    ("네이버_리워드랭킹", "smartstore", "네이버 → 스마트스토어"),
    ("쿠팡",              "coupang",    "쿠팡 광고"),
    ("구글",              "",           "미배분 — 귀속 채널 확정 후 입력"),
    ("메타_올리브영",     "",           "미배분 — 올리브영(오프라인) 채널 없음"),
    ("기타",              "",           "미배분"),
]


def run():
    sheet = get_sheet("ad_channel_map")
    existing = sheet.get_all_values()
    if existing and len(existing) > 1:
        print(f"[ad_channel_map] 이미 {len(existing)-1}행 존재 — 스킵 (수정은 시트에서 직접)")
        return
    sheet.clear()
    rows = [["platform", "shop", "memo"]] + [list(r) for r in DEFAULT_MAP]
    sheet.update("A1", rows, value_input_option="USER_ENTERED")
    print(f"[ad_channel_map] {len(DEFAULT_MAP)}개 플랫폼 매핑 생성 완료")
    for p, s, m in DEFAULT_MAP:
        print(f"  {p:<14} → {s or '(미배분)':<12} {m}")


if __name__ == "__main__":
    run()
