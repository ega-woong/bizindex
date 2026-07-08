"""ETL 공통 설정 — 비밀값은 .env에서 로드 (git에 올라가지 않음)"""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

CAFE24_MALL_ID = "ega4828"
CAFE24_CLIENT_ID = os.environ.get("CAFE24_CLIENT_ID", "")       # Cafe24 개발자센터 앱 Client ID
CAFE24_CLIENT_SECRET = os.environ.get("CAFE24_CLIENT_SECRET", "")  # Cafe24 개발자센터 앱 Client Secret

# Cafe24 어드민 로그인 (analytics 스크래핑용)
CAFE24_ADMIN_ID = os.environ.get("CAFE24_ADMIN_ID", "ega4828")
CAFE24_ADMIN_PW = os.environ.get("CAFE24_ADMIN_PW", "")

# Google Sheets
GOOGLE_SHEETS_ID = "1I6tBAxgxn0BvUv3Wp9Hwups1zpAoTDP82ZAqcsvA-WQ"
GOOGLE_SERVICE_ACCOUNT_JSON = "service_account.json"  # 서비스 계정 키 파일 경로

# 시트 탭 이름
SHEET_ORDERS = "orders"
SHEET_ORDER_ITEMS = "order_items"
SHEET_MANUAL_SALES = "manual_sales"
SHEET_PRODUCTS = "products"
