"""
스마트스토어 정산 ETL
- SettleCaseByCase.xlsx 파일을 읽어서 order_items 시트에 추가
- 중복 방지: origin_item_id 기준으로 이미 있는 건 스킵

사용법:
  python smartstore.py                          # etl/data/smartstore/ 폴더의 모든 파일
  python smartstore.py path/to/file.xlsx        # 특정 파일
"""
import os
import sys
import io
import time
import openpyxl
import msoffcrypto
from pathlib import Path
from sheets import get_sheet

SMARTSTORE_DIR = Path(__file__).parent / "data" / "smartstore"
EXCEL_PASSWORD = "1234"

# 정산 파일 컬럼 인덱스 (0-based)
COL_ORDER_NO      = 1   # 주문번호
COL_ITEM_ORDER_NO = 2   # 상품주문번호
COL_TYPE          = 3   # 분류 (상품주문 / 환불 등)
COL_ITEM_NAME     = 4   # 상품명
COL_BUYER_NAME    = 5   # 배송자명
COL_DATE          = 6   # 결제일 (2026.06.01)
COL_AMOUNT        = 13  # 결제금액
COL_DISCOUNT      = 15  # 결제 할인 쿠폰 합계


def load_excel(path: str) -> list[dict]:
    """엑셀 파일 읽기 (비밀번호 있으면 복호화)"""
    try:
        with open(path, "rb") as f:
            office = msoffcrypto.OfficeFile(f)
            if office.is_encrypted():
                office.load_key(password=EXCEL_PASSWORD)
                buf = io.BytesIO()
                office.decrypt(buf)
                wb = openpyxl.load_workbook(buf)
            else:
                wb = openpyxl.load_workbook(path)
    except Exception:
        wb = openpyxl.load_workbook(path)

    ws = wb.active
    rows = list(ws.iter_rows(min_row=2, values_only=True))  # 헤더 제외
    return rows


def parse_date(val) -> str:
    """'2026.06.01' → '2026-06-01 00:00:00'"""
    if not val:
        return ""
    s = str(val).strip()
    return s.replace(".", "-") + " 00:00:00" if "." in s else s


def parse_rows(rows: list) -> list[dict]:
    """정산 파일 rows → order_items 형태로 변환"""
    result = []
    for row in rows:
        if not row or row[COL_ITEM_ORDER_NO] is None:
            continue

        item_type = str(row[COL_TYPE] or "").strip()
        if item_type == "환불":
            status = "cancel"
        elif item_type == "상품주문":
            status = "order"
        else:
            status = "order"

        origin_id      = str(row[COL_ORDER_NO]      or "").strip()
        origin_item_id = str(row[COL_ITEM_ORDER_NO] or "").strip()
        date           = parse_date(row[COL_DATE])
        item_name      = str(row[COL_ITEM_NAME]  or "").strip()
        buyer_name     = str(row[COL_BUYER_NAME] or "").strip()
        amount         = int(row[COL_AMOUNT] or 0)
        discount       = abs(int(row[COL_DISCOUNT] or 0))

        result.append({
            "origin_id":          origin_id,
            "origin_item_id":     origin_item_id,
            "date":               date,
            "shop":               "smartstore",
            "status":             status,
            "SKU":                "",
            "item_name":          item_name,
            "item_option":        "",
            "category1":          "",
            "category2":          "",
            "combined_name":      item_name,
            "item_business_type": "B2C",
            "order_count":        "1",
            "order_amount":       str(amount),
            "discount_amount":    str(discount),
            "coupon_amount":      "0",
            "member_id":          "",
            "member_name":        buyer_name,
            "member_phone":       "",
            "member_type":        "B2C",
        })
    return result


def run(file_paths: list[str]):
    print("[Smartstore ETL]")

    # 모든 파일 파싱
    all_records = []
    for path in file_paths:
        print(f"  파일 읽는 중: {Path(path).name}")
        rows = load_excel(path)
        records = parse_rows(rows)
        print(f"    → {len(records)}건")
        all_records.extend(records)

    if not all_records:
        print("  데이터 없음")
        return

    print(f"\n  총 {len(all_records)}건 파싱 완료")

    # 기존 시트에서 중복 체크
    sheet = get_sheet("order_items")
    existing = sheet.get_all_values()
    header = existing[0]

    try:
        id_col = header.index("origin_item_id")
    except ValueError:
        print("  order_items 헤더에 origin_item_id 없음")
        return

    existing_ids = {row[id_col] for row in existing[1:] if len(row) > id_col and row[id_col]}
    print(f"  기존 데이터: {len(existing_ids)}건")

    new_records = [r for r in all_records if r["origin_item_id"] not in existing_ids]
    print(f"  신규: {len(new_records)}건 / 중복 스킵: {len(all_records)-len(new_records)}건")

    if not new_records:
        print("  추가할 데이터 없음")
        return

    # 날짜 순 정렬
    new_records.sort(key=lambda r: r["date"])

    # 시트에 추가
    rows_to_append = [[r[h] for h in header] for r in new_records]

    batch = 500
    for i in range(0, len(rows_to_append), batch):
        sheet.append_rows(rows_to_append[i:i+batch], value_input_option="USER_ENTERED")
        print(f"  {min(i+batch, len(rows_to_append))}/{len(rows_to_append)} 추가 중...")
        if i + batch < len(rows_to_append):
            time.sleep(1)

    print(f"\nDone! {len(new_records)}건 추가 완료")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        files = sys.argv[1:]
    else:
        SMARTSTORE_DIR.mkdir(parents=True, exist_ok=True)
        files = sorted(SMARTSTORE_DIR.glob("*.xlsx"))
        if not files:
            print(f"파일 없음: {SMARTSTORE_DIR}")
            print("엑셀 파일을 해당 폴더에 넣고 다시 실행하거나, 파일 경로를 직접 인자로 넘기세요.")
            sys.exit(1)
        files = [str(f) for f in files]

    run(files)
