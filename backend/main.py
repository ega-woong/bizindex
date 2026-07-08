"""
EGA 대시보드 FastAPI 백엔드
Google Sheets 데이터를 읽어서 대시보드용 JSON API 제공
"""
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from datetime import datetime, timedelta
from collections import defaultdict
import gspread
from google.oauth2.service_account import Credentials
import os
import time

import auth

app = FastAPI(title="EGA Dashboard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 인증: /api/* 전체 보호 (로그인·가입만 공개) ────────────────────────────────
AUTH_PUBLIC_PATHS = {"/api/auth/login", "/api/auth/signup"}

@app.middleware("http")
async def require_auth(request, call_next):
    # 서브패스(/ega-woong/bizindex) 아래 마운트돼도 동작하도록 /api 위치 기준으로 판정
    path = request.url.path
    idx = path.find("/api/")
    if (request.method == "OPTIONS" or idx < 0
            or path[idx:] in AUTH_PUBLIC_PATHS):
        return await call_next(request)
    token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    payload = auth.verify_token(token)
    if not payload:
        return JSONResponse({"detail": "인증이 필요합니다"}, status_code=401)
    request.state.user = payload
    return await call_next(request)

# ── Sheets 연결 ───────────────────────────────────────────────────────────────

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

SHEETS_ID = os.environ.get("GOOGLE_SHEETS_ID", "1I6tBAxgxn0BvUv3Wp9Hwups1zpAoTDP82ZAqcsvA-WQ")
# service_account.json은 실행 위치(cwd)와 무관하게 main.py 옆에서 찾는다
_HERE = os.path.dirname(os.path.abspath(__file__))
SA_FILE = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", os.path.join(_HERE, "service_account.json"))

def get_client():
    creds = Credentials.from_service_account_file(SA_FILE, scopes=SCOPES)
    return gspread.authorize(creds)

auth.configure(get_client, SHEETS_ID)
app.include_router(auth.router)

# ── 캐시 (5분 TTL) ────────────────────────────────────────────────────────────
_cache: dict[str, tuple[float, list]] = {}
CACHE_TTL = 300  # 5분

def fetch_sheet(tab: str, force: bool = False) -> list[dict]:
    now = time.time()
    if not force and tab in _cache:
        ts, data = _cache[tab]
        if now - ts < CACHE_TTL:
            return data
    try:
        client = get_client()
        sheet  = client.open_by_key(SHEETS_ID).worksheet(tab)
        data   = sheet.get_all_records()
        _cache[tab] = (now, data)
        return data
    except Exception:
        return _cache.get(tab, (0, []))[1]

# ── 헬퍼 ─────────────────────────────────────────────────────────────────────

def parse_date(s) -> datetime | None:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s)[:19], fmt)
        except:
            continue
    return None

def filter_by_period(rows: list[dict], start: str, end: str) -> list[dict]:
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end,   "%Y-%m-%d") + timedelta(days=1)
    result = []
    for r in rows:
        d = parse_date(r.get("date", ""))
        if d and s <= d < e:
            result.append(r)
    return result

def calc_revenue(r: dict) -> float:
    """한 행의 실결제금액 = 상품금액 + 배송비 - 할인 - 쿠폰 - 포인트"""
    order   = float(r.get("order_amount")    or 0)
    ship    = float(r.get("shipping_amount") or 0)
    disc    = float(r.get("discount_amount") or 0)
    coupon  = float(r.get("coupon_amount")   or 0)
    point   = float(r.get("point_amount")    or 0)
    return order + ship - disc - coupon - point

def default_period():
    today = datetime.now()
    return today.replace(day=1).strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")

# ── 비용 데이터 로더 ──────────────────────────────────────────────────────────

def load_exchange_rates() -> dict:
    """date → USD_KRW 환율. 'latest' 키에 최신값 저장."""
    rows = fetch_sheet("exchange_rates")
    result = {}
    for r in rows:
        date = str(r.get("date", ""))[:10]
        rate = float(r.get("USD_KRW") or 0)
        if date and rate:
            result[date] = rate
    if result:
        result["latest"] = result[max(k for k in result if k != "latest")]
    return result

def get_rate_for_date(rates: dict, date_str: str) -> float:
    """특정 날짜의 환율 반환. 없으면 최근값 사용, 그것도 없으면 기본값."""
    if date_str in rates:
        return rates[date_str]
    if "latest" in rates:
        return rates["latest"]
    return 1350.0  # fallback: 환율 데이터 없을 때

FIXED_COLS = {"item_name", "item_option"}

