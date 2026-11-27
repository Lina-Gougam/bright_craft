import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { USE_MOCK, getFilters, getForecastPage } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import ForecastChart from '../components/ForecastChart'

const LRM = '\u200E'
export default function Forecast() {
    const f = useFilters()
    const { t, lang, locale } = useLang()
    const F = t.fc2
    const { search } = useLocation()
    const nav = useNavigate()
    const [scope, setScope] = useState(f.merchant ? 'merchant' : 'network')
    const [mid, setMid] = useState(f.merchant || 'M017')
    const [flash, setFlash] = useState('')
    const opts = useQuery({ queryKey: ['filters'], queryFn: getFilters })
    const p = scope === 'merchant' ? { scope, merchant: mid, lang } : { scope, lang }
    const q = useQuery({ queryKey: ['forecast-page', p], queryFn: () => getForecastPage(p), placeholderData: (prev) => prev })

    // Click on a chart point -> the page of that incident.
    // A future estimate has no incident yet: it jumps to its row in the warnings table instead.
    const open = (m) => {
        if (!m.incident_id) {
            document.getElementById('fc-alerts')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
            setFlash(m.date); setTimeout(() => setFlash(''), 2500)
            return
        }
        nav({ pathname: `/incidents/${m.incident_id}`, search })
    }

    const merchantTo = (id) => {
        const s = new URLSearchParams(search); s.delete('merchant')
        const qs = s.toString()
        return { pathname: `/merchants/${id}`, search: qs ? `?${qs}` : '' }
    }
    const pct = (v) => String(+(v * 100).toFixed(1)).replace('.', t.dec)
    const day = (s) => new Date(s).toLocaleDateString(locale, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[5]}</h2><p>{F.sub}</p></div>
                <span className="achip">{F.estimate}</span>
            </section>

            <section className="card fcbar">
                <div className="seg">{[['network', F.network], ['merchant', F.oneMerchant]].map(([k, l]) => <button key={k} className={k === scope ? 'on' : ''} onClick={() => setScope(k)}>{l}</button>)}</div>
                {scope === 'merchant' && (
                    <select className="pill sel" value={mid} onChange={e => setMid(e.target.value)}>
                        {(opts.data?.merchants ?? [mid]).map(m => <option key={m} value={m}>{m}</option>)}
                    </select>)}
            </section>

            <Async q={q} h={560}>{d => <>
                <section className="card">
                    <h3>{F.chartTitle}</h3>
                    <p className="mu">{F.chartHint}</p>
                    <ForecastChart data={d} onOpen={open} />
                </section>

                <div className="fcgrid">
                    <section className="card" id="fc-alerts">
                        <h3>{F.alertsTitle}</h3>
                        {d.alerts.length === 0 ? <p className="mu">{F.noAlerts}</p> : (
                            <div className="tw"><table className="tbl fct">
                                <thead><tr>{['day', 'warning', 'merchants'].map(c => <th key={c} className="ns">{F.cols[c]}</th>)}</tr></thead>
                                <tbody>{d.alerts.map(a => (
                                    <tr key={a.date + a.type} className={flash === a.date ? 'sel' : ''}>
                                        <td>{day(a.date)}</td>
                                        <td><b className={'fcw ' + a.type}>{a.type === 'expected_drop' ? '▼' : '▲'} {F.types[a.type]}</b></td>
                                        <td><div className="mchips tight">{a.merchants.map(m => <Link key={m} to={merchantTo(m)} className="mc mlink">{m}</Link>)}</div></td>
                                    </tr>))}</tbody>
                            </table></div>)}
                    </section>
                    <section className="card">
                        <h3>{F.backtest}</h3>
                        <p className="mu">{F.folds(d.backtest.folds)}</p>
                        <div className="bt">
                            <div><b>{LRM}{t.pct(pct(d.backtest.mape))}</b><span>{F.mape}</span></div>
                            <div><b>{LRM}{t.pct(Math.round(d.backtest.coverage * 100))}</b><span>{F.coverage}</span></div>
                        </div>
                    </section>
                </div>
            </>}</Async>

            {USE_MOCK && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}