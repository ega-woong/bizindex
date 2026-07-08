"""
스마트스토어 주문 ETL — 네이버 커머스API (공식)
- 상태변경 기반 조회(last-changed-statuses) → 상품주문 상세(query) → order_items 시트 upsert
- 결제 완료 = order 행 / 취소·반품 완료 = cancel 행 (cafe24와 동일한 순매출 구조)
- 완전 자동: 매일 스케줄에서 최근 N일 재수집 → 늦은 취소/반품도 자동 반영

사전 준비 (1회):
  1. https://apicenter.commerce.naver.com 접속 → 판매자 계정 로그인
  2. 애플리케이션 등록 (스토어당 1개) → 애플리케이션 ID / 시크릿 발급
  3. etl/.env 에 추가:
       NAVER_COMMERCE_CLIENT_ID=발급받은ID
       NAVER_COMMERCE_CLIENT_SECRET=발급받은시크릿

사용법:
  python smartstore_api.py                          # 최근 3일
  python smartstore_api.py 2026-01-01 2026-07-05    # 기간 백필
"""
import os
import sys
import io
import time
import base64
import requests
from datetime import datetime, timedelta
from dotenv import load_dotenv
from sheets import get_sheet, upsert_rows

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
load_dotenv()

CLIENT_ID     = os.environ.get("NAVER_COMMERCE_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("NAVER_COMMERCE_CLIENT_SECRET", "").strip()

BASE = "https://api.commerce.naver.com/external"

# 상품주문 상태 → 대시보드 status 매핑
#   order 행: 결제가 이뤄진 모든 주문 (이후 취소되면 cancel 행이 별도로 상쇄)
#   결제 자체가 안 된 건(CANCELED_BY_NOPAYMENT)은 저장 안 함
CANCEL_STATUSES = {"CANCELED", "RETURNED", "CANCELED_BY_NOPAYMENT"}


def get_token() -> str:
    """bcrypt 서명 → OAuth2 client_credentials 토큰 (유효 3시간)"""
    import bcrypt
    ts = str(int(time.time() * 1000))
    pwd = f"{CLIENT_ID}_{ts}"
    hashed = bcrypt.hashpw(pwd.encode(), CLIENT_SECRET.encode())
    sign = base64.b64encode(hashed).decode()

    res = requests.post(
        f"{BASE}/v1/oauth2/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "client_id": CLIENT_ID,
            "timestamp": ts,
            "client_secret_sign": sign,
            "grant_type": "client_credentials",
            "type": "SELF",
        },
        timeout=15,
    )
    data = res.json()
    if "access_token" not in data:
        raise SystemExit(f"토큰 발급 실패: {data}")
    return data["access_token"]


def _iso(dt: datetime) -> str:
    """네이버 요구 포맷: yyyy-MM-dd'T'HH:mm:ss.SSS+09:00"""
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000+09:00")


def fetch_changed_ids(token: str, start: str, end: str) -> set[str]:
    """기간 내 상태가 변경된 productOrderId 수집 (24시간 창 + moreSequence 페이지네이션)"""
    headers = {"Authorization": f"Bearer {token}"}
    ids: set[str] = set()

    cur = datetime.strptime(start, "%Y-%m-%d")
    end_dt = datetime.strptime(end, "%Y-%m-%d") + timedelta(days=1)

    while cur < end_dt:
        win_end = min(cur + timedelta(hours=24), end_dt)
        params = {"lastChangedFrom": _iso(cur)}
        if win_end < datetime.now():
            params["lastChangedTo"] = _iso(win_end)

        while True:
            res = requests.get(
                f"{BASE}/v1/pay-order/seller/product-orders/last-changed-statuses",
                headers=headers, params=params, timeout=30,
            )
            if res.status_code == 429:
                time.sleep(2); continue
            res.raise_for_status()
            data = res.json().get("data") or {}
            for item in data.get("lastChangeStatuses", []):
                ids.add(item["productOrderId"])
            more = data.get("more")
            if not more:
                break
            params = {"lastChangedFrom": more["moreFrom"], "moreSequence": more["moreSequence"]}
            if win_end < datetime.now():
                params["lastChangedTo"] = _iso(win_end)
            time.sleep(0.3)

        cur = win_end
        time.sleep(0.3)

    return ids


