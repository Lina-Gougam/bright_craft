// Dummy data for GET /merchants/:id. Delete this file once the backend is linked.
// [category, health, first_seen, history_days, confidence, count_7d, amount_7d, rejection_rate, vs_usual %, rate_delta pts, channels % (card, online, mobile)]
const M = {
    M017: ['grocery', 34, '2025-03-02', 620, 'High', 754, 3200000, 0.041, -11, 0.1, [68, 11, 21]],
    M024: ['pharmacy', 52, '2025-05-14', 548, 'High', 512, 1900000, 0.058, -9, 0.9, [61, 10, 29]],
    M003: ['fuel', 61, '2025-01-20', 662, 'High', 1043, 5100000, 0.072, -6, 1.4, [84, 0, 16]],
    M011: ['restaurant', 74, '2025-06-03', 527, 'High', 688, 2400000, 0.049, -4, 0.5, [57, 8, 35]],
    M008: ['retail', 83, '2025-02-11', 640, 'High', 931, 4300000, 0.038, -3, -0.2, [66, 24, 10]],
    M031: ['grocery', 88, '2025-04-22', 568, 'High', 812, 2700000, 0.035, -2, -0.1, [59, 22, 19]],
    M002: ['fuel', 92, '2025-01-09', 673, 'High', 1105, 5600000, 0.031, -1, -0.3, [80, 0, 20]],
    M019: ['pharmacy', 95, '2026-10-18', 25, 'Low', 140, 610000, 0.028, 2, 0, [63, 12, 25]],
}
// [incident id, date, type, level, status, merchants]
const INCS = [
    ['i_031', '2026-11-12', 'rejection_rise', 'Critical', 'Active', ['M003', 'M011', 'M008', 'M031', 'M002', 'M019']],
    ['i_032', '2026-11-12', 'interruption', 'High', 'Active', ['M017']],
    ['i_033', '2026-11-03', 'gradual_decline', 'Medium', 'Acknowledged', ['M024']],
    ['i_034', '2026-11-08', 'surge', 'High', 'Recovering', ['M008']],
    ['i_035', '2026-11-05', 'sudden_drop', 'Medium', 'Resolved', ['M011']],
    ['i_036', '2026-11-01', 'sudden_drop', 'Medium', 'Dismissed', ['M003']],
    ['i_037', '2026-11-11', 'atypical', 'Low', 'Active', ['M031']],
]
const PART = [0.55, 0.92, 0.8, 0.45]
const DAYW = [0.95, 0.95, 0.95, 0.95, 0.95, 0.45, 0.7] // Sun..Sat (Friday is the quiet day)
const RECENT = [
    ['21:36', 'mobile', 'success', 2070], ['19:39', 'mobile', 'rejected', 2360], ['19:33', 'card', 'success', 3320],
    ['18:13', 'card', 'success', 3080], ['16:07', 'mobile', 'success', 4120], ['11:38', 'card', 'cancelled', 3320],
]

export function merchantDetail(id) {
    const r = M[id]
    if (!r) return undefined
    const [category, health, first_seen, history_days, confidence, n, amt, rate, vs, dRate, ch] = r
    const flat = (k) => Array.from({ length: 6 }, (_, i) => k * [20, 32, 45, 44, 44, 40][i] / 45)
    return {
        id, category, health, first_seen, history_days, confidence,
        kpis: {
            count: { value: n, vs_usual: vs, spark: flat(1) },
            amount: { value: amt, vs_usual: vs, spark: flat(1) },
            rejection_rate: { value: rate, vs_usual: dRate, spark: Array.from({ length: 6 }, (_, i) => +(rate * 100 - 0.5 + i * 0.1).toFixed(2)) },
        },
        channels: { card: ch[0], online: ch[1], mobile: ch[2] },
        weekday: PART.map((p) => DAYW.map((d) => +(p * d).toFixed(2))),
        anomalies: INCS.filter((i) => i[5].includes(id)).sort((a, b) => (a[1] < b[1] ? 1 : -1))
            .map((i) => ({ incident_id: i[0], date: i[1], type: i[2], level: i[3], status: i[4] })),
        recent: RECENT.map(([h, channel, status, amount]) => ({ ts: `2026-11-12T${h}:00`, channel, status, amount })),
    }
}

