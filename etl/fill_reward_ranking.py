"""네이버_리워드랭킹 광고비 채우기
- 2026-01-01 ~ 2026-06-22: 30,000원
- 2026-06-23 ~ 2026-07-22: 40,000원
- 2026-07-23 ~           : 30,000원
"""
import time
from sheets import get_sheet

sheet   = get_sheet("ad_cost")
records = sheet.get_all_values()
header  = records[0]
col     = header.index("네이버_리워드랭킹") + 1

def daily_cost(d: str) -> int:
    if d < "2026-01-01":
        return 0
    if d < "2026-06-23":
        return 30000
    if d < "2026-07-23":
        return 40000
    return 30000

updates = []
for i, row in enumerate(records[1:], start=2):
    if row and row[0]:
        cost = daily_cost(row[0])
        if cost:
            updates.append({"range": f"ad_cost!{chr(64+col)}{i}", "values": [[cost]]})

print(f"{len(updates)}일치 업데이트 중...")
for i in range(0, len(updates), 500):
    sheet.spreadsheet.values_batch_update({"valueInputOption": "USER_ENTERED", "data": updates[i:i+500]})
    if i + 500 < len(updates):
        time.sleep(1)

print(f"Done!")
