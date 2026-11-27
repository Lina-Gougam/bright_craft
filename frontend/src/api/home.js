import { getMock, mockChat } from './mock'
import { mockMerchantRoute } from './mockMerchants'
import { incidentDetail, saveStatus, withSavedStatus } from './mockIncident'
import { replayDays } from './mockReplay'
import { evaluationData } from './mockEvaluation'

// true = dummy data (design preview) | false = real backend
export const USE_MOCK = true
export const CHAT_USE_MOCK = import.meta.env.VITE_CHAT_USE_MOCK === 'true'

// params.lang ('en' | 'fr' | 'ar') is sent to the backend so texts come back translated
export async function api(path, params = {}) {
  if (USE_MOCK) {
    await new Promise((r) => setTimeout(r, 400))
    return mockMerchantRoute(path, () => getMock(path, params.lang, params), params)
  }
  const q = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => v && q.set(k, v))
  const r = await fetch(`/api${path}?${q}`)
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

/* ---- Response shapes assumed from section 7 of the spec. Adjust HERE if the backend differs.
 summary: { title, body (may contain **bold**), status: 'Stable'|'Watch'|'Disrupted',
   network_health:{value,delta,spark[]}, active_incidents:{value,critical,spark[]},
   money_at_risk:{value,delta,spark[]}, txn_vs_usual:{value,spark[]} }
 incidents.items: { id, rank, level, title, impact, who_acts, ongoing, start_date }
 merchants.items: { id, category, health }
 trends (hourly): { points:[{ts,value}], expected_band:[{ts,lower,upper}] }
 forecast: { yhat:[{date,value}], lower:[], upper:[], alerts:[{date,type,text}] }
*/
export const getHealth = () => api('/health')
export const getFilters = () => api('/filters')
export const getSummary = (p) => api('/summary', p)
export const getIncidents = (p) => api('/incidents', { ...p, limit: '3' })
export const getHourly = (p) => api('/trends', { ...p, metric: 'count', granularity: 'hour' })
export const getForecast = (p) => api('/forecast', { scope: 'network', ...p })
export const getMerchants = (p) => api('/merchants', p)

// POST /chat -> { answer, evidence:[{source, fields}], refused, intent, language, suggestions }
export async function postChat(question, language) {
  if (CHAT_USE_MOCK) {
    await new Promise((r) => setTimeout(r, 700))
    return mockChat(question, language)
  }
  const apiLang = language === 'fr' || language === 'en' ? language : 'auto'
  const r = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, language: apiLang }),
  })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