def load_bundle_mapping() -> tuple[dict, list]:
    """
    (item_name, item_option) → [(component_name, qty), ...]
    시트 헤더에서 구성품 컬럼을 동적으로 읽음 → 새 컬럼 추가해도 코드 수정 불필요
    """
    now = time.time()
    if "bundle_mapping_raw" in _cache:
        ts, all_values = _cache["bundle_mapping_raw"]
        if now - ts >= CACHE_TTL:
            all_values = None
    else:
        all_values = None

    if all_values is None:
        client = get_client()
        sheet  = client.open_by_key(SHEETS_ID).worksheet("bundle_mapping")
        all_values = sheet.get_all_values()
        _cache["bundle_mapping_raw"] = (now, all_values)
    if not all_values:
        return {}, []

    header = all_values[0]
    components = [h for h in header if h and h not in FIXED_COLS]

    result: dict[tuple, list] = {}
    for row in all_values[1:]:
        if not row:
            continue
        row_dict = dict(zip(header, row))
        name   = str(row_dict.get("item_name", "")).strip()
        option = str(row_dict.get("item_option", "")).strip()
        if not name:
            continue
        comps = []
        for comp in components:
            qty_raw = row_dict.get(comp, "")
            if qty_raw == "" or qty_raw is None:
                continue
            try:
                qty = float(qty_raw)
                if qty > 0:
                    comps.append((comp, qty))
            except (ValueError, TypeError):
                continue
        if comps:
            result[(name, option)] = comps

    return result, components

def load_component_costs(rates: dict) -> dict:
    """component_name → KRW 단위 원가 (USD는 최신 환율로 환산)"""
    rows = fetch_sheet("product_costs")
    if not rows:
        return {}
    latest_rate = rates.get("latest", 1350.0)
    result = {}
    for r in rows:
        comp = str(r.get("component_name", "")).strip()
        if not comp:
            continue
        cost     = float(r.get("cost") or 0)
        currency = str(r.get("currency", "KRW")).upper()
        if currency == "USD":
            cost = cost * latest_rate
        result[comp] = cost
    return result

def calc_item_cost(item_name: str, item_option: str, order_qty: float, bundle: dict, comp_costs: dict) -> float:
    """판매 1건의 원가 = bundle_mapping → component 원가 합산"""
    components = bundle.get((item_name, item_option)) or bundle.get((item_name, ""))
    if components:
        return sum(comp_costs.get(comp, 0) * qty * order_qty for comp, qty in components)
    return 0.0

USD_COMPONENTS = {"스킨부스터", "스킨부스터5일", "피세틴"}

def load_logistics_rules() -> dict:
    """product_type → {base_fee, currency, per_item_surcharge}"""
    rows = fetch_sheet("logistics_cost")
    result = {}
    for r in rows:
        ptype = str(r.get("product_type", "")).upper()
        if not ptype:
            continue
        result[ptype] = {
            "base_fee":            float(r.get("base_fee") or 0),
            "currency":            str(r.get("currency", "KRW")).upper(),
            "per_item_surcharge":  float(r.get("per_item_surcharge") or 0),
        }
    return result

def calc_order_shipping(order_items: list[dict], bundle: dict, logistics: dict, rate: float) -> float:
    """
    주문 1건의 배송비 계산
    - USD 제품과 KRW 제품이 같은 주문에 섞여 있으면 각각 따로 계산 후 합산
    - USD: ceil(수량 / 6) × $9 × 환율
    - KRW: 3,000 + (수량 - 1) × 100
    """
    import math

    usd_qty = 0.0
    krw_qty = 0.0

    for r in order_items:
        name   = str(r.get("item_name", "")).strip()
        option = str(r.get("item_option", "")).strip()
        qty    = float(r.get("order_count") or 1)
        comps  = bundle.get((name, option)) or bundle.get((name, "")) or []
        if any(c in USD_COMPONENTS for c, _ in comps):
            usd_qty += qty
        else:
            krw_qty += qty

    fee = 0.0

    if usd_qty > 0:
        rule = logistics.get("USD", {})
        base = rule.get("base_fee", 9)
        boxes = math.ceil(usd_qty / 6)
        fee += base * boxes * rate

    if krw_qty > 0:
        rule = logistics.get("KRW", {})
        base      = rule.get("base_fee", 3000)
        surcharge = rule.get("per_item_surcharge", 100)
        fee += base + max(0, krw_qty - 1) * surcharge

    return fee

AD_PLATFORMS = [
    "메타_자사몰", "메타_올리브영", "네이버_파워링크", "네이버_브랜드검색", "네이버_리워드랭킹",
    "쿠팡", "구글", "카카오", "CRM", "콘텐츠비",
]

def load_ad_cost() -> dict:
    """date → {platform → spend}  (일별 플랫폼별 광고비)"""
    rows = fetch_sheet("ad_cost")
    result: dict[str, dict[str, float]] = {}
    for r in rows:
        d = str(r.get("date", "")).strip()
        if not d:
            continue
        result[d] = {}
        for p in AD_PLATFORMS:
            val = r.get(p, "")
            if val not in ("", None):
                try:
                    result[d][p] = float(val)
                except (ValueError, TypeError):
                    pass
    return result

