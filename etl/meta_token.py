"""
메타 액세스 토큰 갱신 헬퍼
- Graph API Explorer에서 발급받은 단기 토큰 → 장기 토큰(60일) 교환 → .env 자동 업데이트

사용법:
  1. https://developers.facebook.com/tools/explorer 접속
  2. 앱 선택 → 권한: ads_read → "Generate Access Token" 클릭 (페이스북 로그인)
  3. 복사한 토큰으로 실행:
     python meta_token.py <단기토큰>
"""
import os
import re
import sys
import requests
from dotenv import load_dotenv

load_dotenv()

APP_ID     = os.environ["META_APP_ID"]
APP_SECRET = os.environ["META_APP_SECRET"]
ENV_PATH   = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")


def exchange_long_lived(short_token: str) -> str:
    res = requests.get(
        "https://graph.facebook.com/v25.0/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": APP_ID,
            "client_secret": APP_SECRET,
            "fb_exchange_token": short_token,
        },
        timeout=15,
    )
    data = res.json()
    if "access_token" not in data:
        raise SystemExit(f"토큰 교환 실패: {data}")
    return data["access_token"]


def verify(token: str):
    res = requests.get(
        "https://graph.facebook.com/v25.0/me",
        params={"access_token": token}, timeout=15,
    )
    data = res.json()
    if "error" in data:
        raise SystemExit(f"토큰 검증 실패: {data['error'].get('message')}")
    print(f"  토큰 유효 — 사용자: {data.get('name', data.get('id'))}")


def update_env(token: str):
    with open(ENV_PATH, encoding="utf-8") as f:
        content = f.read()
    new_content = re.sub(r"^META_ACCESS_TOKEN=.*$", f"META_ACCESS_TOKEN={token}",
                         content, flags=re.M)
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)
    print(f"  .env 업데이트 완료")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    short = sys.argv[1].strip()
    print("[1/3] 장기 토큰(60일) 교환 중...")
    long_token = exchange_long_lived(short)
    print("[2/3] 토큰 검증 중...")
    verify(long_token)
    print("[3/3] .env 저장 중...")
    update_env(long_token)
    print("\n✅ 완료! 이제 python meta.py 로 광고비 수집이 가능합니다.")
