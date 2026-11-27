// Dummy data matching the design. Delete this file once the backend is linked.
const pad = (h) => String(h).padStart(2, '0')

// 24 hours for 12 Nov: a daily curve, with 13:00-16:00 well below the normal band
const base = (h) => Math.max(14, 60 + 55 * Math.sin(((h - 6) / 24) * 2 * Math.PI) + 15 * Math.sin(((h - 2) / 12) * 2 * Math.PI))
const hours = Array.from({ length: 24 }, (_, h) => h)
const hourly = {
    points: hours.map((h) => ({
        ts: `2026-11-12T${pad(h)}:00:00`,
        value: Math.round(h >= 13 && h <= 16 ? base(h) * 0.62 : base(h) * (h % 2 ? 1.03 : 0.98)),
    })),
    expected_band: hours.map((h) => ({
        ts: `2026-11-12T${pad(h)}:00:00`,
        lower: Math.round(base(h) * 0.88),
        upper: Math.round(base(h) * 1.12),
    })),
}

const yhat = [1000, 840, 790, 1180, 1200, 1190, 1170]
const forecast = {
    yhat: yhat.map((v, i) => ({ date: `2026-11-${13 + i}`, value: v })),
    lower: yhat.map((v) => Math.round(v * 0.93)),
    upper: yhat.map((v) => Math.round(v * 1.07)),
    alerts: [{ date: '2026-11-15', type: 'expected_drop', text: 'Expected drop on Sunday: about 18% below the lower normal range.' }],
}

export const mock = {
    '/health': { status: 'ok', data_as_of: '2026-11-12' },
    '/filters': {
        merchants: ['M002', 'M003', 'M008', 'M011', 'M017', 'M019', 'M024', 'M031'],
        categories: ['fuel', 'grocery', 'pharmacy', 'restaurant', 'retail'],
        channels: ['card', 'mobile', 'online'],
    },
    '/summary': {
        title: 'Thursday 12 Nov: 3 active incidents, 1 Critical',
        body: 'Top issue: **card payment rejections across 6 merchants**, about **1.2M DZD** not processed. Network health **82**, down 9 points from last week. Expected drop on Sunday.',
        status: 'Disrupted',
        network_health: { value: 82, delta: -9, spark: [93, 94, 91, 90, 87, 85, 82] },
        active_incidents: { value: 3, critical: 1, spark: [1, 1, 2, 1, 2, 3, 3] },
        money_at_risk: { value: 1700000, delta: 42, spark: [30, 32, 32, 36, 42, 50, 60] },
        txn_vs_usual: { value: -11, spark: [60, 58, 62, 55, 50, 44, 36] },
    },
    '/incidents': {
        items: [
            { id: 'i_031', rank: 1, level: 'Critical', title: 'Card payment rejections: 6 merchants', impact: 1200000, who_acts: 'Network operations', ongoing: true, start_date: '2026-11-12' },
            { id: 'i_032', rank: 2, level: 'High', title: 'M017 (grocery): activity interruption', impact: 410000, who_acts: 'Merchant support', ongoing: true, start_date: '2026-11-12' },
            { id: 'i_033', rank: 3, level: 'Medium', title: 'M024 (pharmacy): gradual decline', impact: 86000, who_acts: 'Account management', ongoing: false, start_date: '2026-11-03' },
        ],
        total: 3,
    },
    '/trends': hourly,
    '/forecast': forecast,
    '/merchants': {
        items: [
            { id: 'M017', category: 'grocery', health: 34 }, { id: 'M024', category: 'pharmacy', health: 52 },
            { id: 'M003', category: 'fuel', health: 61 }, { id: 'M011', category: 'restaurant', health: 74 },
            { id: 'M008', category: 'retail', health: 83 }, { id: 'M031', category: 'grocery', health: 88 },
            { id: 'M002', category: 'fuel', health: 92 }, { id: 'M019', category: 'pharmacy', health: 95 },
        ],
        total: 8,
    },
}

