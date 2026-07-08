import { useState, useEffect, useRef } from 'react'
import {
  ComposedChart, Area, Line, BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid, Legend,
} from 'recharts'

// 프로덕션에서는 서브패스(예: /ega-woong/bizindex/) 아래에 배포되므로 현재 경로를 API 베이스로 사용
const API = import.meta.env.VITE_API_URL
  || (import.meta.env.DEV ? '' : window.location.pathname.replace(/\/(index\.html)?$/, ''))

/* ── 인증 ── */
const TOKEN_KEY = 'bi_token'
const getToken   = () => localStorage.getItem(TOKEN_KEY)
const saveToken  = (t) => localStorage.setItem(TOKEN_KEY, t)
const clearToken = () => localStorage.removeItem(TOKEN_KEY)

/* 인증 헤더를 붙이는 fetch 래퍼. 401이면 토큰 폐기 후 로그인 화면으로 */
const api = (url, opts = {}) => {
  const t = getToken()
  return fetch(url, {
    ...opts,
    headers: {
      ...(opts.headers || {}),
      ...(t ? { Authorization: `Bearer ${t}` } : {}),
    },
  }).then(r => {
    if (r.status === 401) { clearToken(); window.location.reload() }
    return r
  })
}

const ROLE_LABELS = { master: '마스터', admin: '관리자', member: '팀원' }

/* ── 상수 ── */
const CHANNEL_COLORS = {
  cafe24:     '#5b8cff',
  smartstore: '#34d399',
  kakao:      '#fbbf24',
  coupang:    '#f87171',
  '외부공구':  '#b65cff',
  '기타매출':  '#6b7280',
}
const CHANNEL_LABELS = {
  cafe24:     'CAFE24 (자사몰)',
  smartstore: '스마트스토어',
  kakao:      '카카오',
  coupang:    '쿠팡',
}
const channelColor = (shop) => CHANNEL_COLORS[shop] || '#6b7280'
const channelLabel = (shop) => CHANNEL_LABELS[shop] || shop

const COMP_COLORS = ['#5b8cff', '#7c5cff', '#b65cff', '#ff7ac0', '#34d399', '#fbbf24', '#38bdf8', '#f87171']
const AD_COLORS = {
  '메타_자사몰':     '#5b8cff',
  '메타_올리브영':   '#7c5cff',
  '카카오':          '#fbbf24',
  'CRM':             '#34d399',
  '콘텐츠비':        '#ff7ac0',
  '네이버_파워링크': '#38bdf8',
  '네이버_브랜드검색': '#0ea5e9',
  '네이버_리워드랭킹': '#818cf8',
  '쿠팡':            '#f87171',
  '구글':            '#fb923c',
}
const adColor = (p, i) => AD_COLORS[p] || COMP_COLORS[i % COMP_COLORS.length]

/* ── 포맷 ── */
const won = (n) => '₩' + Math.round(n || 0).toLocaleString('ko-KR')
const wonShort = (n) => {
  const v = Math.round(n || 0)
  const abs = Math.abs(v)
  if (abs >= 1e8) return (v / 1e8).toFixed(2) + '억'
  if (abs >= 1e4) return Math.round(v / 1e4).toLocaleString() + '만'
  return v.toLocaleString()
}
const num = (n) => Math.round(n || 0).toLocaleString('ko-KR')

/* 로컬 타임존 기준 YYYY-MM-DD (toISOString은 UTC라 하루 밀림) */
const fmtDate = (d) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

/* 전기간 대비 델타 */
function delta(cur, prev) {
  if (prev == null || !isFinite(prev) || prev === 0) return null
  return (cur - prev) / Math.abs(prev)
}
function DeltaLine({ d, invert, cmp = 'MoM' }) {
  if (d == null) return <div className="d">&nbsp;</div>
  const up = d >= 0
  const good = invert ? !up : up
  const abs = Math.abs(d) * 100
  const pct = abs > 999 ? '999%+' : abs.toFixed(1) + '%'
  return (
    <div className="d">
      <span style={{ color: 'var(--dim)', marginRight: 5 }}>{cmp}</span>
      <span className={good ? 'up' : 'down'} style={{ fontWeight: 600 }}>
        {up ? '▲' : '▼'} {pct}
      </span>
    </div>
  )
}

/* ── 공용 컴포넌트 ── */
function Kpi({ label, value, sub, color, d, invert, cmp }) {
  return (
    <div className="kpi">
      <div className="k">{label}</div>
      <div className="v" style={color ? { color } : undefined}>{value}</div>
      {d !== undefined ? <DeltaLine d={d} invert={invert} cmp={cmp} /> : sub ? <div className="d">{sub}</div> : <div className="d">&nbsp;</div>}
    </div>
  )
}

function Th({ label, k, sort, onSort, align }) {
  const sortable = !!k && !!onSort
  const sorted = sort && sort.key === k
  return (
    <th
      className={`${sortable ? 'sortable' : ''} ${sorted ? 'sorted' : ''} ${sorted && sort.dir === 'asc' ? 'asc' : ''}`}
      style={align ? { textAlign: align } : undefined}
      onClick={sortable ? () => onSort(k) : undefined}
    >
      {label}
    </th>
  )
}

function DarkTooltip({ active, payload, label, formatter }) {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: 'var(--panel2)', border: '1px solid var(--line)', borderRadius: 10,
      padding: '8px 14px', fontSize: 12, color: 'var(--text)',
      boxShadow: '0 8px 24px rgba(0,0,0,.4)',
    }}>
      <div style={{ color: 'var(--muted)', marginBottom: 4 }}>{label}</div>
      {payload.map((p, i) => (
        <div key={i} style={{ color: p.stroke || p.fill || 'var(--brand)', fontWeight: 600 }}>
          {p.name}: {formatter ? formatter(p.value) : won(p.value)}
        </div>
      ))}
    </div>
  )
}

/* ── 기간 선택 ──
   이번 달 = 당월 1일 ~ 어제.
   단, 오전 7시 전에는 어제 데이터가 아직 수집 전(06시 ETL)이므로 그저께까지.
   예) 7/8 07시 전 → 7/1~7/6 · 7/8 07시 후 → 7/1~7/7 */
const dataEndDate = () => {
  const now = new Date()
  const daysBack = now.getHours() < 7 ? 2 : 1
  return new Date(now.getTime() - daysBack * 86400000)
}

const thisMonthRange = () => {
  const end = dataEndDate()
  return [fmtDate(new Date(end.getFullYear(), end.getMonth(), 1)), fmtDate(end)]
}

const PRESETS = [
  { key: 'thisMonth', label: '이번 달', fn: thisMonthRange },
  { key: 'lastMonth', label: '지난 달', fn: () => {
    const n = new Date()
    return [fmtDate(new Date(n.getFullYear(), n.getMonth() - 1, 1)),
            fmtDate(new Date(n.getFullYear(), n.getMonth(), 0))]
  }},
  { key: 'd7',  label: '최근 7일',  fn: () => {
    const e = dataEndDate()
    return [fmtDate(new Date(e.getTime() - 6 * 86400000)), fmtDate(e)]
  }},
  { key: 'd30', label: '최근 30일', fn: () => {
    const e = dataEndDate()
    return [fmtDate(new Date(e.getTime() - 29 * 86400000)), fmtDate(e)]
  }},
]

