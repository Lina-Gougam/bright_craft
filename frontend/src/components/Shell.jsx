import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getFilters, getHomeFilters } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import ChatDrawer from './ChatDrawer'
import AlertCenter from './AlertCenter'
import { logout } from '../api/auth'
import { LANGS } from '../i18n/translations'

// [path, icon, index of the label in t.nav]
const NAV = [['/', '◉', 0], ['/overview', '▤', 1], ['/incidents', '⚠', 2], ['/clustering', '❖', 8], ['/merchants', '⌂', 3], ['/compare', '◫', 9],
['/transactions', '⇄', 4], ['/forecast', '↗', 5], ['/replay', '↺', 6], ['/evaluation', '✓', 7]]
const LOGOUT = { en: 'Sign out', fr: 'Se déconnecter', ar: 'تسجيل الخروج' }

export default function Shell() {
    const { pathname, search } = useLocation()
    const clusteringMode = pathname === '/clustering'
    const merchantMode = pathname === '/merchants' || pathname.startsWith('/merchants/')
    const backendMode = pathname === '/' || pathname === '/overview' || pathname === '/incidents' || pathname === '/transactions' || pathname === '/forecast' || pathname === '/replay' || clusteringMode || merchantMode
    const f = useFilters({ backend: backendMode })
    const qc = useQueryClient()
    const navigate = useNavigate()
    const { lang, setLang, t, locale } = useLang()
    const opts = useQuery({
        queryKey: ['filters', backendMode],
        queryFn: backendMode ? getHomeFilters : getFilters,
        enabled: !clusteringMode,
    })
    const [scrolled, setScrolled] = useState(false)
    const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'light')
    const [dateOpen, setDateOpen] = useState(false)
    const [draftFrom, setDraftFrom] = useState('')
    const [draftTo, setDraftTo] = useState('')
    useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('theme', theme) }, [theme])
    useEffect(() => {
        const h = () => setScrolled(window.scrollY > 8)
        window.addEventListener('scroll', h)
        return () => window.removeEventListener('scroll', h)
    }, [])
    const D = (s, o) => new Date(s).toLocaleDateString(locale, o)
    const long = (s) => D(s, { day: 'numeric', month: 'short', year: 'numeric' })
    const range = !f.from || !f.to ? '…'
        : f.from === f.to ? long(f.to)
            : f.from.slice(0, 7) === f.to.slice(0, 7) ? `${new Date(f.from).getDate()} – ${long(f.to)}`
                : `${D(f.from, { day: 'numeric', month: 'short' })} – ${long(f.to)}`
    const toggleDatePicker = () => {
        if (!dateOpen) {
            setDraftFrom(f.from || '')
            setDraftTo(f.to || '')
        }
        setDateOpen(!dateOpen)
    }
    const applyDateRange = (event) => {
        event.preventDefault()
        f.setRange(draftFrom, draftTo)
        setDateOpen(false)
    }
    const resetDateRange = () => {
        f.clearRange()
        setDateOpen(false)
    }
    const label = (key, x) => (key === 'category' ? t.cat[x] : key === 'channel' ? t.chan[x] : x) ?? x
    const sel = (key, list) => (
        <select className={'pill sel' + (f[key] ? ' act' : '')} value={f[key]} onChange={e => f.set(key, e.target.value)}>
            <option value="">{t.f[key]}</option>{list?.map(x => <option key={x} value={x}>{label(key, x)}</option>)}
        </select>)
    const nextLang = () => setLang(LANGS[(LANGS.indexOf(lang) + 1) % LANGS.length])

    const signOut = () => { logout(); navigate('/login', { replace: true }) }

    return (
        <div className="shell">
            <aside className="side">
                <div className="brand"><div className="logo">S</div><div><b>SATIM</b><small>{t.brandSub}</small></div></div>
                <nav>{NAV.map(([to, ic, i]) => <NavLink key={to} to={{ pathname: to, search }} end={to === '/'} className={({ isActive }) => 'nav' + (isActive ? ' on' : '')}><span>{ic}</span>{t.nav[i]}</NavLink>)}</nav>
                <div className="asof"><span><i />{t.dataUpTo}</span><b>{f.asOf ? long(f.asOf) : '…'}</b></div>
            </aside>
            <main className="main">
                <header className={'top' + (scrolled ? ' glass' : '')}>
                    <h1>{t.nav[NAV.find(([to]) => pathname === to || (to !== '/' && pathname.startsWith(to + '/')))?.[2] ?? 0]}</h1>
                    <div className="tools">
                        <input className="pill search" placeholder={t.search} />
                        <button className="round" title={t.refresh} onClick={() => qc.invalidateQueries()}>↻</button>
                        <button className="round" title={t.theme} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? '☀' : '☾'}</button>
                        <AlertCenter />
                        <button className="ask" onClick={() => window.dispatchEvent(new Event('open-chat'))}>{t.ask}</button>
                        <button className="lang" onClick={nextLang}>{lang.toUpperCase()}</button>
                        <button className="round" title={LOGOUT[lang]} aria-label={LOGOUT[lang]} onClick={signOut}>⏻</button>
                    </div>
                    <div className="tools row2">
                        {clusteringMode
                            ? <div className="pill">{t.cl.fullHistory}</div>
                            : <>
                                <div className="seg">{['day', 'week', 'month', 'year'].map(p => <button key={p} className={!f.customRange && p === f.period ? 'on' : ''} onClick={() => { f.set('period', p); setDateOpen(false) }}>{t.period[p]}</button>)}</div>
                                <div className="date-filter">
                                    <button type="button" className="pill date-trigger" aria-label={`${t.dateRange.open}: ${range}`} aria-haspopup="dialog" aria-expanded={dateOpen} onClick={toggleDatePicker}>🗓 {range}</button>
                                    {dateOpen && <form className="card date-range-popover" role="dialog" aria-label={t.dateRange.open} onSubmit={applyDateRange}>
                                        <label>{t.dateRange.from}<input type="date" required value={draftFrom} max={draftTo || f.asOf} onChange={(event) => setDraftFrom(event.target.value)} /></label>
                                        <label>{t.dateRange.to}<input type="date" required value={draftTo} min={draftFrom} max={f.asOf} onChange={(event) => setDraftTo(event.target.value)} /></label>
                                        <div className="date-range-actions">
                                            <button type="button" className="mb" onClick={resetDateRange}>{t.dateRange.reset}</button>
                                            <button type="submit" className="ask" disabled={!draftFrom || !draftTo || draftFrom > draftTo}>{t.dateRange.apply}</button>
                                        </div>
                                    </form>}
                                </div>
                                {sel('merchant', opts.data?.merchants)}{sel('category', opts.data?.categories)}{sel('channel', opts.data?.channels)}
                            </>}
                    </div>
                </header>
                <Outlet />
            </main>
            <button className="fab" onClick={() => window.dispatchEvent(new Event('open-chat'))}>✦</button>
            <ChatDrawer />
        </div>
    )
}