const text = {
    en: { title: mock['/summary'].title, body: mock['/summary'].body, inc: mock['/incidents'].items.map((i) => i.title), alert: forecast.alerts[0].text },
    fr: {
        title: 'Jeudi 12 nov. : 3 incidents actifs, 1 critique',
        body: 'Problème principal : **rejets de paiements par carte chez 6 commerçants**, environ **1,2 M DZD** non traité. Santé du réseau **82**, en baisse de 9 points par rapport à la semaine dernière. Baisse attendue dimanche.',
        inc: ['Rejets de paiements par carte : 6 commerçants', 'M017 (alimentation) : interruption d’activité', 'M024 (pharmacie) : baisse progressive'],
        alert: 'Baisse attendue dimanche : environ 18 % sous la plage normale basse.',
    },
    ar: {
        title: 'الخميس 12 نوفمبر: 3 حوادث نشطة، واحدة حرجة',
        body: 'المشكلة الرئيسية: **رفض مدفوعات البطاقات لدى 6 تجار**، حوالي **1.2 مليون د.ج** لم تتم معالجتها. صحة الشبكة **82**، بانخفاض 9 نقاط عن الأسبوع الماضي. انخفاض متوقع يوم الأحد.',
        inc: ['رفض مدفوعات البطاقات: 6 تجار', 'M017 (بقالة): انقطاع النشاط', 'M024 (صيدلية): تراجع تدريجي'],
        alert: 'انخفاض متوقع يوم الأحد: حوالي 18% دون الحد الأدنى للنطاق الطبيعي.',
    },
}

export function getMock(path, lang = 'en', params = {}) {
    if (path === '/kpis') return kpisFor(params)
    if (path === '/trends') return params.granularity === 'day' ? dayTrend(params.metric || 'count', params.from, params) : hourSeries(params.from || '2026-11-12', params.metric || 'count', params)
    if (path === '/breakdown') return breakdown(params)
    if (path === '/filters') return { ...mock[path], date_min: '2026-09-01', date_max: '2026-11-12' }
    if (path === '/merchants') return { ...mock[path], items: mock[path].items.filter((m) => wt(m.id, { category: params.category, channel: params.channel, merchant: params.merchant }) > 0).map((m) => ({ ...m, active_anomalies: ACT[m.id], spark: spark(SPEND[m.id] ?? 1) })) }
    const L = text[lang] || text.en
    if (path === '/summary') return { ...mock[path], title: L.title, body: L.body }
    if (path === '/incidents') return incidentsFor(params, lang)
    if (path === '/forecast') return { ...mock[path], alerts: [{ ...mock[path].alerts[0], text: L.alert }] }
    return mock[path]
}

