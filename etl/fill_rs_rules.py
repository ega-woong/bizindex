"""
rs_rules 시트 초기화
- order_items에서 공동구매 상품(X EGA / EGA X 패턴) 자동 감지
- 파트너명 추출 후 시트에 입력 (rs_rate는 사용자가 직접 입력)
"""
import re
from sheets import get_sheet

HEADERS = ["partner_name", "rs_rate", "effective_from", "memo"]

# X 양쪽에서 브랜드/제품명으로 판단되면 제외 → 나머지가 파트너
BRAND_KEYWORDS = {"ega", "에가", "손티에이징", "nmn", "skinbooster", "daily", "regenerator", "홈쎄라"}

def is_brand(token: str) -> bool:
    t = token.lower().strip()
    return any(kw in t for kw in BRAND_KEYWORDS)

def extract_partner(item_name: str) -> str | None:
    name = item_name.strip()
    # 대괄호 접두어 제거 (예: [뉴발 런허브 전용] ...)
    clean = re.sub(r'^\[.*?\]\s*', '', name).strip()

    # X 기준으로 분리
    m = re.search(r'^(.+?)\s*[Xx×]\s*(.+)$', clean)
    if not m:
        return None

    left  = m.group(1).strip().split()[-1]   # X 바로 앞 단어
    right = m.group(2).strip().split()[0]    # X 바로 뒤 첫 단어

    # 브랜드가 아닌 쪽이 파트너
    if is_brand(left) and not is_brand(right):
        return right
    if is_brand(right) and not is_brand(left):
        return left
    # 둘 다 브랜드 아닌 경우 → 왼쪽 우선 (사람이름이 보통 앞에)
    if not is_brand(left):
        return left
    return None

def run():
    print("[1/3] order_items에서 공동구매 상품 스캔 중...")
    items_sheet = get_sheet("order_items")
    records = items_sheet.get_all_records()

    # 파트너별 대표 상품명 수집
    partners: dict[str, set] = {}
    for r in records:
        item_name = str(r.get("item_name", "")).strip()
        partner = extract_partner(item_name)
        if partner:
            if partner not in partners:
                partners[partner] = set()
            partners[partner].add(item_name)

    if not partners:
        print("  공동구매 패턴 상품 없음")
        return

    print(f"  {len(partners)}명 파트너 감지:")
    for p, items in sorted(partners.items()):
        print(f"    - {p}: {len(items)}개 상품")
        for item in sorted(items):
            print(f"        · {item}")

    # 2. rs_rules 시트 설정
    print("\n[2/3] rs_rules 시트 초기화 중...")
    rs_sheet = get_sheet("rs_rules")
    existing = rs_sheet.get_all_values()

    if not existing or existing[0] != HEADERS:
        rs_sheet.clear()
        rs_sheet.update("A1", [HEADERS], value_input_option="USER_ENTERED")
        rs_sheet.format("A1:D1", {
            "textFormat": {"bold": True},
            "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
        })

    existing_records = rs_sheet.get_all_records()
    existing_partners = {str(r["partner_name"]).strip() for r in existing_records}

    # 3. 신규 파트너만 추가 (rs_rate는 비워두고 노란색)
    print("[3/3] 시트에 파트너 추가 중...")
    new_rows = []
    for partner in sorted(partners.keys()):
        if partner not in existing_partners:
            new_rows.append([partner, "", "2024-01-01", ""])

    if new_rows:
        start_row = len(existing_records) + 2
        rs_sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
        # rs_rate 비어있는 행 노란색
        yellow = {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}}
        for i in range(len(new_rows)):
            rs_sheet.format(f"A{start_row+i}:D{start_row+i}", yellow)
        print(f"  {len(new_rows)}명 추가 완료 → Sheets에서 rs_rate 컬럼에 요율 입력해주세요 (예: 0.15 = 15%)")
    else:
        print("  추가할 신규 파트너 없음")

    print("\n✅ 완료! rs_rules 탭에서 rs_rate를 입력하세요.")

if __name__ == "__main__":
    run()
