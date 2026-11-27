import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getBackendIncidentDetail, getIncident, sendSms, updateBackendIncidentStatus, updateIncident, USE_MOCK } from '../api/home'
import { useLang } from '../i18n/LanguageContext'
import { buildMessage } from '../i18n/incidentT'
import Async from '../components/Async'
import TrendChart from '../components/TrendChart'
import { money } from '../lib/format'

const LRM = '‎'
const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const STEPS = ['Active', 'Acknowledged', 'Recovering', 'Resolved']
const MSG_LANGS = [['fr', 'Français'], ['en', 'English'], ['ar', 'العربية']]

function BackendIncidentView({ data, note, setNote, busy, failed, onChange, withQuery, done, setDone }) {
    const { t, locale } = useLang()
    const X = t.inc3, I = t.inc2
    const { incident, anomaly, series, metric } = data
    const [color, icon] = LV[incident.level] ?? LV.Low
    const merchantIds = incident.merchants.map((merchant) => merchant.id)
    const primaryMerchant = anomaly?.merchant?.id ?? merchantIds[0]
    const date = (value) => new Date(`${value}T00:00:00Z`).toLocaleDateString(locale, {
        day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
    })
    const value = (amount) => amount == null
        ? X.unavailable
        : metric === 'rate'
            ? `${LRM}${t.pct(String(Math.round(amount * 100)))}`
            : metric === 'amount'
                ? money(amount, t)
                : amount.toLocaleString(locale)
    const factors = anomaly?.factors ?? []
    const components = incident.priority_components

    return <>
        <section className="banner idh">
            <div>
                <h2>{X.incidentTitle(incident.rank, I.types[incident.type] ?? incident.type)}</h2>
                <p><span className="lb" style={{ '--c': color }}>{icon} {incident.level === 'Low' ? I.low : t.level[incident.level]}</span>
                    {' · '}{I.statuses[incident.status] ?? incident.status}
                    {' · '}{incident.start_date === incident.end_date
                        ? date(incident.start_date)
                        : `${date(incident.start_date)} – ${date(incident.end_date)}`}
                </p>
            </div>
            <Link className="mb" to={{ pathname: '/incidents', search: withQuery() }}>{X.back}</Link>
        </section>

        <section className="card">
            <div className="idtop">
                <div className="idscore">
                    <b>{X.priorityScore} {incident.priority_score.toFixed(2)}</b>
                    <span className="pbar"><i style={{ width: `${incident.priority_score * 100}%` }} /></span>
                </div>
                <div className="steps">
                    {STEPS.map((stage) => <span key={stage} className={'step' + (incident.status === stage ? ' on' : '')}>{I.statuses[stage]}</span>)}
                    {incident.status === 'Dismissed' && <span className="step on">{I.statuses.Dismissed}</span>}
                </div>
            </div>
            <div className="idact">
                <input value={note} onChange={(event) => setNote(event.target.value)} placeholder={X.note} />
                <button className="ask" disabled={busy || incident.status !== 'Active'} onClick={() => onChange('Acknowledged')}>{X.ack}</button>
                <button className="mb" disabled={busy || !note.trim() || incident.status === 'Dismissed' || incident.status === 'Resolved'} onClick={() => onChange('Dismissed')}>{X.dismiss}</button>
            </div>
            {!note.trim() && incident.status === 'Active' && <p className="mu">{X.dismissRequiresNote}</p>}
            {failed && <p className="warn">{X.saveError}</p>}
        </section>

        <div className="idg three">
            <section className="card">
                <h3>{X.impact}</h3>
                <b className="idmoney">{money(incident.impact_dzd, t)}</b>
                <p className="mu">{X.memberAnomalyCount(incident.member_count)}</p>
            </section>
            <section className="card">
                <h3>{X.durationTitle}</h3>
                <b className="idmoney">{X.duration(incident.duration_days)}</b>
                <p className="mu">{incident.start_date} – {incident.end_date}</p>
            </section>
            <section className="card">
                <h3>{X.diagnosis}</h3>
                <b>{X.merchantCount(incident.merchant_count)}</b>
                <p className="mu">{X.confidence}: {incident.confidence_score == null ? X.unavailable : incident.confidence_score.toFixed(2)}</p>
            </section>
        </div>

        <section className="card">
            <h3>{X.happened}</h3>
            <p className="idtext">{anomaly?.explanation ?? X.noMembers}</p>
        </section>

        <section className="card">
            <h3>{X.chart}</h3>
            <p className="mu">{X.chartHint[metric]}</p>
            <TrendChart data={series} metric={metric} gran="day" every={2} />
        </section>

        {anomaly && <section className="card">
            <h3>{X.compare}</h3>
            <p className="mu">{X.selectedMember(date(anomaly.date))}</p>
            <div className="tw"><table className="tbl nohv idtbl">
                <thead><tr>{[X.cols.indicator, X.cols.observed, X.cols.usual, X.cols.change].map((heading) => <th key={heading} className="ns">{heading}</th>)}</tr></thead>
                <tbody><tr>
                    <td>{anomaly.indicator ?? X.measure[metric] ?? metric}</td>
                    <td><b>{value(anomaly.observed)}</b></td>
                    <td>{value(anomaly.expected)}</td>
                    <td><b className="chg">{anomaly.change_pct == null ? X.unavailable : `${anomaly.change_pct > 0 ? '+' : ''}${anomaly.change_pct}%`}</b></td>
                </tr></tbody>
            </table></div>
        </section>}

        <div className="idg two">
            <section className="card">
                <h3>{X.membersTitle}</h3>
                {incident.members.length ? <div className="tw"><table className="tbl nohv idtbl">
                    <thead><tr>{Object.values(X.memberCols).map((heading) => <th key={heading} className="ns">{heading}</th>)}</tr></thead>
                    <tbody>{incident.members.map((member) => (
                        <tr key={member.id}>
                            <td>{member.id}</td>
                            <td>{member.merchant_id}</td>
                            <td>{date(member.date)}</td>
                            <td>{I.types[member.type] ?? member.type}</td>
                            <td>{t.level[member.level] ?? member.level}</td>
                            <td>{member.score.toFixed(2)}</td>
                            <td>{money(member.impact_dzd, t)}</td>
                            <td>{member.change_pct == null ? X.unavailable : `${member.change_pct}%`}</td>
                        </tr>
                    ))}</tbody>
                </table></div> : <p className="mu">{X.noMembers}</p>}
            </section>
            <section className="card">
                <h3>{X.why}</h3>
                <p className="mu">{X.whyHint}</p>
                {factors.length ? factors.map((factor, index) => (
                    <div key={`${factor.label}-${index}`} className="why backend-why">
                        <span>{factor.label}</span>
                        <span>{factor.text}</span>
                        <b>{factor.times_normal_limit == null ? X.unavailable : `${factor.times_normal_limit.toFixed(2)}×`}</b>
                    </div>
                )) : <p className="mu">{X.noFactors}</p>}
            </section>
        </div>

        <div className="idg two">
            <section className="card">
                <h3>{X.diagnosis}</h3>
                <p><b>{incident.diagnosis.shared_factor ?? X.none}</b></p>
                <div className="mchips">{incident.merchants.map((merchant) => (
                    <Link key={merchant.id} className="mc mlink" to={{ pathname: `/merchants/${merchant.id}`, search: withQuery() }}>
                        {merchant.id}{merchant.category ? ` · ${merchant.category}` : ''}
                    </Link>
                ))}</div>
                <p className="mu idshared">{incident.diagnosis.dominant_types.map((type) => I.types[type] ?? type).join(', ')}</p>
            </section>
            <section className="card">
                <h3>{X.priorityTitle}</h3>
                <div className="tw"><table className="tbl nohv idtbl">
                    <thead><tr><th className="ns">{X.priorityTitle}</th><th className="ns">{X.score}</th><th className="ns">{X.weight}</th></tr></thead>
                    <tbody>{Object.entries(X.components).map(([key, label]) => (
                        <tr key={key}>
                            <td>{label}</td>
                            <td>{components[key].toFixed(2)}</td>
                            <td>{t.pct(String(Math.round(components.weights[key === 'impact_pct' ? 'impact' : key] * 100)))}</td>
                        </tr>
                    ))}</tbody>
                </table></div>
            </section>
        </div>

        <section className="card">
            <h3>{X.actionsTitle}</h3>
            <p className="mu">{X.whoActs(incident.who_acts ?? X.none)}</p>
            {incident.first_actions.length ? incident.first_actions.map((action, index) => (
                <label key={`${action.text}-${index}`} className="todo">
                    <input type="checkbox" checked={!!done[index]} onChange={(event) => setDone((current) => ({ ...current, [index]: event.target.checked }))} />
                    <span>{action.text}</span>
                </label>
            )) : <p className="mu">{X.noActions}</p>}
        </section>

        <section className="card">
            <h3>{X.timelineTitle}</h3>
            {incident.timeline.length ? <div className="tw"><table className="tbl nohv idtbl">
                <thead><tr><th className="ns">{X.whenLabel}</th><th className="ns">{X.eventLabel}</th><th className="ns">{X.statusLabel}</th><th className="ns">{X.actorLabel}</th><th className="ns">{X.noteLabel}</th></tr></thead>
                <tbody>{incident.timeline.map((item, index) => (
                    <tr key={`${item.ts}-${index}`}>
                        <td>{new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(item.ts) ? item.ts : `${item.ts.replace(' ', 'T')}Z`).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' })}</td>
                        <td>{item.event_type.replace(/_/g, ' ')}</td>
                        <td>{I.statuses[item.status] ?? item.status ?? X.unavailable}</td>
                        <td>{item.actor ?? X.unavailable}</td>
                        <td>{item.note ?? X.unavailable}</td>
                    </tr>
                ))}</tbody>
            </table></div> : <p className="mu">{X.noTimeline}</p>}
        </section>

        <section className="card idbar">
            {primaryMerchant && <Link className="mb" to={{ pathname: `/merchants/${primaryMerchant}`, search: withQuery() }}>{X.viewMerchant}</Link>}
            <Link className="mb" to={{ pathname: '/transactions', search: withQuery({ merchant: primaryMerchant ?? '' }) }}>{X.viewTx}</Link>
            <Link className="mb" to={{ pathname: '/replay', search: withQuery({ date: incident.start_date }) }}>{X.replay}</Link>
        </section>
    </>
}

