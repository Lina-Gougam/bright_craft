import { useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { getChatSuggestions, postChat } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'

const fmtVal = (v) => (v !== null && typeof v === 'object' ? JSON.stringify(v) : String(v))
const fmtEv = (e) => {
    if (e.metric && e.value !== undefined) {
        const val = typeof e.value === 'object' ? fmtVal(e.value) : e.value
        return `${e.metric} | ${e.merchant || 'network'} | ${e.period || 'latest'}: ${val}`
    }
    return `${e.source}: ${Object.entries(e.fields || {}).map(([k, v]) => `${k}=${fmtVal(v)}`).join(', ')}`
}

const PROVIDER_LABELS = {
    Gemini: 'Gemini',
    Template: 'Template',
}

export default function ChatDrawer() {
    const { t, lang } = useLang()
    const { pathname } = useLocation()
    const filters = useFilters()
    const [open, setOpen] = useState(false)
    const [msgs, setMsgs] = useState([])
    const [busy, setBusy] = useState(false)
    const [errorMsg, setErrorMsg] = useState(null)
    const [expandedEv, setExpandedEv] = useState({})
    const [q, setQ] = useState('')
    const [provider, setProvider] = useState('auto')
    const [apiSuggestions, setApiSuggestions] = useState(null)
    const end = useRef(null), input = useRef(null)

    useEffect(() => {
        const o = () => setOpen(true)
        window.addEventListener('open-chat', o)
        return () => window.removeEventListener('open-chat', o)
    }, [])

    useEffect(() => {
        if (!open) return
        let cancelled = false
        getChatSuggestions(lang)
            .then((res) => {
                if (!cancelled && res?.suggestions?.length) {
                    setApiSuggestions(res.suggestions)
                }
            })
            .catch(() => {
                if (!cancelled) setApiSuggestions(null)
            })
        return () => { cancelled = true }
    }, [open, lang])

    useEffect(() => {
        if (!open) return
        const id = setTimeout(() => input.current?.focus(), 60)
        const k = (e) => e.key === 'Escape' && setOpen(false)
        window.addEventListener('keydown', k)
        return () => { clearTimeout(id); window.removeEventListener('keydown', k) }
    }, [open])

    useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])

    function buildUiContext() {
        const routeMatch = pathname.match(/^\/merchants\/([^/]+)/)
        const merchantId = filters.merchant || (routeMatch ? decodeURIComponent(routeMatch[1]) : null)
        const dateRange = (filters.from || filters.to)
            ? { from: filters.from || null, to: filters.to || null }
            : null
        if (!merchantId && !dateRange) return null
        return { merchant_id: merchantId, date_range: dateRange }
    }

    async function send(text) {
        text = text.trim()
        if (!text || busy) return
        setQ('')
        setErrorMsg(null)
        setMsgs((m) => [...m, { role: 'user', text }])
        setBusy(true)
        try {
            const r = await postChat(text, 'auto', buildUiContext(), provider)
            setMsgs((m) => [
                ...m,
                {
                    role: 'bot',
                    text: r.answer,
                    evidence: r.evidence || [],
                    providerUsed: r.provider_used || 'Template',
                    refused: Boolean(r.refused),
                },
            ])
            if (r.suggestions?.length) setApiSuggestions(r.suggestions)
        } catch {
            setErrorMsg(t.chat.error)
            setMsgs((m) => [...m, { role: 'bot', text: t.chat.error, providerUsed: 'Template' }])
        }
        setBusy(false)
    }

    const toggleEvidence = (idx) => {
        setExpandedEv((prev) => ({ ...prev, [idx]: !prev[idx] }))
    }

    const suggestions = apiSuggestions || t.chat.suggestions
    const evLabel = lang === 'fr' ? 'Preuves' : 'Evidence'

    if (!open) return null
    return (
        <div className="chat-back" onClick={() => setOpen(false)}>
            <aside className="chat" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={t.ask}>
                <header>
                    <h2>{t.ask}</h2>
                    <button className="round x" onClick={() => setOpen(false)} aria-label={t.chat.close}>✕</button>
                </header>
                {msgs.length === 0 && <p className="note">{t.chat.note}</p>}
                <div className="chat-provider">
                    <label htmlFor="chat-provider">{t.chat.providerLabel}</label>
                    <select id="chat-provider" value={provider} onChange={(event) => setProvider(event.target.value)}>
                        <option value="auto">{t.chat.providers.auto}</option>
                        <option value="gemini">{t.chat.providers.gemini}</option>
                        <option value="ollama">{t.chat.providers.ollama}</option>
                    </select>
                    <small>{t.chat.providerHint}</small>
                </div>
                {errorMsg && <p className="chat-err" role="alert">{errorMsg}</p>}
                <div className="msgs">
                    {msgs.map((m, i) => (
                        <div key={i} className={'bub ' + (m.role === 'user' ? 'u' : 'b')}>
                            <div className="bub-txt">{m.text}</div>
                            {m.role === 'bot' && (
                                <div className="bub-meta">
                                    {m.providerUsed && (
                                        <span className={`prov-badge prov-${m.providerUsed.toLowerCase()}`}>
                                            {m.providerUsed === 'Local'
                                                ? t.chat.providers.ollama
                                                : PROVIDER_LABELS[m.providerUsed] || m.providerUsed}
                                        </span>
                                    )}
                                    {m.evidence?.length > 0 && (
                                        <button
                                            type="button"
                                            className="ev-toggle"
                                            onClick={() => toggleEvidence(i)}
                                            aria-expanded={Boolean(expandedEv[i])}
                                        >
                                            {evLabel} ({m.evidence.length}) {expandedEv[i] ? '▾' : '▸'}
                                        </button>
                                    )}
                                </div>
                            )}
                            {m.evidence?.length > 0 && expandedEv[i] && (
                                <ul className="ev">
                                    {m.evidence.map((e, k) => <li key={k}>{fmtEv(e)}</li>)}
                                </ul>
                            )}
                        </div>
                    ))}
                    {busy && <div className="bub b typing"><i /><i /><i /></div>}
                    <div ref={end} />
                </div>
                <div className="sugg">{suggestions.map((s) => <button key={s} onClick={() => send(s)}>{s}</button>)}</div>
                <form className="cbox" onSubmit={(e) => { e.preventDefault(); send(q) }}>
                    <input ref={input} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t.chat.placeholder} />
                    <button className="send" disabled={busy || !q.trim()} aria-label={t.chat.send}><span>➤</span></button>
                </form>
            </aside>
        </div>
    )
}