function Controls({ start, end, preset, onPreset, onChange, onSearch }) {
  return (
    <div className="controls">
      <span className="lab">기간</span>
      {PRESETS.map(p => (
        <button key={p.key} className={`pbtn ${preset === p.key ? 'on' : ''}`}
          onClick={() => onPreset(p)}>
          {p.label}
        </button>
      ))}
      <span className="pdiv" />
      <input type="date" value={start} onChange={e => onChange(e.target.value, end)} />
      <span style={{ color: 'var(--dim)', fontSize: 13 }}>~</span>
      <input type="date" value={end} onChange={e => onChange(start, e.target.value)} />
      <button className="gobtn" onClick={onSearch}>조회</button>
    </div>
  )
}

/* ── 비용 구조 워터폴 ── */
function CostWaterfall({ s }) {
  const rows = [
    { label: '실매출액',    val: s.real_revenue,        color: 'var(--brand)',  base: true },
    { label: '매출원가',    val: -s.total_cogs,         color: '#f87171' },
    { label: '매출총이익',  val: s.gross_profit,        color: '#38bdf8',       base: true },
    { label: '물류비',      val: -s.total_logistics,    color: '#fb923c' },
    { label: '광고비',      val: -s.total_ad_spend,     color: '#fbbf24' },
    { label: 'RS 비용',     val: -s.total_rs_cost,      color: '#b65cff' },
    { label: '공헌이익',    val: s.contribution_margin, color: 'var(--good)',   base: true },
  ]
  const max = Math.max(...rows.map(r => Math.abs(r.val || 0)), 1)
  let cursor = 0
  const bars = rows.map(r => {
    const v = r.val || 0
    if (r.base) { cursor = v; return { ...r, left: 0, width: Math.abs(v) } }
    const start = cursor + v
    const bar = { ...r, left: Math.max(Math.min(start, cursor), 0), width: Math.abs(v) }
    cursor = start
    return bar
  })
  return (
    <div>
      {bars.map((r, i) => (
        <div className="wf-row" key={i}>
          <div className="wf-label">{r.label}</div>
          <div className="wf-track">
            <div className="wf-bar" style={{
              left: `${(r.left / max) * 100}%`,
              width: `${Math.max((r.width / max) * 100, 0.5)}%`,
              background: r.color,
              opacity: r.base ? 1 : 0.75,
            }} />
          </div>
          <div className="wf-val" style={{ color: r.base ? r.color : 'var(--muted)' }}>
            {r.base ? won(r.val) : '− ' + won(Math.abs(r.val))}
          </div>
        </div>
      ))}
      <div className="leak">
        실매출 대비 공헌이익률{' '}
        <b className="ok">{s.real_revenue ? ((s.contribution_margin / s.real_revenue) * 100).toFixed(1) : 0}%</b>
        {' '}· 광고비 비중 {s.real_revenue ? ((s.total_ad_spend / s.real_revenue) * 100).toFixed(1) : 0}%
        {' '}· 원가율 {s.real_revenue ? ((s.total_cogs / s.real_revenue) * 100).toFixed(1) : 0}%
      </div>
    </div>
  )
}

/* ── Analytics 퍼널 ── */
function AnalyticsFunnel({ items }) {
  const stages = [
    { key: 'exposure_count', name: '노출',     color: '#5b8cff' },
    { key: 'cart_count',     name: '장바구니', color: '#b65cff' },
    { key: 'order_count',    name: '구매',     color: '#34d399' },
  ]
  const vals = stages.map(s => items.reduce((sum, r) => sum + (r[s.key] || 0), 0))
  const max = vals[0] || 1
  const H = 140
  return (
    <div className="hfunnel">
      {stages.map((s, i) => {
        const v = vals[i]
        const dropRate = i === 0 ? null : 1 - (vals[i - 1] ? v / vals[i - 1] : 0)
        const cls = dropRate == null ? '' : dropRate >= 0.97 ? 'bad' : dropRate >= 0.9 ? 'warn' : 'good'
        return (
          <div className="hcol" key={s.key}>
            <div className="hdrop">
              {i === 0
                ? <span className="tag">시작</span>
                : <span className={`drop ${cls}`}>▼ {(dropRate * 100).toFixed(1)}%</span>}
            </div>
            <div className="htrack">
              <div className="hbar" style={{ height: Math.max((v / max) * H, 6), background: s.color }} />
            </div>
            <div className="hlabel">
              <div className="n">{num(v)}</div>
              <div className="nm">{s.name}</div>
              <div className="reach">도달 {max ? ((v / max) * 100).toFixed(2) : 0}%</div>
            </div>
          </div>
        )
      })}
    </div>
  )
}