function DraftModal({ d, onClose }) {
    const { t, lang } = useLang()
    const X = t.inc3
    const [to, setTo] = useState('merchant')
    const [ml, setMl] = useState(lang)
    const [text, setText] = useState(() => buildMessage(lang, 'merchant', d))
    const [state, setState] = useState('') // '' | sending | sent | demo | error

    // changing the recipient or the language writes a new draft
    const change = (nextTo, nextLang) => { setTo(nextTo); setMl(nextLang); setText(buildMessage(nextLang, nextTo, d)); setState('') }

    useEffect(() => {
        const k = (e) => e.key === 'Escape' && onClose()
        window.addEventListener('keydown', k)
        return () => window.removeEventListener('keydown', k)
    }, [onClose])

    const send = async () => {
        setState('sending')
        try {
            const r = await sendSms(d.id, { to, language: ml, text })
            setState(r.demo ? 'demo' : 'sent')
        } catch { setState('error') }
    }
    const recipient = to === 'bank' ? X.toBank : `${X.toMerchant} ${d.merchants.join(', ')}`
    const note = state === 'sent' ? X.sent : state === 'demo' ? X.sentDemo : state === 'error' ? X.sendError : X.sendHint(recipient)

    return (
        <div className="md-back" onClick={onClose}>
            <div className="md" role="dialog" aria-modal="true" aria-label={X.draft} onClick={(e) => e.stopPropagation()}>
                <div className="md-hd">
                    <h2>{X.draft}</h2>
                    <button className="round" onClick={onClose} aria-label={X.close}>✕</button>
                </div>
                <div className="md-tabs">
                    <div className="seg">{[['merchant', X.toMerchant], ['bank', X.toBank]].map(([k, l]) => <button key={k} className={k === to ? 'on' : ''} onClick={() => change(k, ml)}>{l}</button>)}</div>
                    <div className="seg">{MSG_LANGS.map(([k, l]) => <button key={k} className={k === ml ? 'on' : ''} onClick={() => change(to, k)}>{l}</button>)}</div>
                </div>
                <textarea dir={ml === 'ar' ? 'rtl' : 'ltr'} value={text} onChange={(e) => { setText(e.target.value); setState('') }} />
                <div className="md-ft">
                    <button className="ask" onClick={send} disabled={!text.trim() || state === 'sending' || state === 'sent' || state === 'demo'}>{state === 'sending' ? X.sending : X.send}</button>
                    <span className={'md-note' + (state === 'error' ? ' bad' : '')} role="status">{note}</span>
                </div>
            </div>
        </div>
    )
}

