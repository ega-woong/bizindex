"""
EGA Cafe24 ETL
- Cafe24 주문 API → Google Sheets (orders, order_items 탭)
- 레퍼런스: adroinc 코드 기반, EGA 구조에 맞게 수정
"""
from datetime import datetime, timedelta
import base64
import json
import os
import requests
import gspread
from google.oauth2.service_account import Credentials
from config import (
    CAFE24_MALL_ID, CAFE24_CLIENT_ID, CAFE24_CLIENT_SECRET,
    GOOGLE_SHEETS_ID, GOOGLE_SERVICE_ACCOUNT_JSON,
    SHEET_ORDERS, SHEET_ORDER_ITEMS, SHEET_PRODUCTS,
)
from sheets import get_sheet, upsert_rows

# ── 인증 ──────────────────────────────────────────────────────────────────────

TOKEN_FILE = "cafe24_token.json"  # refresh_token 로컬 저장 (DB 대신)

def _basic_auth() -> str:
    key = f"{CAFE24_CLIENT_ID}:{CAFE24_CLIENT_SECRET}"
    return base64.b64encode(key.encode()).decode()

def load_refresh_token() -> str:
    if not os.path.exists(TOKEN_FILE):
        raise FileNotFoundError(f"{TOKEN_FILE} 없음. 최초 인증 먼저 실행하세요: python cafe24_auth.py")
    with open(TOKEN_FILE) as f:
        return json.load(f)["refresh_token"]

def save_refresh_token(refresh_token: str):
    with open(TOKEN_FILE, "w") as f:
        json.dump({"refresh_token": refresh_token}, f)

def get_access_token() -> str:
    refresh_token = load_refresh_token()
    res = requests.post(
        f"https://{CAFE24_MALL_ID}.cafe24api.com/api/v2/oauth/token",
        headers={
            "Authorization": f"Basic {_basic_auth()}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "refresh_token", "refresh_token": refresh_token},
    )
    data = res.json()
    if "access_token" not in data:
        raise Exception(f"토큰 갱신 실패: {data}")
    save_refresh_token(data["refresh_token"])
    return data["access_token"]

# ── Cafe24 API ────────────────────────────────────────────────────────────────

def fetch_orders(access_token: str, start_date: str, end_date: str) -> list:
    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Cafe24-Api-Version": "2026-03-01",
        "Content-Type": "application/json",
    }
    params = {
        "embed": "items,buyer,return,cancellation",
        "limit": 1000,
        "start_date": start_date,
        "end_date": end_date,
        "offset": 0,
    }
    url = f"https://{CAFE24_MALL_ID}.cafe24api.com/api/v2/admin/orders"
    orders = []

    while True:
        res = requests.get(url, headers=headers, params=params)
        data = res.json()
        if "error" in data:
            raise Exception(f"Cafe24 API 오류: {data['error']}")
        orders.extend(data.get("orders", []))
        links = data.get("links", [])
        if not any(l["rel"] == "next" for l in links):
            break
        params["offset"] += 1000

    print(f"  주문 {len(orders)}건 수신")
    return orders

# ── SKU 카테고리 매핑 ──────────────────────────────────────────────────────────

ITEM_BUSINESS_TYPES = {
    "B2B": "B2B",
    "PS": "플랜에스 전용",
    "W": "보상판매 전용",
    "GB": "공동구매",
    "GB1": "공동구매",
    "GROUP": "공동구매",
}

def load_category_dict() -> dict:
    """products 시트에서 SKU → [category1, category2, product_name] 로드"""
    sheet = get_sheet(SHEET_PRODUCTS)
    records = sheet.get_all_records()
    return {
        r["SKU"].strip(): [r["category1"], r["category2"], r["product_name"]]
        for r in records if r.get("SKU")
    }

def parse_sku(custom_product_code) -> tuple[str, str]:
    """custom_product_code → (sku, item_business_type)"""
    if not custom_product_code:
        return "", "일반"
    custom_product_code = str(custom_product_code)
    if ":" in custom_product_code:
        parts = custom_product_code.split(":")
        btype_key = parts[0].strip()
        sku = parts[-1].strip()
        business_type = ITEM_BUSINESS_TYPES.get(btype_key, "일반")
    else:
        sku = custom_product_code.strip()
        business_type = "일반"
    return sku, business_type

# ── 데이터 변환 ───────────────────────────────────────────────────────────────

