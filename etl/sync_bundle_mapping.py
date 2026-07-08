"""
bundle_mapping 동기화 스크립트
- order_items에서 신규 상품 감지
- 기존 시트 데이터를 학습해서 유사 상품 자동 매핑
- 모르는 항목은 노란색 빈 행으로 추가 (사용자가 직접 입력)
- 기존 행은 절대 수정하지 않음

주기적으로 또는 ETL 실행 후 실행하세요.
"""
import re
from difflib import SequenceMatcher
import openpyxl
from sheets import get_sheet

EXCEL_PATH = r"C:\Users\samsung-user\Downloads\클로드 번들 학습파일.xlsx"

COMPONENTS = ["에센셜", "어드밴스드", "기프트패키지", "미니어처(별반)", "스킨부스터", "스킨부스터7일", "스킨부스터5일", "쇼핑백", "마스크팩", "앰플", "선크림", "피세틴"]
HEADERS    = ["item_name", "item_option"] + COMPONENTS

YELLOW = {"backgroundColor": {"red": 1.0, "green": 0.95, "blue": 0.4}}


# ── 유틸 ──────────────────────────────────────────────────────────────────────

def normalize(s: str) -> str:
    s = s.strip().lower()
    s = s.replace("\n", " ").replace(" : ", " ").replace(": ", " ").replace("=", " ")
    return re.sub(r"\s+", " ", s).strip()

def similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()

def extract_qty(text: str) -> int | None:
    m = re.search(r"(\d+)\s*(?:개입|개|box|박스|팩|pack|ea|스틱|set)", text, re.IGNORECASE)
    return int(m.group(1)) if m else None

def extract_from_option(item_name: str, item_option: str) -> dict:
    opt_l  = item_option.lower()
    name_l = item_name.lower()

    # 마스크팩: 장/개입 = 낱장, 팩 = 4장
    m_ea  = re.search(r"(\d+)\s*(?:장|개입)", opt_l)
    m_pak = re.search(r"(\d+)\s*팩", opt_l) if ("마스크" in opt_l or "마스크" in name_l) else None
    if m_ea:
        return {"마스크팩": int(m_ea.group(1))}
    if m_pak:
        return {"마스크팩": int(m_pak.group(1)) * 4}

    if "피세틴" in opt_l:
        qty = extract_qty(item_option) or 1
        return {"피세틴": qty}

    if "uv healer" in name_l:
        m = re.search(r"(\d+)\s*set", opt_l)
        qty = int(m.group(1)) if m else 1
        return {"앰플": qty}

    if "protector" in name_l or "선크림" in name_l:
        return {"선크림": 1}

    if "7일" in opt_l or "7day" in opt_l:
        m = re.search(r"(\d+)\s*(?:box|박스|팩|pack)", opt_l, re.IGNORECASE)
        qty = int(m.group(1)) if m else 1
        return {"스킨부스터7일": qty}

    m = re.search(r"nmn\s*(\d+)\s*(?:box|박스)", opt_l, re.IGNORECASE)
    if m:
        return {"스킨부스터": int(m.group(1))}

    if "nmn" in name_l:
        m = re.search(r"(\d+)\s*(?:box|박스)", opt_l, re.IGNORECASE)
        if m:
            return {"스킨부스터": int(m.group(1))}

    for comp in COMPONENTS:
        if comp in opt_l:
            return {comp: 1}

    return {}


def best_match(item_name: str, item_option: str, candidates: list[dict], threshold: float = 0.8) -> dict:
    """candidates: [{"name": str, "option": str, "comps": dict}] 형태의 참조 데이터"""
    n = normalize(item_name)
    o = normalize(item_option)

    best_score = 0.0
    best_comps = {}

    for row in candidates:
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

    return best_comps if best_score >= threshold else {}


# ── 데이터 로더 ───────────────────────────────────────────────────────────────

