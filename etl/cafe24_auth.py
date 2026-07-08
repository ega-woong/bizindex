"""
Cafe24 최초 인증 스크립트 (1회만 실행)
실행 후 cafe24_token.json 파일이 생성됩니다.
"""
import base64
import json
import webbrowser
import requests
from urllib.parse import urlencode, urlparse, parse_qs
from config import CAFE24_MALL_ID, CAFE24_CLIENT_ID, CAFE24_CLIENT_SECRET

REDIRECT_URI = "https://webhook.site/7cb3d540-0eb8-4ec2-a593-683d6de31f8d"
SCOPES = "mall.read_order,mall.read_product,mall.read_customer"

def basic_auth():
    key = f"{CAFE24_CLIENT_ID}:{CAFE24_CLIENT_SECRET}"
    return base64.b64encode(key.encode()).decode()

def main():
    auth_url = (
        f"https://{CAFE24_MALL_ID}.cafe24api.com/api/v2/oauth/authorize?"
        + urlencode({
            "response_type": "code",
            "client_id": CAFE24_CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
        })
    )
    print("=" * 60)
    print("Cafe24 최초 인증")
    print("=" * 60)
    print(f"\n▶ 인증 URL:\n  {auth_url}\n")
    print("브라우저가 자동으로 열립니다.")
    print("로그인 → 권한 동의 → 리다이렉트된 URL을 아래에 붙여넣기\n")
    webbrowser.open(auth_url)

    redirected_url = input("🔽 리다이렉트된 URL 전체 붙여넣기:\n  ").strip()
    code = parse_qs(urlparse(redirected_url).query).get("code", [None])[0]
    if not code:
        print("❌ URL에서 code를 찾을 수 없습니다.")
        return

    res = requests.post(
        f"https://{CAFE24_MALL_ID}.cafe24api.com/api/v2/oauth/token",
        headers={
            "Authorization": f"Basic {basic_auth()}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
        },
    )
    data = res.json()
    if "refresh_token" not in data:
        print(f"❌ 토큰 발급 실패: {data}")
        return

    with open("cafe24_token.json", "w") as f:
        json.dump({"refresh_token": data["refresh_token"]}, f)

    print("\n✅ 인증 완료! cafe24_token.json 저장됨")
    print(f"   Access Token 만료: {data.get('expires_at', '알 수 없음')}")

if __name__ == "__main__":
    main()
