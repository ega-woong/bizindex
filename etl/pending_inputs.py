"""
입력 대기 항목 스캔 — 매일 슬랙 보고용
- rs_rules: 요율이 비어 있는 파트너
- bundle_mapping: 구성품이 전부 빈 행 ('선택 안함' 옵션 제외)
출력은 스케줄 세션이 슬랙 보고의 '📝 입력 대기' 섹션에 그대로 활용
"""
import sys
import io
from sheets import get_sheet

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def scan():
    pending_rs = []
    for r in get_sheet("rs_rules").get_all_records():
        partner = str(r.get("partner_name", "")).strip()
        rate = str(r.get("rs_rate", "")).strip()
        if partner and not rate:
            pending_rs.append(partner)

    pending_bundle = []
    values = get_sheet("bundle_mapping").get_all_values()
    for r in values[1:]:
        if not r or not r[0]:
            continue
        opt = r[1] if len(r) > 1 else ""
        if "선택 안함" in opt or "선택안함" in opt:
            continue
        if not any(v for v in r[2:]):
            pending_bundle.append((r[0], opt))

    return pending_rs, pending_bundle


if __name__ == "__main__":
    rs, bundle = scan()
    if not rs and not bundle:
        print("PENDING: NONE")
        sys.exit(0)

    print("PENDING: YES")
    if rs:
        print(f"\n[RS 요율 미입력 파트너 {len(rs)}건] — rs_rules 시트 rs_rate 열")
        for p in rs:
            print(f"  - {p}: 요율 몇 %인가요?")
    if bundle:
        print(f"\n[구성품 미입력 상품 {len(bundle)}건] — bundle_mapping 시트 (노란색 행)")
        for name, opt in bundle:
            print(f"  - {name}" + (f" | {opt}" if opt else ""))
        print("  → 각 행의 구성품(스킨부스터/마스크팩/에센셜 등)과 수량을 알려주세요")
    print("\n※ 슬랙에서 이 메시지에 답장하면 다음날 아침 자동 반영됩니다. 시트 직접 수정도 가능.")