def load_rs_rules() -> list[dict]:
    """partner_name, rs_rate, effective_from → 공동구매 RS 요율 목록"""
    rows = fetch_sheet("rs_rules")
    result = []
    for r in rows:
        partner = str(r.get("partner_name", "")).strip()
        rate_raw = r.get("rs_rate", "")
        if not partner or rate_raw == "" or rate_raw is None:
            continue
        try:
            rate_str = str(rate_raw).replace("%", "").strip()
            rate = float(rate_str)
            if rate > 1:  # 15 → 0.15
                rate = rate / 100
            keywords = [k.strip() for k in str(r.get("extra_keywords", "") or "").split(",") if k.strip()]
            result.append({"partner": partner, "rate": rate, "keywords": keywords})
        except (ValueError, TypeError):
            continue
    return result

def calc_rs_cost(item_name: str, revenue: float, rs_rules: list[dict]) -> float:
    """item_name에 파트너명(또는 extra_keywords) 포함 여부 확인 후 RS 비용 계산"""
    for rule in rs_rules:
        if rule["partner"] in item_name or any(k in item_name for k in rule.get("keywords", [])):
            return revenue * rule["rate"]
    return 0.0

def get_period_months(start: str, end: str) -> list[str]:
    """기간 내 포함된 YYYY-MM 목록"""
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end,   "%Y-%m-%d")
    months = []
    cur = s.replace(day=1)
    while cur <= e:
        months.append(cur.strftime("%Y-%m"))
        if cur.month == 12:
            cur = cur.replace(year=cur.year + 1, month=1)
        else:
            cur = cur.replace(month=cur.month + 1)
    return months

# ── API ───────────────────────────────────────────────────────────────────────

@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": "EGA Dashboard API"}

# 자사몰(cafe24) 전용 마케팅 플랫폼 (ad_channel_map 시트 없을 때 fallback)
D2C_AD_PLATFORMS = {"메타_자사몰", "카카오", "CRM", "콘텐츠비"}


def load_ad_channel_map() -> dict:
    """ad_channel_map 시트: platform → shop (빈 shop = 미배분)"""
    rows = fetch_sheet("ad_channel_map")
    result = {}
    for r in rows:
        platform = str(r.get("platform", "")).strip()
        shop     = str(r.get("shop", "")).strip()
        if platform:
            result[platform] = shop
    return result


def ad_filter_for_shop(shop: str, ad_map: dict) -> set | None:
    """특정 채널 조회 시 포함할 광고 플랫폼 집합 (None = 전체)"""
    if not shop:
        return None
    if ad_map:
        return {p for p, s in ad_map.items() if s == shop}
    return D2C_AD_PLATFORMS if shop == "cafe24" else set()

