// Dummy data for the /compare routes. Delete this file once the backend is linked.
import { getMock } from './mock'
import { mockClusters } from './mockClusters'
import { T, LOCALES } from '../i18n/translations'
import { CL } from '../i18n/clusteringT'
import { CM } from '../i18n/compareT'

// sample thresholds: replace with the values of the backend config
const RULES = { p: 0.05, minEffect: 0.1, minDays: 14 }
// category, transactions per week, ticket (DZD), rejection rate, channels % (card, online, mobile), share per time of day
const M = {
    M017: ['grocery', 754, 4240, 0.041, [68, 11, 21], [0.5, 1, 0.7, 0.35]], M024: ['pharmacy', 512, 3710, 0.058, [61, 10, 29], [0.7, 0.9, 0.8, 0.3]],
    M003: ['fuel', 1043, 4890, 0.072, [84, 0, 16], [0.8, 0.7, 1, 0.6]], M011: ['restaurant', 688, 3490, 0.049, [57, 8, 35], [0.2, 0.6, 0.7, 1]],
    M008: ['retail', 931, 4620, 0.038, [66, 24, 10], [0.4, 0.8, 1, 0.6]], M031: ['grocery', 812, 3330, 0.035, [59, 22, 19], [0.6, 0.9, 0.8, 0.5]],
    M002: ['fuel', 1105, 5070, 0.031, [80, 0, 20], [0.8, 0.8, 0.9, 0.7]], M019: ['pharmacy', 140, 4360, 0.028, [63, 12, 25], [0.5, 0.8, 0.9, 0.4]],
}
const IDS = Object.keys(M), CATS = [...new Set(IDS.map((m) => M[m][0]))]
const BANDS = ['night', 'morning', 'midday', 'evening', 'holiday']
const FIRST = { M019: '2026-10-18' } // new merchants: first day seen
const DAYW = [0.95, 0.95, 0.95, 0.95, 0.95, 0.45, 0.7] // Sun..Sat (Friday is the quiet day)
const END = '2026-11-12', N = 90, DAY = 864e5
const DATES = Array.from({ length: N }, (_, i) => new Date(Date.parse(END) - (N - 1 - i) * DAY).toISOString().slice(0, 10))
const rnd = (a, b) => ((Math.sin(a * 12.9898 + b * 78.233) * 43758.5453) % 1 + 1) % 1
const sum = (a) => a.reduce((x, y) => x + y, 0)
const mean = (a) => (a.length ? sum(a) / a.length : 0)
const median = (a) => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return !s.length ? 0 : s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2 }
const dow = (d) => new Date(d).getUTCDay()

// complementary error function
const erfc = (z) => { const t = 1 / (1 + 0.5 * z); return t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (-0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-0.82215223 + t * 0.17087277))))))))) }
// two totals compared as Poisson counts -> two-sided p-value
const pCount = (a, b) => (a + b ? erfc(Math.abs(a - b) / Math.sqrt(a + b) / Math.SQRT2) : 1)

// Mann-Whitney U test, normal approximation with tie correction -> two-sided p-value
function pValue(x, y) {
    const n1 = x.length, n2 = y.length, n = n1 + n2
    if (!n1 || !n2) return 1
    const all = [...x.map((v) => [v, 0]), ...y.map((v) => [v, 1])].sort((a, b) => a[0] - b[0])
    let r1 = 0, ties = 0
    for (let i = 0, j; i < n; i = j) {
        for (j = i; j < n && all[j][0] === all[i][0]; j++);
        const c = j - i; ties += c ** 3 - c
        for (let k = i; k < j; k++) if (!all[k][1]) r1 += (i + j + 1) / 2
    }
    const sd = Math.sqrt((n1 * n2 / 12) * (n + 1 - ties / (n * (n - 1))))
    if (!sd) return 1
    return erfc(Math.abs(r1 - n1 * (n1 + 1) / 2 - n1 * n2 / 2) / sd / Math.SQRT2)
}

const history = () => mockClusters({ mode: 'time' })
const incidents = (lang) => getMock('/incidents', lang, {}).items

function anomaliesOf(ids, from, to, lang) {
    const inc = incidents(lang).flatMap((i) => i.merchants.filter((m) => ids.includes(m)).map((m) => ({ date: i.start_date, merchant: m, type: i.type, impact: Math.round(i.impact / i.merchants.length), incident_id: i.id })))
    const old = history().points.filter((p) => ids.includes(p.merchant) && !inc.some((i) => i.merchant === p.merchant && i.date === p.date))
        .map((p) => ({ date: p.date, merchant: p.merchant, type: p.type, impact: p.impact, incident_id: null, deviation: p.deviation }))
    return [...inc, ...old].filter((a) => a.date >= from && a.date <= to).sort((a, b) => (a.date < b.date ? -1 : 1))
}

