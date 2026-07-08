"""
product_costs 시트에 원가 데이터 입력
- 기존 데이터는 지우지 않고 새 행만 추가 (이력 보존)
- effective_from: 해당 원가가 적용되기 시작한 날짜
"""
from sheets import get_sheet

# ── 원가 데이터 ────────────────────────────────────────────────────────────────
# (component_name, cost, currency, effective_from, memo)

COSTS = [
    ("에센셜",       3912,  "KRW", "2024-01-01", ""),
    ("기프트패키지", 4700,  "KRW", "2024-01-01", ""),
    ("어드밴스드",   4074,  "KRW", "2024-01-01", ""),
    ("미니어처(별반)", 1735, "KRW", "2024-01-01", ""),
    ("쇼핑백",       2200,  "KRW", "2024-01-01", ""),
    ("마스크팩",     1350,  "KRW", "2024-01-01", ""),
    ("앰플",        24000,  "KRW", "2024-01-01", "박스 단위"),
    ("선크림",       7000,  "KRW", "2024-01-01", ""),
    ("스킨부스터",    18.9,  "USD", "2024-01-01", ""),
    ("스킨부스터7일",  4.41, "USD", "2024-01-01", "18.9 × 7/30"),
    ("스킨부스터5일",  3.15, "USD", "2024-01-01", ""),
    ("피세틴",       20.4,  "USD", "2024-01-01", ""),
    ("홈쎄라",     850000,  "KRW", "2024-01-01", ""),
]

HEADERS = ["component_name", "cost", "currency", "effective_from", "memo"]


def run():
    sheet = get_sheet("product_costs")

    # 헤더 확인
    existing = sheet.get_all_values()
    if not existing or existing[0] != HEADERS:
        sheet.clear()
        sheet.update("A1", [HEADERS], value_input_option="USER_ENTERED")
        sheet.format("A1:E1", {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
        })
        print("  헤더 설정 완료")

    # 기존 데이터 확인 (중복 방지)
    records = sheet.get_all_records()
    existing_keys = {
        (str(r["component_name"]), str(r["effective_from"]))
        for r in records
    }

    new_rows = []
    for name, cost, currency, eff_from, memo in COSTS:
        if (name, eff_from) not in existing_keys:
            new_rows.append([name, cost, currency, eff_from, memo])

    if new_rows:
        sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"  {len(new_rows)}개 원가 입력 완료")
    else:
        print("  추가할 신규 원가 없음 (이미 입력됨)")

    print("\n✅ 완료! product_costs 탭을 확인하세요.")
    print("   나중에 원가가 바뀌면 새 행을 추가하고 effective_from에 변경 일자를 입력하세요.")


if __name__ == "__main__":
    run()
