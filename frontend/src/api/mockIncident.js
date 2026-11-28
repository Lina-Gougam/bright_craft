// Dummy data for GET /incidents/:id, PATCH /incidents/:id and POST /incidents/:id/sms. Delete this file once the backend is linked.
import { getMock } from './mock'
import { T } from '../i18n/translations'

const saved = {} // status changes made on screen, kept until the page is reloaded
const LANGS3 = ['en', 'fr', 'ar']
const allIncidents = (lang) => getMock('/incidents', lang, {}).items

// older cases shown under "Similar past cases" (not part of the current queue); title = index in TXT.similar
const PAST = [
    { id: 'h_001', title: 0, level: 'High', type: 'rejection_rise', impact: 74000, who_acts: 'Network operations', status: 'Resolved', ongoing: false, start_date: '2026-10-28', end_date: '2026-10-29', score: 0.69, merchants: ['M002'] },
    { id: 'h_002', title: 2, level: 'Medium', type: 'surge', impact: 0, who_acts: 'Capacity monitoring', status: 'Resolved', ongoing: false, start_date: '2026-11-05', end_date: '2026-11-05', score: 0.64, merchants: ['M011'] },
]
const DEMO_IDS = new Set(['demo_h_001', 'demo_i_036', 'demo_h_002'])
export const isStaticSimilarCase = (id) => DEMO_IDS.has(id)
const comparableId = (id) => resolve(id).replace(/^([ih])_0+/, '$1_')
export function similarPastCases(rawId, lang = 'en') {
    const id = comparableId(rawId)
    const L = TXT[lang] || TXT.en
    return [
        { id: 'demo_h_001', pct: 86, title: L.similar[0], date: '2026-10-28', days: 2, outcome: 'normal', end: '2026-10-30', demo: true },
        { id: 'demo_i_036', pct: 71, title: L.similar[1], date: '2026-11-01', days: 1, outcome: 'dismissed', demo: true },
        { id: 'demo_h_002', pct: 58, title: L.similar[2], date: '2026-11-05', days: 1, outcome: 'normal', end: '2026-11-06', demo: true },
    ].filter((item) => comparableId(item.id) !== id)
}

// markers of the Overview chart (a_04xx) -> the incident they belong to
const ALIAS = { a_0401: 'i_036', a_0405: 'i_035', a_0408: 'i_034', a_0412: 'i_031' }
const resolve = (id) => ALIAS[id] || id.match(/[ih]_\d+/)?.[0] || id

export const withSavedStatus = (d) => ({ ...d, items: d.items.map((i) => (saved[i.id] ? { ...i, status: saved[i.id] } : i)) })