// daily figures of one merchant
function daily(m, holidays, bad) {
    const [, week, ticket, rate] = M[m], k = IDS.indexOf(m) + 1
    return DATES.map((d, i) => {
        if (d < (FIRST[m] ?? '')) return { date: d, count: 0, amount: 0, rejected: 0 }
        const hit = bad.find((a) => a.merchant === m && a.date === d)
        const holiday = holidays.some((h) => h.from <= d && d <= h.to)
        let count = (week / sum(DAYW)) * DAYW[dow(d)] * (0.9 + rnd(i, k) * 0.2) * (holiday ? 1.15 : 1) * (hit ? 1 - (hit.deviation ?? 0.5) * 0.5 : 1)
        let r = rate * (0.85 + rnd(i, k + 20) * 0.3) * (hit ? 1.6 : 1)
        if (m === 'M017' && d === '2026-11-03') r = 0.41
        if (m === 'M024' && d >= '2026-11-03') count *= 0.75
        count = Math.round(count)
        return { date: d, count, amount: Math.round(count * ticket * (0.94 + rnd(i, k + 40) * 0.12)), rejected: Math.round(count * r) }
    })
}

// one side of a comparison made of merchants (one merchant, a category, or the whole network)
function group(ids, from, to, lang, holidays) {
    const anomalies = anomaliesOf(ids, from, to, lang)
    const bad = anomaliesOf(ids, DATES[0], END, lang)
    const per = ids.map((m) => daily(m, holidays, bad))
    const rows = DATES.map((date, i) => ({ date, count: sum(per.map((s) => s[i].count)), amount: sum(per.map((s) => s[i].amount)), rejected: sum(per.map((s) => s[i].rejected)) }))
        .filter((r) => r.date >= from && r.date <= to && (ids.length > 1 || r.date >= (FIRST[ids[0]] ?? '')))
    const w = (m) => M[m][1], W = sum(ids.map(w))
    const channels = Object.fromEntries(['card', 'online', 'mobile'].map((c, k) => [c, Math.round(sum(ids.map((m) => M[m][4][k] * w(m))) / W)]))
    const weekday = [0, 1, 2, 3].map((row) => DAYW.map((d) => +(d * sum(ids.map((m) => M[m][5][row] * w(m))) / W).toFixed(2)))
    const col = (f) => rows.map(f)
    const total = sum(col((r) => r.count))
    const flags = col((r) => anomalies.filter((a) => a.date === r.date).length)
    return {
        dates: col((r) => r.date), channels, weekday, anomalies, size: rows.length, step: 1,
        series: { count: col((r) => r.count), amount: col((r) => r.amount), rate: col((r) => +(r.rejected / (r.count || 1)).toFixed(4)) },
        kpis: [
            ['txn', 'num', mean(col((r) => r.count)), col((r) => r.count)],
            ['amount', 'money', mean(col((r) => r.amount)), col((r) => r.amount)],
            ['rate', 'pct', sum(col((r) => r.rejected)) / (total || 1), col((r) => r.rejected / (r.count || 1))],
            ['ticket', 'money', sum(col((r) => r.amount)) / (total || 1), col((r) => r.amount / (r.count || 1))],
            ['anomalies', 'num', anomalies.length, flags],
        ],
    }
}

// one side of a comparison made of one anomaly cluster (weekly buckets over the full history)
function cluster(key) {
    const h = history(), mine = h.points.filter((p) => p.cluster === key)
    const start = Date.parse(h.from), weeks = Math.ceil(h.total_days / 7)
    const dates = Array.from({ length: weeks }, (_, i) => new Date(start + i * 7 * DAY).toISOString().slice(0, 10))
    const bucket = dates.map((_, i) => mine.filter((p) => Math.floor((Date.parse(p.date) - start) / (7 * DAY)) === i))
    const share = (c) => Math.round((mine.filter((p) => p.channel === c).length / (mine.length || 1)) * 100)
    const grid = [0, 1, 2, 3].map((row) => Array.from({ length: 7 }, (_, d) => mine.filter((p) => Math.floor(p.hour / 6) === row && dow(p.date) === d).length))
    const top = Math.max(1, ...grid.flat())
    const val = (f) => mine.map(f)
    return {
        dates, size: mine.length, step: 7, anomalies: mine.map((p) => ({ date: p.date, type: p.type, impact: p.impact, incident_id: null })),
        channels: { card: share('card'), online: share('online'), mobile: share('mobile') },
        weekday: grid.map((r) => r.map((v) => +(v / top).toFixed(2))),
        series: { anomalies: bucket.map((b) => b.length), impact: bucket.map((b) => sum(b.map((p) => p.impact))) },
        kpis: [
            ['n', 'num', mine.length],
            ['impact', 'money', mean(val((p) => p.impact)), val((p) => p.impact)],
            ['duration', 'hours', median(val((p) => p.duration)), val((p) => p.duration)],
            ['deviation', 'pct', mean(val((p) => p.deviation)), val((p) => p.deviation)],
        ],
    }
}