/* ══════════════════════════════════════════════
   기준 가이드 — 지표 정의/계산 기준 (실제 파이프라인 로직과 동일하게 유지할 것)
══════════════════════════════════════════════ */
const GUIDE = [
  {
    title: '매출 지표',
    items: [
      ['총 매출액', <>상품금액 + 배송비 − 할인 − 쿠폰 − 포인트. <b>구매자 실결제 금액</b> 기준이며, 취소/환불 건은 <b>취소 완료일</b>에 마이너스로 반영됩니다 (순매출).</>],
      ['실 매출액', <>총 매출액 ÷ 1.1 — <b>부가세(10%) 제외</b> 금액.</>],
      ['매출 인식 시점', <><b>결제일 기준</b>. 주문일이 아닌 결제 완료 시점의 날짜로 집계됩니다.</>],
      ['채널 기준', <>CAFE24(자사몰)는 카페24 주문 API, 스마트스토어는 네이버 커머스API에서 수집. 두 채널 모두 동일하게 <b>구매자 실결제 + 배송비 포함</b> 기준으로 통일되어 있습니다.</>],
    ],
  },
  {
    title: '수익성 지표',
    items: [
      ['매출원가 (COGS)', <>판매 상품을 <b>구성품 단위로 분해</b>(번들 매핑)한 뒤, 구성품별 단위 원가 × 수량 합산. USD 원가는 환율(매일 수집)을 적용해 원화 환산합니다.</>],
      ['매출총이익', <><code>실매출액 − 매출원가</code></>],
      ['물류비', <>주문 1건당 1회 계산. 해외 배송 상품은 6개당 1박스 기준 <b>박스당 $9 × 환율</b>, 국내 상품은 <b>기본 3,000원 + 추가 수량당 100원</b>. 취소된 주문은 제외.</>],
      ['광고비', <>ad_cost 시트의 일별 집행액 합산. <b>채널 귀속은 ad_channel_map 매핑 기준</b> — 메타_자사몰·카카오·CRM·콘텐츠비·구글·기타·네이버 파워링크·브랜드검색 → 자사몰 / 리워드랭킹 → 스마트스토어 / 쿠팡 → 쿠팡 / 메타_올리브영 → 올리브영.</>],
      ['RS 비용', <>공동구매 파트너 상품의 <b>실매출 × 파트너별 요율</b> (상품명에 파트너명 포함 여부로 판별).</>],
      ['공헌이익', <><code>매출총이익 − 물류비 − 광고비 − RS비용</code>. 채널별 수익성 표의 공헌이익도 동일 계산 (채널 귀속 광고비 차감).</>],
    ],
  },
  {
    title: '주문 지표',
    items: [
      ['주문건수', <>고유 주문번호 기준. <b>부분취소 반영 후 순수량이 0보다 큰 주문</b>만 카운트합니다.</>],
      ['주문자수', <>회원은 <b>고유 회원ID 기준(중복 제거)</b>, 비회원은 주문번호 기준 건수로 합산.</>],
      ['평균 주문금액', <><code>총 매출액 ÷ 주문건수</code></>],
      ['판매 수량', <>아이템 수량 합계 (취소 수량 차감된 순수량).</>],
    ],
  },
  {
    title: '고객 분석',
    items: [
      ['재구매자', <><b>조회 기간 이전에 구매 이력이 있는 회원</b>, 또는 조회 기간 내 2회 이상 구매한 회원. 누적 전체 주문 데이터를 기준으로 판별합니다.</>],
      ['신규 구매자', <>조회 기간 내 처음 구매한 회원 (이전 이력 없음 + 기간 내 1회).</>],
      ['재구매율', <><code>재구매자 ÷ (신규 + 재구매자) × 100</code> — 회원 기준.</>],
      ['비회원', <>회원ID가 없어 신규/재구매 구분이 불가하므로 별도 집계(주문 건수)로만 표시.</>],
    ],
  },
  {
    title: '비교 (MoM)',
    items: [
      ['전월 동기간', <>조회 시작일의 <b>전월 동일 일자</b>부터 <b>조회 일수만큼</b> 비교. 예: 7/1~7/6 → 6/1~6/6, 6/28~7/2(5일) → 5/28~6/1(5일). 전월에 없는 일자(3/31 등)는 전월 말일로 보정.</>],
    ],
  },
  {
    title: '구성품별 판매 수량',
    items: [
      ['수량', <>번들 상품을 구성품 단위로 분해한 수량 (예: 3+1 세트 = 구성품 4개). 취소분 차감.</>],
      ['매출 배분', <>번들 상품의 매출을 <b>구성품 원가 비율대로 배분</b>. 매핑이 없는 상품은 "기타"로 집계.</>],
      ['실매출/총매출 토글', <>실매출액 = 총매출액 ÷ 1.1 (부가세 제외).</>],
    ],
  },
  {
    title: '상품 Analytics',
    items: [
      ['출처', <>CAFE24 관리자 통계 (상품별 노출→장바구니→구매 퍼널).</>],
      ['수집 기준', <>매일 오전 6시에 어제 데이터 자동 수집. <b>노출수 10 이하 상품은 제외</b>.</>],
      ['전환율', <>노출→장바구니, 노출→구매, 장바구니→구매 각각 <code>다음 단계 ÷ 이전 단계 × 100</code>.</>],
    ],
  },
  {
    title: '데이터 수집 · 기간',
    items: [
      ['자동 수집', <>매일 <b>오전 6시</b>: 주문(CAFE24·스마트스토어), 광고비(메타·네이버 API), 환율, Analytics. 취소/반품 반영을 위해 주문은 최근 7일, 광고비는 최근 3일을 매일 재수집합니다.</>],
      ['기본 조회 기간', <>당월 1일 ~ 어제. 단 <b>오전 7시 전에는 그저께까지</b> (전일 데이터가 6시 수집 전이므로).</>],
      ['수기 입력', <>카카오·CRM·콘텐츠비 광고비와 올리브영 매출은 구글 시트에 수기 입력.</>],
    ],
  },
]