@app.get("/api/summary")
def summary(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
):
    """채널별 매출 + 수익성 KPI (매출총이익, 공헌이익)"""
    if not start or not end:
        start, end = default_period()
    shop_query = shop  # 아래 집계 루프들이 shop 변수를 덮어쓰므로 파라미터를 별도 보관

    orders = fetch_sheet("orders")
    items  = fetch_sheet("order_items")
    manual = fetch_sheet("manual_sales")

    filtered_orders = filter_by_period(orders, start, end)
    filtered_items  = filter_by_period(items,  start, end)
    filtered_manual = filter_by_period(manual, start, end)

    if shop:
        filtered_orders = [r for r in filtered_orders if r.get("shop") == shop]
        filtered_items  = [r for r in filtered_items  if r.get("shop") == shop]
        filtered_manual = [r for r in filtered_manual if r.get("shop") == shop]

    # 비용 데이터 로드
    ex_rates    = load_exchange_rates()
    bundle, _   = load_bundle_mapping()
    comp_costs  = load_component_costs(ex_rates)
    logistics   = load_logistics_rules()
    ad          = load_ad_cost()
    rs_rules    = load_rs_rules()
    period_months = get_period_months(start, end)
    has_cost_data = bool(comp_costs or logistics or ad)

    # ── 채널별 매출 집계 ──────────────────────────────────────────────────────
    channels: dict[str, dict] = {}

    def init_channel(shop):
        if shop not in channels:
            channels[shop] = {
                "revenue": 0.0,
                "order_count": 0,  # 물류비 계산용 (주문건수)
            }

    orders_shops: set[str] = set()
    for r in filtered_orders:
        shop = r.get("shop", "기타")
        orders_shops.add(shop)
        init_channel(shop)
        amt = calc_revenue(r)
        if r.get("status") == "cancel":
            channels[shop]["revenue"] -= amt
        else:
            channels[shop]["revenue"] += amt
            channels[shop]["order_count"] += 1

    # orders 시트에 없는 채널(스마트스토어 등)은 order_items에서 매출 집계
    for r in filtered_items:
        shop = r.get("shop", "기타")
        if shop in orders_shops:
            continue
        init_channel(shop)
        amt = float(r.get("order_amount") or 0)
        if r.get("status") == "cancel":
            channels[shop]["revenue"] -= amt
        else:
            channels[shop]["revenue"] += amt
            channels[shop]["order_count"] += 1

    for r in filtered_manual:
        shop = r.get("shop", "기타")
        init_channel(shop)
        channels[shop]["revenue"] += float(r.get("order_amount") or 0)

    # ── 채널별 COGS (order_items → bundle_mapping → component 원가) ───────────
    channel_cogs: dict[str, float] = defaultdict(float)
    if comp_costs:
        for r in filtered_items:
            name   = str(r.get("item_name", "")).strip()
            option = str(r.get("item_option", "")).strip()
            qty    = float(r.get("order_count") or 0)
            cost   = calc_item_cost(name, option, qty, bundle, comp_costs)
            shop   = r.get("shop", "기타")
            if r.get("status") == "cancel":
                channel_cogs[shop] -= cost
            else:
                channel_cogs[shop] += cost

    # ── 채널별 물류비 (주문별 그룹핑 후 1회 계산) ───────────────────────────────
    channel_logistics: dict[str, float] = defaultdict(float)
    if logistics:
        # origin_id 기준으로 주문 묶기
        order_groups: dict[str, dict] = defaultdict(lambda: {"shop": "", "items": [], "cancelled": False})
        for r in filtered_items:
            oid = str(r.get("origin_id", ""))
            if not oid:
                continue
            order_groups[oid]["shop"] = r.get("shop", "기타")
            if r.get("status") == "cancel":
                order_groups[oid]["cancelled"] = True
            else:
                order_groups[oid]["items"].append(r)

        latest_rate = ex_rates.get("latest", 1350.0)
        for oid, grp in order_groups.items():
            if grp["cancelled"] or not grp["items"]:
                continue
            fee = calc_order_shipping(grp["items"], bundle, logistics, latest_rate)
            channel_logistics[grp["shop"]] += fee

    # ── 광고비 합계 (일별 → 기간 합산, 플랫폼별 + 채널별 배분) ─────────────────
    ad_map = load_ad_channel_map()
    ad_platform_filter = ad_filter_for_shop(shop_query, ad_map)
    total_ad_by_platform: dict[str, float] = defaultdict(float)
    channel_ad: dict[str, float] = defaultdict(float)   # shop → 광고비 (ad_channel_map 기준)
    unallocated_ad = 0.0                                # 매핑 없는 플랫폼 (전체 합계에만 포함)
    if ad:
        for d, platforms in ad.items():
            if start <= d <= end:
                for platform, spend in platforms.items():
                    if ad_platform_filter is not None and platform not in ad_platform_filter:
                        continue
                    total_ad_by_platform[platform] += spend
                    mapped = ad_map.get(platform, "")
                    if mapped and mapped in channels:
                        channel_ad[mapped] += spend
                    else:
                        # 미지정 또는 매출 채널 없음(예: 올리브영 수기 매출 입력 전)
                        unallocated_ad += spend

    # ── 채널별 RS 비용 (취소분은 차감 — 실판매 기준 정산) ────────────────────
    channel_rs: dict[str, float] = defaultdict(float)
    if rs_rules:
        for r in filtered_items:
            sign = -1 if r.get("status") == "cancel" else 1
            item_name = str(r.get("item_name", "")).strip()
            revenue   = float(r.get("order_amount") or 0) / 1.1
            rs_cost   = calc_rs_cost(item_name, revenue, rs_rules)
            if rs_cost != 0:
                channel_rs[r.get("shop", "기타")] += sign * rs_cost

    # ── 주문건수 / 주문자수 ────────────────────────────────────────────────────
    order_map: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in filtered_items:
        oid = str(r.get("origin_id", ""))
        iid = str(r.get("origin_item_id", ""))
        qty = float(r.get("order_count") or 0)
        if r.get("status") == "cancel":
            order_map[oid][iid] -= qty
        else:
            order_map[oid][iid] += qty

    total_orders     = 0  # 주문건수 (고유 주문번호)
    total_item_count = 0
    for oid, item_dict in order_map.items():
        net_qty = sum(item_dict.values())
        if net_qty > 0:
            total_orders     += 1
            total_item_count += net_qty

    # 주문자수: 고유 회원(member_id) + 비회원(주문번호 기준)
    unique_members  = set()
    guest_order_ids = set()
    for r in filtered_items:
        if r.get("status") == "cancel":
            continue
        mid = str(r.get("member_id", "")).strip()
        oid = str(r.get("origin_id", "")).strip()
        if mid:
            unique_members.add(mid)
        elif oid:
            guest_order_ids.add(oid)
    total_customers = len(unique_members) + len(guest_order_ids)

    # ── 전체 합계 ─────────────────────────────────────────────────────────────
    total_revenue   = sum(v["revenue"] for v in channels.values())
    total_real_rev  = total_revenue / 1.1
    total_cogs      = sum(channel_cogs.values())
    total_logistics = sum(channel_logistics.values())
    total_ad        = sum(total_ad_by_platform.values())
    total_rs        = sum(channel_rs.values())
    total_gross     = total_real_rev - total_cogs
    total_contrib   = total_gross - total_logistics - total_ad - total_rs
    avg_order       = round(total_revenue / total_orders) if total_orders else 0

    # ── 채널별 응답 구성 ──────────────────────────────────────────────────────
    channel_list = []
    for shop, data in sorted(channels.items(), key=lambda x: -x[1]["revenue"]):
        rev      = data["revenue"]
        real_rev = rev / 1.1
        cogs     = channel_cogs.get(shop, 0)
        logi     = channel_logistics.get(shop, 0)
        rs       = channel_rs.get(shop, 0)
        ad_ch    = channel_ad.get(shop, 0)   # ad_channel_map 기준 채널 귀속 광고비
        gross    = real_rev - cogs
        contrib  = gross - logi - ad_ch - rs
        entry = {
            "shop":       shop,
            "revenue":    round(rev),
            "real_revenue": round(real_rev),
        }
        if has_cost_data:
            entry["cogs"]                = round(cogs)
            entry["logistics"]           = round(logi)
            entry["ad_spend"]            = round(ad_ch)
            entry["rs_cost"]             = round(rs)
            entry["gross_profit"]        = round(gross)
            entry["contribution_margin"] = round(contrib)
        channel_list.append(entry)

    response = {
        "period":            {"start": start, "end": end},
        "total_revenue":     round(total_revenue),
        "real_revenue":      round(total_real_rev),
        "avg_order":         avg_order,
        "total_customers":   total_customers,
        "total_orders":      total_orders,
        "total_item_count":  round(total_item_count),
        "channels":          channel_list,
    }
    if has_cost_data:
        response["gross_profit"]        = round(total_gross)
        response["contribution_margin"] = round(total_contrib)
        response["total_cogs"]          = round(total_cogs)
        response["total_logistics"]     = round(total_logistics)
        response["total_ad_spend"]      = round(total_ad)
        response["total_rs_cost"]       = round(total_rs)
        response["ad_by_platform"]      = {p: round(v) for p, v in total_ad_by_platform.items()}
        response["unallocated_ad_spend"] = round(unallocated_ad)

    return response

