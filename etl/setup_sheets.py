"""
Google Sheets 탭 초기 설정 스크립트
새로 추가된 탭들을 생성하고 헤더 + 예시 행을 입력합니다.
이미 탭이 존재하면 헤더만 확인하고 데이터는 건드리지 않습니다.
"""
import gspread
from google.oauth2.service_account import Credentials
from config import GOOGLE_SHEETS_ID, GOOGLE_SERVICE_ACCOUNT_JSON

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# ── 탭별 헤더 + 예시 데이터 정의 ──────────────────────────────────────────────

TABS = {
    "bundle_mapping": {
        "headers": ["SKU", "component_name", "qty_per_unit"],
        "examples": [
            ["MASK-3P",    "NMN 마스크팩",      "12"],
            ["HAND-SET-01","에센셜 핸드크림",    "1"],
            ["HAND-SET-01","어드벤스드 핸드크림","1"],
            ["SERUM-001",  "세럼",               "1"],
        ],
        "notes": [
            "SKU 하나가 여러 component_name으로 구성되면 행을 여러 개 추가하세요",
            "bundle_mapping에 없는 SKU는 자기 자신을 component로 간주합니다 (1:1 패스스루)",
            "qty_per_unit: 해당 SKU 1개 판매 시 포함되는 component 수량",
            "고유 SKU 목록은 order_items 탭에서 확인하세요",
        ],
    },
    "product_costs": {
        "headers": ["component_name", "cost", "currency", "effective_date", "memo"],
        "examples": [
            ["NMN 마스크팩",       "500",  "KRW", "2025-01-01", "개당 원가"],
            ["에센셜 핸드크림",    "3000", "KRW", "2025-01-01", ""],
            ["어드벤스드 핸드크림","3500", "KRW", "2025-01-01", ""],
            ["세럼",               "12.5", "USD", "2025-01-01", "달러 원가 — 환율 자동 환산"],
        ],
        "notes": [
            "component_name은 bundle_mapping의 component_name과 정확히 일치해야 합니다",
            "currency: KRW 또는 USD (USD는 exchange_rates 최신 환율로 자동 환산)",
            "effective_date: 원가 변경 이력 관리용 (현재는 최신 1건 적용)",
        ],
    },
    "logistics_cost": {
        "headers": ["shop", "year_month", "cost_per_order", "memo"],
        "examples": [
            ["cafe24",     "2025-06", "3500", "CJ대한통운 기준"],
            ["smartstore", "2025-06", "3500", ""],
            ["kakao",      "2025-06", "3200", "카카오배송 계약단가"],
            ["coupang",    "2025-06", "0",    "쿠팡 자체배송 — 별도 청구"],
            ["외부공구",    "2025-06", "3000", "공구별 협의 단가"],
        ],
        "notes": [
            "cost_per_order: 주문 1건당 물류비 (KRW)",
            "year_month: YYYY-MM 형식",
            "매월 값이 없으면 해당 월은 물류비 0원으로 계산됩니다",
        ],
    },
    "ad_cost": {
        "headers": ["shop", "year_month", "ad_spend", "memo"],
        "examples": [
            ["cafe24",     "2025-06", "1500000", "네이버 검색광고"],
            ["smartstore", "2025-06", "800000",  "스마트스토어 광고"],
            ["kakao",      "2025-06", "500000",  "카카오 모먼트"],
            ["cafe24",     "2025-06", "700000",  "메타 인스타그램 광고"],
        ],
        "notes": [
            "같은 shop + year_month 조합이 여러 행이면 합산됩니다",
            "memo에 매체명을 기입하면 나중에 매체별 분석에 활용 가능합니다",
        ],
    },
    "exchange_rates": {
        "headers": ["date", "USD_KRW"],
        "examples": [],  # ETL이 자동 채움
        "notes": [
            "exchange_rate.py ETL이 매일 자동으로 채웁니다",
            "수동 입력 시 date: YYYY-MM-DD, USD_KRW: 환율 숫자",
        ],
    },
}

# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def get_or_create_worksheet(spreadsheet, tab_name: str):
    try:
        ws = spreadsheet.worksheet(tab_name)
        print(f"  [{tab_name}] 기존 탭 발견")
        return ws, False  # (worksheet, is_new)
    except gspread.exceptions.WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=tab_name, rows=5000, cols=20)
        print(f"  [{tab_name}] 새 탭 생성")
        return ws, True

def setup_tab(spreadsheet, tab_name: str, config: dict):
    ws, is_new = get_or_create_worksheet(spreadsheet, tab_name)
    headers = config["headers"]
    examples = config["examples"]
    notes = config["notes"]

    existing_first_row = ws.row_values(1)

    if existing_first_row == headers:
        print(f"  [{tab_name}] 헤더 정상 — 데이터 유지")
        return

    if existing_first_row and existing_first_row != headers:
        # 헤더가 있지만 다른 경우 — 안전을 위해 건드리지 않음
        print(f"  [{tab_name}] ⚠️  헤더 불일치. 기존 데이터 보호를 위해 건드리지 않습니다.")
        print(f"         기존: {existing_first_row}")
        print(f"         예상: {headers}")
        return

    # 새 탭이거나 비어 있는 경우 — 헤더 + 예시 + 안내 작성
    all_rows = [headers]

    if notes:
        all_rows.append([])  # 빈 줄
        for note in notes:
            all_rows.append([f"# {note}"])
        all_rows.append([])  # 빈 줄

    if examples:
        all_rows.extend(examples)

    ws.update("A1", all_rows, value_input_option="USER_ENTERED")

    # 헤더 행 굵게 + 배경색
    ws.format("A1:Z1", {
        "textFormat": {"bold": True},
        "backgroundColor": {"red": 0.95, "green": 0.95, "blue": 1.0},
    })

    # 주석 행 회색 처리
    if notes:
        note_start = 3
        note_end   = 2 + len(notes)
        ws.format(f"A{note_start}:A{note_end}", {
            "textFormat": {"italic": True},
            "textRotation": {},
        })

    print(f"  [{tab_name}] 헤더 + 예시 데이터 입력 완료")


# ── 메인 ─────────────────────────────────────────────────────────────────────

def run():
    print("[Setup] Google Sheets 탭 초기화 시작")
    creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_JSON, scopes=SCOPES)
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(GOOGLE_SHEETS_ID)

    for tab_name, config in TABS.items():
        setup_tab(spreadsheet, tab_name, config)

    print("\n[Setup] 완료!")
    print("\n📋 다음 단계:")
    print("  1. product_costs 탭 — SKU별 원가 입력")
    print("  2. logistics_cost 탭 — 채널별 월간 물류비 단가 입력")
    print("  3. ad_cost 탭 — 채널별 월간 광고비 입력")
    print("  4. python exchange_rate.py 실행 — 오늘 환율 수집")
    print("\n  원가 입력 후 대시보드를 새로고침하면 수익성 지표가 표시됩니다.")


if __name__ == "__main__":
    run()
