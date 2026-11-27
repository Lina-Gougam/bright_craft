import { useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getBackendMerchant, getBackendMerchantSeries, getBackendMerchantTransactions } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Kpi from '../components/Kpi'
import TrendChart from '../components/TrendChart'
import { money, mStatus } from '../lib/format'

const LRM = '\u200E'
const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }

function Gauge({ v, color }) {
    const C = 60, R = 46, s = 150, sw = 240
    const pt = (a) => [C + R * Math.cos((a * Math.PI) / 180), C + R * Math.sin((a * Math.PI) / 180)]
    const arc = (a0, a1) => { const [x0, y0] = pt(a0), [x1, y1] = pt(a1); return `M${x0} ${y0}A${R} ${R} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1} ${y1}` }
    const { t } = useLang()
    return (
        <svg className="gauge" viewBox="0 0 120 112">
            <path className="g-trk" d={arc(s, s + sw)} fill="none" strokeWidth="10" strokeLinecap="round" />
            {v != null && <path d={arc(s, s + (sw * Math.max(v, 1)) / 100)} fill="none" strokeWidth="10" strokeLinecap="round" style={{ stroke: color }} />}
            <text x={C} y="66" textAnchor="middle" fontSize="30" fontWeight="800" fill="var(--tx)">{v ?? '—'}</text>
            <text x={C} y="82" textAnchor="middle" fontSize="10" fill="var(--mu)">{t.mer.of100}</text>
        </svg>
    )
}

