import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getFilters, getTransactions, USE_MOCK } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import { money } from '../lib/format'

const LRM = '\u200E'
const PAGE = 50
const STATUSES = ['success', 'rejected', 'cancelled']
const ICON = { success: '●', rejected: '✕', cancelled: '○' }

export default function Transactions() {
    const f = useFilters()
    const { t, locale } = useLang()
    const X = t.tx, M = t.mer
    const { search } = useLocation()
    const [status, setStatus] = useState('')
    const [dFrom, setDFrom] = useState('') // '' = follow the period chosen in the top bar
    const [dTo, setDTo] = useState('')
    const [page, setPage] = useState(1)

    // changing Day / Week / Month / Year in the top bar resets the page's own dates
    useEffect(() => { setDFrom(''); setDTo('') }, [f.period])

    const from = dFrom || f.from, to = dTo || f.to
    const p = { from, to, merchant: f.merchant || undefined, category: f.category || undefined, channel: f.channel || undefined, status: status || undefined }
    const key = JSON.stringify(p)
    useEffect(() => { setPage(1) }, [key]) // any filter change goes back to page 1

    const opts = useQuery({ queryKey: ['filters'], queryFn: getFilters })
    const q = useQuery({
        queryKey: ['transactions', p, page],
        queryFn: () => getTransactions({ ...p, page, page_size: PAGE }),
        enabled: f.ready,
        placeholderData: (prev) => prev, // keeps the previous page on screen while the next one loads
    })

    // Click on a merchant id -> that merchant's page (its own specifications). The merchant filter is dropped from the
    // URL so the top bar does not stay locked on the merchant we came from.
    const merchantTo = (id) => {
        const s = new URLSearchParams(search); s.delete('merchant')
        const qs = s.toString()
        return { pathname: `/merchants/${id}`, search: qs ? `?${qs}` : '' }
    }

    const pct = (v) => String(+(v * 100).toFixed(1)).replace('.', t.dec)

    const exportCsv = async () => {
        if (!USE_MOCK) {
            const u = new URLSearchParams()
            Object.entries(p).forEach(([k, v]) => v && u.set(k, v))
            window.location.href = `/api/export/transactions.csv?${u}`
            return
        }
        const all = await getTransactions({ ...p, page: 1, page_size: 1000000 })
        const esc = (v) => `"${String(v).replace(/"/g, '""')}"`
        const rows = [['date', 'merchant', 'category', 'channel', 'status', 'amount_dzd'],
        ...all.items.map(r => [r.ts.replace('T', ' ').slice(0, 16), r.merchant, r.category, r.channel, r.status, r.amount])]
        const blob = new Blob(['\ufeff' + rows.map(r => r.map(esc).join(',')).join('\n')], { type: 'text/csv;charset=utf-8' })
        const a = document.createElement('a')
        a.href = URL.createObjectURL(blob); a.download = 'transactions.csv'; a.click(); URL.revokeObjectURL(a.href)
    }

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[4]}</h2><p>{X.sub}</p></div>
                <button className="ask" onClick={exportCsv}>⬇ {X.export}</button>
            </section>

            <section className="card txbar">
                <select className="pill sel" value={f.merchant} onChange={e => f.set('merchant', e.target.value)}>
                    <option value="">{X.allMerchants}</option>
                    {opts.data?.merchants?.map(m => <option key={m} value={m}>{m}</option>)}
                </select>
                <select className="pill sel" value={f.category} onChange={e => f.set('category', e.target.value)}>
                    <option value="">{X.allCategories}</option>
                    {opts.data?.categories?.map(c => <option key={c} value={c}>{t.cat[c] ?? c}</option>)}
                </select>
                <select className="pill sel" value={f.channel} onChange={e => f.set('channel', e.target.value)}>
                    <option value="">{X.allChannels}</option>
                    {opts.data?.channels?.map(c => <option key={c} value={c}>{t.chan[c] ?? c}</option>)}
                </select>
                <select className="pill sel" value={status} onChange={e => setStatus(e.target.value)}>
                    <option value="">{X.allStatuses}</option>
                    {STATUSES.map(s => <option key={s} value={s}>{M.tstatus[s]}</option>)}
                </select>
                <label className="dl">{X.from}</label>
                <input className="pill" type="date" value={from || ''} min={opts.data?.date_min} max={to || opts.data?.date_max} onChange={e => setDFrom(e.target.value)} />
                <label className="dl">{X.to}</label>
                <input className="pill" type="date" value={to || ''} min={from || opts.data?.date_min} max={opts.data?.date_max} onChange={e => setDTo(e.target.value)} />
            </section>

            <Async q={q} h={520}>{d => {
                const S = d.summary, pages = Math.max(1, Math.ceil(d.total / PAGE))
                return <>
                    <div className="kpis three">
                        <div className="card kpi tk"><small>{X.count}</small><b>{S.count.toLocaleString(locale)}</b><span>{X.inFilter}</span></div>
                        <div className="card kpi tk"><small>{X.amount}</small><b>{money(S.amount, t)}</b><span>{X.inFilter}</span></div>
                        <div className="card kpi tk"><small>{X.rate}</small><b>{LRM}{t.pct(pct(S.rejection_rate))}</b><span>{X.inFilter}</span></div>
                    </div>

                    <section className="card">
                        {d.items.length === 0 ? <div className="empty"><p className="mu">{X.empty}</p></div> : <>
                            <div className="tw"><table className="tbl txt">
                                <thead><tr>{['date', 'merchant', 'category', 'channel', 'status', 'amount'].map(c => <th key={c} className="ns">{M.tcols[c]}</th>)}</tr></thead>
                                <tbody>{d.items.map((r, i) => (
                                    <tr key={`${r.ts}-${r.merchant}-${i}`}>
                                        <td>{r.ts.replace('T', ' ').slice(0, 16)}</td>
                                        <td><Link to={merchantTo(r.merchant)} className="mc mlink" title={X.openMerchant}>{r.merchant}</Link></td>
                                        <td>{t.cat[r.category] ?? r.category}</td>
                                        <td>{t.chan[r.channel] ?? r.channel}</td>
                                        <td><span className={'spill ' + r.status}>{ICON[r.status]} {M.tstatus[r.status]}</span></td>
                                        <td><b>{r.amount.toLocaleString(locale)}</b> {t.units.cur}</td>
                                    </tr>))}</tbody>
                            </table></div>
                            <div className="pager">
                                <button className="mb" disabled={page <= 1} onClick={() => setPage(x => x - 1)}>{X.prev}</button>
                                <span>{X.page(page, pages)}</span>
                                <button className="mb" disabled={page >= pages} onClick={() => setPage(x => x + 1)}>{X.next}</button>
                            </div>
                        </>}
                    </section>
                </>
            }}</Async>

            {USE_MOCK && <p className="txnote">{X.note}</p>}
        </div>
    )
}