// GET /chat/suggestions?language=en|fr -> { suggestions: [...] }
export async function getChatSuggestions(language) {
  if (CHAT_USE_MOCK) return null
  const apiLang = language === 'fr' ? 'fr' : 'en'
  const r = await fetch(`/api/chat/suggestions?language=${apiLang}`)
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

// Overview. kpis -> { count:{value,vs_usual,spark}, amount:{...}, rejection_rate:{value (0-1), vs_usual (points), spark} }
// trends -> { points:[{ts,value}], expected_band:[{ts,lower,upper,expected}], anomaly_markers:[{ts,anomaly_id}] }
// breakdown by=channel -> { items:[{key,count,success,rejected,cancelled}] } | by=category -> { items:[{key,amount}] }
// breakdown by=merchant_day -> { merchants:[id], days:[YYYY-MM-DD], cells:[[score 0-1 per day] per merchant] }
export const getKpis = (p) => api('/kpis', p)
export const getTrend = (p) => api('/trends', p)
export const getBreakdown = (p) => api('/breakdown', p)

// Incidents page: one call, the page then filters by level / type / status / date / score instantly.
// items: { id, rank, level, type, title, impact, who_acts, status, ongoing, start_date, end_date, score, merchants:[id],
//          members:[{id, merchant, date, type, score, impact}] }   (rank is the strict global rank, never renumbered)
export const getIncidentList = async (p) => {
  const d = await api('/incidents', { ...p, limit: '500' })
  return USE_MOCK ? withSavedStatus(d) : d
}

// Incident detail page. GET /incidents/:id?lang  (:id may be an incident id or an anomaly id)
// -> { id, level, type, title, score, status, ongoing, start_date, end_date, impact, who_acts, who_label, merchants:[id],
//      metric:'count'|'rate', observed, usual, happened (text), series (same shape as /trends, daily, 14 points),
//      compare:[{key,observed,usual,change}], insights:[text], factors:[{label,value,weight 0-1}], affected,
//      diagnosis:{merchants:[id], shared|null}, actions:[text], similar:[{id?,pct,title,date,days,outcome:'normal'|'dismissed',end?}],
//      evidence:{observed:[from,to], reference:[from,to], used, affected, amount}, typeNames:{en,fr,ar}, indicatorNames:{en,fr,ar} }
// PATCH /incidents/:id { status, note }        POST /incidents/:id/sms { to:'merchant'|'bank', language, text }
const wait = () => new Promise((r) => setTimeout(r, 500))
const send = async (url, method, body) => {
  const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}
export async function getIncident(id, lang) {
  if (!USE_MOCK) return api(`/incidents/${id}`, { lang })
  await wait()
  return incidentDetail(id, lang)
}
export async function updateIncident(id, body) {
  if (!USE_MOCK) return send(`/api/incidents/${id}`, 'PATCH', body)
  await wait()
  return saveStatus(id, body.status)
}
// the backend finds the phone number of the recipient and sends the SMS
export async function sendSms(id, body) {
  if (!USE_MOCK) return send(`/api/incidents/${id}/sms`, 'POST', body)
  await wait()
  return { ok: true, demo: true } // demo mode: nothing is really sent
}

// Merchants. GET /merchants items also need: active_anomalies, is_new, spark[]
// GET /merchants/:id -> { id, category, health, first_seen, history_days, confidence:'High'|'Medium'|'Low',
//   kpis:{count,amount,rejection_rate} (last 7 days), channels:{card,online,mobile (percent)}, weekday:[4 rows x 7 cols (Sun..Sat), 0-1],
//   anomalies:[{incident_id,date,type,level,status}], recent:[{ts,channel,status,amount}] }
export const getMerchant = (id, p) => api(`/merchants/${id}`, p)

// Transactions. GET /transactions?from&to&merchant&category&channel&status&page&page_size=50
// -> { items:[{ ts, merchant, category, channel, status:'success'|'rejected'|'cancelled', amount }], total,
//      summary:{ count, amount (successful only, DZD), rejection_rate (0-1) } }   (summary covers ALL pages of the filter)
// CSV export: GET /export/transactions.csv with the same filters (no page / page_size).
export const getTransactions = (p) => api('/transactions', p)

// Forecast page. GET /forecast?include=history&scope=network|merchant&merchant=M017&lang
// -> { history:[{date,value}]  (14 days up to data_as_of),
//      yhat:[{date,value}], lower:[], upper:[]  (next 7 days, same length),
//      markers:[{ date, incident_id | null, kind:'anomaly'|'expected_drop' }]  (incident_id opens that incident; null = future estimate),
//      alerts:[{ date, type:'expected_drop'|'capacity_peak', merchants:[id] }],
//      backtest:{ folds, mape (0-1), coverage (0-1) } }
export const getForecastPage = (p) => api('/forecast', { include: 'history', ...p })

// Replay page. GET /replay?lang -> { days:[{ date, health, incidents:[{id, level, title, merchants:[id], start_date}] }] }
// (oldest first; each day must be computed only with the data available up to that day)
export async function getReplay(lang) {
  if (!USE_MOCK) return api('/replay', { lang })
  await new Promise((r) => setTimeout(r, 400))
  return replayDays(lang)
}

// Evaluation page. GET /evaluation?lang
// -> { metrics:{ precision, recall, f1, false_positive_rate (0-1) },
//      quality:{ duplicates_removed, missing_merchant_or_date, invalid_dates, missing_amounts, negative_amounts, zero_amounts },
//      pr_curve:{ chosen:[{recall,precision}], rejected:[{recall,precision}] }  (0-1, recall ascending),
//      comparison:{ chosen:{ name, pr_auc, episode_precision }, rejected:{ name, pr_auc, episode_precision } },
//      thresholds:{ detection, critical:{ score, top_impact_pct }, high, medium, low:[from,to], review_minutes, analyst_cost_per_minute },
//      backtest:{ mape (0-1), coverage (0-1) } }
export async function getEvaluation(lang) {
  if (!USE_MOCK) return api('/evaluation', { lang })
  await new Promise((r) => setTimeout(r, 400))
  return evaluationData()
}