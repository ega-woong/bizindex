"""
bundle_mapping 시트 완전 초기화 후 재작성
1. order_items 시트에서 고유 SKU + item_name + item_option 추출
2. 엑셀 학습 파일에서 구성품 수량 읽기
3. 매칭해서 bundle_mapping 시트에 저장
"""
import re
import openpyxl
from sheets import get_sheet

EXCEL_PATH = r"C:\Users\samsung-user\Downloads\클로드 번들 학습파일.xlsx"

COMPONENTS = ["에센셜", "어드밴스드", "기프트패키지", "미니어처(별반)", "스킨부스터", "스킨부스터7일", "스킨부스터5일", "쇼핑백", "마스크팩", "앰플", "선크림", "피세틴"]
HEADERS = ["item_name", "item_option"] + COMPONENTS


def load_excel_mapping(path: str) -> list[dict]:
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h).strip() if h else "" for h in rows[0]]
    comp_indices = {comp: header.index(comp) for comp in COMPONENTS if comp in header}

    mapping = []
    for row in rows[1:]:
        if not any(row):
            continue
        name   = str(row[0]).strip() if row[0] else ""
        option = str(row[1]).strip() if row[1] else ""
        if not name:
            continue
        comps = {}
        for comp, idx in comp_indices.items():
            val = row[idx] if idx < len(row) else None
            if val is not None and str(val).strip() not in ("", "None"):
                try:
                    comps[comp] = float(val)
                except (ValueError, TypeError):
                    pass
        mapping.append({"name": name, "option": option, "comps": comps})
    return mapping


def extract_qty(text: str) -> int | None:
    """텍스트에서 숫자 추출 (3개, 6개, 3Box, 12팩 등)"""
    m = re.search(r'(\d+)\s*(?:개|box|팩|pack|ea|스틱)', text, re.IGNORECASE)
    return int(m.group(1)) if m else None

def extract_from_option(item_name: str, item_option: str) -> dict:
    """옵션명 패턴으로 구성품 수량 직접 추출"""
    opt_l  = item_option.lower()
    name_l = item_name.lower()

    # 마스크팩: 장/개/개입 = 낱장, 팩 = 4장
    m_ea  = re.search(r'(\d+)\s*(?:장|개입)', opt_l)
    m_pak = re.search(r'(\d+)\s*팩', opt_l) if ("마스크" in opt_l or "마스크" in name_l) else None
    if m_ea:
        return {"마스크팩": int(m_ea.group(1))}
    if m_pak:
        return {"마스크팩": int(m_pak.group(1)) * 4}

    # 피세틴 옵션 (피세틴 스틱팩 N개)
    if "피세틴" in opt_l:
        qty = extract_qty(item_option) or 1
        return {"피세틴": qty}

    # 상품명에 FISETIN/피세틴이 있고 옵션에 NMN N박스/Box → 스킨부스터
    is_fisetin_product = "fisetin" in name_l or "피세틴" in name_l
    # NMN 7일팩 → 스킨부스터7일
    if "7일" in opt_l or "7day" in opt_l:
        m = re.search(r'(\d+)\s*(?:box|박스|팩|pack)', opt_l, re.IGNORECASE)
        qty = int(m.group(1)) if m else 1
        return {"스킨부스터7일": qty}

    m = re.search(r'nmn\s*(\d+)\s*(?:box|박스)', opt_l, re.IGNORECASE)
    if m:
        return {"스킨부스터": int(m.group(1))}

    # 순수 NMN 제품 옵션에서 N Box/박스
    if "nmn" in name_l:
        m = re.search(r'(\d+)\s*(?:box|박스)', opt_l, re.IGNORECASE)
        if m:
            return {"스킨부스터": int(m.group(1))}

    # 옵션에 컴포넌트 이름이 직접 포함된 경우 (단품, 수량=1)
    # 예: "에센셜 핸드크림(실내)" → 에센셜=1
    for comp in COMPONENTS:
        if comp in opt_l:
            return {comp: 1}

    return {}