// ---- Chat mock (replies to the 5 suggested questions; anything else is refused politely) ----
import { T } from '../i18n/translations'
const chatEv = [
    [{ source: '/incidents', fields: { rank: 1, impact_dzd: 1200000 } }],
    [{ source: '/anomalies/a_0412', fields: { merchant: 'M017', date: '2026-11-03' } }],
    [{ source: '/summary', fields: { money_at_risk: 1700000 } }],
    [{ source: '/forecast', fields: { scope: 'network', date: '2026-11-15' } }],
    [{ source: '/compare', fields: { mode: 'merchant', a: 'M003', b: 'M011' } }],
]
const chatText = {
    en: ['The top incident is card payment rejections across 6 merchants, about 1.2M DZD not processed. Network operations should act first.',
        'M017 (grocery) had 41% rejected transactions on Tuesday 3 Nov, against about 4% on a usual working day. Most of it was on card payments.',
        'About 1.7M DZD is at risk this week, 42% more than last week.',
        'Sunday 15 Nov shows an expected drop, mainly M017, M024 and M031. This is an estimate.',
        'M003 has 4 times more rejected transactions than M011 (12% vs 3% per active day), mostly on card payments.'],
    fr: ['L’incident principal : rejets de paiements par carte chez 6 commerçants, environ 1,2 M DZD non traité. Les opérations réseau doivent agir en premier.',
        'M017 (alimentation) a eu 41 % de transactions rejetées le mardi 3 nov., contre environ 4 % un jour ouvrable habituel. L’essentiel concerne les paiements par carte.',
        'Environ 1,7 M DZD sont à risque cette semaine, soit 42 % de plus que la semaine dernière.',
        'Le dimanche 15 nov. montre une baisse attendue, surtout M017, M024 et M031. Il s’agit d’une estimation.',
        'M003 a 4 fois plus de transactions rejetées que M011 (12 % contre 3 % par jour actif), surtout sur les paiements par carte.'],
    ar: ['أبرز حادث: رفض مدفوعات البطاقات لدى 6 تجار، حوالي 1.2 مليون د.ج لم تتم معالجتها. على عمليات الشبكة التحرك أولاً.',
        'سجّل M017 (بقالة) نسبة 41% من المعاملات المرفوضة يوم الثلاثاء 3 نوفمبر، مقابل نحو 4% في يوم عمل معتاد. معظمها على مدفوعات البطاقات.',
        'نحو 1.7 مليون د.ج معرّضة للخطر هذا الأسبوع، أي أكثر بنسبة 42% من الأسبوع الماضي.',
        'يُتوقع انخفاض يوم الأحد 15 نوفمبر، خاصة لدى M017 وM024 وM031. هذا مجرد تقدير.',
        'لدى M003 رفض معاملات أكثر بأربع مرات من M011 (12% مقابل 3% لكل يوم نشاط)، ويرتبط ذلك أساساً بمدفوعات البطاقات.'],
}
const refusal = {
    en: 'Sorry, I can only answer questions about the dashboard figures.',
    fr: 'Désolé, je ne peux répondre qu’aux questions sur les chiffres du tableau de bord.',
    ar: 'عذراً، يمكنني الإجابة فقط عن الأسئلة المتعلقة بأرقام لوحة المتابعة.',
}
export function mockChat(question, lang = 'en') {
    const i = T[lang].chat.suggestions.indexOf(question)
    if (i < 0) return { answer: refusal[lang], evidence: [], refused: true }
    return { answer: chatText[lang][i], evidence: chatEv[i], refused: false }
}


// ---- Overview mock ----
const rnd = (h, sd) => ((Math.sin(h * 12.9898 + sd * 78.233) * 43758.5453) % 1 + 1) % 1
const DAYS = Array.from({ length: 12 }, (_, i) => `2026-11-${pad(i + 1)}`)
const dayCount = [900, 1010, 1010, 1010, 1100, 560, 795, 1030, 1010, 1010, 1010, 890]
const dayExp = [1000, 1000, 1000, 1000, 1000, 600, 800, 1000, 1000, 1000, 1000, 1000]
const dayRate = [0.04, 0.04, 0.05, 0.04, 0.05, 0.06, 0.05, 0.04, 0.05, 0.05, 0.06, 0.225]
const dayMarks = [0, 4, 7, 11].map((i) => ({ ts: DAYS[i], anomaly_id: `a_04${pad(i + 1)}` }))

const kpis = {
    count: { value: 886, vs_usual: -11, spark: [20, 32, 45, 44, 44, 40] },
    amount: { value: 3200000, vs_usual: -11, spark: [20, 32, 45, 44, 44, 40] },
    rejection_rate: { value: 0.225, vs_usual: 18.5, spark: [5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 26] },
}

function dayTrend(metric, from, p = {}) {
    const k = metric === 'amount' ? 3600 : 1, rate = metric === 'rate'
    const mult = rate ? rateScale(p) : active(p) ? factor(p) : 1
    const keep = DAYS.map((d, i) => i).filter((i) => !from || DAYS[i] >= from)
    const exp = (i) => (rate ? 0.05 : dayExp[i] * k) * mult
    const marks = dayMarks.filter((m) => !from || m.ts >= from)
    return {
        points: keep.map((i) => ({ ts: DAYS[i], value: (rate ? dayRate[i] : dayCount[i] * k) * mult })),
        expected_band: keep.map((i) => ({ ts: DAYS[i], lower: exp(i) * (rate ? 0.6 : 0.88), upper: exp(i) * (rate ? 1.4 : 1.1), expected: exp(i) })),
        anomaly_markers: active(p) ? marks.filter((m, j) => j % 2 === 1) : marks,
    }
}

