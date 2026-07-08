"""
logistics_cost 시트에 배송비 규칙 입력

규칙:
- USD 제품 주문: 건당 $9 고정
- KRW 제품 주문: 기본 3,000원 + (총 수량 - 1) × 100원
"""
from sheets import get_sheet

HEADERS = ["product_type", "base_fee", "currency", "per_item_surcharge", "effective_from", "memo"]

ROWS = [
    ["KRW", 3000, "KRW", 100, "2024-01-01", "기본 3,000원 + 추가 수량당 100원"],
    ["USD", 9,    "USD", 0,   "2024-01-01", "건당 $9 고정"],
]

def run():
    sheet = get_sheet("logistics_cost")
    sheet.clear()
    sheet.update("A1", [HEADERS] + ROWS, value_input_option="USER_ENTERED")
    sheet.format("A1:F1", {
        "textFormat": {"bold": True},
        "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
    })
    print("✅ logistics_cost 입력 완료")

if __name__ == "__main__":
    run()