@app.get("/api/daily")
def daily(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
    detail: int = Query(default=0),
):
    """일별 매출 트렌드 (detail=1이면 일별 수익성 컬럼 포함)"""
    if not start or not end:
        start, end = default_period()

    orders = fetch_sheet("orders")
    manual = fetch_sheet("manual_sales")

    filtered = filter_by_period(orders, start, end)
    if shop:
        filtered = [r for r in filtered if r.get("shop") == shop]

    daily_map: dict[str, float] = {}
    for r in filtered:
        d = parse_date(r.get("date", ""))
        if not d:
            continue
        key = d.strftime("%Y-%m-%d")
        amt = calc_revenue(r)
        daily_map[key] = daily_map.get(key, 0) + (
            -amt if r.get("status") == "cancel" else amt
        )

    for r in filter_by_period(manual, start, end):
        key = str(r.get("date", ""))[:10]
        if not shop or r.get("shop") == shop:
            daily_map[key] = daily_map.get(key, 0) + float(r.get("order_amount") or 0)

    # ── detail=1: 일별 원가/물류/광고/RS ──
    day_cogs: dict[str, float] = defaultdict(float)
    day_logi: dict[str, float] = defaultdict(float)
    day_rs:   dict[str, float] = defaultdict(float)
    day_ad:   dict[str, float] = defaultdict(float)
    if detail:
        ex_rates   = load_exchange_rates()
        bundle, _  = load_bundle_mapping()
        comp_costs = load_component_costs(ex_rates)
        logistics  = load_logistics_rules()
        rs_rules   = load_rs_rules()

        # 광고비 (일 단위 원본 → 그대로 매핑, 채널 조회 시 ad_channel_map 기준 필터)
        ad_platform_filter = ad_filter_for_shop(shop, load_ad_channel_map())
        for d, platforms in load_ad_cost().items():
            if start <= d <= end:
                for platform, spend in platforms.items():
                    if ad_platform_filter is not None and platform not in ad_platform_filter:
                        continue
                    day_ad[d] += spend

        items = fetch_sheet("order_items")
        filtered_items = filter_by_period(items, start, end)
        if shop:
            filtered_items = [r for r in filtered_items if r.get("shop") == shop]

        # 원가 + RS (아이템 단위, 일자별)
        for r in filtered_items:
            d = parse_date(r.get("date", ""))
            if not d:
                continue
            key  = d.strftime("%Y-%m-%d")
            sign = -1 if r.get("status") == "cancel" else 1
            name   = str(r.get("item_name", "")).strip()
            option = str(r.get("item_option", "")).strip()
            qty    = float(r.get("order_count") or 0)
            if comp_costs:
                day_cogs[key] += sign * calc_item_cost(name, option, qty, bundle, comp_costs)
            if rs_rules:
                rev = float(r.get("order_amount") or 0) / 1.1
                day_rs[key] += sign * calc_rs_cost(name, rev, rs_rules)

        # 물류비 (주문 단위 그룹핑, 주문일 기준)
        if logistics:
            order_groups: dict[str, dict] = defaultdict(lambda: {"items": [], "cancelled": False, "date": ""})
            for r in filtered_items:
                oid = str(r.get("origin_id", ""))
                if not oid:
                    continue
                g = order_groups[oid]
                if r.get("status") == "cancel":
                    g["cancelled"] = True
                else:
                    g["items"].append(r)
                    if not g["date"]:
                        d = parse_date(r.get("date", ""))
                        g["date"] = d.strftime("%Y-%m-%d") if d else ""
            latest_rate = ex_rates.get("latest", 1350.0)
            for oid, g in order_groups.items():
                if g["cancelled"] or not g["items"] or not g["date"]:
                    continue
                day_logi[g["date"]] += calc_order_shipping(g["items"], bundle, logistics, latest_rate)

    # 기간 내 모든 날짜를 0으로 채워서 반환
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end,   "%Y-%m-%d")
    all_dates = []
    cur = s
    while cur <= e:
        key = cur.strftime("%Y-%m-%d")
        rev = daily_map.get(key, 0)
        entry = {"date": key, "revenue": round(rev)}
        if detail:
            real  = rev / 1.1
            cogs  = day_cogs.get(key, 0)
            logi  = day_logi.get(key, 0)
            rs    = day_rs.get(key, 0)
            ad    = day_ad.get(key, 0)
            gross = real - cogs
            entry.update({
                "real_revenue":        round(real),
                "cogs":                round(cogs),
                "gross_profit":        round(gross),
                "logistics":           round(logi),
                "ad_spend":            round(ad),
                "rs_cost":             round(rs),
                "contribution_margin": round(gross - logi - ad - rs),
            })
        all_dates.append(entry)
        cur += timedelta(days=1)

    return {"daily": all_dates}

