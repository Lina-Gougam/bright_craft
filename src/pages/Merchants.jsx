import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getFilters, getMerchants } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import { Mini } from '../components/Charts'
import { mStatus } from '../lib/format'

export default function Merchants() {
    const f = useFilters()
    const { t } = useLang()
    const M = t.mer
    const { search } = useLocation()
    const nav = useNavigate()
    const [q, setQ] = useState('')
    const [cat, setCat] = useState('')
    const [view, setView] = useState('grid')
    const opts = useQuery({ queryKey: ['filters'], queryFn: getFilters })
    const p = { category: cat || f.category || undefined, channel: f.channel || undefined, merchant: f.merchant || undefined }
    const list = useQuery({ queryKey: ['merchants-page', p], queryFn: () => getMerchants(p) })
    const to = (id) => ({ pathname: `/merchants/${id}`, search })

    const chips = (m) => <>
        {m.active_anomalies > 0 && <span className="achip">{M.active(m.active_anomalies)}</span>}
        {m.is_new && <span className="achip">{M.newM}</span>}
    </>

    return (
        <div className="page">
            <section className="banner"><div><h2>{t.nav[3]}</h2><p>{M.sub}</p></div></section>

            <section className="card mtool">
                <input className="pill search" placeholder={M.search} value={q} onChange={e => setQ(e.target.value)} />
                <select className="pill" value={cat} onChange={e => setCat(e.target.value)}>
                    <option value="">{M.allCats}</option>
                    {opts.data?.categories?.map(c => <option key={c} value={c}>{t.cat[c] ?? c}</option>)}
                </select>
                <div className="seg">{['grid', 'table'].map(v => <button key={v} className={v === view ? 'on' : ''} onClick={() => setView(v)}>{M[v]}</button>)}</div>
            </section>

            <Async q={list} h={360}>{d => {
                const s = q.trim().toLowerCase()
                const rows = [...d.items]
                    .filter(m => !s || m.id.toLowerCase().includes(s) || (t.cat[m.category] ?? m.category).toLowerCase().includes(s))
                    .sort((a, b) => a.health - b.health)
                if (rows.length === 0) return <section className="card empty"><p className="mu">{M.empty}</p></section>
                if (view === 'grid') return (
                    <div className="mgrid">{rows.map(m => {
                        const [k, c, ic] = mStatus(m)
                        return (
                            <Link key={m.id} to={to(m.id)} className="card mcard">
                                <div className="mtop"><b>{m.id}</b><em style={{ color: c }}>{m.health}</em></div>
                                <div className="msub">{t.cat[m.category] ?? m.category} · <b style={{ color: c }}>{ic} {t.mStatus[k]}</b></div>
                                <Mini v={m.spark} />
                                <div className="mtags">{chips(m)}</div>
                            </Link>)
                    })}</div>)
                return (
                    <section className="card"><div className="tw"><table className="tbl">
                        <thead><tr>{['merchant', 'category', 'health', 'anomalies'].map(c => <th key={c} className="ns">{M.cols[c]}</th>)}</tr></thead>
                        <tbody>{rows.map(m => {
                            const [k, c, ic] = mStatus(m)
                            return (
                                <tr key={m.id} onClick={() => nav(to(m.id))}>
                                    <td>{m.id}{m.is_new && <span className="achip">{M.newM}</span>}</td>
                                    <td>{t.cat[m.category] ?? m.category}</td>
                                    <td><span style={{ color: c }}><b>{m.health}</b> {ic} {t.mStatus[k]}</span></td>
                                    <td>{m.active_anomalies}</td>
                                </tr>)
                        })}</tbody>
                    </table></div></section>)
            }}</Async>
        </div>
    )
}