function GuideModal({ onClose }) {
  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <h2>기준 가이드</h2>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <p className="modal-sub">
          Biz Index의 모든 지표 정의와 계산 기준. 데이터 원천은 Google Sheets이며 매일 오전 6시 자동 갱신됩니다.
        </p>
        {GUIDE.map(sec => (
          <div className="guide-section" key={sec.title}>
            <h3>{sec.title}</h3>
            {sec.items.map(([k, v]) => (
              <div className="guide-item" key={k}>
                <div className="gk">{k}</div>
                <div className="gv">{v}</div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}

/* ══════════════════════════════════════════════
   매출 대시보드 (자사몰/전체 공용)
══════════════════════════════════════════════ */
function SalesDash({ scope, data, compBasis, compChannel, onCompFilter }) {
  const { summary, prevSummary, daily, dailyByChannel, products, customers, components, adDaily } = data
  const s = summary || {}
  const p = prevSummary || {}
  const isAll = scope === 'all'
  const [dailyExpand, setDailyExpand] = useState(false)

  const COMP_CHANNELS = [
    { value: 'all',        label: '전체' },
    { value: 'cafe24',     label: 'CAFE24' },
    { value: 'smartstore', label: '스마트스토어' },
  ]
  const BASES = [
    { value: 'real',  label: '실매출액' },
    { value: 'total', label: '총매출액' },
  ]

  /* 비교 = 전월 동기간 → MoM 고정 */
  const cmpLabel = 'MoM'

  /* 일별 + 7일 이동평균 (합산) */
  const dailyData = (daily?.daily || []).map((d, i, arr) => {
    const from = Math.max(0, i - 6)
    const slice = arr.slice(from, i + 1)
    return { ...d, ma7: slice.reduce((t, x) => t + x.revenue, 0) / slice.length }
  })

  /* 채널별 일별 (전체 탭) — {date, cafe24: n, smartstore: n, ...} */
  const channelKeys = Object.keys(dailyByChannel || {})
  const channelDaily = (() => {
    if (!isAll || !channelKeys.length) return []
    const byDate = {}
    for (const shop of channelKeys) {
      for (const d of dailyByChannel[shop] || []) {
        if (!byDate[d.date]) byDate[d.date] = { date: d.date }
        byDate[d.date][shop] = d.revenue
      }
    }
    return Object.values(byDate).sort((a, b) => a.date.localeCompare(b.date))
  })()

  if (!summary) return null

  return (
    <>
      {/* KPI — 매출 & 이익 (값은 전부 중립색, 증감률만 색상) */}
      <div className="kpis c4">
        <Kpi label="총 매출액" value={won(s.total_revenue)} cmp={cmpLabel}
          d={delta(s.total_revenue, p.total_revenue)} />
        <Kpi label="실 매출액" value={won(s.real_revenue)} cmp={cmpLabel}
          d={delta(s.real_revenue, p.real_revenue)} />
        <Kpi label="매출총이익" value={won(s.gross_profit)} cmp={cmpLabel}
          d={delta(s.gross_profit, p.gross_profit)} />
        <Kpi label="공헌이익" value={won(s.contribution_margin)} cmp={cmpLabel}
          d={delta(s.contribution_margin, p.contribution_margin)} />
      </div>

      {/* KPI — 주문 */}
      <div className="kpis c4" style={{ marginBottom: 20 }}>
        <Kpi label="주문건수" value={num(s.total_orders) + '건'} cmp={cmpLabel}
          d={delta(s.total_orders, p.total_orders)} />
        <Kpi label="주문자수" value={num(s.total_customers) + '명'} cmp={cmpLabel}
          d={delta(s.total_customers, p.total_customers)} />
        <Kpi label="평균 주문금액" value={won(s.avg_order)} cmp={cmpLabel}
          d={delta(s.avg_order, p.avg_order)} />
        <Kpi label="판매 수량" value={num(s.total_item_count) + '개'} cmp={cmpLabel}
          d={delta(s.total_item_count, p.total_item_count)} />
      </div>

      {/* 채널 믹스 (전체 탭 전용) */}
      {isAll && (s.channels || []).length > 1 && (
        <div className="panel">
          <div className="panelhead">
            <div>
              <h2>채널 믹스</h2>
              <p className="hint">채널별 매출 비중 (총매출 기준)</p>
            </div>
          </div>
          <div style={{ display: 'flex', height: 26, borderRadius: 8, overflow: 'hidden', marginBottom: 12 }}>
            {(s.channels || []).map((c, i) => {
              const share = s.total_revenue ? (c.revenue / s.total_revenue) * 100 : 0
              if (share <= 0) return null
              return (
                <div key={i} title={`${channelLabel(c.shop)} ${share.toFixed(1)}%`}
                  style={{ width: `${share}%`, background: channelColor(c.shop), minWidth: 2 }} />
              )
            })}
          </div>
          <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}>
            {(s.channels || []).map((c, i) => {
              const share = s.total_revenue ? (c.revenue / s.total_revenue) * 100 : 0
              return (
                <div key={i} style={{ fontSize: 12.5, color: 'var(--muted)' }}>
                  <span className="dot" style={{ background: channelColor(c.shop) }} />
                  {channelLabel(c.shop)}{' '}
                  <b style={{ color: 'var(--text)' }}>{wonShort(c.revenue)}</b>{' '}
                  <span style={{ color: 'var(--dim)' }}>({share.toFixed(1)}%)</span>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* 수익 구조 워터폴 — 사용자 요청으로 일단 비노출 (복원 시 주석 해제)
      <div className="panel">
        <div className="panelhead">
          <div>
            <h2>수익 구조 — 실매출에서 공헌이익까지</h2>
            <p className="hint">실매출액(VAT 제외) 기준. 원가 → 물류 → 광고 → RS 순서로 차감.</p>
          </div>
        </div>
        <CostWaterfall s={s} />
      </div>
      */}

      {/* 일별 트렌드 */}
      {dailyData.length > 0 && (
        <div className="panel">
          <div className="panelhead">
            <div>
              <h2>일별 매출 트렌드</h2>
              <p className="hint">
                {isAll && channelDaily.length
                  ? '채널별 스택 막대 + 점선 = 전체 7일 이동평균'
                  : '영역 = 일 매출 · 점선 = 7일 이동평균'}
              </p>
            </div>
          </div>
          <ResponsiveContainer width="100%" height={230}>
            {isAll && channelDaily.length ? (
              <ComposedChart data={channelDaily.map((d, i) => ({ ...d, ma7: dailyData[i]?.ma7 }))}>
                <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={d => d.slice(5).replace('-', '/')}
                  fontSize={11} stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} />
                <YAxis tickFormatter={wonShort} fontSize={11}
                  stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} axisLine={false} />
                <Tooltip content={<DarkTooltip />} cursor={{ fill: 'rgba(255,255,255,.03)' }} />
                <Legend wrapperStyle={{ fontSize: 12 }}
                  formatter={v => <span style={{ color: 'var(--muted)' }}>{channelLabel(v)}</span>} />
                {channelKeys.map((shop, i) => (
                  <Bar key={shop} dataKey={shop} name={shop} stackId="rev"
                    fill={channelColor(shop)}
                    radius={i === channelKeys.length - 1 ? [3, 3, 0, 0] : [0, 0, 0, 0]} />
                ))}
                <Line type="monotone" dataKey="ma7" name="7일 평균" stroke="#fbbf24"
                  strokeWidth={1.5} strokeDasharray="5 4" dot={false} />
              </ComposedChart>
            ) : (
              <ComposedChart data={dailyData}>
                <defs>
                  <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#5b8cff" stopOpacity={0.35} />
                    <stop offset="100%" stopColor="#5b8cff" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={d => d.slice(5).replace('-', '/')}
                  fontSize={11} stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} />
                <YAxis tickFormatter={wonShort} fontSize={11}
                  stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} axisLine={false} />
                <Tooltip content={<DarkTooltip />} />
                <Area type="monotone" dataKey="revenue" name="일 매출" stroke="#5b8cff"
                  strokeWidth={2} fill="url(#revGrad)" dot={false} />
                <Line type="monotone" dataKey="ma7" name="7일 평균" stroke="#fbbf24"
                  strokeWidth={1.5} strokeDasharray="5 4" dot={false} />
              </ComposedChart>
            )}
          </ResponsiveContainer>

          {/* 일별 상세 테이블 — 최신순, 30일 + 더 보기 */}
          {(() => {
            const detailed = dailyData.filter(d => d.real_revenue !== undefined)
            if (!detailed.length) return null
            const desc = [...detailed].reverse()
            const visible = dailyExpand ? desc : desc.slice(0, 30)
            return (
              <div style={{ marginTop: 18 }}>
                <div style={{ overflowX: 'auto' }}>
                  <table>
                    <thead>
                      <tr>
                        <Th label="날짜" align="left" />
                        <Th label="매출액" />
                        <Th label="실매출액" />
                        <Th label="매출원가" />
                        <Th label="매출총이익" />
                        <Th label="물류비" />
                        <Th label="광고비" />
                        <Th label="RS비용" />
                        <Th label="공헌이익" />
                      </tr>
                    </thead>
                    <tbody>
                      {visible.map(d => {
                        const profit = (d.contribution_margin || 0) >= 0
                        const dow = ['일', '월', '화', '수', '목', '금', '토'][new Date(d.date + 'T00:00:00').getDay()]
                        const weekend = dow === '토' || dow === '일'
                        return (
                          <tr key={d.date}>
                            <td className="name">
                              {d.date.slice(5).replace('-', '/')}
                              <span style={{ marginLeft: 6, fontSize: 11,
                                color: weekend ? 'var(--bad)' : 'var(--dim)' }}>{dow}</span>
                            </td>
                            <td className="strong">{won(d.revenue)}</td>
                            <td className="pct">{won(d.real_revenue)}</td>
                            <td style={{ color: 'var(--dim)' }}>{won(d.cogs)}</td>
                            <td className="strong">{won(d.gross_profit)}</td>
                            <td style={{ color: 'var(--dim)' }}>{won(d.logistics)}</td>
                            <td style={{ color: 'var(--dim)' }}>{won(d.ad_spend)}</td>
                            <td style={{ color: 'var(--dim)' }}>{won(d.rs_cost)}</td>
                            <td style={{ color: profit ? 'var(--good)' : 'var(--bad)', fontWeight: 700 }}>
                              {won(d.contribution_margin)}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
                {desc.length > 30 && (
                  <div style={{ textAlign: 'center', marginTop: 12 }}>
                    <button className="pbtn" onClick={() => setDailyExpand(v => !v)}>
                      {dailyExpand ? '접기 ▴' : `더 보기 (${desc.length - 30}일) ▾`}
                    </button>
                  </div>
                )}
              </div>
            )
          })()}
        </div>
      )}

      {/* 채널별 수익성 */}
      <div className="panel">
        <div className="panelhead">
          <div>
            <h2>채널별 수익성</h2>
          </div>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table>
            <thead>
              <tr>
                {['채널', '매출액', '실매출액', '매출원가', '매출총이익', '물류비', '광고비', 'RS비용', '공헌이익'].map((h, i) => (
                  <Th key={h} label={h} align={i === 0 ? 'left' : 'right'} />
                ))}
              </tr>
            </thead>
            <tbody>
              {(s.channels || []).map((c, i) => {
                const profit = (c.contribution_margin || 0) >= 0
                return (
                  <tr key={i}>
                    <td className="name">
                      <span className="dot" style={{ background: channelColor(c.shop) }} />{channelLabel(c.shop)}
                    </td>
                    <td className="strong">{won(c.revenue)}</td>
                    <td className="pct">{won(c.real_revenue)}</td>
                    <td style={{ color: 'var(--dim)' }}>{won(c.cogs)}</td>
                    <td className="strong">{won(c.gross_profit)}</td>
                    <td style={{ color: 'var(--dim)' }}>{won(c.logistics)}</td>
                    <td style={{ color: 'var(--dim)' }}>{won(c.ad_spend)}</td>
                    <td style={{ color: 'var(--dim)' }}>{won(c.rs_cost)}</td>
                    <td style={{ color: profit ? 'var(--good)' : 'var(--bad)', fontWeight: 700 }}>
                      {won(c.contribution_margin)}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {s.unallocated_ad_spend > 0 && (
          <div className="leak">
            채널 미배분 광고비 <b>{won(s.unallocated_ad_spend)}</b>
            {' '}— 매핑 미지정이거나 해당 채널 매출이 아직 없는 광고비 (예: 올리브영 수기 매출 입력 전).
            전체 공헌이익에는 반영됨. 매핑은 ad_channel_map 시트에서 관리.
          </div>
        )}
      </div>

      {/* 구성품별 판매 수량 */}
      <div className="panel">
        <div className="panelhead">
          <div>
            <h2>구성품별 판매 수량</h2>
          </div>
          <div className="chips">
            {isAll && COMP_CHANNELS.map(ch => (
              <span key={ch.value}
                className={`chip ${compChannel === ch.value ? 'on' : ''}`}
                onClick={() => onCompFilter(ch.value, undefined)}>
                {ch.label}
              </span>
            ))}
            {BASES.map(b => (
              <span key={b.value}
                className={`chip ${compBasis === b.value ? 'on green' : ''}`}
                onClick={() => onCompFilter(undefined, b.value)}>
                {b.label}
              </span>
            ))}
          </div>
        </div>
        {components?.components?.length ? (
          <>
            <div className="cardgrid">
              {components.components.map((c, i) => {
                const share = components.total_revenue ? Math.abs(c.revenue) / components.total_revenue * 100 : 0
                const color = COMP_COLORS[i % COMP_COLORS.length]
                return (
                  <div className={`scard ${c.name === '기타' ? 'warnish' : ''}`} key={i}>
                    <div className="t">{c.name}</div>
                    {c.quantity != null && (
                      <div className="n">{num(c.quantity)}<span className="unit">개</span></div>
                    )}
                    <div className={`r ${c.revenue < 0 ? 'neg' : ''}`}>{won(c.revenue)}</div>
                    <div className="p">{c.pct}%</div>
                    <div className="bar"><i style={{ width: `${Math.min(share, 100)}%`, background: color }} /></div>
                  </div>
                )
              })}
            </div>
            <div className="leak" style={{ marginTop: 16 }}>
              구성품 합계 <b className="ok">{won(components.components.reduce((t, c) => t + (c.revenue || 0), 0))}</b>
              {' '}= {compChannel === 'all' ? '전체' : channelLabel(compChannel)} {compBasis === 'real' ? '실매출액' : '총매출액'} {won(components.total_revenue)}
            </div>
          </>
        ) : (
          <div style={{ color: 'var(--dim)', fontSize: 13, textAlign: 'center', padding: '24px 0' }}>데이터 없음</div>
        )}
      </div>

      {/* 마케팅 비용 상세 */}
      <div className="panel">
        <div className="panelhead">
          <div>
            <h2>마케팅 비용 상세</h2>
            <p className="hint">
              {isAll ? '전체 채널 · 일별 집행 내역' : '자사몰 귀속 채널 · 일별 집행 내역'}
            </p>
          </div>
          {adDaily?.total > 0 && <span className="badge accent">합계 {won(adDaily.total)}</span>}
        </div>
        {adDaily?.platforms?.length ? (
          <>
            {(() => {
              const days = adDaily.daily.length || 1
              const adShare = s.real_revenue ? (adDaily.total / s.real_revenue) * 100 : 0
              return (
                <div className="kpis c3" style={{ marginBottom: 18 }}>
                  <Kpi label="총 마케팅비용" value={won(adDaily.total)}
                    sub={`집행일 ${days}일`} />
                  <Kpi label="일평균 집행액" value={won(adDaily.total / days)}
                    sub="집행일 기준" />
                  <Kpi label="실매출 대비 비중" value={adShare.toFixed(1) + '%'}
                    color={adShare >= 30 ? 'var(--bad)' : adShare >= 20 ? 'var(--warn)' : undefined}
                    sub="마케팅비 ÷ 실매출액" />
                </div>
              )
            })()}
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={adDaily.daily}>
                <CartesianGrid stroke="var(--line)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="date" tickFormatter={d => d.slice(5).replace('-', '/')}
                  fontSize={11} stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} />
                <YAxis tickFormatter={wonShort} fontSize={11}
                  stroke="var(--line)" tick={{ fill: 'var(--muted)' }} tickLine={false} axisLine={false} />
                <Tooltip content={<DarkTooltip />} cursor={{ fill: 'rgba(255,255,255,.03)' }} />
                <Legend wrapperStyle={{ fontSize: 12 }}
                  formatter={v => <span style={{ color: 'var(--muted)' }}>{v.replace('_', ' ')}</span>} />
                {adDaily.platforms.map((p2, i) => (
                  <Bar key={p2.name} dataKey={p2.name} name={p2.name} stackId="ad"
                    fill={adColor(p2.name, i)}
                    radius={i === adDaily.platforms.length - 1 ? [3, 3, 0, 0] : [0, 0, 0, 0]} />
                ))}
              </BarChart>
            </ResponsiveContainer>
            <div style={{ overflowX: 'auto', marginTop: 14 }}>
              <table>
                <thead>
                  <tr>
                    <Th label="채널" align="left" />
                    <Th label="집행액" />
                    <Th label="비중" />
                    <Th label="일평균" />
                    <Th label="" align="left" />
                  </tr>
                </thead>
                <tbody>
                  {adDaily.platforms.map((p2, i) => {
                    const share = adDaily.total ? (p2.total / adDaily.total) * 100 : 0
                    const days = adDaily.daily.filter(d => d[p2.name] > 0).length || 1
                    return (
                      <tr key={p2.name}>
                        <td className="name">
                          <span className="dot" style={{ background: adColor(p2.name, i) }} />
                          {p2.name.replace('_', ' ')}
                        </td>
                        <td className="strong" style={{ color: 'var(--warn)' }}>{won(p2.total)}</td>
                        <td className="pct">{share.toFixed(1)}%</td>
                        <td className="pct">{won(p2.total / days)}</td>
                        <td style={{ width: 160 }}>
                          <span className="mini" style={{
                            width: `${share * 1.4}px`, marginLeft: 0,
                            background: adColor(p2.name, i),
                          }} />
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <div className="leak">
              최대 집행 채널 <b className="ok">{adDaily.platforms[0]?.name.replace('_', ' ')}</b>
              {' '}({adDaily.total ? ((adDaily.platforms[0]?.total / adDaily.total) * 100).toFixed(1) : 0}%)
              {s.real_revenue > 0 && <> · 마케팅비 1원당 실매출 {adDaily.total ? (s.real_revenue / adDaily.total).toFixed(2) : '-'}원</>}
            </div>
          </>
        ) : (
          <div style={{ color: 'var(--dim)', fontSize: 13, textAlign: 'center', padding: '24px 0' }}>
            이 기간의 마케팅 비용 데이터가 없어요. (ad_cost 시트 확인)
          </div>
        )}
      </div>

      {/* TOP10 + 고객 */}
      <div className="grid2">
        {products && (
          <div className="panel" style={{ marginBottom: 0 }}>
            <div className="panelhead">
              <div>
                <h2>상품별 매출 TOP 10</h2>
                <p className="hint">취소/환불 반영 순매출 기준.</p>
              </div>
            </div>
            <div style={{ overflowX: 'auto' }}>
              <table>
                <thead>
                  <tr>
                    <Th label="#" align="left" />
                    <Th label="상품명" align="left" />
                    <Th label="판매량" />
                    <Th label="매출" />
                    {products.has_cost_data && <Th label="매출총이익" />}
                  </tr>
                </thead>
                <tbody>
                  {(products.products || []).map((pr, i) => {
                    return (
                      <tr key={i}>
                        <td style={{ color: i < 3 ? 'var(--brand)' : 'var(--dim)', fontWeight: 700 }}>{i + 1}</td>
                        <td className="name">{pr.name}</td>
                        <td className="pct">{num(pr.quantity)}개</td>
                        <td className="strong">{won(pr.revenue)}</td>
                        {products.has_cost_data && (
                          <td style={{
                            color: (pr.gross_profit || 0) >= 0 ? 'var(--good)' : 'var(--bad)',
                            fontWeight: 600,
                          }}>
                            {won(pr.gross_profit)}
                          </td>
                        )}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {customers && (
          <div className="panel" style={{ marginBottom: 0 }}>
            <div className="panelhead">
              <div>
                <h2>고객 분석</h2>
                <p className="hint">회원 구매자 기준.</p>
              </div>
            </div>
            <div style={{ textAlign: 'center', padding: '14px 0 20px' }}>
              <div style={{ fontSize: 11, color: 'var(--muted)', marginBottom: 6 }}>재구매율</div>
              <div style={{ fontSize: 44, fontWeight: 800, color: 'var(--brand)', letterSpacing: '-1.5px' }}>
                {customers.returning_rate}%
              </div>
            </div>
            {[
              { l: '신규 구매자', v: num(customers.new_customers) + '명', c: 'var(--good)' },
              { l: '재구매자',    v: num(customers.returning_customers) + '명', c: 'var(--brand)' },
              { l: '비회원 주문', v: num(customers.guest_orders) + '건', c: 'var(--dim)' },
            ].map(x => (
              <div className="cstat" key={x.l}>
                <span className="l">{x.l}</span>
                <span className="v" style={{ color: x.c }}>{x.v}</span>
              </div>
            ))}
            <div className="foot">비회원은 신규/재구매 구분 불가</div>
          </div>
        )}
      </div>

      <div className="foot" style={{ marginTop: 24 }}>
        EGA Biz Index · {isAll ? 'CAFE24 + 스마트스토어' : 'CAFE24 (자사몰)'} · Google Sheets 연동
      </div>
    </>
  )
}

/* ══════════════════════════════════════════════
   로그인 / 회원가입
══════════════════════════════════════════════ */
function Login({ onLogin }) {
  const [mode, setMode] = useState('login')   // 'login' | 'signup'
  const [email, setEmail] = useState('')
  const [name,  setName]  = useState('')
  const [pw,  setPw]  = useState('')
  const [pw2, setPw2] = useState('')
  const [err,  setErr]  = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setErr('')
    if (mode === 'signup') {
      if (!/@ega\.co\.kr$/i.test(email.trim())) return setErr('@ega.co.kr 이메일로만 가입할 수 있습니다')
      if (pw.length < 8) return setErr('비밀번호는 8자 이상이어야 합니다')
      if (pw !== pw2)    return setErr('비밀번호가 서로 다릅니다')
    }
    setBusy(true)
    try {
      const body = mode === 'login'
        ? { email: email.trim(), password: pw }
        : { email: email.trim(), name: name.trim(), password: pw }
      const res = await fetch(`${API}/api/auth/${mode}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || '요청에 실패했습니다')
      saveToken(data.token)
      onLogin(data.user)
    } catch (e2) {
      setErr(e2.message)
    }
    setBusy(false)
  }

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="login-logo">
          <img src="/ega-logo.png" alt="EGA" style={{ height: 18 }} />
          <span className="badge accent">Biz Index</span>
        </div>
        <h1>{mode === 'login' ? '로그인' : '회원가입'}</h1>
        <p className="login-sub">
          {mode === 'login'
            ? 'EGA 구성원 전용 대시보드입니다.'
            : '@ega.co.kr 이메일로만 가입할 수 있습니다.'}
        </p>

        <input className="login-input" type="email" placeholder="이메일 (name@ega.co.kr)"
          value={email} onChange={e => setEmail(e.target.value)} autoFocus required />
        {mode === 'signup' && (
          <input className="login-input" type="text" placeholder="이름"
            value={name} onChange={e => setName(e.target.value)} required />
        )}
        <input className="login-input" type="password" placeholder="비밀번호 (8자 이상)"
          value={pw} onChange={e => setPw(e.target.value)} required />
        {mode === 'signup' && (
          <input className="login-input" type="password" placeholder="비밀번호 확인"
            value={pw2} onChange={e => setPw2(e.target.value)} required />
        )}

        {err && <div className="login-err">{err}</div>}

        <button className="login-btn" type="submit" disabled={busy}>
          {busy ? '처리 중…' : mode === 'login' ? '로그인' : '가입하기'}
        </button>

        <div className="login-switch">
          {mode === 'login' ? (
            <>계정이 없나요? <a onClick={() => { setMode('signup'); setErr('') }}>회원가입</a></>
          ) : (
            <>이미 계정이 있나요? <a onClick={() => { setMode('login'); setErr('') }}>로그인</a></>
          )}
        </div>
      </form>
    </div>
  )
}

/* ══════════════════════════════════════════════
   멤버 관리 (마스터 전용) — 관리자 임명/해제
══════════════════════════════════════════════ */
function MembersModal({ onClose }) {
  const [users, setUsers] = useState(null)
  const [err, setErr] = useState('')

  const load = () => api(`${API}/api/auth/users`).then(r => r.json())
    .then(d => setUsers(d.users || []))
    .catch(() => setErr('멤버 목록을 불러오지 못했습니다'))
  useEffect(() => { load() }, []) // eslint-disable-line

  const changeRole = async (email, role) => {
    setErr('')
    const res = await api(`${API}/api/auth/role`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, role }),
    })
    if (!res.ok) {
      const d = await res.json().catch(() => ({}))
      setErr(d.detail || '등급 변경에 실패했습니다')
      return
    }
    load()
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 560 }} onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <h2>멤버 관리</h2>
          <button className="modal-close" onClick={onClose}>✕</button>
        </div>
        <p className="modal-sub">관리자 임명/해제. 세부 권한은 추후 세분화 예정.</p>
        {err && <div className="login-err">{err}</div>}
        {!users ? (
          <div className="loading">불러오는 중…</div>
        ) : (
          <table className="members-table">
            <thead>
              <tr><th>이름</th><th>이메일</th><th>가입일</th><th>등급</th></tr>
            </thead>
            <tbody>
              {users.map(u => (
                <tr key={u.email}>
                  <td>{u.name}</td>
                  <td className="dim">{u.email}</td>
                  <td className="dim">{String(u.created_at).slice(0, 10)}</td>
                  <td>
                    {u.role === 'master' ? (
                      <span className="role-chip master">마스터</span>
                    ) : (
                      <select className="role-select" value={u.role}
                        onChange={e => changeRole(u.email, e.target.value)}>
                        <option value="admin">관리자</option>
                        <option value="member">팀원</option>
                      </select>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  )
}

/* ══════════════════════════════════════════════
   메인
══════════════════════════════════════════════ */
const EMPTY = {
  summary: null, prevSummary: null, daily: null, dailyByChannel: null,
  products: null, customers: null, components: null, adDaily: null,
}

export default function App() {
  const [initStart, initEnd] = thisMonthRange()
  const [start, setStart] = useState(initStart)
  const [end,   setEnd]   = useState(initEnd)
  const [preset, setPreset] = useState('thisMonth')

  /* 인증 상태: 토큰 있으면 /me로 검증 후 입장 */
  const [user, setUser] = useState(null)
  const [authChecked, setAuthChecked] = useState(false)
  const [showMembers, setShowMembers] = useState(false)
  useEffect(() => {
    if (!getToken()) { setAuthChecked(true); return }
    fetch(`${API}/api/auth/me`, { headers: { Authorization: `Bearer ${getToken()}` } })
      .then(r => r.ok ? r.json() : Promise.reject())
      .then(d => { saveToken(d.token); setUser(d.user) })
      .catch(() => clearToken())
      .finally(() => setAuthChecked(true))
  }, [])
  const logout = () => { clearToken(); setUser(null) }

  const [d2cData, setD2cData] = useState(EMPTY)
  const [allData, setAllData] = useState(EMPTY)
  const [analytics, setAnalytics] = useState(null)
  const [aSort, setASort] = useState({ key: 'order_amount', dir: 'desc' })
  const [compBasis,   setCompBasis]   = useState('real')
  const [compChannel, setCompChannel] = useState('all')  // 전체 탭 전용
  const [page,    setPage]    = useState('sales_d2c')
  const [loading, setLoading] = useState(false)
  const [showGuide, setShowGuide] = useState(false)
  const loadedKeys = useRef({ d2c: null, all: null })     // 'start|end' 별 로딩 여부

  /* 전월 동기간: 시작일의 전월 동일 일자부터 조회 일수만큼
     예) 7/1~7/6 → 6/1~6/6 · 6/28~7/2(5일) → 5/28~6/1(5일)
     전월에 없는 일자(3/31 등)는 전월 말일로 보정 */
  const prevPeriod = (s, e) => {
    const sd = new Date(s + 'T00:00:00'), ed = new Date(e + 'T00:00:00')
    const len = Math.round((ed - sd) / 86400000) + 1
    const prevMonthLastDay = new Date(sd.getFullYear(), sd.getMonth(), 0).getDate()
    const ps = new Date(sd.getFullYear(), sd.getMonth() - 1,
                        Math.min(sd.getDate(), prevMonthLastDay))
    const pe = new Date(ps.getTime() + (len - 1) * 86400000)
    return [fmtDate(ps), fmtDate(pe)]
  }

  const fetchComponents = (s, e, shop, basis) => {
    const shopParam = shop && shop !== 'all' ? `&shop=${shop}` : ''
    return api(`${API}/api/components?start=${s}&end=${e}${shopParam}&basis=${basis}`).then(r => r.json())
  }

  /* scope: 'd2c'(cafe24) | 'all'(전 채널) */
  const loadScope = async (s, e, scope) => {
    setLoading(true)
    try {
      const shopQ = scope === 'd2c' ? '&shop=cafe24' : ''
      const [ps, pe] = prevPeriod(s, e)
      const compShop = scope === 'd2c' ? 'cafe24' : compChannel

      const [sumRes, prevRes, dayRes, prodRes, custRes, compRes, adRes] = await Promise.all([
        api(`${API}/api/summary?start=${s}&end=${e}${shopQ}`).then(r => r.json()),
        api(`${API}/api/summary?start=${ps}&end=${pe}${shopQ}`).then(r => r.json()),
        api(`${API}/api/daily?start=${s}&end=${e}${shopQ}&detail=1`).then(r => r.json()),
        api(`${API}/api/products?start=${s}&end=${e}&limit=10${shopQ}`).then(r => r.json()),
        api(`${API}/api/customers?start=${s}&end=${e}${shopQ}`).then(r => r.json()),
        fetchComponents(s, e, compShop, compBasis),
        api(`${API}/api/ad_daily?start=${s}&end=${e}${shopQ}`).then(r => r.json()),
      ])

      /* 전체 탭: 채널별 일별 매출 병렬 조회 */
      let dailyByChannel = null
      if (scope === 'all') {
        const shops = (sumRes.channels || []).map(c => c.shop)
        const results = await Promise.all(shops.map(shop =>
          api(`${API}/api/daily?start=${s}&end=${e}&shop=${shop}`).then(r => r.json())
        ))
        dailyByChannel = Object.fromEntries(shops.map((shop, i) => [shop, results[i].daily || []]))
      }

      const next = {
        summary: sumRes, prevSummary: prevRes, daily: dayRes, dailyByChannel,
        products: prodRes, customers: custRes, components: compRes, adDaily: adRes,
      }
      if (scope === 'd2c') setD2cData(next); else setAllData(next)
      loadedKeys.current[scope] = `${s}|${e}`

      /* analytics는 d2c 로딩에 편승 (cafe24 전용) */
      if (scope === 'd2c') {
        api(`${API}/api/analytics?start=${s}&end=${e}`).then(r => r.json()).then(setAnalytics)
      }
    } catch (err) { console.error(err) }
    setLoading(false)
  }

  /* 로그인 후에만 데이터 로딩 */
  useEffect(() => { if (user) loadScope(start, end, 'd2c') }, [user]) // eslint-disable-line

  const scopeForPage = page === 'sales_all' ? 'all' : 'd2c'

  /* 탭 전환 시 해당 스코프 미로딩이면 로딩 */
  const handleTab = (key) => {
    setPage(key)
    const scope = key === 'sales_all' ? 'all' : 'd2c'
    if (key !== 'analytics' && loadedKeys.current[scope] !== `${start}|${end}`) {
      loadScope(start, end, scope)
    }
  }

  const handlePreset = (p) => {
    const [s, e] = p.fn()
    setPreset(p.key); setStart(s); setEnd(e)
    loadedKeys.current = { d2c: null, all: null }
    loadScope(s, e, scopeForPage)
  }
  const handleChange = (s, e) => { setPreset(null); setStart(s); setEnd(e) }
  const handleSearch = () => {
    loadedKeys.current = { d2c: null, all: null }
    loadScope(start, end, scopeForPage)
  }

  const handleCompFilter = (ch, bs) => {
    const c = ch ?? (scopeForPage === 'd2c' ? 'cafe24' : compChannel)
    const b = bs ?? compBasis
    if (ch !== undefined) setCompChannel(c)
    if (bs !== undefined) setCompBasis(b)
    const shop = scopeForPage === 'd2c' ? 'cafe24' : c
    fetchComponents(start, end, shop, b).then(comp => {
      if (scopeForPage === 'd2c') setD2cData(d => ({ ...d, components: comp }))
      else setAllData(d => ({ ...d, components: comp }))
    })
  }

  if (!authChecked) return null
  if (!user) return <Login onLogin={setUser} />

  return (
    <div style={{ minHeight: '100vh' }}>
      {/* 헤더 */}
      <div className="topbar">
        <div className="logo">
          <img src="/ega-logo.png" alt="EGA" style={{ height: 15, display: 'block' }} />
          <span className="badge">Biz Index</span>
          <button className="guide-btn" onClick={() => setShowGuide(true)}>기준 가이드</button>
        </div>
        <div className="tabs">
          {[
            { key: 'sales_d2c', label: 'Biz Index (자사몰)' },
            /* 구축중 가림막 — 사용자가 떼라고 하면 disabled: true 만 제거 */
            { key: 'sales_all', label: 'Biz Index (전체)', disabled: true },
            { key: 'analytics', label: '상품 Analytics' },
          ].map(t => (
            <button key={t.key}
              className={`tab ${page === t.key ? 'on' : ''} ${t.disabled ? 'disabled' : ''}`}
              onClick={() => !t.disabled && handleTab(t.key)}>
              {t.label}
              {t.disabled && <span className="soon">구축중</span>}
            </button>
          ))}
        </div>
        <div className="userbox">
          <span className={`role-chip ${user.role}`}>{ROLE_LABELS[user.role] || user.role}</span>
          <span className="username">{user.name}</span>
          {user.role === 'master' && (
            <button className="guide-btn" onClick={() => setShowMembers(true)}>멤버 관리</button>
          )}
          <button className="guide-btn" onClick={logout}>로그아웃</button>
        </div>
      </div>

      {showGuide && <GuideModal onClose={() => setShowGuide(false)} />}
      {showMembers && <MembersModal onClose={() => setShowMembers(false)} />}

      <div className="wrap">
        <Controls start={start} end={end} preset={preset}
          onPreset={handlePreset} onChange={handleChange} onSearch={handleSearch} />

        {loading && <div className="loading">데이터 불러오는 중…</div>}

        {/* 매출 대시보드 (자사몰) */}
        {!loading && page === 'sales_d2c' && (
          <SalesDash scope="d2c" data={d2cData}
            compBasis={compBasis} compChannel="cafe24" onCompFilter={handleCompFilter} />
        )}

        {/* 매출 대시보드 (전체) */}
        {!loading && page === 'sales_all' && (
          <SalesDash scope="all" data={allData}
            compBasis={compBasis} compChannel={compChannel} onCompFilter={handleCompFilter} />
        )}

        {/* 상품 Analytics */}
        {!loading && page === 'analytics' && (
          analytics?.analytics?.length ? (
            <>
              {(() => {
                const items = analytics.analytics
                const exp   = items.reduce((t, r) => t + (r.exposure_count || 0), 0)
                const cart  = items.reduce((t, r) => t + (r.cart_count || 0), 0)
                const order = items.reduce((t, r) => t + (r.order_count || 0), 0)
                const amt   = items.reduce((t, r) => t + (r.order_amount || 0), 0)
                return (
                  <div className="kpis c4">
                    <Kpi label="총 노출수" value={num(exp)} sub="상품 상세 페이지 노출" />
                    <Kpi label="장바구니 담기" value={num(cart)}
                      sub={`노출 대비 ${exp ? (cart / exp * 100).toFixed(2) : 0}%`} />
                    <Kpi label="구매 건수" value={num(order)}
                      sub={`노출 대비 ${exp ? (order / exp * 100).toFixed(2) : 0}%`} />
                    <Kpi label="판매금액" value={won(amt)} sub="Analytics 집계 기준" />
                  </div>
                )
              })()}

              <div className="panel" style={{ marginTop: 8 }}>
                <div className="panelhead">
                  <div>
                    <h2>전체 퍼널 — 노출 → 장바구니 → 구매</h2>
                    <p className="hint">선택 기간 전체 상품 합산. 배지 = 직전 단계 대비 이탈률.</p>
                  </div>
                </div>
                <AnalyticsFunnel items={analytics.analytics} />
              </div>

              <div className="panel">
                <div className="panelhead">
                  <div>
                    <h2>상품별 퍼널</h2>
                    <p className="hint">헤더 클릭 = 정렬. 노출수 10 이하 상품은 수집 제외.</p>
                  </div>
                </div>
                {(() => {
                  const COLS = [
                    { k: null,                     label: '#',            align: 'right' },
                    { k: null,                     label: '상품명',       align: 'left' },
                    { k: 'exposure_count',         label: '노출수' },
                    { k: 'cart_count',             label: '장바구니' },
                    { k: 'order_count',            label: '구매건수' },
                    { k: 'order_amount',           label: '판매금액' },
                    { k: 'cart_to_exposure_rate',  label: '노출→장바구니' },
                    { k: 'order_to_exposure_rate', label: '노출→구매' },
                    { k: 'order_to_cart_rate',     label: '장바구니→구매' },
                  ]
                  const onSort = (k) => setASort(prev =>
                    prev.key === k ? { key: k, dir: prev.dir === 'desc' ? 'asc' : 'desc' } : { key: k, dir: 'desc' })
                  const sorted = [...analytics.analytics].sort((a, b) => {
                    const v = x => x[aSort.key] ?? 0
                    return aSort.dir === 'desc' ? v(b) - v(a) : v(a) - v(b)
                  })
                  const maxAmt = Math.max(...sorted.map(r => r.order_amount || 0), 1)
                  return (
                    <div style={{ overflowX: 'auto' }}>
                      <table>
                        <thead>
                          <tr>{COLS.map(c => <Th key={c.label} label={c.label} k={c.k} sort={aSort} onSort={onSort} align={c.align} />)}</tr>
                        </thead>
                        <tbody>
                          {sorted.map((r, i) => (
                            <tr key={r.product_no}>
                              <td style={{ textAlign: 'right', color: 'var(--dim)', fontWeight: 600 }}>{i + 1}</td>
                              <td className="name" style={{ maxWidth: 250, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                                {r.product_name}
                              </td>
                              <td>{num(r.exposure_count)}</td>
                              <td style={{ color: 'var(--purple)', fontWeight: 600 }}>{num(r.cart_count)}</td>
                              <td style={{ color: 'var(--good)', fontWeight: 600 }}>{num(r.order_count)}</td>
                              <td>
                                <span className="strong">{won(r.order_amount)}</span>
                                <span className="mini" style={{ width: (r.order_amount / maxAmt) * 44 }} />
                              </td>
                              <td><span className="drop warn">{r.cart_to_exposure_rate}%</span></td>
                              <td><span className="drop good">{r.order_to_exposure_rate}%</span></td>
                              <td><span className="drop brand">{r.order_to_cart_rate}%</span></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )
                })()}
                <div className="foot">CAFE24 Analytics · 매일 06:00 자동 수집</div>
              </div>
            </>
          ) : (
            <div className="empty">
              <div className="ico">📊</div>
              <div>이 기간의 Analytics 데이터가 없어요.</div>
              <div style={{ fontSize: 12, marginTop: 10, color: 'var(--dim)' }}>
                ETL 실행: <code>python cafe24_analytics.py {start} {end}</code>
              </div>
            </div>
          )
        )}
      </div>
    </div>
  )
}