@app.get("/api/products")
def products(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
    limit: int = Query(default=20),
):
    """상품별 매출 TOP N (원가 데이터 있으면 매출총이익 포함)"""
    if not start or not end:
        start, end = default_period()

    ex_rates   = load_exchange_rates()
    bundle, _  = load_bundle_mapping()
    comp_costs = load_component_costs(ex_rates)

    items = fetch_sheet("order_items")
    filtered = filter_by_period(items, start, end)
    if shop:
        filtered = [r for r in filtered if r.get("shop") == shop]

    product_map: dict[str, dict] = {}
    for r in filtered:
        name = r.get("combined_name") or r.get("item_name") or "알 수 없음"
        sku  = r.get("SKU", "")
        key  = f"{sku}|{name}"
        if key not in product_map:
            product_map[key] = {"name": name, "sku": sku, "revenue": 0.0, "quantity": 0.0, "cogs": 0.0}
        amt    = float(r.get("order_amount") or 0)
        qty    = float(r.get("order_count") or 0)
        name_r = str(r.get("item_name", "")).strip()
        opt_r  = str(r.get("item_option", "")).strip()
        cost   = calc_item_cost(name_r, opt_r, qty, bundle, comp_costs)
        if r.get("status") == "cancel":
            product_map[key]["revenue"]  -= amt
            product_map[key]["quantity"] -= qty
            product_map[key]["cogs"]     -= cost
        else:
            product_map[key]["revenue"]  += amt
            product_map[key]["quantity"] += qty
            product_map[key]["cogs"]     += cost

    sorted_products = sorted(product_map.values(), key=lambda x: -x["revenue"])[:limit]
    has_cost_data = bool(comp_costs)

    result = []
    for p in sorted_products:
        real_rev = p["revenue"] / 1.1
        entry = {
            "name":        p["name"],
            "sku":         p["sku"],
            "revenue":     round(p["revenue"]),
            "real_revenue": round(real_rev),
            "quantity":    round(p["quantity"]),
        }
        if has_cost_data:
            entry["cogs"]         = round(p["cogs"])
            entry["gross_profit"] = round(real_rev - p["cogs"])
        result.append(entry)

    return {"products": result, "has_cost_data": has_cost_data}