function hourSeries(date, metric = 'count', p = {}) {
    const dip = date === '2026-11-12', sd = +date.slice(-2), rate = metric === 'rate', k = metric === 'amount' ? 3600 : 1
    const mult = rate ? rateScale(p) : active(p) ? factor(p) : 1
    const ts = (h) => `${date}T${pad(h)}:00:00`
    const mid = (h) => (rate ? 0.05 : base(h) * k) * mult
    const low = (h) => dip && h >= 13 && h <= 16
    const val = (h) => (rate ? (low(h) ? 0.22 : 0.05 + rnd(h, sd) * 0.015) : Math.round(base(h) * k * (low(h) ? 0.62 : 0.92 + rnd(h, sd) * 0.16))) * mult
    return {
        points: hours.map((h) => ({ ts: ts(h), value: val(h) })),
        expected_band: hours.map((h) => ({ ts: ts(h), lower: mid(h) * (rate ? 0.6 : 0.88), upper: mid(h) * (rate ? 1.4 : 1.12), expected: mid(h) })),
        anomaly_markers: dip ? [13, 15].map((h) => ({ ts: ts(h), anomaly_id: 'a_0412' })) : [],
    }
}

function breakdown(p) {
    if (p.by === 'channel') return {
        items: CHS.filter((c) => !p.channel || c === p.channel).map((c) => {
            const raw = IDS.reduce((a, m) => a + wt(m, { ...p, channel: undefined }) * mshare(m, c), 0)
            const k = raw / CHALL[c], [su, re, ca] = CHBASE[c].map((v) => Math.round(v * k))
            return { key: c, count: su + re + ca, success: su, rejected: re, cancelled: ca }
        }).filter((i) => !active(p) || i.count > 0)
    }
    if (p.by === 'category') return {
        items: Object.keys(CATBASE).filter((c) => !p.category || c === p.category).map((c) => {
            const mine = IDS.filter((m) => META[m].cat === c)
            const k = mine.reduce((a, m) => a + wt(m, { ...p, category: undefined }), 0) / mine.reduce((a, m) => a + META[m].w, 0)
            return { key: c, amount: Math.round(CATBASE[c] * k) }
        }).filter((i) => !active(p) || i.amount > 0)
    }
    const ms = IDS.filter((m) => wt(m, p) > 0)
    const keep = DAYS.map((d, i) => i).filter((i) => !p.from || DAYS[i] >= p.from)
    const cell = (m, c) => {
        const r = IDS.indexOf(m)
        let v = 0.07 + rnd(c, r) * 0.05
        if (m === 'M024' && c >= 2) v = 0.3 + c * 0.025 + rnd(c, r) * 0.06
        if (m === 'M003' && c === 0) v = 0.62
        if (m === 'M011' && c === 4) v = 0.78
        if (m === 'M008' && c === 7) v = 0.52
        if (c === 11) v = m === 'M024' ? 0.62 : m === 'M017' ? 0.8 : 0.88 + rnd(c, r) * 0.1
        return +Math.min(1, v).toFixed(2)
    }
    return { merchants: ms, days: keep.map((i) => DAYS[i]), cells: ms.map((m) => keep.map((i) => cell(m, i))) }
}

const ACT = { M017: 1, M024: 1, M003: 2, M011: 2, M008: 2, M031: 1, M002: 2, M019: 1 }
const SPEND = { M017: 6 }
const spark = (end) => Array.from({ length: 12 }, (_, i) => 10 - (i === 6 ? 5 : i === 7 ? 2 : 0) - (i === 11 ? end : 0))

