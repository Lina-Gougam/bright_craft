import { getMock, mockChat } from './mock'

// true = dummy data (design preview) | false = real backend
export const USE_MOCK = true

// params.lang ('en' | 'fr' | 'ar') is sent to the backend so texts come back translated
export async function api(path, params = {}) {
  if (USE_MOCK) {
    await new Promise((r) => setTimeout(r, 400))
    return getMock(path, params.lang)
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
export const getMerchants = () => api('/merchants')

// POST /chat -> { answer, evidence:[{source, fields}], refused }
export async function postChat(question, language) {
  if (USE_MOCK) {
    await new Promise((r) => setTimeout(r, 700))
    return mockChat(question, language)
  }
  const r = await fetch('/api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question, language }) })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}