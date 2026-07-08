"""
Google Sheets 공통 write 유틸
"""
import time
import gspread
from google.oauth2.service_account import Credentials
from config import GOOGLE_SHEETS_ID, GOOGLE_SERVICE_ACCOUNT_JSON

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

def get_sheet(tab_name: str):
    creds = Credentials.from_service_account_file(GOOGLE_SERVICE_ACCOUNT_JSON, scopes=SCOPES)
    client = gspread.authorize(creds)
    spreadsheet = client.open_by_key(GOOGLE_SHEETS_ID)
    try:
        return spreadsheet.worksheet(tab_name)
    except gspread.exceptions.WorksheetNotFound:
        return spreadsheet.add_worksheet(title=tab_name, rows=50000, cols=30)

def ensure_header(sheet, headers: list[str]):
    existing = sheet.row_values(1)
    if existing != headers:
        sheet.insert_row(headers, index=1)

def upsert_rows(sheet, rows: list[dict], key_col: str, batch_size: int = 500):
    """
    key_col 기준으로 중복 체크 후 upsert
    - 신규: append_rows로 배치 처리
    - 기존: batch_update로 한 번에 처리
    - Sheets API 할당량 초과 방지를 위해 배치 처리
    """
    if not rows:
        return

    # key_col: str 또는 [str, ...] — 복합 키 지원
    # (order/cancel 행이 같은 origin_id를 공유하므로 status를 키에 포함해야
    #  나중에 발생한 cancel이 기존 order 행을 덮어쓰지 않음)
    key_cols = [key_col] if isinstance(key_col, str) else list(key_col)

    def make_key(d: dict) -> str:
        return "|".join(str(d.get(k, "")) for k in key_cols)

    headers = list(rows[0].keys())
    ensure_header(sheet, headers)

    all_data = sheet.get_all_records()
    key_to_row_idx = {make_key(r): i + 2 for i, r in enumerate(all_data)}

    append_batch = []
    update_batch = []  # (row_idx, values)

    for row in rows:
        key = make_key(row)
        values = [row.get(h, "") for h in headers]
        idx = key_to_row_idx.get(key)
        if idx is None:
            append_batch.append(values)
            key_to_row_idx[key] = -1  # 같은 배치 내 중복 표시
        elif idx == -1:
            continue  # 같은 배치 내 중복 키 — 첫 행 유지
        else:
            update_batch.append((idx, values))

    # 신규 행: 500개씩 나눠서 append
    for i in range(0, len(append_batch), batch_size):
        chunk = append_batch[i:i + batch_size]
        sheet.append_rows(chunk, value_input_option="USER_ENTERED")
        if i + batch_size < len(append_batch):
            time.sleep(1)

    # 기존 행 업데이트: batch_update로 한 번에
    if update_batch:
        updates = [
            {"range": f"A{row_idx}", "values": [values]}
            for row_idx, values in update_batch
        ]
        # 한 번에 최대 500개씩
        for i in range(0, len(updates), batch_size):
            sheet.batch_update(updates[i:i + batch_size])
            if i + batch_size < len(updates):
                time.sleep(1)
