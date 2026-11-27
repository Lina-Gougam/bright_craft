import { USE_MOCK, api } from './home'
import { compareOptions, comparePeers, compare } from './mockCompare'

// Compare page. The backend computes everything, the page only draws it.
// GET /compare/options -> { merchants:[id], categories:[key], clusters:[key], date_min, date_max }
// GET /compare/peers?merchant=M017 -> { items:[{ id, category, health }] }   (similar healthy merchants)
// GET /compare?mode=merchant|category|cluster|period&a&b&m&lang      (period: a and b are "from_to", m = merchant id or "all")
// -> { status:'ok'|'not_enough_history', min_days, days:{a,b}, names:{a,b},
//      kpis:[{ key, format:'num'|'money'|'pct'|'hours', a, b, diff (relative, a vs b), significant, p }],
//      dates:{a:[date],b:[date]}, series:{ [metric]:{a:[n],b:[n]} }, holidays:[{name,from,to}], step (days per point),
//      channels:{a:{card,online,mobile},b}, weekday:{a:[4 rows x 7 cols (Sun..Sat), 0-1],b},
//      anomalies:{a:[{date,type,impact,incident_id|null}],b}, shared:[date],
//      insights:[{ id, text, next, evidence:[text], links:[{type:'merchant'|'incident',id}] }] }
const wait = () => new Promise((r) => setTimeout(r, 400))
const call = async (path, p, mock) => {
    if (!USE_MOCK) return api(path, p)
    await wait()
    return mock(p)
}
export const getCompareOptions = () => call('/compare/options', {}, compareOptions)
export const getPeers = (p) => call('/compare/peers', p, comparePeers)
export const getCompare = (p) => call('/compare', p, compare)