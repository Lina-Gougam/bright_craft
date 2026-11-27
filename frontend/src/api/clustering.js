import { USE_MOCK, api } from './home'
import { mockClusters } from './mockClusters'

// Clustering page. GET /clusters?mode=time|category&merchant&category&channel&lang
// -> { from, to, total_days, holiday_days,
//      holidays:[{ name, from, to }],
//      clusters:[{ id, key, name? }]   (key: time -> night|morning|midday|evening|holiday, category -> grocery|...; name overrides the label)
//      points:[{ id, cluster (cluster id), date, hour (0-23), merchant, category, channel, type,
//                duration (hours), impact (DZD), deviation (0-1), holiday (name | null) }] }
// The backend decides which cluster each anomaly belongs to; the page only draws and summarises them.
export async function getClusters(p) {
    if (!USE_MOCK) return api('/clusters', p)
    await new Promise((r) => setTimeout(r, 400))
    return mockClusters(p)
}