// Called by api() in home.js while USE_MOCK = true
export function mockMerchantRoute(path, fallback, params = {}) {
    if (path === '/transactions') return transactionsFor(params)
    if (path === '/forecast' && params.include === 'history') return forecastPage(params)
    if (path.startsWith('/merchants/')) return merchantDetail(path.split('/')[2])
    const d = fallback()
    if (path === '/merchants') return { ...d, items: d.items.map((m) => ({ ...m, is_new: m.id === 'M019' })) }
    return d
}

/* ================= Transactions (GET /transactions) =================
   Deterministic dummy records, 1 Sep -> 12 Nov 2026, so every filter / period gives stable numbers.
   Nov 1-12 = 1,320 records (as in the design). Delete this block once the backend is linked. */
const rng = (seed) => () => {
    seed = (seed + 0x6D2B79F5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
}
const AMT = { fuel: 5000, grocery: 2300, pharmacy: 1900, restaurant: 1700, retail: 5300 }
const HOUR_W = [2, 4, 6, 7, 7, 6, 6, 7, 8, 8, 8, 7, 5, 3, 2] // weight of each hour, 07h .. 21h
const SURGE = ['M003', 'M011', 'M008', 'M031', 'M002', 'M019'] // merchants of incident i_031 (card rejections on 12 Nov)
const AS_OF = '2026-11-12'
let TX

const pick = (rand, items, w) => {
    let r = rand() * items.reduce((a, x) => a + w(x), 0)
    for (const x of items) { r -= w(x); if (r <= 0) return x }
    return items[items.length - 1]
}
const p2 = (n) => String(n).padStart(2, '0')

function buildTx() {
    const rand = rng(2026), out = [], ids = Object.keys(M)
    for (let d = Date.UTC(2026, 8, 1); d <= Date.UTC(2026, 10, 12); d += 864e5) {
        const date = new Date(d).toISOString().slice(0, 10), dow = new Date(d).getUTCDay()
        const total = Math.round(118 * (dow === 5 ? 0.5 : dow === 6 ? 0.69 : 1)) // Friday is the quiet day
        const live = ids.filter((id) => M[id][2] <= date)
        for (let i = 0; i < total; i++) {
            const id = pick(rand, live, (x) => M[x][5])
            const [category, , , , , , , rate, , , mix] = M[id]
            const channel = pick(rand, ['card', 'online', 'mobile'], (c) => mix[['card', 'online', 'mobile'].indexOf(c)])
            const hour = 7 + pick(rand, HOUR_W.map((_, k) => k), (k) => HOUR_W[k])
            let minute = Math.floor(rand() * 60)
            if (date === AS_OF && hour === 21 && minute > 40) minute = Math.floor(rand() * 41) // data stops at 21:40
            const surge = date === AS_OF && SURGE.includes(id) && channel === 'card' && hour >= 13
            const r = rand()
            const status = r < (surge ? 0.36 : rate * 1.04) ? 'rejected' : r > 0.975 ? 'cancelled' : 'success'
            const amount = Math.round((AMT[category] * (0.4 + rand() * 1.2)) / 10) * 10
            out.push({ ts: `${date}T${p2(hour)}:${p2(minute)}:00`, merchant: id, category, channel, status, amount })
        }
    }
    return out.sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : 0))
}

