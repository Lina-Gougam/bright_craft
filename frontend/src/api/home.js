import { getMock, mockChat } from './mock'
import { mockMerchantRoute } from './mockMerchants'
import { incidentDetail, isStaticSimilarCase, saveStatus, similarPastCases, withSavedStatus } from './mockIncident'
import { replayDays } from './mockReplay'
import { evaluationData } from './mockEvaluation'
import { T } from '../i18n/translations'
import { ID } from '../i18n/incidentT'

// true = dummy data (design preview) | false = real backend
export const USE_MOCK = true
export const CHAT_USE_MOCK = import.meta.env.VITE_CHAT_USE_MOCK === 'true'

// params.lang ('en' | 'fr' | 'ar') is sent to the backend so texts come back translated
export async function api(path, params = {}, useMock = USE_MOCK) {
  if (useMock) {
    await new Promise((r) => setTimeout(r, 400))
    return mockMerchantRoute(path, () => getMock(path, params.lang, params), params)
  }
  const q = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => v && q.set(k, v))
  const r = await fetch(`/api${path}?${q}`)
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

// Home uses these explicit live adapters while other pages remain in mock mode.
export const getHealth = () => api('/health')
export const getFilters = () => api('/filters')
export const getSummary = (p) => api('/summary', p)
export const getIncidents = (p) => api('/incidents', { ...p, limit: '3' })
export const getHourly = (p) => api('/trends', { ...p, metric: 'count', granularity: 'hour' })
export const getForecast = (p) => api('/forecast', { scope: 'network', ...p })
export const getMerchants = (p) => api('/merchants', p)

export const getHomeHealth = () => api('/health', {}, false)
export async function getHomeFilters() {
  const response = await api('/filters', {}, false)
  return {
    ...response,
    merchants: response.merchants.map((merchant) => merchant.id),
  }
}

export async function getBackendTransactions(params) {
  const response = await api('/transactions', params, false)
  return {
    ...response,
    items: response.items.map(({ merchant_id, status_group, ...item }) => ({
      ...item,
      merchant: merchant_id,
      status: status_group,
    })),
  }
}

export async function getHomeSummary(date) {
  const current = await api('/summary', date ? { date } : {}, false)
  let moneyDelta = null

  if (current.date) {
    const previousDate = new Date(`${current.date}T00:00:00Z`)
    previousDate.setUTCDate(previousDate.getUTCDate() - 7)
    const previous = await api('/summary', { date: previousDate.toISOString().slice(0, 10) }, false)
    if (previous.money_at_risk > 0) {
      moneyDelta = Math.round(((current.money_at_risk - previous.money_at_risk) / previous.money_at_risk) * 100)
    }
  }

  return {
    date: current.date,
    status: current.status,
    network_health: {
      value: current.network_health,
      delta: current.network_health_change,
      spark: [],
    },
    active_incidents: {
      value: current.active_incidents.total,
      critical: current.active_incidents.by_level.Critical,
      spark: [],
    },
    money_at_risk: {
      value: current.money_at_risk,
      delta: moneyDelta,
      spark: [],
    },
    txn_vs_usual: {
      value: current.txn_vs_usual == null ? null : current.txn_vs_usual * 100,
      spark: [],
    },
  }
}

export async function getHomeIncidents(params) {
  const response = await api('/incidents', {
    from: params.from,
    to: params.to,
    merchant: params.merchant,
    limit: '3',
  }, false)
  return {
    ...response,
    items: response.items.map((incident) => ({
      ...incident,
      impact: incident.impact_dzd,
      ongoing: ['Active', 'Acknowledged', 'Recovering'].includes(incident.status),
    })),
  }
}

export function getHomeHourly(params) {
  return api('/trends', {
    from: params.date,
    to: params.date,
    merchant: params.merchant,
    category: params.category,
    channel: params.channel,
    metric: 'count',
    granularity: 'hour',
  }, false)
}

export async function getHomeForecast() {
  const response = await api('/forecast', { scope: 'network', metric: 'txn_count' }, false)
  return {
    yhat: response.forecast.map((point) => ({ date: point.date, value: point.yhat })),
    lower: response.forecast.map((point) => point.lower),
    upper: response.forecast.map((point) => point.upper),
    alerts: response.alerts.map((alert) => ({ date: alert.date, type: alert.alert })),
  }
}