export const compareOptions = () => ({ merchants: [...IDS].sort(), categories: CATS, clusters: BANDS, date_min: DATES[0], date_max: END })

export function comparePeers({ merchant }) {
    const cat = M[merchant]?.[0]
    const items = getMock('/merchants', 'en', {}).items.filter((m) => m.id !== merchant && m.health >= 80)
        .sort((a, b) => (b.category === cat) - (a.category === cat) || b.health - a.health)
    return { items: items.slice(0, 3) }
}

export function compare({ mode, a, b, m = 'all', lang = 'en' }) {
    const L = CM[lang], t = T[lang]
    const { holidays } = history()
    const date = (d) => new Date(d).toLocaleDateString(LOCALES[lang], { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const side = (v) => {
        if (mode === 'cluster') return { ...cluster(v), name: CL[lang].bands[v] }
        if (mode === 'category') return { ...group(IDS.filter((x) => M[x][0] === v), DATES[0], END, lang, holidays), name: t.cat[v] }
        if (mode === 'period') { const [from, to] = v.split('_'); return { ...group(m === 'all' ? IDS : [m], from, to, lang, holidays), name: `${date(from)} – ${date(to)}` } }
        const since = [DATES[0], FIRST[a] ?? '', FIRST[b] ?? ''].sort().pop() // both sides use the same days
        return { ...group([v], since, END, lang, holidays), name: v }
    }
    const A = side(a), B = side(b)
    const base = { names: { a: A.name, b: B.name }, days: { a: A.size, b: B.size }, min_days: RULES.minDays }
    if (Math.min(A.size, B.size) < RULES.minDays) return { ...base, status: 'not_enough_history' }

    const kpis = A.kpis.map(([key, format, va, xa], i) => {
        const [, , vb, xb] = B.kpis[i]
        const diff = vb ? (va - vb) / vb : null, p = key === 'n' ? pCount(va, vb) : pValue(xa, xb)
        return { key, format, a: va, b: vb, diff, p, significant: p < RULES.p && diff !== null && Math.abs(diff) >= RULES.minEffect }
    })
    const shared = mode === 'period' ? [] : [...new Set(A.anomalies.map((x) => x.date))].filter((d) => B.anomalies.some((y) => y.date === d))

    const fmt = (k, v) => (k.format === 'pct' ? `${(v * 100).toFixed(1)}%` : k.format === 'money' ? `${Math.round(v).toLocaleString(LOCALES[lang])} ${t.units.cur}` : k.format === 'hours' ? `${v.toFixed(1)} h` : `${Math.round(v * 10) / 10}`)
    const links = () => {
        const ids = mode === 'merchant' ? [a, b] : mode === 'period' && m !== 'all' ? [m] : []
        const hit = [...A.anomalies, ...B.anomalies].filter((x) => x.incident_id).sort((x, y) => (x.date < y.date ? 1 : -1))[0]
        return [...ids.map((id) => ({ type: 'merchant', id })), ...(hit ? [{ type: 'incident', id: hit.incident_id }] : [])]
    }
    const insights = kpis.filter((k) => k.significant).sort((x, y) => Math.abs(y.diff) - Math.abs(x.diff)).map((k) => ({
        id: k.key, next: L.next[k.key], links: links(),
        text: L.ins(L.metric[k.key], A.name, B.name, Math.round(Math.abs(k.diff) * 100), k.diff > 0, fmt(k, k.a), fmt(k, k.b)),
        evidence: [`${A.name}: ${fmt(k, k.a)}`, `${B.name}: ${fmt(k, k.b)}`, L.sample(A.size, B.size, mode === 'cluster'), L[k.key === 'n' ? 'countTest' : 'test'](k.p < 0.001 ? '< 0.001' : `= ${k.p.toFixed(3)}`)],
    }))
    const gap = ['card', 'online', 'mobile'].map((c) => [c, A.channels[c] - B.channels[c]]).sort((x, y) => Math.abs(y[1]) - Math.abs(x[1]))[0]
    if (Math.abs(gap[1]) >= 10) insights.push({
        id: 'channel', next: L.next.channel, links: links(),
        text: L.mix(t.chan[gap[0]], A.name, B.name, Math.abs(gap[1]), gap[1] > 0),
        evidence: [`${A.name}: ${A.channels[gap[0]]}%`, `${B.name}: ${B.channels[gap[0]]}%`],
    })
    if (shared.length) insights.push({ id: 'shared', next: L.next.shared, links: links(), text: L.shared(shared.length), evidence: shared.slice(-6).map(date) })

    const metrics = Object.keys(A.series)
    return {
        ...base, status: 'ok', kpis, shared, insights, holidays, step: A.step,
        dates: { a: A.dates, b: B.dates },
        series: Object.fromEntries(metrics.map((k) => [k, { a: A.series[k], b: B.series[k] }])),
        channels: { a: A.channels, b: B.channels }, weekday: { a: A.weekday, b: B.weekday },
        anomalies: { a: A.anomalies, b: B.anomalies },
    }
}