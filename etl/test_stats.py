import os, time, hmac, hashlib, base64, json, requests
from dotenv import load_dotenv
load_dotenv(override=True)

ACCESS_KEY  = os.environ['NAVER_AD_ACCESS_KEY'].strip()
SECRET_KEY  = os.environ['NAVER_AD_SECRET_KEY'].strip()
CUSTOMER_ID = os.environ['NAVER_AD_CUSTOMER_ID'].strip()
BASE_URL    = 'https://api.searchad.naver.com'

def get_header(method, uri):
    timestamp = str(round(time.time() * 1000))
    message   = '{}.{}.{}'.format(timestamp, method, uri)
    sig       = base64.b64encode(hmac.new(bytes(SECRET_KEY, 'utf-8'), bytes(message, 'utf-8'), hashlib.sha256).digest())
    return {'Content-Type': 'application/json; charset=UTF-8', 'X-Timestamp': timestamp, 'X-API-KEY': ACCESS_KEY, 'X-Customer': str(CUSTOMER_ID), 'X-Signature': sig}

# 결제/청구 관련 엔드포인트 탐색
endpoints = [
    '/billing/receipts',
    '/billing/histories',
    '/charge/histories',
    '/charge/receipts',
    '/payment/histories',
    '/money/charge-histories',
    '/money/histories',
    '/customer/money',
]

for ep in endpoints:
    r = requests.get(BASE_URL + ep, headers=get_header('GET', ep))
    print(f'{ep}: {r.status_code} {r.text[:80]}')
