// Dummy data for GET /clusters. Delete this file once the backend is linked.
const FROM = '2025-11-13', TO = '2026-11-12'
const DAY = 864e5
const iso = (ms) => new Date(ms).toISOString().slice(0, 10)
const rnd = (a, b) => ((Math.sin(a * 12.9898 + b * 78.233) * 43758.5453) % 1 + 1) % 1

// sample holiday windows (religious dates are approximate)
const HOLIDAYS = [
    ['Yennayer', '2026-01-11', '2026-01-13'], ['Eid al-Fitr', '2026-03-19', '2026-03-22'], ['Labour Day', '2026-04-30', '2026-05-02'],
    ['Eid al-Adha', '2026-05-26', '2026-05-29'], ['Independence Day', '2026-07-04', '2026-07-06'], ['Mawlid', '2026-08-25', '2026-08-26'],
    ['Revolution Day', '2026-10-31', '2026-11-02'],
].map(([name, from, to]) => ({ name, from, to }))

// category: merchants, typical duration (h), typical deviation, impact multiplier
const CATS = {
    grocery: { m: ['M017', 'M031'], dur: 5, dev: 0.3, k: 1.15 },
    pharmacy: { m: ['M024', 'M019'], dur: 14, dev: 0.2, k: 0.6 },
    fuel: { m: ['M003', 'M002'], dur: 3, dev: 0.7, k: 1.3 },
    restaurant: { m: ['M011'], dur: 10, dev: 0.45, k: 0.75 },
    retail: { m: ['M008'], dur: 19, dev: 0.58, k: 1 },
}
const CHANNELS = { M017: ['card', 'online'], M024: ['card', 'mobile'], M003: ['card'], M011: ['card', 'mobile'], M008: ['card', 'online'], M031: ['card', 'online', 'mobile'], M002: ['card', 'mobile'], M019: ['card', 'online'] }
// time band: first hour, width, typical impact, anomalies per category
const BANDS = { night: [0, 6, 28000, 6], morning: [6, 5, 75000, 10], midday: [11, 5, 190000, 12], evening: [16, 8, 115000, 10], holiday: [8, 14, 290000, 8] }
const TYPES = { night: ['interruption', 'atypical'], morning: ['sudden_drop', 'gradual_decline'], midday: ['rejection_rise', 'sudden_drop'], evening: ['surge', 'rejection_rise'], holiday: ['surge', 'atypical'] }

const holidayOn = (d) => HOLIDAYS.find((h) => h.from <= d && d <= h.to)
const start = Date.parse(FROM)
const TOTAL = Math.round((Date.parse(TO) - start) / DAY) + 1
const ALL_DAYS = Array.from({ length: TOTAL }, (_, i) => iso(start + i * DAY))
const NORMAL = ALL_DAYS.filter((d) => !holidayOn(d)), SPECIAL = ALL_DAYS.filter((d) => holidayOn(d))
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))

const POINTS = Object.entries(CATS).flatMap(([cat, c], ci) =>
    Object.entries(BANDS).flatMap(([band, [h0, w, imp, n]], bi) =>
        Array.from({ length: n }, (_, i) => {
            const r = (s) => rnd(i + 1 + bi * 40 + ci * 400, s)
            const days = band === 'holiday' ? SPECIAL : NORMAL
            const date = days[Math.floor(r(1) * days.length)]
            const merchant = c.m[Math.floor(r(2) * c.m.length)]
            const ch = CHANNELS[merchant]
            return {
                id: `a_${cat}_${band}_${i}`, band, date, merchant, category: cat,
                hour: h0 + Math.floor(r(3) * w),
                channel: ch[Math.floor(r(4) * ch.length)],
                type: TYPES[band][r(5) > 0.65 ? 1 : 0],
                duration: +clamp(c.dur + (r(6) + r(7) - 1) * 5, 0.5, 24).toFixed(1),
                deviation: +clamp(c.dev + (r(8) + r(9) - 1) * 0.16, 0.05, 0.9).toFixed(2),
                impact: Math.round(imp * c.k * (0.55 + r(10) * 0.9) / 100) * 100,
                holiday: holidayOn(date)?.name ?? null,
            }
        })))

export function mockClusters(p = {}) {
    const mode = p.mode === 'category' ? 'category' : 'time'
    const keys = Object.keys(mode === 'time' ? BANDS : CATS)
    const points = POINTS
        .filter((x) => (!p.merchant || x.merchant === p.merchant) && (!p.category || x.category === p.category) && (!p.channel || x.channel === p.channel))
        .map(({ band, ...x }) => ({ ...x, cluster: mode === 'time' ? band : x.category }))
    return {
        from: FROM, to: TO, total_days: TOTAL, holiday_days: SPECIAL.length, holidays: HOLIDAYS,
        clusters: keys.filter((k) => points.some((x) => x.cluster === k)).map((k) => ({ id: k, key: k })),
        points,
    }
}