// ---- filter model: every merchant has a category, channels, volume weight, rejection rate ----
const META = {
    M017: { cat: 'grocery', w: 90, ch: ['card', 'online'], rate: 0.41, vs: -35 },
    M024: { cat: 'pharmacy', w: 60, ch: ['card', 'mobile'], rate: 0.12, vs: -20 },
    M003: { cat: 'fuel', w: 160, ch: ['card'], rate: 0.35, vs: -8 },
    M011: { cat: 'restaurant', w: 110, ch: ['card', 'mobile'], rate: 0.2, vs: -5 },
    M008: { cat: 'retail', w: 150, ch: ['card', 'online'], rate: 0.2, vs: -6 },
    M031: { cat: 'grocery', w: 70, ch: ['card', 'online', 'mobile'], rate: 0.18, vs: -4 },
    M002: { cat: 'fuel', w: 170, ch: ['card', 'mobile'], rate: 0.2, vs: -3 },
    M019: { cat: 'pharmacy', w: 80, ch: ['card', 'online'], rate: 0.15, vs: -2 },
}
const IDS = Object.keys(META), TOTW = IDS.reduce((a, m) => a + META[m].w, 0)
const CHS = ['card', 'online', 'mobile'], CS = { card: 0.64, online: 0.18, mobile: 0.18 }
const CHBASE = { card: [770, 55, 22], online: [232, 4, 3], mobile: [234, 0, 0] }
const CATBASE = { grocery: 1210000, pharmacy: 627000, fuel: 1190000, restaurant: 390000, retail: 1120000 }
const mshare = (m, c) => (META[m].ch.includes(c) ? CS[c] / META[m].ch.reduce((a, x) => a + CS[x], 0) : 0)
const CHALL = Object.fromEntries(CHS.map((c) => [c, IDS.reduce((a, m) => a + META[m].w * mshare(m, c), 0)]))
const wt = (m, p) => ((!p.category || META[m].cat === p.category) && (!p.merchant || m === p.merchant) ? META[m].w * (p.channel ? mshare(m, p.channel) : 1) : 0)
const active = (p) => !!(p.merchant || p.category || p.channel)
const factor = (p) => IDS.reduce((a, m) => a + wt(m, p), 0) / TOTW
const rateOf = (p) => { const W = IDS.reduce((a, m) => a + wt(m, p), 0) || 1; return IDS.reduce((a, m) => a + wt(m, p) * META[m].rate, 0) / W }
const rateScale = (p) => (active(p) ? rateOf(p) / 0.225 : 1)

function kpisFor(p) {
    if (!active(p)) return kpis
    const f = factor(p), W = IDS.reduce((a, m) => a + wt(m, p), 0) || 1
    const rate = rateOf(p), vs = Math.round(IDS.reduce((a, m) => a + wt(m, p) * META[m].vs, 0) / W)
    return {
        count: { value: Math.round(886 * f), vs_usual: vs, spark: kpis.count.spark },
        amount: { value: Math.round(3200000 * f), vs_usual: vs, spark: kpis.amount.spark },
        rejection_rate: { value: +rate.toFixed(3), vs_usual: +((rate - 0.04) * 100).toFixed(1), spark: kpis.rejection_rate.spark },
    }
}

