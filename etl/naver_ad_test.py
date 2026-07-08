import os, time, hmac, hashlib, base64, requests
from dotenv import load_dotenv
load_dotenv()

ACCESS_KEY  = os.environ["NAVER_AD_ACCESS_KEY"].strip()
SECRET_KEY  = os.environ["NAVER_AD_SECRET_KEY"].strip()
CUSTOMER_ID = os.environ["NAVER_AD_CUSTOMER_ID"].strip()

print(f"ACCESS_KEY: {ACCESS_KEY[:10]}... ({len(ACCESS_KEY)}자)")
print(f"SECRET_KEY: {SECRET_KEY[:10]}... ({len(SECRET_KEY)}자)")
print(f"CUSTOMER_ID: {CUSTOMER_ID}")

BASE_URL = "https://api.naver.com"

def test(label, key_bytes):
    ts  = str(int(time.time() * 1000))
    msg = f"{ts}.GET./stats".encode("utf-8")
    sig = base64.b64encode(hmac.new(key_bytes, msg, hashlib.sha256).digest()).decode()
    h = {
        "X-Timestamp": ts,
        "X-API-KEY":   ACCESS_KEY,
        "X-Customer":  CUSTOMER_ID,
        "X-Signature": sig,
    }
    qs = "reportTp=POWERLINK&timeUnit=DAY&since=20260601&until=20260629&fields=salesAmt"
    r  = requests.get(f"{BASE_URL}/stats?{qs}", headers=h)
    print(f"\n[{label}] {r.status_code}: {r.text[:150]}")

print("\n--- raw string key ---")
test("raw", SECRET_KEY.encode("utf-8"))

print("\n--- base64 decoded key ---")
test("b64", base64.b64decode(SECRET_KEY))