def load_excel_data(path: str) -> list[dict]:
    import os
    if not os.path.exists(path):
        print(f"  (학습 엑셀 없음 — 시트 학습 데이터만 사용: {path})")
        return []
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h).strip() if h else "" for h in rows[0]]
    comp_indices = {c: header.index(c) for c in COMPONENTS if c in header}

    result = []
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
            if val and str(val).strip() not in ("", "None"):
                try:
                    comps[comp] = float(val)
                except (ValueError, TypeError):
                    pass
        result.append({"name": name, "option": option, "comps": comps})
    return result


def load_sheet_learned(sheet_records: list[dict]) -> list[dict]:
    """시트에서 구성품이 하나라도 입력된 행 = 학습 데이터"""
    learned = []
    for r in sheet_records:
        comps = {c: float(r[c]) for c in COMPONENTS if r.get(c) not in ("", None)}
        if comps:
            learned.append({
                "name":   str(r.get("item_name", "")),
                "option": str(r.get("item_option", "")),
                "comps":  comps,
            })
    return learned


# ── 메인 ─────────────────────────────────────────────────────────────────────

def run():
    # 1. 현재 bundle_mapping 시트 읽기
    print("[1/4] bundle_mapping 시트 읽는 중...")
    bm_sheet = get_sheet("bundle_mapping")
    existing_records = bm_sheet.get_all_records()

    existing_keys = {
        (str(r.get("item_name", "")).strip(), str(r.get("item_option", "")).strip())
        for r in existing_records
    }
    learned = load_sheet_learned(existing_records)
    print(f"  기존 {len(existing_keys)}개 항목, 학습 데이터 {len(learned)}개")

    # 2. order_items에서 신규 항목 감지
    print("[2/4] order_items에서 신규 항목 감지 중...")
    items_sheet = get_sheet("order_items")
    all_items = items_sheet.get_all_records()

    new_items = {}
    for r in all_items:
        name   = str(r.get("item_name", "")).strip()
        option = str(r.get("item_option", "")).strip()
        key    = (name, option)
        if name and key not in existing_keys and key not in new_items:
            new_items[key] = {"item_name": name, "item_option": option}

    if not new_items:
        print("  신규 항목 없음. 완료!")
        return

    print(f"  신규 항목 {len(new_items)}개 발견")

    # 3. 엑셀 데이터 로드
    print("[3/4] 엑셀 + 학습 데이터로 매핑 중...")
    excel_data = load_excel_data(EXCEL_PATH)

    # 4. 신규 항목 매핑 후 시트 추가
    print("[4/4] 시트에 추가 중...")
    new_rows     = []
    unmatched    = []
    row_offset   = len(existing_records) + 2  # 헤더(1) + 기존행 다음

    for (name, option), s in sorted(new_items.items()):
        # 매핑 우선순위: 패턴 추출 → 엑셀 → 시트 학습 데이터
        comps = (
            extract_from_option(name, option)
            or best_match(name, option, excel_data, threshold=0.8)
            or best_match(name, option, learned, threshold=0.85)
        )
        row = [name, option] + [comps.get(c, "") for c in COMPONENTS]
        new_rows.append((row, bool(comps)))

    if new_rows:
        bm_sheet.append_rows([r for r, _ in new_rows], value_input_option="USER_ENTERED")

        # 미매핑 행 노란색
        for i, (_, matched) in enumerate(new_rows):
            if not matched:
                row_num = row_offset + i
                bm_sheet.format(f"A{row_num}:Z{row_num}", YELLOW)
                unmatched.append(new_rows[i][0][0] + " / " + new_rows[i][0][1])

    matched_count = sum(1 for _, m in new_rows if m)
    print(f"\n  추가 완료: {matched_count}개 자동 매핑 / {len(new_rows) - matched_count}개 노란색 표시")

    if unmatched:
        print(f"\n  ⚠️  Sheets에서 직접 입력이 필요한 항목:")
        for u in unmatched:
            print(f"  - {u}")

    print("\n✅ 동기화 완료!")


if __name__ == "__main__":
    run()