const TXT = {
    en: {
        ind: { count: 'transaction count', rate: 'rejection rate' },
        happened: (x) => `${x.name}: ${x.ind} was ${x.obs} on ${x.day}, against about ${x.usual} on a usual day. That is ${x.diff}. ${x.factors} The reference uses the last 28 comparable days.`,
        below: (n) => `${n}% below normal`, above: (n) => `${n}% above normal`, points: (n) => `${n} points above normal`,
        insights: ['The change is visible against the same type of day.', 'Other merchants did not move the same way.'], insightsMany: ['The change is visible against the same type of day.', 'Several merchants moved the same way at the same time.'],
        silent: 'Silent period this afternoon', card: 'Card payments', peers: (c) => `Peers in ${c} also down`, together: 'Merchants affected together', days: 'Days in a row below normal', volume: 'Volume above the usual level', unusual: 'Unusual hours in the day',
        h: 'h', d: 'd', sharedCard: 'card payments',
        who: { 'Network operations': 'Network operations', 'Merchant support': 'Merchant support', 'Account management': 'Account management', 'Capacity monitoring': 'Capacity monitoring', 'Analyst review': 'Analyst review' },
        actions: {
            'Network operations': ['Check the card authorisation path', 'Contact the acquiring bank', 'Record the outcome on this incident'],
            'Merchant support': ['Call the merchant', 'Check terminal power and connectivity', 'Record the outcome on this incident'],
            'Account management': ['Contact the merchant account owner', 'Review the last 4 weeks of activity', 'Record the outcome on this incident'],
            'Capacity monitoring': ['Check capacity for this merchant', 'Confirm whether a promotion or event is running', 'Record the outcome on this incident'],
            'Analyst review': ['Review the transaction pattern', 'Compare with similar merchants', 'Record the outcome on this incident'],
        },
        similar: ['M002 (fuel): rejection rise', 'M003 (fuel): drop on 1 November', 'M011 (restaurant): activity surge'],
    },
    fr: {
        ind: { count: 'nombre de transactions', rate: 'taux de rejet' },
        happened: (x) => `${x.name} : le ${x.ind} était de ${x.obs} le ${x.day}, contre environ ${x.usual} un jour habituel, soit ${x.diff}. ${x.factors} La référence utilise les 28 derniers jours comparables.`,
        below: (n) => `${n} % sous la normale`, above: (n) => `${n} % au-dessus de la normale`, points: (n) => `${n} points au-dessus de la normale`,
        insights: ['L’écart est visible par rapport au même type de jour.', 'Les autres commerçants n’ont pas évolué de la même façon.'], insightsMany: ['L’écart est visible par rapport au même type de jour.', 'Plusieurs commerçants ont évolué de la même façon au même moment.'],
        silent: 'Période silencieuse cet après-midi', card: 'Paiements par carte', peers: (c) => `Pairs (${c}) aussi en baisse`, together: 'Commerçants touchés ensemble', days: 'Jours consécutifs sous la normale', volume: 'Volume au-dessus du niveau habituel', unusual: 'Heures inhabituelles dans la journée',
        h: 'h', d: 'j', sharedCard: 'paiements par carte',
        who: { 'Network operations': 'Opérations réseau', 'Merchant support': 'Support commerçants', 'Account management': 'Gestion des comptes', 'Capacity monitoring': 'Suivi de capacité', 'Analyst review': 'Analyse' },
        actions: {
            'Network operations': ['Vérifier le circuit d’autorisation carte', 'Contacter la banque acquéreuse', 'Noter le résultat sur cet incident'],
            'Merchant support': ['Appeler le commerçant', 'Vérifier l’alimentation et la connexion du terminal', 'Noter le résultat sur cet incident'],
            'Account management': ['Contacter le responsable du compte', 'Examiner les 4 dernières semaines d’activité', 'Noter le résultat sur cet incident'],
            'Capacity monitoring': ['Vérifier la capacité pour ce commerçant', 'Confirmer si une promotion ou un événement est en cours', 'Noter le résultat sur cet incident'],
            'Analyst review': ['Examiner le profil des transactions', 'Comparer avec des commerçants similaires', 'Noter le résultat sur cet incident'],
        },
        similar: ['M002 (carburant) : hausse des rejets', 'M003 (carburant) : baisse le 1er novembre', 'M011 (restaurant) : pic d’activité'],
    },
    ar: {
        ind: { count: 'عدد المعاملات', rate: 'معدل الرفض' },
        happened: (x) => `${x.name}: ${x.ind} بلغ ${x.obs} يوم ${x.day}، مقابل حوالي ${x.usual} في يوم معتاد، أي ${x.diff}. ${x.factors} يعتمد المرجع على آخر 28 يوماً مماثلاً.`,
        below: (n) => `أقل من المعتاد بنسبة ${n}%`, above: (n) => `أعلى من المعتاد بنسبة ${n}%`, points: (n) => `أعلى من المعتاد بمقدار ${n} نقطة`,
        insights: ['التغير واضح مقارنة بنفس نوع اليوم.', 'لم يتغير التجار الآخرون بنفس الطريقة.'], insightsMany: ['التغير واضح مقارنة بنفس نوع اليوم.', 'تغيّر عدة تجار بنفس الطريقة في الوقت نفسه.'],
        silent: 'فترة صمت هذا المساء', card: 'مدفوعات البطاقة', peers: (c) => `انخفاض لدى النظراء أيضاً (${c})`, together: 'تجار متأثرون معاً', days: 'أيام متتالية أقل من المعتاد', volume: 'حجم أعلى من المستوى المعتاد', unusual: 'ساعات غير معتادة خلال اليوم',
        h: 'سا', d: 'يوم', sharedCard: 'مدفوعات البطاقة',
        who: { 'Network operations': 'عمليات الشبكة', 'Merchant support': 'دعم التجار', 'Account management': 'إدارة الحسابات', 'Capacity monitoring': 'مراقبة السعة', 'Analyst review': 'مراجعة المحلل' },
        actions: {
            'Network operations': ['فحص مسار تفويض البطاقات', 'الاتصال بالبنك المقتني', 'تسجيل النتيجة في هذا الحادث'],
            'Merchant support': ['الاتصال بالتاجر', 'فحص تغذية جهاز الدفع واتصاله', 'تسجيل النتيجة في هذا الحادث'],
            'Account management': ['الاتصال بمسؤول حساب التاجر', 'مراجعة نشاط الأسابيع الأربعة الأخيرة', 'تسجيل النتيجة في هذا الحادث'],
            'Capacity monitoring': ['فحص السعة لهذا التاجر', 'التأكد من وجود عرض ترويجي أو حدث', 'تسجيل النتيجة في هذا الحادث'],
            'Analyst review': ['مراجعة نمط المعاملات', 'المقارنة مع تجار مشابهين', 'تسجيل النتيجة في هذا الحادث'],
        },
        similar: ['M002 (وقود): ارتفاع الرفض', 'M003 (وقود): انخفاض في 1 نوفمبر', 'M011 (مطعم): ارتفاع في النشاط'],
    },
}

