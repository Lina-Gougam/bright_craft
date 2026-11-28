import { USE_MOCK, api } from './home'

// Additive AI-feature endpoints merged into the backend (Tasks A, B, D, F, G, I).
// Same USE_MOCK / api() convention as every other file in src/api/ -- when USE_MOCK
// is flipped to false (see api/home.js), these call the real FastAPI endpoints
// added in backend/app/api/ai_features.py.
const wait = () => new Promise((r) => setTimeout(r, 300))
const send = async (url, method, body) => {
  const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(String(r.status))
  return r.json()
}

// GET /new-merchant/:id -> Task A cold-start baseline estimate for a merchant with little history
export async function getNewMerchantBaseline(merchantId, lang) {
  if (!USE_MOCK) return api(`/new-merchant/${merchantId}`, { lang })
  await wait()
  return {
    merchant_id: merchantId,
    estimates: [{
      merchant_id: merchantId, date: new Date().toISOString().slice(0, 10), active_days: 6,
      own_weight: 0.55, method: 'hybrid(count=knn_k5_euclidean, amount=category_median)',
      category: 'Retail', usual_count: 12.4, usual_amount: 5230, low_confidence: true,
      explanation: '(demo data) Peer-based estimate while this merchant builds up its own history.',
    }],
  }
}

// GET /contactless-alerts?limit -> Task A business rule: merchants near the contactless limit
export async function getContactlessAlerts(limit = 50) {
  if (!USE_MOCK) return api('/contactless-alerts', { limit: String(limit) })
  await wait()
  return {
    items: [
      { merchant_id: 'MER-3964', rank: 1, queue_category: 'contactless_limit', payments: 285,
        first_date: '2026-09-01', last_date: '2026-11-13', highest_amount: 2500, total_amount: 99000,
        recent_payments: 73, recent_amount: 182000, other_attempts: 11, status: 'unconfirmed_draft',
        limit_dzd: 2500, message_en: '(demo data) UNCONFIRMED DRAFT - not sent.' },
    ],
  }
}

// GET /shared-incidents?from&to -> Task B: multi-merchant outage detector
export async function getSharedIncidents(dateFrom, dateTo) {
  if (!USE_MOCK) return api('/shared-incidents', { from: dateFrom, to: dateTo })
  await wait()
  return {
    items: [
      { id: 1, date: '2026-11-05', scope: 'channel', value: 'E-commerce (CIB / Edahabia)',
        observed_rate: 0.426, usual_rate: 0.025, n_affected: 27, n_active_merchants: 36,
        affected_share: 0.75, explanation: '(demo data) Shared channel incident: elevated decline rate across many merchants at once.' },
    ],
  }
}

// GET /slow-degradation?merchant -> Task D: slow, gradual degradation warnings
export async function getSlowDegradation(merchant) {
  if (!USE_MOCK) return api('/slow-degradation', merchant ? { merchant } : {})
  await wait()
  return { items: [] }
}

// GET /threshold-simulation -> Task F: alert threshold simulator (real + synthetic rows)
export async function getThresholdSimulation() {
  if (!USE_MOCK) return api('/threshold-simulation', {})
  await wait()
  const row = (u, saved) => ({
    unit_threshold: u, raw_threshold: u, is_saved_threshold: saved, alerts: 100 - u * 10,
    true_found: 80 - u * 5, missed: u * 2, false_alarms: 20 - u, precision: 0.6 + u * 0.03,
    recall: 0.9 - u * 0.02, episode_precision: 0.7, episode_recall: 0.8, review_minutes: 5,
  })
  return {
    real: [0, 0.5, 1, 1.5, 2].map((u) => row(u, u === 0.5)),
    synthetic: [0, 0.5, 1, 1.5, 2].map((u) => row(u, u === 0.5)),
    note: '(demo data)',
  }
}

// GET /bank-report/:id -> Task I: one-click merchant brief (markdown) for the bank
export async function getBankReport(merchantId) {
  if (!USE_MOCK) return api(`/bank-report/${merchantId}`, {})
  await wait()
  return { merchant_id: merchantId, markdown: `# Merchant Brief: ${merchantId}\n\n*(demo data) Generated locally.*\n\nOperational anomaly monitoring only.` }
}

// POST /anomaly-feedback { anomaly_id, action, reason, actor } -> Task G operator feedback
export async function submitAnomalyFeedback(anomalyId, action, reason, actor) {
  if (!USE_MOCK) return send('/api/anomaly-feedback', 'POST', { anomaly_id: anomalyId, action, reason, actor })
  await wait()
  return { anomaly_id: anomalyId, action, reason, actor, ts: new Date().toISOString() }
}

// GET /anomaly-feedback?anomaly_id -> Task G feedback log
export async function getFeedbackLog(anomalyId) {
  if (!USE_MOCK) return api('/anomaly-feedback', anomalyId ? { anomaly_id: anomalyId } : {})
  await wait()
  return { items: [] }
}

// GET /incidents/:id/feedback-adjustment -> Task G: informational priority nudge
// (deliberately NOT folded into the incident's own priority_score/rank -- see report)
export async function getFeedbackAdjustment(incidentId) {
  if (!USE_MOCK) return api(`/incidents/${incidentId}/feedback-adjustment`, {})
  await wait()
  return { incident_id: incidentId, priority_score_adjustment: 0 }
}