export async function getHomeMerchants(params = {}) {
  const response = await api('/merchants', {
    search: params.merchant,
    category: params.category,
    sort: 'health',
    order: 'asc',
  }, false)
  return {
    ...response,
    items: response.items.slice(0, 8).map((merchant) => ({
      ...merchant,
      health: merchant.health?.score ?? null,
      spark: [],
    })),
  }
}

export function getHomeCategoryBreakdown(params) {
  return api('/breakdown', { ...params, by: 'category' }, false)
}

export async function getOverviewKpis(params) {
  const response = await api('/kpis', params, false)
  const percent = (value) => value == null ? null : value * 100
  return {
    count: { value: response.count, vs_usual: percent(response.vs_usual.count), spark: [] },
    amount: { value: response.amount, vs_usual: percent(response.vs_usual.amount), spark: [] },
    rejection_rate: {
      value: response.rejection_rate,
      vs_usual: percent(response.vs_usual.rejection_rate),
      spark: [],
    },
  }
}

export async function getOverviewTrend(params, metric, granularity) {
  const response = await api('/trends', {
    ...params,
    metric: metric === 'rate' ? 'rejection_rate' : metric,
    granularity,
  }, false)
  return {
    ...response,
    points: response.points.map((point) => ({
      ts: point.ts || `${point.date}T00:00:00Z`,
      value: point.value,
    })),
    anomaly_markers: granularity === 'day'
      ? response.anomaly_markers.map((marker) => ({ ...marker, ts: `${marker.date}T00:00:00Z` }))
      : [],
  }
}

export function getOverviewBreakdown(params, by) {
  return api('/breakdown', { ...params, by }, false)
}

export async function getOverviewMerchants(params) {
  const response = await api('/merchants', {
    search: params.merchant,
    category: params.category,
    sort: 'health',
    order: 'asc',
  }, false)
  let channelMerchantIds = null

  if (params.channel) {
    const breakdown = await api('/breakdown', {
      by: 'merchant',
      channel: params.channel,
      category: params.category,
      merchant: params.merchant,
    }, false)
    channelMerchantIds = new Set(breakdown.items.map((item) => item.key))
  }

  return {
    ...response,
    items: response.items
      .filter((merchant) => !channelMerchantIds || channelMerchantIds.has(merchant.id))
      .map((merchant) => ({
        ...merchant,
        health: merchant.health?.score ?? null,
        spark: [],
      })),
  }
}

export async function getBackendMerchants(params = {}) {
  const { category, channel, from, to, merchant } = params
  const [response, channelBreakdown] = await Promise.all([
    api('/merchants', { category }, false),
    channel
      ? api('/breakdown', { by: 'merchant', from, to, category, channel }, false)
      : Promise.resolve(null),
  ])
  const channelMerchantIds = channelBreakdown
    ? new Set(channelBreakdown.items.map((item) => item.key))
    : null
  return {
    ...response,
    items: response.items
      .filter((item) => !merchant || item.id === merchant)
      .filter((item) => !channelMerchantIds || channelMerchantIds.has(item.id))
      .map((item) => ({
        ...item,
        health: item.health?.score ?? null,
        spark: [],
      })),
  }
}

export function getBackendMerchant(id, params = {}) {
  return api(`/merchants/${encodeURIComponent(id)}`, params, false)
}

export async function getBackendMerchantSeries(id, params) {
  const metric = params.metric === 'rate' ? 'rejection_rate' : params.metric
  const response = await api(`/merchants/${encodeURIComponent(id)}/series`, { ...params, metric }, false)
  const indexedPoints = response.points.map((point, index) => ({ point, index }))
  const plottedPoints = indexedPoints.filter(({ point }) => point.value != null)
  const hasExpectedSeries = plottedPoints.every(({ index }) => response.expected[index] != null)
  const hasBounds = plottedPoints.every(({ index }) => response.lower[index] != null && response.upper[index] != null)
  return {
    points: plottedPoints
      .map(({ point }) => ({ ts: `${point.date}T00:00:00Z`, value: point.value })),
    expected: hasExpectedSeries
      ? plottedPoints.map(({ index }) => response.expected[index])
      : [],
    expected_band: hasBounds
      ? plottedPoints.map(({ index }) => ({
          lower: response.lower[index],
          upper: response.upper[index],
          expected: response.expected[index],
        }))
      : [],
    anomaly_markers: response.anomalies.map((anomaly) => ({
      ts: `${anomaly.date}T00:00:00Z`,
      anomaly_id: anomaly.anomaly_id,
    })),
  }
}