const CAT = { M017: 'grocery', M024: 'pharmacy', M003: 'fuel', M011: 'restaurant', M008: 'retail', M031: 'grocery', M002: 'fuel', M019: 'pharmacy' }
// per incident: metric, observed, usual, affected transactions, transactions used
const NUM = {
    i_031: ['rate', 0.36, 0.04, 282, 18420], i_032: ['count', 38, 134, 96, 3752], i_033: ['count', 61, 88, 41, 2464],
    i_034: ['count', 214, 133, 81, 3724], i_035: ['count', 47, 98, 51, 2744], i_036: ['count', 82, 149, 67, 4172], i_037: ['count', 96, 116, 20, 3248],
    h_001: ['rate', 0.27, 0.04, 38, 3140], h_002: ['count', 158, 98, 60, 2744],
}
const iso = (base, add) => new Date(new Date(base).getTime() + add * 864e5).toISOString().slice(0, 10)

function series(metric, observed, usual, start) {
    const rate = metric === 'rate'
    const days = Array.from({ length: 14 }, (_, k) => iso(start, k - 13))
    const exp = days.map((d) => {
        const dow = new Date(d).getUTCDay() // Friday is the quiet day
        return rate ? usual : Math.round(usual * (dow === 5 ? 0.55 : dow === 6 ? 0.8 : 1))
    })
    return {
        points: days.map((d, k) => ({ ts: d, value: k === 13 ? observed : exp[k] })),
        expected_band: days.map((d, k) => ({ ts: d, lower: exp[k] * (rate ? 0.6 : 0.87), upper: exp[k] * (rate ? 1.4 : 1.11), expected: exp[k] })),
        anomaly_markers: [{ ts: start, anomaly_id: 'current' }],
    }
}

export function incidentDetail(rawId, lang = 'en') {
    const id = resolve(rawId)
    const L = TXT[lang] || TXT.en
    const old = PAST.find((x) => x.id === id)
    const i = old ? { ...old, title: L.similar[old.title] } : allIncidents(lang).find((x) => x.id === id)
    if (!i) return null
    const [metric, observed, usual, affected, used] = NUM[id]
    const many = i.merchants.length > 1, cat = CAT[i.merchants[0]]
    const catName = T[lang].cat[cat]
    const peerCat = catName.toLowerCase()
    const pct = Math.round((observed / usual - 1) * 100)
    const score = id === 'i_032' ? 0.81 : i.score

    const F = {
        interruption: [[L.silent, `3 ${L.h}`, 0.82], [L.card, '77%', 0.77], [L.peers(peerCat), '0 / 1', 0.08]],
        rejection_rise: [[L.together, '6 / 8', 0.75], [L.card, '94%', 0.94], [L.unusual, `4 ${L.h}`, 0.4]],
        gradual_decline: [[L.days, `9 ${L.d}`, 0.8], [L.card, '61%', 0.61], [L.peers(peerCat), '0 / 1', 0.08]],
        surge: [[L.volume, '+61%', 0.61], [L.card, '66%', 0.66], [L.peers(peerCat), '0 / 0', 0.03]],
        sudden_drop: [[L.unusual, `5 ${L.h}`, 0.65], [L.card, '57%', 0.57], [L.peers(peerCat), '0 / 1', 0.08]],
        atypical: [[L.unusual, `3 ${L.h}`, 0.5], [L.card, '59%', 0.59], [L.peers(peerCat), '0 / 1', 0.08]],
    }[i.type].map(([label, value, weight]) => ({ label, value, weight }))

    const val = (v) => (metric === 'rate' ? `${Math.round(v * 100)}%` : String(v))
    const day = new Date(i.start_date).toLocaleDateString({ en: 'en-GB', fr: 'fr-FR', ar: 'ar-DZ-u-nu-latn' }[lang], { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })
    const diff = metric === 'rate' ? L.points(Math.round((observed - usual) * 100)) : pct < 0 ? L.below(-pct) : L.above(pct)
    const status = saved[id] || i.status

    return {
        ...i, score, status, metric, observed, usual,
        happened: L.happened({
            name: many ? i.title : `${i.merchants[0]} (${catName})`, ind: L.ind[metric], obs: val(observed), day, usual: val(usual), diff,
            factors: F.map((x) => `${x.label}: ${x.value}.`).join(' '),
        }),
        series: series(metric, observed, usual, i.start_date),
        compare: [{ key: metric, observed, usual, change: metric === 'rate' ? Math.round((observed - usual) * 100) : pct }],
        insights: many ? L.insightsMany : L.insights,
        factors: F,
        affected,
        diagnosis: { merchants: i.merchants, shared: i.id === 'i_031' ? L.sharedCard : null },
        who_label: L.who[i.who_acts],
        actions: L.actions[i.who_acts],
        similar: similarPastCases(id, lang),
        evidence: { observed: [i.start_date, i.end_date], reference: [iso(i.start_date, -28), iso(i.start_date, -1)], used, affected, amount: i.impact },
        // names in the 3 languages, for the message draft
        typeNames: Object.fromEntries(LANGS3.map((l) => [l, T[l].inc2.types[i.type]])),
        indicatorNames: Object.fromEntries(LANGS3.map((l) => [l, l === 'fr' ? TXT.fr.ind[metric].replace(/^./, (c) => c.toUpperCase()) : TXT[l].ind[metric]])),
    }
}

export function saveStatus(rawId, status) {
    saved[resolve(rawId)] = status
    return { ok: true }
}