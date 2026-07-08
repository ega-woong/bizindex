"""
EGA 일일 통합 ETL — 매일 오전 6시 스케줄 실행용
(cafe24_analytics.py는 별도 실행 — Playwright 의존)

순서:
  1. exchange_rate fill  : 환율 누락분 백필 (~오늘)
  2. update_ad_cost      : ad_cost 날짜 행 추가 + 고정 광고비 (~어제)
  3. meta                : 메타 광고비 (최근 3일 재수집 — 어트리뷰션 지연 대비)
  4. naver_ad            : 네이버 검색광고비 (최근 3일)
  5. cafe24              : 주문 ETL (최근 7일 upsert — 취소/반품 반영)

사용법:
  python daily_etl.py            → 전체 실행
  python daily_etl.py --skip-orders  → 주문 ETL 제외
"""
import subprocess
import sys
import io
from datetime import date, timedelta

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PY = sys.executable
yesterday = (date.today() - timedelta(days=1)).strftime("%Y-%m-%d")
d3_ago    = (date.today() - timedelta(days=3)).strftime("%Y-%m-%d")
d7_ago    = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")

STEPS = [
    ("환율",          [PY, "-X", "utf8", "exchange_rate.py", "fill"]),
    ("ad_cost 행",    [PY, "-X", "utf8", "update_ad_cost.py"]),
    ("메타 광고비",   [PY, "-X", "utf8", "meta.py", d3_ago, yesterday]),
    ("네이버 광고비", [PY, "-X", "utf8", "naver_ad.py", d3_ago, yesterday]),
    ("주문(cafe24)",  [PY, "-X", "utf8", "cafe24.py", d7_ago, yesterday]),
    ("주문(스마트스토어)", [PY, "-X", "utf8", "smartstore_api.py", d7_ago, yesterday]),
    ("신규상품 감지",  [PY, "-X", "utf8", "product_watch.py", "7"]),
    ("번들 동기화",    [PY, "-X", "utf8", "sync_bundle_mapping.py"]),
]


def main():
    skip_orders = "--skip-orders" in sys.argv
    results = []
    for name, cmd in STEPS:
        if skip_orders and name == "주문(cafe24)":
            results.append((name, "SKIP"))
            continue
        print(f"\n{'='*50}\n▶ {name}: {' '.join(cmd[3:])}\n{'='*50}")
        try:
            r = subprocess.run(cmd, timeout=1200)
            results.append((name, "OK" if r.returncode == 0 else f"FAIL({r.returncode})"))
        except subprocess.TimeoutExpired:
            results.append((name, "TIMEOUT"))
        except Exception as e:
            results.append((name, f"ERROR({e})"))

    print(f"\n{'='*50}\n📋 일일 ETL 결과\n{'='*50}")
    failed = False
    for name, status in results:
        mark = "✅" if status == "OK" else "⏭️" if status == "SKIP" else "❌"
        if status not in ("OK", "SKIP"):
            failed = True
        print(f"  {mark} {name}: {status}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
