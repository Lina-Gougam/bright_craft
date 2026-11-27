// Dummy data matching the design. Delete this file once the backend is linked.
const pad = (h) => String(h).padStart(2, '0')

// 24 hours for 12 Nov: a daily curve, with 13:00-16:00 well below the normal band
const base = (h) => 60 + 55 * Math.sin(((h - 6) / 24) * 2 * Math.PI) + 15 * Math.sin(((h - 2) / 12) * 2 * Math.PI)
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

export function getMock(path, lang = 'en') {
    const L = text[lang] || text.en
    if (path === '/summary') return { ...mock[path], title: L.title, body: L.body }
    if (path === '/incidents') return { ...mock[path], items: mock[path].items.map((i, k) => ({ ...i, title: L.inc[k] })) }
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