def extract_order_row(order: dict, status: str, date: str) -> dict:
    ia = order["initial_order_amount"]
    aa = order.get("actual_order_amount", ia)

    if status == "order":
        order_amount   = float(ia["order_price_amount"])
        coupon_amount  = float(ia["coupon_discount_price"])
        point_amount   = float(ia["points_spent_amount"])
        shipping_amount= float(ia["shipping_fee"])
        discount_amount= (
            float(ia.get("membership_discount_price") or ia.get("membership_discount_amount") or 0)
            + float(ia.get("set_product_discount_price") or ia.get("set_product_discount_amount") or 0)
            + float(ia.get("app_discount_amount") or 0)
            + float(ia.get("market_other_discount_amount") or 0)
            + float(ia.get("shipping_fee_discount_amount") or 0)
            + sum(float(i.get("additional_discount_price") or 0) for i in order["items"])
        )
    else:  # cancel — 차분
        order_amount   = float(ia["order_price_amount"])   - float(aa["order_price_amount"])
        coupon_amount  = float(ia["coupon_discount_price"])- float(aa["coupon_discount_price"])
        point_amount   = float(ia["points_spent_amount"])  - float(aa["points_spent_amount"])
        shipping_amount= 0
        discount_amount= 0

    return {
        "origin_id":      order["order_id"],
        "date":           date,
        "shop":           "cafe24",
        "status":         status,
        "order_count":    len(order["items"]),
        "order_amount":   order_amount,
        "discount_amount":discount_amount,
        "coupon_amount":  coupon_amount,
        "point_amount":   point_amount,
        "shipping_amount":shipping_amount,
        "member_id":      order.get("member_id", ""),
        "member_email":   order.get("member_email", ""),
        "member_name":    order["buyer"]["name"],
        "member_phone":   order["buyer"]["cellphone"],
        "member_type":    "B2B" if order["buyer"].get("member_group_no") == 3 else "B2C",
    }

def extract_item_row(order: dict, item: dict, status: str, date: str, category_dict: dict,
                     point_amount: float = 0.0) -> dict:
    custom_code = item.get("custom_product_code", "")
    sku, business_type = parse_sku(custom_code)
    first_sku = sku.split(",")[0].strip()

    cat = category_dict.get(first_sku, [None, None, item.get("product_name", "")])
    category1, category2, combined_name = cat[0], cat[1], cat[2]

    order_count   = float(item["quantity"])
    order_amount  = (float(item["product_price"]) + float(item["option_price"])) * order_count
    coupon_amount = float(item.get("coupon_discount_price") or 0)
    discount_amount = (
        float(item.get("additional_discount_price") or 0)
        + float(item.get("app_item_discount_amount") or 0)
        + float(item.get("market_discount_amount") or 0)
    )

    return {
        "origin_id":         order["order_id"],
        "origin_item_id":    item["order_item_code"],
        "date":              date,
        "shop":              "cafe24",
        "status":            status,
        "SKU":               sku,
        "item_name":         item.get("product_name", ""),
        "item_option":       item.get("option_value", ""),
        "category1":         category1 or "",
        "category2":         category2 or "",
        "combined_name":     combined_name or "",
        "item_business_type":business_type,
        "order_count":       order_count,
        "order_amount":      order_amount,
        "discount_amount":   discount_amount,
        "coupon_amount":     coupon_amount,
        "point_amount":      round(point_amount, 2),
        "member_id":         order.get("member_id", ""),
        "member_name":       order["buyer"]["name"],
        "member_phone":      order["buyer"]["cellphone"],
        "member_type":       "B2B" if order["buyer"].get("member_group_no") == 3 else "B2C",
    }

# ── 메인 ──────────────────────────────────────────────────────────────────────

