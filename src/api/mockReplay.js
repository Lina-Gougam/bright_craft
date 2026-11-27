// Dummy data for GET /replay. Delete this file once the backend is linked.
import { incidentDetail } from './mockIncident'

const FIRST = '2026-10-25'
// network health per day, 25 Oct -> 12 Nov
const HEALTH = [91, 93, 94, 87, 90, 92, 89, 87, 92, 89, 91, 92, 93, 94, 91, 90, 87, 85, 82]
// [incident id, first day it is active, last day]
const ACTIVE = [
    ['h_001', '2026-10-28', '2026-10-29'], ['i_036', '2026-11-01', '2026-11-01'], ['i_033', '2026-11-03', '2026-11-12'],
    ['h_002', '2026-11-05', '2026-11-05'], ['i_035', '2026-11-06', '2026-11-06'], ['i_034', '2026-11-08', '2026-11-09'],
    ['i_031', '2026-11-12', '2026-11-12'], ['i_032', '2026-11-12', '2026-11-12'],
]

export function replayDays(lang = 'en') {
    return {
        days: HEALTH.map((health, k) => {
            const date = new Date(new Date(FIRST).getTime() + k * 864e5).toISOString().slice(0, 10)
            const incidents = ACTIVE.filter(([, from, to]) => from <= date && date <= to).map(([id, from]) => {
                const d = incidentDetail(id, lang)
                return { id, level: d.level, title: d.title, merchants: d.merchants, start_date: from }
            })
            return { date, health, incidents }
        }),
    }
}