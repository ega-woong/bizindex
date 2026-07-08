"""
Analytics 과거 데이터 일별 백필
사용법:
  python backfill_analytics.py 2026-01-01 2026-07-05   # 지정 기간 (일별)
  python backfill_analytics.py                          # 올해 1월 1일~어제
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

from datetime import datetime, timedelta
from cafe24_analytics import run, get_token

if __name__ == "__main__":
    if len(sys.argv) == 3:
        start = datetime.strptime(sys.argv[1], "%Y-%m-%d")
        end   = datetime.strptime(sys.argv[2], "%Y-%m-%d")
    else:
        start = datetime(datetime.now().year, 1, 1)
        end   = datetime.now() - timedelta(days=1)

    total = (end - start).days + 1
    print(f"백필 범위: {start.strftime('%Y-%m-%d')} ~ {end.strftime('%Y-%m-%d')} ({total}일)\n")

    print("[1/2] CAFE24 로그인 및 JWT 취득...")
    get_token()

    print(f"\n[2/2] 일별 데이터 수집 시작\n")
    cur = start
    i = 0
    while cur <= end:
        i += 1
        d = cur.strftime("%Y-%m-%d")
        print(f"  [{i}/{total}] ", end="")
        try:
            run(d, d)
        except Exception as ex:
            print(f"  오류: {ex}")
        cur += timedelta(days=1)

    print("\n백필 완료!")
