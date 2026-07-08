# EGA 대시보드 프로젝트 컨텍스트

## 프로젝트 개요

### 목적
EGA 브랜드의 멀티채널 매출 통합 대시보드. 채널별·상품별 매출 실적과 수익성 지표를 경영진 및 전사에 공유하기 위한 웹앱.

### 담당자
- **프로젝트 오너**: EGA 브랜드 기획 총괄 이사
- **공유 대상**: 경영진, 전사

---

## 대시보드 뷰 구성

### 1. 채널별 매출 뷰
| 지표 | 설명 |
|---|---|
| 매출액 | 순매출 (주문 - 취소/환불) |
| 실매출액 | 매출액 ÷ 1.1 (부가세 10% 제외) |
| 매출총이익 | 실매출액 - 매출원가 |
| 공헌이익 | 매출총이익 - 물류비 - 광고비 |
| 채널 믹스 | 채널별 매출 비중 (%) |
| MoM | 전월 대비 성장률 |
| YoY | 전년 동기 대비 성장률 |

### 2. 상품별 실적 뷰
| 지표 | 설명 |
|---|---|
| 매출액 / 실매출액 | 상품 단위 집계 |
| 매출총이익 / 공헌이익 | 상품별 원가 적용 |
| 판매 수량 | 주문건수 (net, 취소 반영) |
| 실제 제품 수량 | bundle_mapping 적용한 구성 제품별 수량 |

### 3. 고객 분석 뷰 (회원 기준)
| 지표 | 설명 |
|---|---|
| 신규 구매자 | 해당 기간 첫 구매 member_id |
| 재구매자 | 누적 데이터 기준 이전 구매 이력 있는 member_id |
| 비회원 구매 | member_id 없는 건 별도 집계 (신규/재구매 구분 불가) |

> **검토 결과**: Cafe24 API는 member_id를 제공하므로 회원 구매자는 누적 orders 데이터 기준으로 신규/재구매 구분 가능. 비회원은 불가.

---

## KPI 계산 공식

```
실결제금액 = order_amount + shipping_amount - discount_amount - coupon_amount - point_amount
순매출     = order 합계 - cancel 합계
실매출액   = 순매출 ÷ 1.1  (부가세 10% 제외)
매출원가   = Σ (SKU별 원가 × 판매 수량)  ← bundle_mapping 적용 후 구성 제품 기준
매출총이익 = 실매출액 - 매출원가
공헌이익   = 매출총이익 - 물류비 - 광고비
```

### 주문자수 / 주문건수 계산
- `order_items` 기준, origin_id별 net 수량 계산
- net > 0인 origin_id 수 = 주문자수
- net 수량 합계 = 주문건수
- 부분취소: 취소된 item만 제외, 나머지 유지

---

## 비용 데이터 설계

### 원가 (`product_costs` 시트)
사용자가 직접 입력. SKU별 단위 원가.

| 컬럼 | 설명 |
|---|---|
| SKU | 상품 코드 |
| cost | 원가 금액 |
| currency | `KRW` 또는 `USD` |
| effective_date | 적용 시작일 (원가 변경 이력 관리) |

- `currency = USD`인 SKU는 환율을 적용해 KRW로 환산하여 계산
- 원가는 bundle_mapping의 구성 제품(component) 단위로 입력

### 물류비 (`logistics_cost` 시트)
채널별·기간별 단가를 사용자가 입력.

| 컬럼 | 설명 |
|---|---|
| shop | 채널명 (cafe24, smartstore 등) |
| year_month | 적용 월 (YYYY-MM) |
| cost_per_order | 주문건당 물류비 (KRW) |

> 주문건수 × cost_per_order = 해당 채널 물류비

### 광고비 (`ad_cost` 시트)
채널별·월별 광고비를 사용자가 입력.

| 컬럼 | 설명 |
|---|---|
| shop | 채널명 |
| year_month | 집행 월 (YYYY-MM) |
| ad_spend | 광고비 합계 (KRW) |
| memo | 비고 (매체명 등) |

---

## 환율 처리

- USD 원가가 있는 SKU는 KRW 환산 필요
- ETL 실행 시 외부 API로 당일 USD/KRW 환율을 가져와 `exchange_rates` 시트에 저장
- 원가 계산 시 해당 날짜(또는 해당 월 평균)의 환율 적용
- **환율 API 후보**: 한국수출입은행 Open API (무료, 공식), ExchangeRate-API (무료 tier)

### `exchange_rates` 시트 구조
| 컬럼 | 설명 |
|---|---|
| date | 날짜 (YYYY-MM-DD) |
| USD_KRW | USD → KRW 환율 |

---

## 채널 구분

| 그룹 | 채널 | 수집 방식 |
|---|---|---|
| 그룹A | cafe24 | API 자동 (구현 완료) |
| 그룹A | smartstore | API 자동 (미구현) |
| 그룹A | kakao | API 자동 (미구현) |
| 그룹A | coupang | API 자동 (미구현) |
| 그룹B | 외부공구 | 수기 입력 |
| 그룹B | 기타매출 | 수기 입력 |