def fetch_details(token: str, ids: list[str]) -> list[dict]:
    """productOrderId → 상세 (300개씩 배치)"""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    out = []
    for i in range(0, len(ids), 300):
        chunk = ids[i:i + 300]
        while True:
            res = requests.post(
                f"{BASE}/v1/pay-order/seller/product-orders/query",
                headers=headers, json={"productOrderIds": chunk}, timeout=60,
            )
            if res.status_code == 429:
                time.sleep(2); continue
            res.raise_for_status()
            break
        out.extend(res.json().get("data", []))
        print(f"    상세 {min(i + 300, len(ids))}/{len(ids)}")
        time.sleep(0.5)
    return out


def _fmt_dt(s: str) -> str:
    """ISO(+09:00) → 'YYYY-MM-DD HH:MM:SS'"""
    if not s:
        return ""
    try:
        return datetime.fromisoformat(s).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return str(s)[:19].replace("T", " ")


def to_rows(details: list[dict]) -> list[dict]:
    """API 상세 → order_items 행 (order + cancel)"""
    rows = []
    for d in details:
        order = d.get("order", {})
        po    = d.get("productOrder", {})
        status = po.get("productOrderStatus", "")
        pay_date = _fmt_dt(order.get("paymentDate", "") or order.get("orderDate", ""))

        # 미결제 취소는 매출에 영향 없음 → 스킵
        if status == "CANCELED_BY_NOPAYMENT" or not pay_date:
            continue

        qty    = float(po.get("quantity") or 0)
        amount = float(po.get("totalPaymentAmount") or 0)   # 구매자 실결제 (할인 반영, 배송비 포함 시 포함)

        base = {
            "origin_id":          str(order.get("orderId", "")),
            "origin_item_id":     str(po.get("productOrderId", "")),
            "date":               pay_date,
            "shop":               "smartstore",
            "status":             "order",
            "SKU":                str(po.get("sellerProductCode") or ""),
            "item_name":          str(po.get("productName") or ""),
            "item_option":        str(po.get("productOption") or ""),
            "category1":          "",
            "category2":          "",
            "combined_name":      str(po.get("productName") or ""),
            "item_business_type": "B2C",
            "order_count":        qty,
            "order_amount":       amount,
            "discount_amount":    0,
            "coupon_amount":      0,
            "point_amount":       0,
            "member_id":          "",
            "member_name":        str(order.get("ordererName") or ""),
            "member_phone":       "",
            "member_type":        "B2C",
        }
        rows.append(base)

        # 취소/반품 완료 → cancel 행 (동일 금액 상쇄)
        if status in ("CANCELED", "RETURNED"):
            cancel_date = _fmt_dt(
                (d.get("cancel") or {}).get("claimCompleteOperationDate", "")
                or (d.get("return") or {}).get("claimCompleteOperationDate", "")
            ) or pay_date
            cancel_row = dict(base)
            cancel_row["origin_item_id"] = base["origin_item_id"] + "_C"
            cancel_row["date"]   = cancel_date
            cancel_row["status"] = "cancel"
            rows.append(cancel_row)

    return rows


