import { USE_MOCK, api } from './home'
import { getMock } from './mock'
import { withSavedStatus } from './mockIncident'

// Admin alerts.
// GET  /incidents?lang&limit=500      -> same items as the Incidents page (checked every minute)
// GET  /alert-settings                -> { email_enabled, email, min_level: 'Critical'|'High' }
// PUT  /alert-settings      (same body)
// POST /alert-settings/test { email, lang }
// The BACKEND must send the emails: after each detection run, for every NEW active incident at or above
// min_level, it sends one email to `email` (once per incident). A web page cannot send email by itself.
const KEY = 'satim-alert-settings'
const DEFAULTS = { email_enabled: false, email: '', min_level: 'High' }
const wait = () => new Promise((r) => setTimeout(r, 400))
const send = async (url, method, body) => {
    const r = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
    if (!r.ok) throw new Error(String(r.status))
    return r.json()
}

// no period / merchant filters here: an emergency must be reported whatever the admin is looking at
export async function getAlertIncidents(lang) {
    if (!USE_MOCK) return api('/incidents', { lang, limit: '500' })
    await wait()
    return withSavedStatus(getMock('/incidents', lang, {}))
}

export async function getAlertSettings() {
    if (!USE_MOCK) return api('/alert-settings')
    try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY)) } } catch { return DEFAULTS }
}

export async function saveAlertSettings(body) {
    if (!USE_MOCK) return send('/api/alert-settings', 'PUT', body)
    await wait()
    try { localStorage.setItem(KEY, JSON.stringify(body)) } catch { /* storage blocked */ }
    return body
}

export async function sendTestEmail(body) {
    if (!USE_MOCK) return send('/api/alert-settings/test', 'POST', body)
    await wait()
    return { ok: true, demo: true } // demo mode: nothing is really sent
}