export default function MerchantDetail() {
    const { id } = useParams()
    const f = useFilters({ backend: true })
    const { t, locale } = useLang()
    const { search } = useLocation()
    const M = t.mer
    const txSearch = (() => { const s = new URLSearchParams(search); s.set('merchant', id); return `?${s}` })() // "All transactions" opens pre-filtered on this merchant
    const [metric, setMetric] = useState('count')
    const d = useQuery({
        queryKey: ['merchant', id, f.from, f.to],
        queryFn: () => getBackendMerchant(id, { from: f.from, to: f.to }),
        enabled: f.ready,
    })
    const tp = { from: f.from, to: f.to, merchant: id, metric, granularity: 'day' }
    const trend = useQuery({
        queryKey: ['m-trend', id, f.from, f.to, metric],
        queryFn: () => getBackendMerchantSeries(id, tp),
        enabled: f.ready,
    })
    const recent = useQuery({
        queryKey: ['merchant-transactions', id, f.from, f.to],
        queryFn: () => getBackendMerchantTransactions(id, { from: f.from, to: f.to }),
        enabled: f.ready,
    })
    const anomalies = d.data?.anomalies.filter(a => (!f.from || a.date >= f.from) && (!f.to || a.date <= f.to)) ?? []
    const maxWeekdayCount = Math.max(...(d.data?.weekday_profile ?? []).map(item => item.avg_count ?? 0), 1)

    const pct = (v) => String(+(v * 100).toFixed(1)).replace('.', t.dec)
    const day = (s, o) => new Date(s).toLocaleDateString(locale, { ...o, timeZone: 'UTC' })
    const wd = Array.from({ length: 7 }, (_, i) => new Date(Date.UTC(2026, 10, 2 + i)).toLocaleDateString(locale, { weekday: 'short', timeZone: 'UTC' }))
    const comparison = (value) => value == null ? t.homeSummary.noComparison : t.ov.vs(value * 100)

    return (
        <div className="page">
            <Async q={d} h={150}>{m => {
                const health = m.health.score
                const [k, c, ic] = health == null ? [null, 'var(--mu)', ''] : mStatus({ health })
                return <>
                    <section className="banner mhero">
                        <div>
                            <h2>{m.profile.id} · {t.cat[m.profile.category] ?? m.profile.category}</h2>
                            <p>{M.firstSeen}: {day(m.profile.first_seen, { day: 'numeric', month: 'short', year: 'numeric' })} · {M.history(m.profile.active_days)}</p>
                        </div>
                        <div className="gw"><Gauge v={health} color={c} />{k && <b style={{ color: c }}>{ic} {t.mStatus[k]}</b>}</div>
                    </section>
                    <div className="kpis three">
                        <Kpi label={M.tx7} big={m.kpis.count.toLocaleString(locale)} sub={comparison(m.kpis.vs_usual.count)} v={[]} />
                        <Kpi label={M.amt7} big={money(m.kpis.amount, t)} sub={comparison(m.kpis.vs_usual.amount)} v={[]} />
                        <Kpi label={M.rej7} big={m.kpis.rejection_rate == null ? '—' : `${LRM}${t.pct(pct(m.kpis.rejection_rate))}`} sub={comparison(m.kpis.vs_usual.rejection_rate)} v={[]} />
                    </div>
                </>
            }}</Async>

            <section className="card">
                <div className="hd tr-hd">
                    <h3>{M.avs}</h3>
                    <div className="seg">{['count', 'amount', 'rate'].map(x => <button key={x} className={x === metric ? 'on' : ''} onClick={() => setMetric(x)}>{t.ov.trend[x]}</button>)}</div>
                </div>
                <Async q={trend} h={400}>{x => <TrendChart data={x} metric={metric} gran="day" />}</Async>
            </section>

            <Async q={d} h={300}>{m => <>
                <div className="grid two">
                    <section className="card">
                        <h3>{M.channels}</h3>
                        {m.channels.filter(channel => channel.share > 0).map(channel => (
                            <div key={channel.channel} className="crow">
                                <span>{t.chan[channel.channel] ?? channel.channel}</span>
                                <span className="ctrack"><i style={{ width: `${channel.share * 100}%` }} /></span>
                                <b>{LRM}{t.pct(channel.share * 100)}</b>
                            </div>))}
                    </section>
                    <section className="card">
                        <h3>{M.weekday}</h3><p className="mu">{M.weekdayHint}</p>
                        <div className="wk">
                            <span />
                            {wd.map((label, index) => <span key={index} className="wd">{label}</span>)}
                            <span className="wl">{M.avgCount}</span>
                            {m.weekday_profile.map(item => {
                                const label = wd[item.weekday]
                                const value = item.avg_count
                                const title = value == null
                                    ? M.noWeekdayData
                                    : M.weekdayAvg(value.toLocaleString(locale, { maximumFractionDigits: 1 }))
                                return <i
                                    key={item.weekday}
                                    className="wc"
                                    title={`${label}: ${title}`}
                                    aria-label={`${label}: ${title}`}
                                    style={{ '--v': `${value == null ? 0 : Math.round((value / maxWeekdayCount) * 100)}%` }}
                                />
                            })}
                        </div>
                    </section>
                </div>

                <div className="grid two mrow">
                    <section className="card">
                        <h3>{M.timeline}</h3>
                        {anomalies.length === 0 ? <p className="mu">{M.noAnom}</p> : (
                            <div className="tl">{anomalies.map(a => (
                                <Link key={a.id} to={{ pathname: `/incidents/${a.incident_id || a.id}`, search }} className="tli" style={{ '--c': (LV[a.level] ?? LV.Low)[0] }}>
                                    <b>{day(a.date, { day: 'numeric', month: 'short' })}</b>
                                    <span>· {t.inc2.types[a.type] ?? a.type}</span>
                                    <span className="lb">{(LV[a.level] ?? LV.Low)[1]} {t.level[a.level] ?? a.level}</span>
                                    {a.status && <span className="tp">{t.inc2.statuses[a.status] ?? a.status}</span>}
                                </Link>))}</div>)}
                    </section>
                    <section className="card">
                        <div className="hd"><h3>{M.recent}</h3><Link to={{ pathname: '/transactions', search: txSearch }} className="lnk">{M.allTx}</Link></div>
                        <Async q={recent} h={180}>{transactions => <div className="tw"><table className="tbl nohv rtx">
                            <thead><tr>{['date', 'merchant', 'category', 'channel', 'status', 'amount'].map(c => <th key={c} className="ns">{M.tcols[c]}</th>)}</tr></thead>
                            <tbody>{transactions.length === 0 ? <tr><td colSpan={6} className="mu">{M.noRecent}</td></tr> : transactions.map((r, i) => (
                                <tr key={i}>
                                    <td>{r.ts.replace('T', ' ').slice(0, 16)}</td>
                                    <td><span className="mc">{m.profile.id}</span></td>
                                    <td>{t.cat[m.profile.category] ?? m.profile.category}</td>
                                    <td>{t.chan[r.channel] ?? r.channel}</td>
                                    <td><span className={'spill ' + r.status}>{r.status === 'success' ? '●' : r.status === 'rejected' ? '✕' : '○'} {M.tstatus[r.status] ?? r.status}</span></td>
                                    <td><b>{r.amount == null ? '—' : r.amount.toLocaleString(locale)}</b> {r.amount == null ? '' : t.units.cur}</td>
                                </tr>))}</tbody>
                        </table></div>}</Async>
                    </section>
                </div>
            </>}</Async>
        </div>
    )
}