def to_order_rows(details: list[dict]) -> list[dict]:
    """
    주문 단위 행 (orders 시트) — cafe24와 동일 구조로 배송비 포함 매출 기준 통일
    - order_amount = Σ 상품주문 totalPaymentAmount (배송비 제외 상품 결제액)
    - shipping_amount = Σ deliveryFeeAmount (구매자 지불 배송비)
    - cancel 행: 취소/반품된 상품주문 금액 합 (배송비 0 — cafe24 cancel과 동일)
    """
    by_order: dict[str, list[dict]] = {}
    for d in details:
        oid = str(d.get("order", {}).get("orderId", ""))
        if oid:
            by_order.setdefault(oid, []).append(d)

    rows = []
    for oid, items in by_order.items():
        order = items[0].get("order", {})
        pay_date = _fmt_dt(order.get("paymentDate", "") or order.get("orderDate", ""))
        valid = [d for d in items
                 if d["productOrder"].get("productOrderStatus") != "CANCELED_BY_NOPAYMENT"]
        if not pay_date or not valid:
            continue

        amount   = sum(float(d["productOrder"].get("totalPaymentAmount") or 0) for d in valid)
        shipping = sum(float(d["productOrder"].get("deliveryFeeAmount") or 0) for d in valid)

        base = {
            "origin_id":      oid,
            "date":           pay_date,
            "shop":           "smartstore",
            "status":         "order",
            "order_count":    len(valid),
            "order_amount":   amount,
            "discount_amount": 0,
            "coupon_amount":  0,
            "point_amount":   0,
            "shipping_amount": shipping,
            "member_id":      str(order.get("ordererId") or ""),
            "member_email":   "",
            "member_name":    str(order.get("ordererName") or ""),
            "member_phone":   "",
            "member_type":    "B2C",
        }
        rows.append(base)

        cancelled = [d for d in valid
                     if d["productOrder"].get("productOrderStatus") in ("CANCELED", "RETURNED")]
        if cancelled:
            cancel_amt = sum(float(d["productOrder"].get("totalPaymentAmount") or 0) for d in cancelled)
            cancel_dates = [
                _fmt_dt((d.get("cancel") or {}).get("claimCompleteOperationDate", "")
                        or (d.get("return") or {}).get("claimCompleteOperationDate", ""))
                for d in cancelled
            ]
            cancel_row = dict(base)
            cancel_row["status"]          = "cancel"
            cancel_row["date"]            = max(cd for cd in cancel_dates if cd) if any(cancel_dates) else pay_date
            cancel_row["order_count"]     = len(cancelled)
            cancel_row["order_amount"]    = cancel_amt
            cancel_row["shipping_amount"] = 0
            rows.append(cancel_row)

    return rows


def run(start: str = None, end: str = None):
    if not CLIENT_ID or not CLIENT_SECRET:
        print("[Smartstore] NAVER_COMMERCE_CLIENT_ID/SECRET 미설정 — 스킵")
        print("  1회 설정: https://apicenter.commerce.naver.com 에서 앱 등록 후 .env에 추가")
        return

    if not end:
        end = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    if not start:
        start = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")

    print(f"[Smartstore ETL] {start} ~ {end}")
    token = get_token()
    print("  토큰 발급 완료")

    ids = fetch_changed_ids(token, start, end)
    print(f"  상태변경 상품주문 {len(ids)}건")
    if not ids:
        print("  수집할 주문 없음")
        return

    details = fetch_details(token, sorted(ids))
    rows = to_rows(details)
    n_order  = sum(1 for r in rows if r["status"] == "order")
    n_cancel = sum(1 for r in rows if r["status"] == "cancel")
    net = sum((-1 if r["status"] == "cancel" else 1) * r["order_amount"] for r in rows)
    print(f"  상품 행: order {n_order}건 / cancel {n_cancel}건 / 순매출(배송비 제외) {net:,.0f}원")

    order_rows = to_order_rows(details)
    ship = sum(r["shipping_amount"] for r in order_rows)
    print(f"  주문 행: {len(order_rows)}건 / 배송비 {ship:,.0f}원")

    upsert_rows(get_sheet("order_items"), rows, key_col=["origin_item_id", "status"])
    upsert_rows(get_sheet("orders"), order_rows, key_col=["origin_id", "status"])
    print("Done!")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 2:
        run(args[0], args[1])
    elif len(args) == 1:
        run(args[0])
    else:
        run()
