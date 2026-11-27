import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { USE_MOCK } from '../api/home'
import { getAlertIncidents, getAlertSettings, saveAlertSettings, sendTestEmail } from '../api/alerts'
import { useLang } from '../i18n/LanguageContext'
import { money } from '../lib/format'
import { satimCard, satimIcon } from '../lib/satimNotif'
import '../styles/alerts.css'

const EVERY = 60000 // how often new incidents are checked (ms)
const SENT = 'satim-alerts-sent', DESK = 'satim-alerts-desktop'
const LOOK = { Critical: ['#e11d2e', '●'], High: ['#f2762e', '▲'] }

const TXT = {
    en: {
        title: 'Alerts', none: 'No urgent incident right now.', error: 'Alerts could not be loaded.', retry: 'Retry',
        urgent: (l) => `${l} incident`, check: 'Check the dashboard', open: 'Open', close: 'Close',
        settings: 'Notify me', level: 'For', both: 'Critical and High', crit: 'Critical only',
        desktop: 'Desktop notification', desktopHint: 'Appears near the clock while this site is open.',
        blocked: 'Notifications are blocked. Allow them for this site in the browser settings.', unsupported: 'This browser does not support desktop notifications.',
        test: 'Send a test', testBody: 'This is a test. Desktop alerts work.',
        email: 'Email alert', address: 'Admin email address', save: 'Save', saved: '✓ Saved', badEmail: 'Enter a valid email address.',
        sent: '✓ Test email sent', demo: 'Demo mode: no email is really sent.', failed: 'That did not work. Try again.',
    },
    fr: {
        title: 'Alertes', none: 'Aucun incident urgent pour le moment.', error: 'Impossible de charger les alertes.', retry: 'Réessayer',
        urgent: (l) => `Incident : ${l.toLowerCase()}`, check: 'Vérifiez le tableau de bord', open: 'Ouvrir', close: 'Fermer',
        settings: 'Me prévenir', level: 'Pour', both: 'Critique et élevé', crit: 'Critique uniquement',
        desktop: 'Notification sur le PC', desktopHint: 'S’affiche près de l’horloge tant que ce site est ouvert.',
        blocked: 'Les notifications sont bloquées. Autorisez-les pour ce site dans les réglages du navigateur.', unsupported: 'Ce navigateur ne gère pas les notifications.',
        test: 'Envoyer un test', testBody: 'Ceci est un test. Les alertes fonctionnent.',
        email: 'Alerte par e-mail', address: 'Adresse e-mail de l’administrateur', save: 'Enregistrer', saved: '✓ Enregistré', badEmail: 'Saisissez une adresse e-mail valide.',
        sent: '✓ E-mail de test envoyé', demo: 'Mode démo : aucun e-mail n’est réellement envoyé.', failed: 'Échec. Réessayez.',
    },
    ar: {
        title: 'التنبيهات', none: 'لا توجد حادثة عاجلة حالياً.', error: 'تعذّر تحميل التنبيهات.', retry: 'إعادة المحاولة',
        urgent: (l) => `حادثة ${l}`, check: 'تحقّق من لوحة المتابعة', open: 'فتح', close: 'إغلاق',
        settings: 'نبّهني', level: 'عند', both: 'حرجة ومرتفعة', crit: 'حرجة فقط',
        desktop: 'إشعار على الحاسوب', desktopHint: 'يظهر قرب الساعة ما دام الموقع مفتوحاً.',
        blocked: 'الإشعارات محظورة. اسمح بها لهذا الموقع من إعدادات المتصفح.', unsupported: 'هذا المتصفح لا يدعم إشعارات سطح المكتب.',
        test: 'إرسال تجربة', testBody: 'هذه تجربة. التنبيهات تعمل.',
        email: 'تنبيه بالبريد الإلكتروني', address: 'البريد الإلكتروني للمسؤول', save: 'حفظ', saved: '✓ تم الحفظ', badEmail: 'أدخل عنوان بريد صحيحاً.',
        sent: '✓ أُرسلت رسالة التجربة', demo: 'وضع العرض: لا تُرسل أي رسالة فعلياً.', failed: 'لم تنجح العملية. حاول مجدداً.',
    },
}

const read = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d } catch { return d } }
const write = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)) } catch { /* storage blocked */ } }
const permission = () => (typeof Notification === 'undefined' ? 'unsupported' : Notification.permission)