@app.get("/api/components")
def components(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
    basis: str = Query(default="real"),  # "real"=실매출(/1.1), "total"=총매출
):
    """구성품별 판매 수량 + 매출액 (원가 비율로 매출 배분)"""
    if not start or not end:
        start, end = default_period()

    ex_rates   = load_exchange_rates()
    bundle, _  = load_bundle_mapping()
    comp_costs = load_component_costs(ex_rates)

    items    = fetch_sheet("order_items")
    filtered = filter_by_period(items, start, end)
    if shop:
        filtered = [r for r in filtered if r.get("shop") == shop]

    # ── Step 1: orders 시트에서 총매출 계산 (summary와 완전히 동일한 기준) ──
    all_orders    = fetch_sheet("orders")
    period_orders = filter_by_period(all_orders, start, end)
    if shop:
        period_orders = [r for r in period_orders if r.get("shop") == shop]

    total_real_revenue = 0.0
    shipping_revenue   = 0.0

    if period_orders:
        # orders 시트에 데이터 있으면 orders 기준 (cafe24 등)
        for r in period_orders:
            sign = -1 if r.get("status") == "cancel" else 1
            total_real_revenue += sign * calc_revenue(r)
            shipping_revenue   += sign * float(r.get("shipping_amount") or 0)
    else:
        # orders에 없으면 order_items 기준 (스마트스토어 등)
        for r in filtered:
            sign = -1 if r.get("status") == "cancel" else 1
            amt  = float(r.get("order_amount") or 0)
            disc = float(r.get("discount_amount") or 0)
            coupon = float(r.get("coupon_amount") or 0)
            total_real_revenue += sign * (amt - disc - coupon)

    # basis에 따라 VAT 처리
    if basis == "real":
        total_real_revenue = total_real_revenue / 1.1
        shipping_revenue   = shipping_revenue   / 1.1
    product_revenue = total_real_revenue - shipping_revenue  # 배송비 제외 상품 매출

    # ── Step 2: 아이템별로 직접 구성품에 매출 배분 ──
    # 각 주문 건의 revenue를 해당 item의 구성품들에만 분배 (글로벌 풀 방식 X)
    comp_qty:     dict[str, float] = defaultdict(float)
    comp_revenue: dict[str, float] = defaultdict(float)
    items_revenue_total = 0.0   # order_items 기준 집계 합계
    unallocated_revenue = 0.0

    # 매출 배분에서 제외할 구성품: {구성품명: {YYYY-MM, ...}}
    ZERO_REVENUE_MONTHS: dict[str, set] = {
        "선크림": {"2026-06"},
    }

    for r in filtered:
        name   = str(r.get("item_name", "")).strip()
        option = str(r.get("item_option", "")).strip()
        qty    = float(r.get("order_count") or 0)
        raw    = (float(r.get("order_amount") or 0)
                  - float(r.get("discount_amount") or 0)
                  - float(r.get("coupon_amount") or 0)
                  - float(r.get("point_amount") or 0))
        if basis == "real":
            raw = raw / 1.1
        sign   = -1 if r.get("status") == "cancel" else 1
        month  = str(r.get("date", ""))[:7]  # YYYY-MM
        comps  = bundle.get((name, option)) or bundle.get((name, "")) or []

        if not comps:
            unallocated_revenue += sign * raw
            items_revenue_total += sign * raw
            continue

        # 수량은 항상 전체 comps 기준
        for comp, cqty in comps:
            comp_qty[comp] += sign * cqty * qty

        # 매출 배분용: 해당 월에 0원 처리된 구성품 제외
        revenue_comps = [(c, q) for c, q in comps
                         if month not in ZERO_REVENUE_MONTHS.get(c, set())]
        if not revenue_comps:
            unallocated_revenue += sign * raw
            items_revenue_total += sign * raw
            continue

        # 이 item의 raw revenue를 구성품 원가 비율로 직접 배분
        item_cost = sum(comp_costs.get(c, 0) * cqty * qty for c, cqty in revenue_comps)
        for comp, cqty in revenue_comps:
            if item_cost > 0:
                ratio = (comp_costs.get(comp, 0) * cqty * qty) / item_cost
                comp_revenue[comp] += sign * raw * ratio
            else:
                comp_revenue[comp] += sign * raw / len(revenue_comps)

        items_revenue_total += sign * raw

    result = [
        {
            "name":     c,
            "quantity": round(q),
            "revenue":  round(comp_revenue.get(c, 0)),
            "pct":      round(comp_revenue.get(c, 0) / total_real_revenue * 100, 1) if total_real_revenue else 0,
        }
        for c, q in sorted(comp_qty.items(), key=lambda x: -comp_revenue.get(x[0], 0))
        if q > 0 or comp_revenue.get(c, 0) != 0
    ]

    if shipping_revenue > 0:
        result.append({
            "name":     "배송비 매출",
            "quantity": None,
            "revenue":  round(shipping_revenue),
            "pct":      round(shipping_revenue / total_real_revenue * 100, 1) if total_real_revenue else 0,
        })

    result.append({
        "name":     "기타",
        "quantity": None,
        "revenue":  round(unallocated_revenue),
        "pct":      round(unallocated_revenue / total_real_revenue * 100, 1) if total_real_revenue else 0,
    })

    return {"components": result, "total_revenue": round(total_real_revenue)}