---

## Google Sheets 구조

Sheets ID: `1I6tBAxgxn0BvUv3Wp9Hwups1zpAoTDP82ZAqcsvA-WQ`

| 탭 이름 | 설명 | 상태 |
|---|---|---|
| orders | 주문 단위 데이터 | 운영 중 |
| order_items | 상품 단위 데이터 | 운영 중 |
| manual_sales | 그룹B 수기 입력 | 운영 중 |
| products | SKU 매핑 테이블 | 운영 중 |
| bundle_mapping | 세트상품 구성 매핑 | **구현 예정** |
| product_costs | SKU별 원가 입력 | **구현 예정** |
| logistics_cost | 채널별 물류비 입력 | **구현 예정** |
| ad_cost | 채널별 광고비 입력 | **구현 예정** |
| exchange_rates | USD/KRW 환율 이력 | **구현 예정** |

### orders 탭 컬럼
`origin_id, date, shop, status(order/cancel), order_count, order_amount, discount_amount, coupon_amount, point_amount, shipping_amount, member_id, member_email, member_name, member_phone, member_type`

### order_items 탭 컬럼
`origin_id, origin_item_id, date, shop, status(order/cancel), SKU, item_name, item_option, category1, category2, combined_name, item_business_type, order_count, order_amount, discount_amount, coupon_amount, member_id, member_name, member_phone, member_type`

---

## bundle_mapping 설계

EGA 제품은 세트 상품이 많음. 실제 구성 제품별 판매 수량 파악이 필요.

### `bundle_mapping` 시트 구조
| SKU | component_name | qty_per_unit |
|---|---|---|
| MASK-3P | NMN 마스크팩 | 12 |
| HAND-SET-01 | 에센셜 핸드크림 | 1 |
| HAND-SET-01 | 어드벤스드 핸드크림 | 1 |

- bundle_mapping에 있는 SKU → 구성 제품으로 분해
- bundle_mapping에 없는 SKU → 1:1 패스스루 (자기 자신)
- 원가도 bundle_mapping의 component 단위로 입력

---

## 기술 스택

| 레이어 | 기술 | 배포 |
|---|---|---|
| ETL | Python (`etl/` 폴더) | 로컬 실행 (추후 스케줄링) |
| 스토리지 | Google Sheets | - |
| 백엔드 | FastAPI (`backend/` 폴더) | Render (예정) |
| 프론트엔드 | React + Vite + Recharts (`frontend/` 폴더) | Vercel (예정) |

---

## Cafe24 설정

- Mall ID: `ega4828`
- Client ID: `rBlq8I7HMBIkqyjsfgVARG`
- Redirect URI: `https://webhook.site/7cb3d540-0eb8-4ec2-a593-683d6de31f8d` (인증용 임시)
- ETL 실행: `cd etl && python cafe24.py` (최근 30일 수집)

---

## 폴더 구조

```
ega dashboard/
├── etl/
│   ├── config.py           # 설정값 (API keys, Sheets ID 등)
│   ├── cafe24.py           # Cafe24 ETL (완성)
│   ├── cafe24_auth.py      # Cafe24 최초 인증 스크립트
│   ├── sheets.py           # Google Sheets write 유틸
│   ├── cafe24_token.json   # Cafe24 refresh_token 저장
│   ├── service_account.json
│   └── requirements.txt
├── backend/
│   ├── main.py             # FastAPI (완성)
│   ├── service_account.json
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.jsx         # 메인 대시보드 (완성)
│   │   ├── main.jsx
│   │   └── index.css
│   ├── index.html
│   ├── package.json
│   └── vite.config.js
└── CONTEXT.md
```

---

## 로컬 실행 방법

```bash
# 백엔드
cd "ega dashboard/backend"
python -m uvicorn main:app --reload

# 프론트엔드 (새 터미널)
cd "ega dashboard/frontend"
npm run dev
# → http://localhost:5173
```

---

## 작업 현황

### 완료
- [x] Cafe24 ETL (orders, order_items → Google Sheets)
- [x] FastAPI 백엔드 (기본 KPI 엔드포인트)
- [x] React 프론트엔드 (채널별 KPI 대시보드)

### 진행 예정 (우선순위 순)
1. **비용 Sheets 탭 생성** — `product_costs`, `logistics_cost`, `ad_cost`, `exchange_rates`
2. **환율 ETL** — 한국수출입은행 API로 USD/KRW 일별 수집
3. **bundle_mapping 구현** — SKU 목록 추출 → 백엔드 적용 → 프론트 "실제 제품 수량" 뷰
4. **수익성 지표 백엔드** — 매출총이익, 공헌이익 계산 엔드포인트
5. **프론트엔드 확장** — MoM/YoY, 채널 믹스, 상품별 수익성, 고객 분석 뷰
6. **그룹A 추가 채널** — smartstore, kakao, coupang ETL
