"""
bundle_mapping 초안 생성 스크립트
order_items에서 고유 SKU 목록을 추출해서 bundle_mapping 탭에 입력 양식을 만들어줍니다.
사용자가 구성품명과 수량을 직접 채워 넣으면 됩니다.

bundle_mapping 시트 형태:
SKU | item_name | item_option | 구성품1 | 수량1 | 구성품2 | 수량2 | ... (최대 6개 구성품)
"""
from sheets import get_sheet
from config import GOOGLE_SHEETS_ID

MAX_COMPONENTS = 6  # 구성품 최대 개수 (필요하면 늘려도 됩니다)

SHEET_ORDER_ITEMS   = "order_items"
SHEET_BUNDLE_MAPPING = "bundle_mapping"


def build_headers() -> list[str]:
    base = ["SKU", "item_name", "item_option"]
    for i in range(1, MAX_COMPONENTS + 1):
        base += [f"구성품{i}", f"수량{i}"]
    return base


def extract_skus() -> list[dict]:
    """order_items에서 SKU + item_name + item_option 고유 조합 추출"""
    sheet = get_sheet(SHEET_ORDER_ITEMS)
    records = sheet.get_all_records()

    seen = {}
    for r in records:
        sku    = str(r.get("SKU", "")).strip()
        name   = str(r.get("item_name", "")).strip()
        option = str(r.get("item_option", "")).strip()
        if not sku:
            continue
        key = sku
        if key not in seen:
            seen[key] = {"SKU": sku, "item_name": name, "item_option": option}

    return sorted(seen.values(), key=lambda x: x["SKU"])


def run():
    print("[extract_skus] order_items에서 SKU 목록 추출 중...")
    skus = extract_skus()
    print(f"  고유 SKU {len(skus)}개 발견")

    # bundle_mapping 시트 현재 상태 확인
    bm_sheet = get_sheet(SHEET_BUNDLE_MAPPING)
    existing = bm_sheet.get_all_values()

    # 이미 데이터가 있으면 새 SKU만 추가 (기존 입력 보호)
    existing_skus = set()
    if existing and len(existing) > 1:
        header = existing[0]
        sku_col = header.index("SKU") if "SKU" in header else 0
        existing_skus = {row[sku_col] for row in existing[1:] if row and row[sku_col]}
        print(f"  기존 bundle_mapping에 SKU {len(existing_skus)}개 있음 — 새 SKU만 추가합니다")

    headers = build_headers()

    # 헤더 설정 (처음 실행 시)
    if not existing or existing[0] != headers:
        bm_sheet.update("A1", [headers], value_input_option="USER_ENTERED")
        bm_sheet.format("A1:Z1", {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
        })

    # 새 SKU 행 추가
    new_rows = []
    for sku_data in skus:
        if sku_data["SKU"] in existing_skus:
            continue
        row = [sku_data["SKU"], sku_data["item_name"], sku_data["item_option"]]
        row += [""] * (MAX_COMPONENTS * 2)  # 구성품/수량 빈칸
        new_rows.append(row)

    if new_rows:
        bm_sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
        print(f"  {len(new_rows)}개 SKU 추가 완료")
    else:
        print("  추가할 새 SKU 없음")

    print("\n✅ 완료!")
    print("   Google Sheets의 bundle_mapping 탭을 열어서")
    print("   각 SKU의 구성품명과 수량을 채워 넣으세요.")
    print("   - 단품 상품: 구성품1에 상품명, 수량1에 1 입력")
    print("   - 세트 상품: 구성품1~N에 구성 제품명, 수량1~N에 각 수량 입력")
    print("   - 구성이 없는 칸은 비워두세요")


if __name__ == "__main__":
    run()
