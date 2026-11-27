import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getBackendForecastPage, getHomeFilters } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import ForecastChart from '../components/ForecastChart'

const LRM = '\u200E'
export default function Forecast() {
    const f = useFilters({ backend: true })
    const { t, locale } = useLang()
    const F = t.fc2
    const { search } = useLocation()
    const nav = useNavigate()
    const [scope, setScope] = useState(f.merchant ? 'merchant' : 'network')
    const [mid, setMid] = useState(f.merchant || '')
    const [flash, setFlash] = useState('')
    const opts = useQuery({ queryKey: ['filters', true], queryFn: getHomeFilters })
    const merchantIds = opts.data?.merchants ?? []
    const merchantId = merchantIds.includes(mid) ? mid
        : merchantIds.includes(f.merchant) ? f.merchant
            : merchantIds[0] ?? ''
    const p = { scope, merchant: scope === 'merchant' ? merchantId : undefined, history_days: 14 }
    const q = useQuery({
        queryKey: ['forecast-page', p],
        queryFn: () => getBackendForecastPage(p),
        enabled: f.ready && (scope !== 'merchant' || (opts.isSuccess && Boolean(merchantId))),
        placeholderData: (prev) => prev,
    })

    // Forecast warning markers jump to their table row; linked anomaly markers open the incident.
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
    const displayPct = (v) => v == null ? '—' : `${LRM}${t.pct(pct(v))}`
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
                    <select className="pill sel" value={merchantId} onChange={e => setMid(e.target.value)}>
                        {merchantIds.map(m => <option key={m} value={m}>{m}</option>)}
                    </select>)}
            </section>

            {scope === 'merchant' && opts.isError ? <section className="card empty"><p className="mu">{F.filtersUnavailable}</p></section>
                : scope === 'merchant' && opts.isSuccess && !merchantId
                    ? <section className="card empty"><p className="mu">{F.noMerchants}</p></section>
                    : <Async q={q} h={560}>{d => <>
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
                        <p className="mu">{d.backtest.sampleCount == null
                            ? F.noBacktest
                            : F.holdout(d.backtest.sampleCount, d.backtest.method, scope)}</p>
                        <div className="bt">
                            <div><b>{displayPct(d.backtest.mape)}</b><span>{F.mape}</span></div>
                            <div><b>{displayPct(d.backtest.coverage)}</b><span>{F.coverage}</span></div>
                        </div>
                    </section>
                </div>
            </>}</Async>}
        </div>
    )
}