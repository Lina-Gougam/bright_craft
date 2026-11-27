import { Fragment, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getMerchant, getTrend, USE_MOCK } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Kpi from '../components/Kpi'
import TrendChart from '../components/TrendChart'
import { money, mStatus } from '../lib/format'

const LRM = '\u200E'
const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const PARTS = ['morning', 'midday', 'afternoon', 'evening']

function Gauge({ v, color }) {
    const C = 60, R = 46, s = 150, sw = 240
    const pt = (a) => [C + R * Math.cos((a * Math.PI) / 180), C + R * Math.sin((a * Math.PI) / 180)]
    const arc = (a0, a1) => { const [x0, y0] = pt(a0), [x1, y1] = pt(a1); return `M${x0} ${y0}A${R} ${R} 0 ${a1 - a0 > 180 ? 1 : 0} 1 ${x1} ${y1}` }
    const { t } = useLang()
    return (
        <svg className="gauge" viewBox="0 0 120 112">
            <path className="g-trk" d={arc(s, s + sw)} fill="none" strokeWidth="10" strokeLinecap="round" />
            <path d={arc(s, s + (sw * Math.max(v, 1)) / 100)} fill="none" strokeWidth="10" strokeLinecap="round" style={{ stroke: color }} />
            <text x={C} y="66" textAnchor="middle" fontSize="30" fontWeight="800" fill="var(--tx)">{v}</text>
            <text x={C} y="82" textAnchor="middle" fontSize="10" fill="var(--mu)">{t.mer.of100}</text>
        </svg>
    )
}

export default function MerchantDetail() {
    const { id } = useParams()
    const f = useFilters()
    const { t, locale } = useLang()
    const { search } = useLocation()
    const M = t.mer
    const txSearch = (() => { const s = new URLSearchParams(search); s.set('merchant', id); return `?${s}` })() // "All transactions" opens pre-filtered on this merchant
    const [metric, setMetric] = useState('count')
    const d = useQuery({ queryKey: ['merchant', id], queryFn: () => getMerchant(id) })
    const tp = { from: f.from, to: f.to, merchant: id, metric, granularity: 'day' }
    const trend = useQuery({ queryKey: ['m-trend', id, f.from, f.to, metric], queryFn: () => getTrend(tp), enabled: f.ready })

    const pct = (v) => String(+(v * 100).toFixed(1)).replace('.', t.dec)
    const day = (s, o) => new Date(s).toLocaleDateString(locale, { ...o, timeZone: 'UTC' })
    const wd = Array.from({ length: 7 }, (_, i) => new Date(Date.UTC(2026, 10, 15 + i)).toLocaleDateString(locale, { weekday: 'short', timeZone: 'UTC' }))

    return (
        <div className="page">
            <Async q={d} h={150}>{m => {
                const [k, c, ic] = mStatus(m), K = m.kpis
                return <>
                    <section className="banner mhero">
                        <div>
                            <h2>{m.id} · {t.cat[m.category] ?? m.category}</h2>
                            <p>{M.firstSeen}: {day(m.first_seen, { day: 'numeric', month: 'short', year: 'numeric' })} · <span className="cf">● {M.conf[m.confidence]}</span> · {M.history(m.history_days)}</p>
                        </div>
                        <div className="gw"><Gauge v={m.health} color={c} /><b style={{ color: c }}>{ic} {t.mStatus[k]}</b></div>
                    </section>
                    <div className="kpis three">
                        <Kpi label={M.tx7} big={K.count.value.toLocaleString(locale)} sub={t.ov.vs(K.count.vs_usual)} v={K.count.spark} />
                        <Kpi label={M.amt7} big={money(K.amount.value, t)} sub={t.ov.vs(K.amount.vs_usual)} v={K.amount.spark} />
                        <Kpi label={M.rej7} big={`${LRM}${t.pct(pct(K.rejection_rate.value))}`} sub={M.pts(K.rejection_rate.vs_usual)} v={K.rejection_rate.spark} />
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
                        {Object.entries(m.channels).filter(([, v]) => v > 0).map(([ch, v]) => (
                            <div key={ch} className="crow">
                                <span>{t.chan[ch] ?? ch}</span>
                                <span className="ctrack"><i style={{ width: `${v}%` }} /></span>
                                <b>{LRM}{t.pct(v)}</b>
                            </div>))}
                    </section>
                    <section className="card">
                        <h3>{M.weekday}</h3><p className="mu">{M.weekdayHint}</p>
                        <div className="wk">
                            {m.weekday.map((row, r) => <Fragment key={r}>
                                <span className="wl">{M.parts[PARTS[r]]}</span>
                                {row.map((v, c) => <i key={`${r}-${c}`} className="wc" style={{ '--v': `${Math.round(v * 100)}%` }} />)}
                            </Fragment>)}
                            <span />{wd.map((x, i) => <span key={i} className="wd">{x}</span>)}
                        </div>
                    </section>
                </div>

                <div className="grid two mrow">
                    <section className="card">
                        <h3>{M.timeline}</h3>
                        {m.anomalies.length === 0 ? <p className="mu">{M.noAnom}</p> : (
                            <div className="tl">{m.anomalies.map(a => (
                                <Link key={a.incident_id} to={{ pathname: `/incidents/${a.incident_id}`, search }} className="tli" style={{ '--c': LV[a.level][0] }}>
                                    <b>{day(a.date, { day: 'numeric', month: 'short' })}</b>
                                    <span>· {t.inc2.types[a.type]}</span>
                                    <span className="lb">{LV[a.level][1]} {t.level[a.level]}</span>
                                    <span className="tp">{t.inc2.statuses[a.status]}</span>
                                </Link>))}</div>)}
                    </section>
                    <section className="card">
                        <div className="hd"><h3>{M.recent}</h3><Link to={{ pathname: '/transactions', search: txSearch }} className="lnk">{M.allTx}</Link></div>
                        <div className="tw"><table className="tbl nohv rtx">
                            <thead><tr>{['date', 'merchant', 'category', 'channel', 'status', 'amount'].map(c => <th key={c} className="ns">{M.tcols[c]}</th>)}</tr></thead>
                            <tbody>{m.recent.map((r, i) => (
                                <tr key={i}>
                                    <td>{r.ts.replace('T', ' ').slice(0, 16)}</td>
                                    <td><span className="mc">{m.id}</span></td>
                                    <td>{t.cat[m.category] ?? m.category}</td>
                                    <td>{t.chan[r.channel] ?? r.channel}</td>
                                    <td><span className={'spill ' + r.status}>{r.status === 'success' ? '●' : r.status === 'rejected' ? '✕' : '○'} {M.tstatus[r.status]}</span></td>
                                    <td><b>{r.amount.toLocaleString(locale)}</b> {t.units.cur}</td>
                                </tr>))}</tbody>
                        </table></div>
                    </section>
                </div>
            </>}</Async>

            {USE_MOCK && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}