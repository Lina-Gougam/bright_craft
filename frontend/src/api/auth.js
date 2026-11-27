import { USE_MOCK } from './home'

// DEMO ONLY: this account is checked in the browser. In production the backend must check the password.
export const DEMO = { email: 'test@gmail.com', password: 'test123' }
const DEMO_EMAILS = [DEMO.email, 'test@gmail']
const KEY = 'satim-session'

export function getSession() {
    try { return JSON.parse(sessionStorage.getItem(KEY) || localStorage.getItem(KEY)) } catch { return null }
}

export function logout() {
    sessionStorage.removeItem(KEY)
    localStorage.removeItem(KEY)
}

// remember = stay signed in after the browser is closed
// real backend: POST /api/auth/login { email, password } -> { email, token }, 401 when wrong
export async function login(email, password, remember) {
    let user
    if (USE_MOCK) {
        await new Promise((r) => setTimeout(r, 900))
        if (!DEMO_EMAILS.includes(email.trim().toLowerCase()) || password !== DEMO.password) throw new Error('401')
        user = { email: email.trim().toLowerCase() }
    } else {
        const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: email.trim(), password }) })
        if (!r.ok) throw new Error(String(r.status))
        user = await r.json()
    }
    logout()
        ; (remember ? localStorage : sessionStorage).setItem(KEY, JSON.stringify(user))
    return user
}