export default function AlertCenter() {
    const { t, lang } = useLang()
    const L = TXT[lang] || TXT.en
    const navigate = useNavigate()
    const { search } = useLocation()
    const box = useRef(null)
    const [open, setOpen] = useState(false)
    const [perm, setPerm] = useState(permission)
    const [desktop, setDesktop] = useState(() => read(DESK, false))
    const [form, setForm] = useState(null)
    const [note, setNote] = useState('')

    const q = useQuery({ queryKey: ['alerts', lang], queryFn: () => getAlertIncidents(lang), refetchInterval: EVERY, refetchIntervalInBackground: true })
    const saved = useQuery({ queryKey: ['alert-settings'], queryFn: getAlertSettings })
    useEffect(() => { if (saved.data && !form) setForm(saved.data) }, [saved.data, form])

    const levels = form?.min_level === 'Critical' ? ['Critical'] : ['Critical', 'High']
    const urgent = (q.data?.items ?? []).filter((i) => levels.includes(i.level) && i.status === 'Active')
    const deskOn = desktop && perm === 'granted'

    const goTo = (id) => { setOpen(false); navigate({ pathname: `/incidents/${id}`, search }) }
    const popup = (title, body, tag, onClick, image) => {
        try {
            const n = new Notification(title, { body, tag, image, icon: satimIcon(), requireInteraction: true })
            n.onclick = () => { window.focus(); onClick?.(); n.close() }
        } catch { /* some mobile browsers refuse this */ }
    }

    // one incident as a SATIM styled system notification
    const announce = (i, tag = i.id) => {
        const level = `${LOOK[i.level][1]} ${L.urgent(t.level[i.level])}`, impact = `${t.inc.impact} ${money(i.impact, t)}`
        popup(`SATIM · ${level}`, `${i.title}\n${impact}. ${L.check}.`, tag, () => goTo(i.id),
            satimCard({ level, title: i.title, impact, check: L.check, rtl: lang === 'ar' }))
    }
    const sendTest = () => (urgent[0] ? announce(urgent[0], `satim-test-${Date.now()}`) : popup('SATIM', L.testBody, 'satim-test'))

    // send one Windows / system notification per urgent incident (again only if its level changes)
    const keys = urgent.map((i) => `${i.id}:${i.level}`).join()
    const ready = Boolean(form) || saved.isError
    useEffect(() => {
        if (!deskOn || !ready || !keys) return
        const sent = read(SENT, [])
        const fresh = urgent.filter((i) => !sent.includes(`${i.id}:${i.level}`))
        if (!fresh.length) return
        write(SENT, [...sent, ...fresh.map((i) => `${i.id}:${i.level}`)].slice(-300))
        fresh.slice(0, 3).forEach((i) => announce(i))
    }, [keys, ready, deskOn]) // eslint-disable-line react-hooks/exhaustive-deps

    useEffect(() => {
        if (!open) return
        setPerm(permission())
        const out = (e) => { if (!box.current.contains(e.target)) setOpen(false) }
        const esc = (e) => e.key === 'Escape' && setOpen(false)
        document.addEventListener('mousedown', out); document.addEventListener('keydown', esc)
        return () => { document.removeEventListener('mousedown', out); document.removeEventListener('keydown', esc) }
    }, [open])

    const toggleDesktop = async (on) => {
        let p = permission()
        if (on && p === 'default') p = await Notification.requestPermission()
        setPerm(p)
        const next = on && p === 'granted'
        setDesktop(next); write(DESK, next)
        if (next && !urgent.length) popup('SATIM', L.testBody, 'satim-test') // otherwise the real alerts are sent right away
    }

    const edit = (k, v) => { setForm({ ...form, [k]: v }); setNote('') }
    const valid = () => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)
    const store = async (next) => {
        if (next.email_enabled && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(next.email)) return setNote(L.badEmail)
        try { await saveAlertSettings(next); setNote(L.saved) } catch { setNote(L.failed) }
    }
    const testEmail = async () => {
        if (!valid()) return setNote(L.badEmail)
        try { const r = await sendTestEmail({ email: form.email, lang }); setNote(r.demo ? L.demo : L.sent) } catch { setNote(L.failed) }
    }

    return (
        <div className="al" ref={box}>
            <button className="round al-bell" title={L.title} aria-label={`${L.title}: ${urgent.length}`} aria-expanded={open} onClick={() => setOpen(!open)}>
                <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" /></svg>
                {urgent.length > 0 && <b>{urgent.length}</b>}
            </button>

            {open && (
                <div className="al-panel" role="dialog" aria-label={L.title}>
                    <h3>{L.title}</h3>
                    {q.isError ? <p className="al-mu">{L.error} <button className="al-link" onClick={() => q.refetch()}>{L.retry}</button></p>
                        : q.isLoading ? <div className="al-skel" />
                            : urgent.length === 0 ? <p className="al-mu">✓ {L.none}</p>
                                : <ul>{urgent.map((i) => (
                                    <li key={i.id}><button onClick={() => goTo(i.id)} style={{ '--c': LOOK[i.level][0] }}>
                                        <em>{LOOK[i.level][1]} {t.level[i.level]}</em><span>{i.title}</span><small>{t.inc.impact} {money(i.impact, t)}</small>
                                    </button></li>))}</ul>}

                    {form && <div className="al-set">
                        <h4>{L.settings}</h4>
                        <label className="al-line"><span>{L.level}</span>
                            <select value={form.min_level} onChange={(e) => { const next = { ...form, min_level: e.target.value }; setForm(next); store(next) }}>
                                <option value="High">{L.both}</option><option value="Critical">{L.crit}</option>
                            </select></label>

                        <label className="al-line"><span>{L.desktop}</span>
                            <input type="checkbox" className="al-switch" checked={deskOn} disabled={perm === 'unsupported' || perm === 'denied'} onChange={(e) => toggleDesktop(e.target.checked)} /></label>
                        <p className="al-mu">{perm === 'denied' ? L.blocked : perm === 'unsupported' ? L.unsupported : L.desktopHint}</p>
                        {deskOn && <button className="al-link" onClick={sendTest}>{L.test}</button>}

                        <label className="al-line"><span>{L.email}</span>
                            <input type="checkbox" className="al-switch" checked={form.email_enabled} onChange={(e) => edit('email_enabled', e.target.checked)} /></label>
                        <input type="email" className="al-input" dir="ltr" placeholder="admin@satim.dz" aria-label={L.address} value={form.email} onChange={(e) => edit('email', e.target.value)} />
                        <div className="al-actions">
                            <button className="al-save" onClick={() => store(form)}>{L.save}</button>
                            <button className="al-link" onClick={testEmail}>{L.test}</button>
                        </div>
                        {USE_MOCK && <p className="al-mu">{L.demo}</p>}
                        <p className="al-note" role="status">{note}</p>
                    </div>}
                </div>)}
        </div>
    )
}