// ---- Incidents mock ----
const INC = [
    { id: 'i_031', rank: 1, level: 'Critical', type: 'rejection_rise', impact: 1200000, who_acts: 'Network operations', status: 'Active', ongoing: true, start_date: '2026-11-12', end_date: '2026-11-12', score: 0.91, merchants: ['M003', 'M011', 'M008', 'M031', 'M002', 'M019'], channels: ['card'] },
    { id: 'i_032', rank: 2, level: 'High', type: 'interruption', impact: 410000, who_acts: 'Merchant support', status: 'Active', ongoing: true, start_date: '2026-11-12', end_date: '2026-11-12', score: 0.81, merchants: ['M017'], channels: ['card', 'online'] },
    { id: 'i_033', rank: 3, level: 'Medium', type: 'gradual_decline', impact: 86000, who_acts: 'Account management', status: 'Acknowledged', ongoing: false, start_date: '2026-11-03', end_date: '2026-11-12', score: 0.74, merchants: ['M024'], channels: ['card', 'mobile'] },
    { id: 'i_034', rank: 4, level: 'High', type: 'surge', impact: 0, who_acts: 'Capacity monitoring', status: 'Recovering', ongoing: false, start_date: '2026-11-08', end_date: '2026-11-09', score: 0.72, merchants: ['M008'], channels: ['card', 'online'] },
    { id: 'i_035', rank: 5, level: 'Medium', type: 'sudden_drop', impact: 62000, who_acts: 'Merchant support', status: 'Resolved', ongoing: false, start_date: '2026-11-05', end_date: '2026-11-06', score: 0.66, merchants: ['M011'], channels: ['card', 'mobile'] },
    { id: 'i_036', rank: 6, level: 'Medium', type: 'sudden_drop', impact: 54000, who_acts: 'Merchant support', status: 'Dismissed', ongoing: false, start_date: '2026-11-01', end_date: '2026-11-01', score: 0.62, merchants: ['M003'], channels: ['card'] },
    { id: 'i_037', rank: 7, level: 'Low', type: 'atypical', impact: 12000, who_acts: 'Analyst review', status: 'Active', ongoing: true, start_date: '2026-11-11', end_date: '2026-11-12', score: 0.55, merchants: ['M031'], channels: ['card', 'online'] },
]
const TTL = {
    en: ['Card payment rejections: 6 merchants', 'M017 (grocery): activity interruption', 'M024 (pharmacy): gradual decline', 'M008 (retail): surge in activity', 'M011 (restaurant): drop on 5 November', 'M003 (fuel): drop on 1 November', 'M031 (grocery): atypical pattern'],
    fr: ['Rejets de paiements par carte : 6 commerçants', 'M017 (alimentation) : interruption d’activité', 'M024 (pharmacie) : baisse progressive', 'M008 (commerce) : pic d’activité', 'M011 (restaurant) : baisse le 5 novembre', 'M003 (carburant) : baisse le 1er novembre', 'M031 (alimentation) : comportement atypique'],
    ar: ['رفض مدفوعات البطاقات: 6 تجار', 'M017 (بقالة): انقطاع النشاط', 'M024 (صيدلية): تراجع تدريجي', 'M008 (تجارة): ارتفاع في النشاط', 'M011 (مطعم): انخفاض في 5 نوفمبر', 'M003 (وقود): انخفاض في 1 نوفمبر', 'M031 (بقالة): نمط غير معتاد'],
}
// what each incident measures, with the observed and usual value (i_031 has one observed value per merchant)
const MEASURE = {
    i_031: ['rate', [0.41, 0.39, 0.37, 0.35, 0.33, 0.31], 0.04], i_032: ['count', [38], 134], i_033: ['count', [61], 88],
    i_034: ['count', [214], 133], i_035: ['count', [47], 98], i_036: ['count', [82], 149], i_037: ['count', [96], 116],
}
const MSCORE = { i_031: [0.93, 0.91, 0.89, 0.87, 0.85, 0.83] }
function incidentsFor(p, lang) {
    const T = TTL[lang] || TTL.en
    const all = INC.map((i, k) => ({
        ...i, title: T[k], metric: MEASURE[i.id][0],
        members: i.merchants.map((m, n) => ({ id: `a_${i.id}_${m}`, merchant: m, date: i.start_date, type: i.type, score: MSCORE[i.id]?.[n] ?? i.score, impact: Math.round(i.impact / i.merchants.length), observed: MEASURE[i.id][1][n], usual: MEASURE[i.id][2] })),
    })).filter((i) =>
        (!p.merchant || i.merchants.includes(p.merchant)) && (!p.category || i.merchants.some((m) => META[m].cat === p.category)) &&
        (!p.channel || i.channels.includes(p.channel)) && (!p.to || i.start_date <= p.to) && (!p.from || i.end_date >= p.from))
    return { items: p.limit ? all.slice(0, +p.limit) : all, total: all.length }
}