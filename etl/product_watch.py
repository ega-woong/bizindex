"""
신규 상품 사전 감지 — CAFE24 상품 API
- 최근 등록된 상품 + 옵션 조합을 주문 발생 '전에' bundle_mapping에 미리 추가 (노란색 = 구성 입력 필요)
- 상품명에서 콜라보 파트너([쏭냥 x EGA] 등)를 추출해 rs_rules 미등록 파트너 알림
- 매일 스케줄에서 실행 → 알림 내용은 슬랙 보고에 포함

사용법:
  python product_watch.py          # 최근 7일 등록 상품
  python product_watch.py 30       # 최근 30일
"""
import re
import sys
import io
import requests
from datetime import datetime, timedelta
from cafe24 import get_access_token, CAFE24_MALL_ID
from sheets import get_sheet

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

YELLOW = {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}}
FIXED_COLS = {"item_name", "item_option"}


def fetch_new_products(token: str, days: int) -> list[dict]:
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Cafe24-Api-Version": "2026-03-01",
        "Content-Type": "application/json",
    }
    start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    end   = datetime.now().strftime("%Y-%m-%d")
    url = f"https://{CAFE24_MALL_ID}.cafe24api.com/api/v2/admin/products"
    params = {
        "created_start_date": start,
        "created_end_date":   end,
        "embed": "options",
        "limit": 100,
        "offset": 0,
    }
    products = []
    while True:
        res = requests.get(url, headers=headers, params=params, timeout=30)
        data = res.json()
        if "error" in data:
            raise Exception(f"상품 API 오류: {data['error']}")
        batch = data.get("products", [])
        products.extend(batch)
        if len(batch) < 100:
            break
        params["offset"] += 100
    return products


def option_combos(product: dict) -> list[str]:
    """상품 옵션 → 주문 item_option 형식('옵션명=값') 목록"""
    combos = []
    opts = (product.get("options") or {})
    for opt in (opts.get("options") or []):
        name = str(opt.get("option_name", "옵션")).strip()
        for v in (opt.get("option_value") or []):
            text = str(v.get("option_text", "")).strip()
            if text:
                combos.append(f"{name}={text}")
    return combos


def extract_partner(product_name: str) -> str | None:
    """'[쏭냥 x EGA ...]' → '쏭냥'"""
    m = re.search(r"\[([^\[\]]+?)\s*[xX×]\s*EGA", product_name)
    return m.group(1).strip() if m else None


def run(days: int = 7):
    print(f"[상품 감지] 최근 {days}일 등록 상품 조회")
    token = get_access_token()
    products = fetch_new_products(token, days)
    print(f"  신규 등록 상품 {len(products)}건")
    if not products:
        print("완료 — 신규 상품 없음")
        return

    # bundle_mapping 기존 키
    bm = get_sheet("bundle_mapping")
    bm_values = bm.get_all_values()
    header = bm_values[0]
    existing = {(r[0].strip(), r[1].strip() if len(r) > 1 else "")
                for r in bm_values[1:] if r and r[0]}

    # rs_rules 기존 파트너
    rs_partners = {str(r.get("partner_name", "")).strip()
                   for r in get_sheet("rs_rules").get_all_records()}

    new_rows = []
    new_partners = {}
    for p in products:
        pname = str(p.get("product_name", "")).strip()
        if not pname:
            continue
        partner = extract_partner(pname)
        if partner and partner not in rs_partners:
            new_partners.setdefault(partner, []).append(pname)

        combos = option_combos(p) or [""]
        for opt in combos:
            key = (pname, opt)
            if key not in existing:
                new_rows.append([pname, opt] + [""] * (len(header) - 2))
                existing.add(key)

    if new_rows:
        start_row = len(bm_values) + 1
        bm.append_rows(new_rows, value_input_option="USER_ENTERED")
        bm.format(f"A{start_row}:Z{start_row + len(new_rows) - 1}", YELLOW)
        print(f"\n  bundle_mapping에 {len(new_rows)}행 사전 추가 (노란색 — 구성품 입력 필요):")
        for r in new_rows:
            print(f"    - {r[0]} | {r[1]}")
    else:
        print("  bundle_mapping: 추가할 신규 조합 없음")

    if new_partners:
        print(f"\n  ⚠️ RS 미등록 콜라보 파트너 감지 — rs_rules 시트에 요율 등록 필요:")
        for partner, names in new_partners.items():
            print(f"    - '{partner}' (상품 {len(names)}건, 예: {names[0]})")

    print("\n완료!")


if __name__ == "__main__":
    args = sys.argv[1:]
    run(int(args[0]) if args else 7)