def normalize(s: str) -> str:
    s = s.strip().lower()
    s = s.replace("\n", " ")
    # 옵션 구분자 통일: "=" ":" 앞뒤 공백 제거 후 공백으로 대체
    s = s.replace(" : ", " ").replace(": ", " ").replace(" :", " ").replace("=", " ")
    s = s.replace("  ", " ").strip()
    return s


from difflib import SequenceMatcher

def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()

def find_match(item_name: str, item_option: str, excel_data: list[dict]) -> dict:
    n = normalize(item_name)
    o = normalize(item_option)

    # 옵션명에서 수량 직접 추출
    extracted = extract_from_option(item_name, item_option)
    if extracted:
        return extracted

    # 앰플 (UV Healer, 앰플 포함 옵션)
    if "uv healer" in n:
        m = re.search(r'(\d+)\s*set', item_option.lower())
        qty = int(m.group(1)) if m else 1
        return {"앰플": qty}

    # 선크림 단품
    if "protector" in n or "선크림" in n:
        return {"선크림": 1}

    best_score = 0.0
    best_comps = {}

    for row in excel_data:
        en = normalize(row["name"])
        eo = normalize(row["option"])

        name_score   = similarity(n, en)
        option_score = similarity(o, eo) if (o or eo) else 1.0

        if (o == "") != (eo == ""):
            option_score *= 0.3

        score = name_score * 0.6 + option_score * 0.4

        if score > best_score:
            best_score = score
            best_comps = row["comps"]

    # 유사도 0.8 미만이면 미매핑 (노란색 표시 대상)
    if best_score < 0.8:
        return {}

    return best_comps


def run():
    # 1. order_items에서 고유 SKU 목록 추출
    print("[1/3] order_items 시트에서 SKU 목록 읽는 중...")
    items_sheet = get_sheet("order_items")
    records = items_sheet.get_all_records()

    seen = {}
    for r in records:
        name   = str(r.get("item_name", "")).strip()
        option = str(r.get("item_option", "")).strip()
        if not name:
            continue
        key = (name, option)
        if key not in seen:
            seen[key] = {"item_name": name, "item_option": option}

    skus = sorted(seen.values(), key=lambda x: x["item_name"])
    print(f"  고유 SKU {len(skus)}개 발견")

    # 2. 엑셀 파일에서 구성품 매핑 읽기
    print("[2/3] 엑셀 학습 파일 읽는 중...")
    excel_data = load_excel_mapping(EXCEL_PATH)
    print(f"  엑셀 데이터 {len(excel_data)}행 로드 완료")

    # 3. bundle_mapping 시트 완전 초기화 후 재작성
    print("[3/3] bundle_mapping 시트 재작성 중...")
    bm_sheet = get_sheet("bundle_mapping")
    bm_sheet.clear()

    matched        = 0
    unmatched_rows = []  # (row_index, label)
    new_rows       = [HEADERS]

    for s in skus:
        comps = find_match(s["item_name"], s["item_option"], excel_data)
        row = [s["item_name"], s["item_option"]] + [comps.get(c, "") for c in COMPONENTS]
        new_rows.append(row)
        if comps:
            matched += 1
        else:
            unmatched_rows.append((len(new_rows), f"{s['item_name']} / {s['item_option'] or '(옵션 없음)'}"))

    bm_sheet.update("A1", new_rows, value_input_option="USER_ENTERED")
    bm_sheet.format("A1:Z1", {
        "textFormat": {"bold": True},
        "backgroundColor": {"red": 0.9, "green": 0.93, "blue": 1.0},
    })

    # 미매핑 행 노란색 하이라이트
    yellow = {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}}
    for row_num, _ in unmatched_rows:
        bm_sheet.format(f"A{row_num}:Z{row_num}", yellow)

    print(f"\n  매핑 완료: {matched}개 / 전체 {len(skus)}개")

    if unmatched_rows:
        print(f"\n  ⚠️  노란색으로 표시된 {len(unmatched_rows)}개 항목을 Sheets에서 직접 입력해주세요:")
        for _, label in unmatched_rows:
            print(f"  - {label}")

    print("\n✅ 완료! Google Sheets bundle_mapping 탭을 확인하세요.")


if __name__ == "__main__":
    run()
