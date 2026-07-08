"""
메타 액세스 토큰 만료일 체크
- Graph API debug_token으로 실제 만료 시각 조회
- D-day 출력 (스케줄 작업이 매일 실행 후 슬랙 보고에 포함)

사용법:
  python meta_token_check.py
출력 예:
  TOKEN_STATUS: OK
  EXPIRES: 2026-09-04
  DDAY: 60
"""
import os
import sys
import io
from datetime import datetime
import requests
from dotenv import load_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
load_dotenv()

TOKEN      = os.environ["META_ACCESS_TOKEN"]
APP_ID     = os.environ["META_APP_ID"]
APP_SECRET = os.environ["META_APP_SECRET"]


def main():
    res = requests.get(
        "https://graph.facebook.com/v25.0/debug_token",
        params={"input_token": TOKEN, "access_token": f"{APP_ID}|{APP_SECRET}"},
        timeout=15,
    )
    data = res.json().get("data", {})

    if not data.get("is_valid"):
        print("TOKEN_STATUS: INVALID")
        print(f"REASON: {data.get('error', {}).get('message', '알 수 없음')}")
        print("ACTION: https://developers.facebook.com/tools/explorer 에서 재발급 후 python meta_token.py <토큰>")
        sys.exit(1)

    expires_at = data.get("expires_at", 0)          # 0 = 무기한 (시스템 유저 토큰)
    data_expires = data.get("data_access_expires_at", 0)

    # 실질 만료 = 둘 중 빠른 시점 (0은 제외)
    candidates = [t for t in (expires_at, data_expires) if t]
    if not candidates:
        print("TOKEN_STATUS: OK")
        print("EXPIRES: 무기한")
        print("DDAY: 9999")
        return

    exp = min(candidates)
    exp_date = datetime.fromtimestamp(exp)
    dday = (exp_date.date() - datetime.now().date()).days

    print("TOKEN_STATUS: OK")
    print(f"EXPIRES: {exp_date.strftime('%Y-%m-%d')}")
    print(f"DDAY: {dday}")
    if dday <= 5:
        print(f"⚠️ WARNING: 토큰 만료 {dday}일 전! 재발급 필요:")
        print("  1) https://developers.facebook.com/tools/explorer 에서 ads_read 권한 토큰 발급")
        print("  2) python meta_token.py <새토큰>")


if __name__ == "__main__":
    main()
