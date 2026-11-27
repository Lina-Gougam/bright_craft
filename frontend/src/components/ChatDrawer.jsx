import { useEffect, useRef, useState } from 'react'
import { getChatSuggestions, postChat } from '../api/home'
import { useLang } from '../i18n/LanguageContext'

const fmtVal = (v) => (v !== null && typeof v === 'object' ? JSON.stringify(v) : String(v))
const fmtEv = (e) => `${e.source}: ${Object.entries(e.fields || {}).map(([k, v]) => `${k}=${fmtVal(v)}`).join(', ')}`

export default function ChatDrawer() {
    const { t, lang } = useLang()
    const [open, setOpen] = useState(false)
    const [msgs, setMsgs] = useState([])
    const [busy, setBusy] = useState(false)
    const [q, setQ] = useState('')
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

    async function send(text) {
        text = text.trim()
        if (!text || busy) return
        setQ('')
        setMsgs((m) => [...m, { role: 'user', text }])
        setBusy(true)
        try {
            const r = await postChat(text, lang)
            setMsgs((m) => [...m, { role: 'bot', text: r.answer, evidence: r.evidence }])
            if (r.suggestions?.length) setApiSuggestions(r.suggestions)
        } catch {
            setMsgs((m) => [...m, { role: 'bot', text: t.chat.error }])
        }
        setBusy(false)
    }

    const suggestions = apiSuggestions || t.chat.suggestions

    if (!open) return null
    return (
        <div className="chat-back" onClick={() => setOpen(false)}>
            <aside className="chat" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={t.ask}>
                <header>
                    <h2>{t.ask}</h2>
                    <button className="round x" onClick={() => setOpen(false)} aria-label={t.chat.close}>✕</button>
                </header>
                {msgs.length === 0 && <p className="note">{t.chat.note}</p>}
                <div className="msgs">
                    {msgs.map((m, i) => (
                        <div key={i} className={'bub ' + (m.role === 'user' ? 'u' : 'b')}>
                            {m.text}
                            {m.evidence?.length > 0 && <ul className="ev">{m.evidence.map((e, k) => <li key={k}>{fmtEv(e)}</li>)}</ul>}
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