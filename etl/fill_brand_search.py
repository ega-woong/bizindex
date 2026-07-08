"""브랜드검색 광고비 일 30,000원씩 ad_cost 시트 전체 채우기"""
import time
from sheets import get_sheet

sheet   = get_sheet("ad_cost")
records = sheet.get_all_values()
header  = records[0]
col     = header.index("네이버_브랜드검색") + 1

updates = []
for i, row in enumerate(records[1:], start=2):
    if row and row[0]:
        updates.append({"range": f"ad_cost!{chr(64+col)}{i}", "values": [[30000]]})

print(f"{len(updates)}일치 업데이트 중...")
for i in range(0, len(updates), 500):
    sheet.spreadsheet.values_batch_update({"valueInputOption": "USER_ENTERED", "data": updates[i:i+500]})
    if i + 500 < len(updates):
        time.sleep(1)

print(f"Done! ({len(updates)}일 x 30,000원 = {len(updates)*30000:,}원)")