export async function getBackendMerchantTransactions(id, params = {}) {
  const response = await api('/transactions', {
    ...params,
    merchant: id,
    page: '1',
    page_size: '6',
  }, false)
  return response.items.map((item) => ({
    ts: item.ts,
    channel: item.channel,
    status: item.status_group,
    amount: item.amount,
  }))
}

export async function getOverviewHeat(params) {
  const response = await api('/trends', {
    ...params,
    metric: 'count',
    granularity: 'day',
  }, false)
  const scoreByMerchant = new Map()
  const scoreByCell = new Map()

  response.anomaly_markers.forEach((marker) => {
    scoreByMerchant.set(marker.merchant_id, Math.max(scoreByMerchant.get(marker.merchant_id) ?? 0, marker.score))
    const cellKey = `${marker.merchant_id}:${marker.date}`
    scoreByCell.set(cellKey, Math.max(scoreByCell.get(cellKey) ?? 0, marker.score))
  })

  const merchants = [...scoreByMerchant.keys()]
    .sort((a, b) => scoreByMerchant.get(b) - scoreByMerchant.get(a) || a.localeCompare(b))
    .slice(0, 12)
  const days = response.points.map((point) => point.date)
  return {
    merchants,
    days,
    cells: merchants.map((merchant) => days.map((day) => scoreByCell.get(`${merchant}:${day}`) ?? 0)),
  }
}