export default function IncidentDetail() {
    const { id } = useParams()
    const { t, lang, locale } = useLang()
    const X = t.inc3, I = t.inc2
    const { search } = useLocation()
    const qc = useQueryClient()
    const isBackend = /^(?:i_\d+|a_\d+)$/.test(id)
    const [note, setNote] = useState('')
    const [done, setDone] = useState({})
    const [draft, setDraft] = useState(false)
    const [busy, setBusy] = useState(false)
    const [failed, setFailed] = useState(false)
    const q = useQuery({
        queryKey: ['incident', id, lang],
        queryFn: () => isBackend ? getBackendIncidentDetail(id) : getIncident(id, lang),
    })

    useEffect(() => { window.scrollTo(0, 0); setNote(''); setDone({}); setDraft(false); setFailed(false) }, [id])

    const day = (s) => new Date(s).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    // keeps the period in the URL, and replaces the merchant filter when a link targets one merchant
    const withQuery = (extra = {}) => {
        const s = new URLSearchParams(search)
            ;['focus', 'merchant'].forEach((k) => s.delete(k))
        Object.entries(extra).forEach(([k, v]) => v && s.set(k, v))
        const qs = s.toString()
        return qs ? `?${qs}` : ''
    }

    const change = async (status, backendIncidentId = id) => {
        setBusy(true); setFailed(false)
        try {
            if (isBackend) await updateBackendIncidentStatus(backendIncidentId, { status, note })
            else await updateIncident(id, { status, note })
            setNote('')
            await Promise.all([qc.invalidateQueries({ queryKey: ['incident'] }), qc.invalidateQueries({ queryKey: ['incidents-all'] })])
        } catch { setFailed(true) }
        setBusy(false)
    }

    return (
        <div className="page idpage">
            <Async q={q} h={520}>{(d) => {
                if (d.source === 'backend') {
                    return <BackendIncidentView
                        data={d}
                        note={note}
                        setNote={setNote}
                        busy={busy}
                        failed={failed}
                        onChange={(status) => change(status, d.incident.id)}
                        withQuery={withQuery}
                        done={done}
                        setDone={setDone}
                    />
                }
                const [color, icon] = LV[d.level]
                const one = d.merchants.length === 1
                // the merchant of this anomaly: the one picked in the members table, else the first (highest score)
                const merchant = d.merchants.find((m) => id.endsWith(`_${m}`)) || d.merchants[0]
                const val = (v) => (d.metric === 'rate' ? `${LRM}${t.pct(Math.round(v * 100))}` : v.toLocaleString(locale))
                const E = d.evidence
                return <>
                    <section className="banner idh">
                        <div>
                            <h2>{d.title}</h2>
                            <p><span className="lb" style={{ '--c': color }}>{icon} {d.level === 'Low' ? I.low : t.level[d.level]}</span> · {I.types[d.type]} · {d.ongoing ? t.inc.ongoing : d.start_date === d.end_date ? day(d.start_date) : `${day(d.start_date)} – ${day(d.end_date)}`}</p>
                        </div>
                        <Link className="mb" to={{ pathname: '/incidents', search: withQuery() }}>{X.back}</Link>
                    </section>

                    <section className="card">
                        <div className="idtop">
                            <div className="idscore">
                                <b>{X.score} {d.score.toFixed(2)}</b>
                                <span className="pbar"><i style={{ width: `${d.score * 100}%` }} /></span>
                            </div>
                            <div className="steps">
                                {STEPS.map((s) => <span key={s} className={'step' + (d.status === s ? ' on' : '')}>{I.statuses[s]}</span>)}
                                {d.status === 'Dismissed' && <span className="step on">{I.statuses.Dismissed}</span>}
                            </div>
                        </div>
                        <div className="idact">
                            <input value={note} onChange={(e) => setNote(e.target.value)} placeholder={X.note} />
                            <button className="ask" disabled={busy || d.status !== 'Active'} onClick={() => change('Acknowledged')}>{X.ack}</button>
                            <button className="mb" disabled={busy || d.status === 'Dismissed' || d.status === 'Resolved'} onClick={() => change('Dismissed')}>{X.dismiss}</button>
                        </div>
                        {failed && <p className="warn">{X.saveError}</p>}
                    </section>

                    <section className="card">
                        <h3>{X.happened}</h3>
                        <p className="idtext">{d.happened}</p>
                    </section>

                    <section className="card">
                        <h3>{X.chart}</h3>
                        <p className="mu">{X.chartHint[d.metric]}</p>
                        <TrendChart data={{ ...d.series, anomaly_markers: d.series.anomaly_markers.map((m) => ({ ...m, anomaly_id: d.id })) }} metric={d.metric} gran="day" every={2} />
                    </section>

                    <div className="idg two">
                        <section className="card">
                            <h3>{X.compare}</h3>
                            <div className="tw"><table className="tbl nohv idtbl">
                                <thead><tr>{['indicator', 'observed', 'usual', 'change'].map((c) => <th key={c} className="ns">{X.cols[c]}</th>)}</tr></thead>
                                <tbody>{d.compare.map((r) => {
                                    const name = d.indicatorNames[lang]
                                    return (
                                        <tr key={r.key}>
                                            <td>{name.charAt(0).toUpperCase() + name.slice(1)}</td>
                                            <td><b>{val(r.observed)}</b></td>
                                            <td>{val(r.usual)}</td>
                                            <td><b className="chg">{LRM}{r.change > 0 ? '+' : ''}{r.change}{d.metric === 'rate' ? ' pts' : '%'}</b></td>
                                        </tr>)
                                })}</tbody>
                            </table></div>
                            <ul className="idins">{d.insights.map((x) => <li key={x}>{x}</li>)}</ul>
                        </section>
                        <section className="card">
                            <h3>{X.why}</h3>
                            <p className="mu">{X.whyHint}</p>
                            {d.factors.map((x, k) => (
                                <div key={x.label} className="why">
                                    <span>{k + 1}. {x.label}</span>
                                    <span className="pbar"><i style={{ width: `${x.weight * 100}%` }} /></span>
                                    <b>{x.value}</b>
                                </div>))}
                        </section>
                    </div>

                    <div className="idg three">
                        <section className="card">
                            <h3>{X.impact}</h3>
                            <b className="idmoney">{money(d.impact, t)}</b>
                            <p className="mu">{X.affected(d.affected)}</p>
                            <div className="idnote">{X.assumption}</div>
                        </section>
                        <section className="card">
                            <h3>{X.diagnosis}</h3>
                            <b>{one ? X.single : X.several(d.merchants.length)}</b>
                            <div className="mchips">{d.diagnosis.merchants.map((m) => <Link key={m} className="mc mlink" to={{ pathname: `/merchants/${m}`, search: withQuery() }}>{m}</Link>)}</div>
                            <p className="mu idshared">{X.shared} {d.diagnosis.shared || X.none}</p>
                        </section>
                        <section className="card">
                            <h3>{X.todo}</h3>
                            <p className="mu">{X.whoActs(d.who_label)}</p>
                            {d.actions.map((a, k) => (
                                <label key={a} className="todo">
                                    <input type="checkbox" checked={!!done[k]} onChange={(e) => setDone((x) => ({ ...x, [k]: e.target.checked }))} />
                                    <span>{a}</span>
                                </label>))}
                        </section>
                    </div>

                    <section className="card">
                        <h3>{X.similar}</h3>
                        <div className="idg three sim">{d.similar.map((s) => {
                            const body = <>
                                <span className="tp">{X.similarPct(s.pct)}</span>
                                <h4>{s.title}</h4>
                                <small>{X.when(day(s.date), s.days)}</small>
                                <small>{s.outcome === 'normal' ? X.ended.normal(day(s.end)) : X.ended.dismissed}</small>
                            </>
                            return <Link key={s.id} className="simc" to={{ pathname: `/incidents/${s.id}`, search }}>{body}</Link>
                        })}</div>
                    </section>

                    <details className="card evid">
                        <summary>{X.evidence}</summary>
                        <div className="tw"><table className="tbl nohv">
                            <tbody>
                                {[[X.observedW, `${day(E.observed[0])} → ${day(E.observed[1])}`],
                                [X.referenceW, `${day(E.reference[0])} → ${day(E.reference[1])}`],
                                [X.used, E.used.toLocaleString('en-US')],
                                [X.affectedL, E.affected],
                                [X.amount, money(E.amount, t)]].map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}
                            </tbody>
                        </table></div>
                        <p className="mu">{X.aggregated}</p>
                    </details>

                    <section className="card idbar">
                        <button className="ask" onClick={() => setDraft(true)}>{X.draftBtn}</button>
                        <Link className="mb" to={{ pathname: `/merchants/${merchant}`, search: withQuery() }}>{X.viewMerchant}</Link>
                        <Link className="mb" to={{ pathname: '/transactions', search: withQuery({ merchant: one || id.endsWith(`_${merchant}`) ? merchant : '' }) }}>{X.viewTx}</Link>
                        <Link className="mb" to={{ pathname: '/replay', search: withQuery({ date: d.start_date }) }}>{X.replay}</Link>
                    </section>

                    {draft && <DraftModal d={d} onClose={() => setDraft(false)} />}
                </>
            }}</Async>

            {q.data === null && <p className="mu">{X.notFound}</p>}
            {USE_MOCK && !isBackend && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}