@app.get("/api/ad_daily")
def ad_daily(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
):
    """일별 플랫폼별 광고비 (마케팅 비용 상세용)"""
    if not start or not end:
        start, end = default_period()

    ad = load_ad_cost()
    platform_filter = ad_filter_for_shop(shop, load_ad_channel_map())

    daily_rows = []
    platform_totals: dict[str, float] = defaultdict(float)
    for d in sorted(ad.keys()):
        if not (start <= d <= end):
            continue
        row = {"date": d}
        for platform, spend in ad[d].items():
            if platform_filter is not None and platform not in platform_filter:
                continue
            row[platform] = round(spend)
            platform_totals[platform] += spend
        if len(row) > 1:
            daily_rows.append(row)

    return {
        "daily":     daily_rows,
        "platforms": [
            {"name": p, "total": round(v)}
            for p, v in sorted(platform_totals.items(), key=lambda x: -x[1])
        ],
        "total": round(sum(platform_totals.values())),
    }


@app.get("/api/customers")
def customers(
    start: str = Query(default=None),
    end:   str = Query(default=None),
    shop:  str = Query(default=None),
):
    """신규 vs 재구매 고객 분석 (회원 기준)"""
    if not start or not end:
        start, end = default_period()

    all_orders     = fetch_sheet("orders")
    period_orders  = filter_by_period(all_orders, start, end)
    if shop:
        period_orders = [r for r in period_orders if r.get("shop") == shop]

    s = datetime.strptime(start, "%Y-%m-%d")

    # 기간 이전 구매 이력이 있는 member_id
    prev_buyers = {
        str(r["member_id"])
        for r in all_orders
        if r.get("member_id") and r.get("status") == "order"
        and parse_date(r.get("date", "")) and parse_date(r.get("date", "")) < s
    }

    # 기간 내 회원별 주문 횟수
    member_order_count: dict[str, int] = {}
    guest_count = 0

    for r in period_orders:
        if r.get("status") != "order":
            continue
        mid = str(r.get("member_id", "")).strip()
        if not mid:
            guest_count += 1
            continue
        member_order_count[mid] = member_order_count.get(mid, 0) + 1

    new_count = 0
    returning_count = 0
    for mid, cnt in member_order_count.items():
        if mid in prev_buyers or cnt >= 2:
            returning_count += 1
        else:
            new_count += 1

    total_members = new_count + returning_count
    return {
        "period":          {"start": start, "end": end},
        "new_customers":   new_count,
        "returning_customers": returning_count,
        "guest_orders":    guest_count,
        "returning_rate":  round(returning_count / total_members * 100, 1) if total_members else 0,
        "note":            "회원 구매자 기준. 비회원(게스트)은 신규/재구매 구분 불가.",
    }


@app.get("/api/analytics")
def analytics(
    start: str = Query(default=None),
    end:   str = Query(default=None),
):
    """CAFE24 Analytics — 상품별 노출/장바구니/구매 퍼널 데이터"""
    if not start or not end:
        start, end = default_period()

    rows = fetch_sheet("analytics")
    s = datetime.strptime(start, "%Y-%m-%d")
    e = datetime.strptime(end,   "%Y-%m-%d")

    # date 컬럼 기준 기간 내 행을 상품별로 집계
    agg: dict[str, dict] = {}
    for r in rows:
        try:
            d = datetime.strptime(r.get("date", ""), "%Y-%m-%d")
        except:
            continue
        if d < s or d > e:
            continue
        key = str(r.get("product_no", ""))
        if key not in agg:
            agg[key] = {
                "product_no":          r.get("product_no"),
                "product_name":        r.get("product_name"),
                "exposure_count":      0,
                "cart_count":          0,
                "order_count":         0,
                "order_product_count": 0,
                "order_amount":        0,
            }
        agg[key]["exposure_count"]      += int(r.get("exposure_count") or 0)
        agg[key]["cart_count"]          += int(r.get("cart_count") or 0)
        agg[key]["order_count"]         += int(r.get("order_count") or 0)
        agg[key]["order_product_count"] += int(r.get("order_product_count") or 0)
        agg[key]["order_amount"]        += int(r.get("order_amount") or 0)

    # 파생 지표 계산 후 판매금액 내림차순 정렬
    result = []
    for p in sorted(agg.values(), key=lambda x: -x["order_amount"]):
        exp  = p["exposure_count"] or 0
        cart = p["cart_count"] or 0
        result.append({
            **p,
            "cart_to_exposure_rate":  round(cart / exp * 100, 1) if exp else 0,
            "order_to_exposure_rate": round(p["order_count"] / exp * 100, 1) if exp else 0,
            "order_to_cart_rate":     round(p["order_count"] / cart * 100, 1) if cart else 0,
        })

    return {"analytics": result, "period": {"start": start, "end": end}}


# ── 프로덕션: 빌드된 프론트엔드(dist) 서빙 ─────────────────────────────────────
from fastapi.staticfiles import StaticFiles

_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "frontend", "dist")
if os.path.isdir(_DIST):
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="frontend")

# Nginx가 /ega-woong/bizindex 프리픽스를 벗기지 않고 그대로 넘겨도 동작하도록
# 같은 앱을 루트와 서브패스 양쪽에 마운트. 배포(PM2)에서는 main:root_app을 실행
root_app = FastAPI()
root_app.mount("/ega-woong/bizindex", app)
root_app.mount("/", app)
