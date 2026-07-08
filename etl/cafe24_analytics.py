"""
CAFE24 Analytics ETL
- Playwright로 어드민 로그인 → JWT 토큰 탈취
- ca-internal.cafe24data.com/ca2/products/sales API 호출
- Google Sheets analytics 탭에 저장

사용법:
  python cafe24_analytics.py                   # 어제 기준 1일치
  python cafe24_analytics.py 2026-07-01 2026-07-06  # 기간 지정
"""
import sys, asyncio, json, time, requests
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import CAFE24_MALL_ID, CAFE24_ADMIN_ID, CAFE24_ADMIN_PW
from sheets import get_sheet

ANALYTICS_API = "https://ca-internal.cafe24data.com/ca2/products/sales"
ADMIN_URL     = f"https://{CAFE24_MALL_ID}.cafe24api.com"
ANALYTICS_URL = f"https://{CAFE24_MALL_ID}.cafe24.com/disp/admin/shop1/menu/cafe24analytics?type=products-by-product"

# ── 토큰 캐시 ─────────────────────────────────────────────────────────────────
_token_cache: dict = {}   # {"token": str, "expires_at": float}

def _token_expired() -> bool:
    if not _token_cache:
        return True
    return time.time() > _token_cache.get("expires_at", 0) - 60  # 1분 여유

async def _get_token_via_playwright() -> str:
    """Playwright로 CAFE24 어드민 로그인 후 analytics JWT 탈취"""
    from playwright.async_api import async_playwright

    token_holder = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context()
        page    = await context.new_page()

        # 네트워크 요청 인터셉트
        def on_request(request):
            if "ca-internal.cafe24data.com" in request.url:
                auth = request.headers.get("authorization", "")
                if auth.startswith("Bearer "):
                    token_holder["token"] = auth.replace("Bearer ", "")

        page.on("request", on_request)

        # 1) CAFE24 어드민 로그인
        print("  로그인 중...")
        await page.goto(f"https://{CAFE24_MALL_ID}.cafe24.com/disp/admin/shop1/login")
        await page.wait_for_load_state("networkidle")

        # ID/PW 입력
        await page.fill("#mall_id", CAFE24_ADMIN_ID)
        await page.fill("#userpasswd", CAFE24_ADMIN_PW)
        await page.click("button.btnStrong")

        # 어드민 대시보드 진입까지 폴링 대기 (eclogin → ega4828.cafe24.com 멀티 리다이렉트)
        for _ in range(30):
            await asyncio.sleep(1)
            if CAFE24_MALL_ID + ".cafe24.com" in page.url:
                break
        await asyncio.sleep(2)  # 페이지 안정화
        print(f"  로그인 완료 → {page.url[:60]}")

        # 2) analytics 페이지 이동 (iframe 로드 시 JWT 발급)
        print("  analytics 페이지 로딩...")
        try:
            await page.goto(ANALYTICS_URL, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass  # ERR_ABORTED 무시 (iframe redirect 때문)
        await asyncio.sleep(10)  # iframe + JWT 발급 대기

        # 최대 15초 추가 대기 (JWT 발급될 때까지)
        for _ in range(30):
            if token_holder.get("token"):
                break
            await asyncio.sleep(0.5)

        await browser.close()

    if not token_holder.get("token"):
        raise Exception("JWT 토큰 취득 실패 — 로그인 또는 analytics 페이지 로딩 오류")

    token = token_holder["token"]

    # JWT exp 파싱해서 캐시
    import base64
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    claims  = json.loads(base64.b64decode(payload))
    _token_cache["token"]      = token
    _token_cache["expires_at"] = float(claims.get("exp", time.time() + 7200))
    print(f"  JWT 취득 완료 (유효: {datetime.fromtimestamp(_token_cache['expires_at']).strftime('%H:%M')}까지)")
    return token


def get_token() -> str:
    if not _token_expired():
        return _token_cache["token"]
    return asyncio.run(_get_token_via_playwright())


# ── API 호출 ──────────────────────────────────────────────────────────────────

def fetch_product_sales(start_date: str, end_date: str, limit: int = 100) -> list[dict]:
    """상품별 판매 데이터 (노출→장바구니→구매 퍼널 포함)"""
    token   = get_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type":  "application/json",
        "Origin":        f"https://ca-web.cafe24data.com",
        "Referer":       f"https://ca-web.cafe24data.com/",
    }
    all_rows = []
    offset   = 0

    while True:
        params = {
            "device_type": "total",
            "limit":       min(limit, 100),
            "sort":        "order_amount",
            "order":       "desc",
            "start_date":  start_date,
            "end_date":    end_date,
            "offset":      offset,
            "tier":        "premium",
        }
        res  = requests.get(ANALYTICS_API, headers=headers, params=params)
        data = res.json()
        rows = data.get("sales", [])
        all_rows.extend(rows)

        if len(rows) < 100:
            break
        offset += 100

    print(f"  상품 {len(all_rows)}개 조회 완료")
    return all_rows


# ── Google Sheets 저장 ────────────────────────────────────────────────────────

SHEET_ANALYTICS = "analytics"

HEADER = [
    "date",
    "product_no", "product_name",
    "exposure_count", "cart_count", "order_count", "order_product_count",
    "order_amount",
]

def save_to_sheets(rows: list[dict], start_date: str, end_date: str):
    sheet    = get_sheet(SHEET_ANALYTICS)
    existing = sheet.get_all_values()

    if not existing or existing[0] != HEADER:
        sheet.clear()
        sheet.append_row(HEADER)
        existing = [HEADER]

    # 중복 키: date + product_no
    existing_keys = set()
    for row in existing[1:]:
        if len(row) >= 2:
            existing_keys.add((row[0], row[1]))

    new_rows = []
    for r in rows:
        if int(r.get("exposure_count", 0)) <= 10:
            continue
        key = (start_date, str(r.get("product_no", "")))
        if key in existing_keys:
            continue
        new_rows.append([
            start_date,
            r.get("product_no", ""),
            r.get("product_name", ""),
            r.get("exposure_count", 0),
            r.get("cart_count", 0),
            r.get("order_count", 0),
            r.get("order_product_count", 0),
            r.get("order_amount", 0),
        ])

    if not new_rows:
        print("  추가할 데이터 없음 (중복)")
        return

    sheet.append_rows(new_rows, value_input_option="USER_ENTERED")
    print(f"  {len(new_rows)}건 저장 완료 → Sheets [{SHEET_ANALYTICS}]")


# ── 메인 ─────────────────────────────────────────────────────────────────────

def run(start_date: str, end_date: str):
    print(f"[CAFE24 Analytics ETL] {start_date} ~ {end_date}")
    rows = fetch_product_sales(start_date, end_date)
    save_to_sheets(rows, start_date, end_date)
    print("Done!")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        start_date = sys.argv[1]
        end_date   = sys.argv[2]
    else:
        # 기본: 어제
        yesterday  = datetime.now() - timedelta(days=1)
        start_date = yesterday.strftime("%Y-%m-%d")
        end_date   = yesterday.strftime("%Y-%m-%d")

    run(start_date, end_date)