def run(start_date: str = None, end_date: str = None, days: int = 30):
    now = datetime.now()
    if not end_date:
        end_date = now.strftime("%Y-%m-%d")
    if not start_date:
        start_date = (now - timedelta(days=days)).strftime("%Y-%m-%d")
    print(f"[Cafe24] {start_date} ~ {end_date} 수집 시작")

    access_token  = get_access_token()
    category_dict = load_category_dict()

    # Cafe24 API는 최대 6개월(180일)씩만 조회 가능 → 구간 분할
    s = datetime.strptime(start_date, "%Y-%m-%d")
    e = datetime.strptime(end_date,   "%Y-%m-%d")
    orders = []
    cur = s
    while cur <= e:
        chunk_end = min(cur + timedelta(days=89), e)
        print(f"  구간: {cur.strftime('%Y-%m-%d')} ~ {chunk_end.strftime('%Y-%m-%d')}")
        orders += fetch_orders(access_token, cur.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d"))
        cur = chunk_end + timedelta(days=1)

    order_rows = []
    item_rows  = []

    for order in orders:
        # 결제일 없으면 스킵
        if not order.get("payment_date"):
            continue
        pay_date = datetime.fromisoformat(order["payment_date"]).strftime("%Y-%m-%d %H:%M:%S")

        # order 행 — 저장된 값을 그대로 gap 계산에 활용
        order_row = extract_order_row(order, "order", pay_date)
        order_rows.append(order_row)
        order_net = (order_row["order_amount"]
                     - order_row["discount_amount"]
                     - order_row["coupon_amount"]
                     - order_row["point_amount"])

        ia = order["initial_order_amount"]
        order_point = order_row["point_amount"]

        items_total_amt = sum(
            (float(i["product_price"]) + float(i["option_price"])) * float(i["quantity"])
            for i in order["items"]
        )

        # 각 아이템 기본 row 생성 (point 배분 포함)
        raw_item_rows = []
        for item in order["items"]:
            item_amt  = (float(item["product_price"]) + float(item["option_price"])) * float(item["quantity"])
            item_point = (item_amt / items_total_amt * order_point) if items_total_amt else 0.0
            raw_item_rows.append(extract_item_row(order, item, "order", pay_date, category_dict, item_point))

        # order_items 순매출 합산 후 orders 기준 대비 쿠폰 gap 계산
        items_net = sum(
            r["order_amount"] - r["discount_amount"] - r["coupon_amount"] - r["point_amount"]
            for r in raw_item_rows
        )
        coupon_gap = order_net - items_net  # 양수 = order_items에 쿠폰이 덜 잡힘

        # gap(order_net - items_net)이 음수 → items_net이 높음 → 쿠폰 차감 늘려야 함
        # coupon_amount += -gap * share  (gap 음수 → 쿠폰 증가 → net 감소)
        if coupon_gap and items_total_amt:
            for r in raw_item_rows:
                share = r["order_amount"] / items_total_amt
                r["coupon_amount"] = round(r["coupon_amount"] - coupon_gap * share, 2)

        item_rows.extend(raw_item_rows)

        # cancel 행 (취소/반품 항목이 있을 때)
        cancelled_items = [i for i in order["items"] if i["status_code"][0] != "N"]
        if cancelled_items:
            cancel_dates = [
                i["cancel_date"] or i["return_confirmed_date"]
                for i in cancelled_items if i.get("cancel_date") or i.get("return_confirmed_date")
            ]
            if cancel_dates:
                cancel_date = datetime.fromisoformat(max(cancel_dates)).strftime("%Y-%m-%d %H:%M:%S")
                order_rows.append(extract_order_row(order, "cancel", cancel_date))

                # 취소 아이템도 동일하게 gap 배분 (cancel_row 저장된 값 기준)
                cancel_row = order_rows[-1]  # 방금 append한 cancel row
                cancel_order_net = (cancel_row["order_amount"]
                                    - cancel_row["discount_amount"]
                                    - cancel_row["coupon_amount"]
                                    - cancel_row["point_amount"])
                cancel_items_total_amt = sum(
                    (float(i["product_price"]) + float(i["option_price"])) * float(i["quantity"])
                    for i in cancelled_items
                )

                raw_cancel_rows = []
                for item in cancelled_items:
                    item_date = item.get("cancel_date") or item.get("return_confirmed_date")
                    if item_date:
                        item_amt  = (float(item["product_price"]) + float(item["option_price"])) * float(item["quantity"])
                        item_point = (item_amt / items_total_amt * order_point) if items_total_amt else 0.0
                        raw_cancel_rows.append(
                            extract_item_row(order, item, "cancel",
                                             datetime.fromisoformat(item_date).strftime("%Y-%m-%d %H:%M:%S"),
                                             category_dict, item_point)
                        )

                cancel_items_net = sum(
                    r["order_amount"] - r["discount_amount"] - r["coupon_amount"] - r["point_amount"]
                    for r in raw_cancel_rows
                )
                cancel_coupon_gap = cancel_order_net - cancel_items_net
                if cancel_coupon_gap and cancel_items_total_amt:
                    for r in raw_cancel_rows:
                        share = r["order_amount"] / cancel_items_total_amt
                        r["coupon_amount"] = round(r["coupon_amount"] - cancel_coupon_gap * share, 2)

                item_rows.extend(raw_cancel_rows)

    # Sheets write
    print(f"  주문 행 {len(order_rows)}개, 상품 행 {len(item_rows)}개 Sheets 저장 중...")
    orders_sheet = get_sheet(SHEET_ORDERS)
    items_sheet  = get_sheet(SHEET_ORDER_ITEMS)
    upsert_rows(orders_sheet, order_rows, key_col=["origin_id", "status"])
    upsert_rows(items_sheet,  item_rows,  key_col=["origin_item_id", "status"])
    print("  완료!")

if __name__ == "__main__":
    import sys
    # 사용법:
    #   python cafe24.py                          → 최근 30일
    #   python cafe24.py 2026-01-01               → 2026-01-01 ~ 오늘
    #   python cafe24.py 2026-01-01 2026-06-25    → 지정 기간
    args = sys.argv[1:]
    if len(args) == 0:
        run()
    elif len(args) == 1:
        run(start_date=args[0])
    else:
        run(start_date=args[0], end_date=args[1])