// params: { from, to, merchant, category, channel, status, page, page_size }
// -> { items:[{ts, merchant, category, channel, status, amount}], total, page, page_size, summary:{count, amount, rejection_rate} }
function transactionsFor(p = {}) {
    TX = TX || buildTx()
    const rows = TX.filter((r) => (!p.from || r.ts.slice(0, 10) >= p.from) && (!p.to || r.ts.slice(0, 10) <= p.to)
        && (!p.merchant || r.merchant === p.merchant) && (!p.category || r.category === p.category)
        && (!p.channel || r.channel === p.channel) && (!p.status || r.status === p.status))
    const size = +p.page_size || 50, page = Math.max(1, +p.page || 1), total = rows.length
    return {
        items: rows.slice((page - 1) * size, page * size), total, page, page_size: size,
        summary: {
            count: total,
            amount: rows.reduce((a, r) => a + (r.status === 'success' ? r.amount : 0), 0),
            rejection_rate: total ? rows.filter((r) => r.status === 'rejected').length / total : 0,
        },
    }
}


/* ================= Forecast page (GET /forecast?include=history) =================
   14 days of history (30 Oct -> 12 Nov) + 7 days of estimate (13 -> 19 Nov). Delete this block once the backend is linked. */
const NRM = [560, 795, 1010, 1010, 1010, 1010, 1010, 560, 795, 1010, 1010, 1010, 1010, 1010] // 30 Oct .. 12 Nov (Friday = quiet day)
const NET_OV = { 2: 900, 6: 1100, 9: 1030, 13: 890 } // network-only deviations (1, 5, 8 and 12 Nov)
const P_DROP = [808, 500, 396, 960, 1000, 990, 940] // estimate 13 .. 19 Nov, with the drop on Sunday 15 Nov
const P_MILD = [880, 700, 760, 960, 1000, 990, 940]
const DROP = ['M017', 'M024', 'M031'], PEAK = ['M011', 'M002']
const NET_MARKS = [['2026-11-01', 'i_036'], ['2026-11-05', 'i_035'], ['2026-11-08', 'i_034'], ['2026-11-12', 'i_031']]
const dayAt = (i) => new Date(Date.UTC(2026, 9, 30 + i)).toISOString().slice(0, 10)

function forecastPage(p = {}) {
    const id = p.scope === 'merchant' && M[p.merchant] ? p.merchant : null
    const tot = Object.values(M).reduce((a, r) => a + r[5], 0)
    const share = id ? (M[id][5] / tot) * 1.05 : 1
    const cut = id && INCS.some((i) => i[2] === 'interruption' && i[1] === AS_OF && i[5].includes(id)) ? 0.29 : 1
    const history = NRM.map((v, i) => ({ date: dayAt(i), value: Math.round((id ? v * (i === 13 ? cut : 1) : NET_OV[i] ?? v) * share) }))
    const base = !id || DROP.includes(id) ? P_DROP : P_MILD
    const yhat = base.map((v, k) => ({ date: dayAt(14 + k), value: Math.round(v * share * (id && PEAK.includes(id) && k === 4 ? 1.15 : 1)) }))
    const markers = (id
        ? INCS.filter((i) => i[5].includes(id) && i[1] >= dayAt(0)).map((i) => [i[1], i[0]])
        : NET_MARKS).map(([date, incident_id]) => ({ date, incident_id, kind: 'anomaly' }))
    if (!id || DROP.includes(id)) markers.push({ date: '2026-11-15', incident_id: null, kind: 'expected_drop' })
    const alerts = [
        { date: '2026-11-15', type: 'expected_drop', merchants: DROP },
        { date: '2026-11-17', type: 'capacity_peak', merchants: PEAK },
    ].filter((a) => !id || a.merchants.includes(id))
    const n = id ? +id.slice(1) : 0
    return {
        history, yhat,
        lower: yhat.map((y) => y.value * 0.88), upper: yhat.map((y) => y.value * 1.1313),
        markers, alerts,
        backtest: id ? { folds: 3, mape: 0.08 + (n % 6) / 100, coverage: 0.78 + (n % 5) / 100 } : { folds: 3, mape: 0.094, coverage: 0.81 },
    }
}