// POST /chat -> { answer, evidence:[...], provider_used, refused, latency_ms, intent, language, suggestions }
export async function postChat(message, language, uiContext = null, provider = 'auto') {
  if (CHAT_USE_MOCK && provider === 'auto') {
    await new Promise((r) => setTimeout(r, 700))
    return { ...mockChat(message, language), provider_used: 'Template', latency_ms: 12 }
  }
  const apiLang = language === 'fr' || language === 'en' || language === 'dz' ? language : 'auto'
  const payload = { message, lang: apiLang, provider }
  if (uiContext && (uiContext.merchant_id || uiContext.date_range)) {
    payload.ui_context = uiContext
  }
  const r = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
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

// Generic API adapters retained for pages that still use the mock-shaped response contract.
export const getKpis = (p) => api('/kpis', p)
export const getTrend = (p) => api('/trends', p)
export const getBreakdown = (p) => api('/breakdown', p)

// Mock-mode incident list; live incidents use getBackendIncidentList below.
export const getIncidentList = async (p) => {
  if (!USE_MOCK) return getBackendIncidentList(p)
  const d = await api('/incidents', { ...p, limit: '500' })
  return withSavedStatus(d)
}

async function getAllBackendIncidents(params) {
  const items = []
  let response
  do {
    response = await api('/incidents', {
      ...params,
      limit: '200',
      offset: String(items.length),
    }, false)
    items.push(...response.items)
  } while (items.length < response.total && response.items.length > 0)
  return { ...response, items }
}

export async function getBackendIncidentList(params) {
  const { category, channel, ...filters } = params
  const incidentFilters = {
    from: filters.from,
    to: filters.to,
    merchant: filters.merchant,
    min_score: filters.min_score,
    include_low: filters.include_low,
  }
  const [incidents, dismissed, categoryMerchants, channelMerchants] = await Promise.all([
    getAllBackendIncidents(incidentFilters),
    getAllBackendIncidents({ ...incidentFilters, status: 'Dismissed' }),
    category ? api('/merchants', { category }, false) : Promise.resolve(null),
    channel ? api('/breakdown', {
      by: 'merchant',
      from: filters.from,
      to: filters.to,
      category,
      channel,
    }, false) : Promise.resolve(null),
  ])
  const merchantSets = [
    categoryMerchants && new Set(categoryMerchants.items.map((merchant) => merchant.id)),
    channelMerchants && new Set(channelMerchants.items.map((merchant) => merchant.key)),
  ].filter(Boolean)
  const uniqueItems = new Map([...incidents.items, ...dismissed.items].map((item) => [item.id, item]))
  const items = [...uniqueItems.values()]
    .filter((incident) => merchantSets.length === 0 || incident.merchants.some(
      (merchantId) => merchantSets.every((merchantSet) => merchantSet.has(merchantId)),
    ))
    .sort((a, b) => a.rank - b.rank)
    .map((incident) => ({
      ...incident,
      impact: incident.impact_dzd,
      ongoing: ['Active', 'Acknowledged', 'Recovering'].includes(incident.status),
    }))
  return { ...incidents, items, total: items.length }
}

export function getBackendIncidentMembers(id) {
  return api(`/incidents/${id}`, {}, false)
}

export async function getBackendIncidentDetail(rawId, lang = 'en') {
  let incidentId = rawId
  let anomaly = null
  if (/^a_\d+$/.test(rawId)) {
    anomaly = await api(`/anomalies/${rawId}`, {}, false)
    if (!anomaly.incident_id) throw new Error(`Anomaly ${rawId} is not linked to an incident`)
    incidentId = anomaly.incident_id
  }

  const incident = await api(`/incidents/${encodeURIComponent(incidentId)}`, {}, false)
  if (!anomaly && incident.members.length > 0) {
    anomaly = await api(`/anomalies/${incident.members[0].id}`, {}, false)
  }
  if (!anomaly) throw new Error(`Incident ${incidentId} has no anomaly details`)

  const merchantId = anomaly.merchant?.id ?? incident.merchants[0]?.id
  const indicator = anomaly?.indicator?.toLowerCase() ?? ''
  const metric = indicator.includes('rejection') || indicator.includes('rate') ? 'rate' : 'count'
  const sourceMetric = metric === 'rate' ? 'rejection_rate' : 'count'
  let series = { points: [], expected: [], expected_band: [], anomaly_markers: [] }

  if (merchantId) {
    const from = new Date(`${incident.start_date}T00:00:00Z`)
    from.setUTCDate(from.getUTCDate() - 13)
    const fromDate = from.toISOString().slice(0, 10)
    const response = await api(`/merchants/${encodeURIComponent(merchantId)}/series`, {
      metric: sourceMetric,
      from: fromDate,
      to: incident.end_date,
    }, false)
    const aligned = response.points
      .map((point, index) => ({
        ts: point.date,
        value: point.value,
        expected: response.expected[index],
        lower: response.lower[index],
        upper: response.upper[index],
      }))
      .filter((point) => Number.isFinite(point.value))
    const hasExpected = aligned.length > 1 && aligned.every((point) => Number.isFinite(point.expected))
    const hasBand = aligned.length > 1 && aligned.every((point) => Number.isFinite(point.lower) && Number.isFinite(point.upper))
    series = {
      points: aligned.map(({ ts, value }) => ({ ts, value })),
      expected: hasExpected ? aligned.map((point) => point.expected) : [],
      expected_band: hasBand
        ? aligned.map((point) => ({
          ts: point.ts,
          expected: point.expected,
          lower: point.lower,
          upper: point.upper,
        }))
        : [],
      anomaly_markers: incident.members
        .filter((member) => member.merchant_id === merchantId)
        .map((member) => ({ ts: member.date, anomaly_id: member.id, incident_id: incident.id })),
    }
  }

  const [detail, evidence] = await Promise.all([
    Promise.resolve(anomaly),
    api(`/anomalies/${anomaly.id}/evidence`, {}, false),
  ])
  const language = ['en', 'fr', 'ar'].includes(lang) ? lang : 'en'
  const merchantIds = incident.merchants.map((merchant) => merchant.id)
  const typeNames = Object.fromEntries(
    ['en', 'fr', 'ar'].map((key) => [key, T[key].inc2.types[incident.type] || incident.type]),
  )
  const indicatorNames = Object.fromEntries(
    ['en', 'fr', 'ar'].map((key) => [key, ID[key].measure[metric]]),
  )
  const observed = Number.isFinite(detail.observed)
    ? detail.observed
    : metric === 'rate' ? evidence.rates.rejection_rate : evidence.counts.txn_count
  const usual = Number.isFinite(detail.expected)
    ? detail.expected
    : metric === 'rate' ? evidence.rates.expected_rej_rate : evidence.counts.expected_count
  if (!Number.isFinite(observed) || !Number.isFinite(usual)) {
    throw new Error(`Incident ${incidentId} has no observed or expected value`)
  }
  const rawFactors = Array.isArray(detail.factors) ? detail.factors : []
  const factors = rawFactors.map((factor) => ({
    label: factor.label || factor.signal,
    value: factor.text || '',
    weight: Math.max(0, Math.min(1, Number(factor.model_effect) || 0)),
  }))
  const peerCount = evidence.peers.merchants_flagged_that_day
  const peerInsight = {
    en: peerCount === 1
      ? 'One other merchant in this category was flagged on the same day.'
      : `${peerCount} other merchants in this category were flagged on the same day.`,
    fr: peerCount === 1
      ? 'Un autre commerçant de cette catégorie a été signalé le même jour.'
      : `${peerCount} autres commerçants de cette catégorie ont été signalés le même jour.`,
    ar: `تم رصد ${peerCount} تجار آخرين في هذه الفئة في اليوم نفسه.`,
  }
  const scoreChange = metric === 'rate'
    ? Math.round((observed - usual) * 100)
    : detail.change_pct

  return {
    source: 'backend',
    id: incident.id,
    level: incident.level,
    type: incident.type,
    title: `${typeNames[language]} - ${merchantIds.join(', ')}`,
    score: detail.score,
    status: incident.status,
    ongoing: ['Active', 'Acknowledged', 'Recovering'].includes(incident.status),
    start_date: incident.start_date,
    end_date: incident.end_date,
    impact: incident.impact_dzd,
    who_acts: incident.who_acts,
    who_label: incident.who_acts || detail.who_acts,
    merchants: merchantIds,
    metric,
    observed,
    usual,
    happened: detail.explanation,
    series,
    compare: [{ key: metric, observed, usual, change: scoreChange }],
    insights: [peerInsight[language]],
    factors,
    affected: detail.impact_txn,
    diagnosis: {
      merchants: merchantIds,
      shared: incident.shared_factor,
    },
    actions: incident.first_actions.map((action) => (
      typeof action === 'string' ? action : action.text
    )),
    similar: similarPastCases(incident.id, language),
    evidence: {
      observed: [evidence.windows.observed.from, evidence.windows.observed.to],
      reference: [evidence.windows.baseline.from, evidence.windows.baseline.to],
      used: evidence.counts.transactions_used_baseline,
      affected: detail.impact_txn,
      amount: evidence.amounts.impact_dzd,
    },
    typeNames,
    indicatorNames,
  }
}

const wait = () => new Promise((r) => setTimeout(r, 500))
const send = async (url, method, body) => {
  const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}
export async function getIncident(id, lang) {
  if (isStaticSimilarCase(id)) {
    const detail = incidentDetail(id, lang)
    if (!detail) throw new Error(`Static incident ${id} was not found`)
    return detail
  }
  return getBackendIncidentDetail(id, lang)
}
export async function updateIncident(id, body) {
  if (isStaticSimilarCase(id)) return saveStatus(id, body.status)
  return updateBackendIncidentStatus(id, body)
}
export function updateBackendIncidentStatus(id, body) {
  return send(`/api/incidents/${id}/status`, 'POST', body)
}
// the backend finds the phone number of the recipient and sends the SMS
export async function sendSms(id, body) {
  if (!USE_MOCK && !isStaticSimilarCase(id)) return send(`/api/incidents/${id}/sms`, 'POST', body)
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

export async function getBackendForecastPage({ scope = 'network', merchant, history_days = 14 }) {
  const forecast = await api('/forecast', {
    scope,
    merchant: scope === 'merchant' ? merchant : undefined,
    metric: 'txn_count',
    history_days,
  }, false)
  const alertParams = { days: '7', scope: 'merchant', limit: '500', offset: '0' }
  const firstAlertPage = await api('/forecast/alerts', alertParams, false)
  const alertItems = [...firstAlertPage.items]

  while (alertItems.length < firstAlertPage.total) {
    const nextPage = await api('/forecast/alerts', {
      ...alertParams,
      offset: String(alertItems.length),
    }, false)
    if (nextPage.items.length === 0) break
    alertItems.push(...nextPage.items)
  }

  const groupedAlerts = new Map()
  alertItems.forEach((alert) => {
    if (alert.target !== 'txn_count' || !alert.merchant_id
      || (scope === 'merchant' && alert.merchant_id !== merchant)) return

    const key = `${alert.date}:${alert.alert}`
    if (!groupedAlerts.has(key)) {
      groupedAlerts.set(key, { date: alert.date, type: alert.alert, merchants: [] })
    }
    const group = groupedAlerts.get(key)
    if (!group.merchants.includes(alert.merchant_id)) group.merchants.push(alert.merchant_id)
  })
  const alerts = [...groupedAlerts.values()]
    .sort((a, b) => a.date.localeCompare(b.date) || a.type.localeCompare(b.type))

  const backtestRow = (tableName) => {
    const table = forecast.backtest?.tables?.[tableName]
    if (!table?.columns || !Array.isArray(table.rows)) return null
    const indexes = Object.fromEntries(table.columns.map((column, index) => [column, index]))
    const values = table.rows.find((row) => row[indexes.target] === 'transaction_count'
      && row[indexes.level] === scope
      && row[indexes.method] === forecast.method)
    return values
      ? Object.fromEntries(table.columns.map((column, index) => [column, values[index]]))
      : null
  }
  const holdout = backtestRow('forecast_holdout')
  const interval = backtestRow('forecast_interval_coverage')

  return {
    history: forecast.history,
    yhat: forecast.forecast.map(({ date, yhat }) => ({ date, value: yhat })),
    lower: forecast.forecast.map((point) => point.lower),
    upper: forecast.forecast.map((point) => point.upper),
    markers: alerts.map((alert) => ({ date: alert.date, incident_id: null, kind: alert.type })),
    alerts,
    backtest: {
      method: forecast.method,
      sampleCount: holdout?.n ?? null,
      mape: Number.isFinite(holdout?.['MAPE_%']) ? holdout['MAPE_%'] / 100 : null,
      coverage: Number.isFinite(interval?.['coverage_%']) ? interval['coverage_%'] / 100 : null,
    },
  }
}

// Replay page. GET /replay?lang -> { days:[{ date, health, incidents:[{id, level, title, merchants:[id], start_date}] }] }
// (oldest first; each day must be computed only with the data available up to that day)
export async function getReplay(lang) {
  if (!USE_MOCK) return api('/replay', { lang })
  await new Promise((r) => setTimeout(r, 400))
  return replayDays(lang)
}

export async function getBackendReplayDays() {
  const response = await api('/replay/days', {}, false)
  return response.items
}

async function getReplayActiveIncidents(date) {
  const items = []
  let response
  do {
    response = await api('/incidents', {
      date,
      active_only: true,
      limit: '200',
      offset: String(items.length),
    }, false)
    items.push(...response.items)
  } while (items.length < response.total && response.items.length > 0)
  return items
}

export async function getBackendReplayDay(date) {
  const [replay, activeIncidents] = await Promise.all([
    api('/replay', { date }, false),
    getReplayActiveIncidents(date),
  ])
  return { ...replay, active_incident_items: activeIncidents }
}

export async function getBackendReplayChannelMerchants(date, filters) {
  const response = await api('/breakdown', {
    by: 'merchant',
    from: date,
    to: date,
    channel: filters.channel,
    category: filters.category,
    merchant: filters.merchant,
  }, false)
  return response.items.map((item) => item.key)
}

export const getBackendEvaluation = () => api('/evaluation', {}, false)

// Design-preview data for consumers that explicitly opt into the mock adapter.
export async function getEvaluation(lang) {
  if (!USE_MOCK) return api('/evaluation', { lang })
  await new Promise((r) => setTimeout(r, 400))
  return evaluationData()
}