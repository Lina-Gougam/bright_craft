import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getBackendReplayChannelMerchants, getBackendReplayDay, getBackendReplayDays } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Kpi from '../components/Kpi'

const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const HEALTH_STATE = { red: ['#ef3340', '●'], amber: ['#e3b01e', '◆'], green: ['var(--tx)', '●'] }
const ORDER = ['Critical', 'High', 'Medium', 'Low']
const SPEEDS = [0.5, 1, 2, 4]
const STEP = 1200 // milliseconds per day at 1×

function Player({ days }) {
    const { t, locale } = useLang()
    const R = t.rp
    const f = useFilters({ backend: true })
    const nav = useNavigate()
    const { search } = useLocation()
    const [sp, setSp] = useSearchParams()
    const last = days.length - 1
    // ?date= comes from "Replay this day" on an incident; without it the player starts on the latest day
    const found = days.findIndex((d) => d.date === sp.get('date'))
    const [i, setI] = useState(found >= 0 ? found : last)
    const [playing, setPlaying] = useState(false)
    const [speed, setSpeed] = useState(1)
    const day = days[i]
    const detailQuery = useQuery({
        queryKey: ['replay-day', day.date],
        queryFn: () => getBackendReplayDay(day.date),
    })
    const channelQuery = useQuery({
        queryKey: ['replay-channel-merchants', day.date, f.channel, f.category, f.merchant],
        queryFn: () => getBackendReplayChannelMerchants(day.date, f),
        enabled: Boolean(f.channel),
    })

    // the simulation: one day forward every STEP / speed, until the last day
    useEffect(() => {
        if (!playing || i >= last) return
        const id = setTimeout(() => {
            setI(i + 1)
            if (i + 1 >= last) setPlaying(false)
        }, STEP / speed)
        return () => clearTimeout(id)
    }, [playing, i, speed, last])

    const toggle = () => {
        if (!playing && i >= last) setI(0) // finished: play again from the first day
        setPlaying(!playing)
    }

    const fmt = (o) => new Date(day.date).toLocaleDateString(locale, { ...o, timeZone: 'UTC' })

    // remembers the day in the URL, so the browser's back button returns to the same day
    const open = (incidentId) => {
        setPlaying(false)
        const s = new URLSearchParams(search); s.set('date', day.date)
        setSp(s, { replace: true })
        const next = new URLSearchParams(search); next.delete('date')
        next.set('focus', incidentId)
        const qs = next.toString()
        setTimeout(() => nav({ pathname: '/incidents', search: `?${qs}` }))
    }

    const renderDay = (detail, channelMerchantIds) => {
        const shown = (detail.merchant_states ?? []).filter((merchant) =>
            (!f.merchant || merchant.merchant_id === f.merchant)
            && (!f.category || merchant.category === f.category)
            && (!channelMerchantIds || channelMerchantIds.has(merchant.merchant_id)))
        const shownIds = new Set(shown.map((merchant) => merchant.merchant_id))
        const incidents = (detail.active_incident_items ?? []).filter((incident) =>
            incident.merchants.some((merchantId) => shownIds.has(merchantId)))
        const critical = incidents.filter((incident) => incident.level === 'Critical').length
        const fired = (detail.alerts_fired ?? [])
            .filter((alert) => shownIds.has(alert.merchant_id))
            .sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level) || Number(b.score) - Number(a.score))
        const stateOf = (merchantId) => {
            const incident = incidents
                .filter((item) => item.merchants.includes(merchantId))
                .sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level))[0]
            return incident ?? fired.find((alert) => alert.merchant_id === merchantId)
        }
        const health = detail.network_health ?? day.network_health

        return (
            <>
                <div className="kpis three rpk">
                    <Kpi label={R.day} big={fmt({ day: 'numeric', month: 'short' })} sub={fmt({ weekday: 'short' })} />
                    <Kpi label={R.health} big={health == null ? '—' : String(health)} sub={R.onDay}
                        v={days.slice(Math.max(0, i - 6), i + 1).map((item) => item.network_health).filter((value) => value != null)} />
                    <Kpi label={R.active} big={String(incidents.length)} sub={t.critical(critical)} />
                </div>

                <div className="rpgrid">
                    <section className="card">
                        <h3>{R.states}</h3>
                        <div className="rptiles">{shown.map((merchant) => {
                            const anomaly = stateOf(merchant.merchant_id)
                            const [color, icon] = anomaly ? (LV[anomaly.level] ?? LV.Low) : (HEALTH_STATE[merchant.state] ?? ['var(--mu)', '○'])
                            const label = anomaly ? t.level[anomaly.level] : (R.healthState[merchant.state] ?? R.noData)
                            const incidentId = anomaly?.incident_id ?? (String(anomaly?.id ?? '').startsWith('i_') ? anomaly.id : null)
                            const body = <>
                                <span className="rpic" style={{ color }}>{icon}</span>
                                <small>{merchant.merchant_id} · {t.cat[merchant.category] ?? merchant.category}</small>
                                <em style={{ color }}>{label}</em>
                            </>
                            return incidentId
                                ? <button key={merchant.merchant_id} className="tile rpt go" style={{ borderBottomColor: color }} title={R.open} onClick={() => open(incidentId)}>{body}</button>
                                : <div key={merchant.merchant_id} className="tile rpt" style={{ borderBottomColor: color }}>{body}</div>
                        })}</div>
                    </section>

                    <section className="card">
                        <h3>{R.alerts}</h3>
                        <p className="mu">{R.alertsHint}</p>
                        {fired.length === 0 ? <p className="mu">{R.none}</p> : (
                            <div className="tl rptl">{fired.map((alert) => {
                                const [color, icon] = LV[alert.level] ?? LV.Low
                                const content = <>
                                    <span className="lb" style={{ '--c': color }}>{icon} {t.level[alert.level]}</span>
                                    <span>{t.inc2.types[alert.type] || alert.type} · {alert.merchant_id}</span>
                                </>
                                return alert.incident_id
                                    ? <Link key={alert.id} to={`/incidents?focus=${alert.incident_id}`} className="tli" onClick={(event) => { event.preventDefault(); open(alert.incident_id) }}>{content}</Link>
                                    : <div key={alert.id} className="tli">{content}</div>
                            })}</div>)}
                    </section>
                </div>
            </>
        )
    }

    return (
        <>
            <section className="card rpbar">
                <button className="ask" onClick={toggle}>{playing ? R.pause : R.play}</button>
                <input type="range" min="0" max={last} step="1" value={i} aria-label={R.timeline} aria-valuetext={fmt({ day: 'numeric', month: 'long' })}
                    onChange={(event) => { setPlaying(false); setI(+event.target.value) }} />
                <div className="seg" aria-label={R.speed}>{SPEEDS.map((value) => <button key={value} className={value === speed ? 'on' : ''} onClick={() => setSpeed(value)}><bdi dir="ltr">{value}×</bdi></button>)}</div>
            </section>
            <Async q={detailQuery} h={480}>{(detail) => f.channel
                ? <Async q={channelQuery} h={480}>{(ids) => renderDay(detail, new Set(ids))}</Async>
                : renderDay(detail, null)}
            </Async>
        </>
    )
}

export default function Replay() {
    const { t } = useLang()
    const query = useQuery({ queryKey: ['replay-days'], queryFn: getBackendReplayDays, placeholderData: (previous) => previous })

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[6]}</h2><p>{t.rp.sub}</p></div>
            </section>
            <Async q={query} h={480}>{(days) => days.length
                ? <Player days={days} />
                : <section className="card mu">{t.rp.noDays}</section>}
            </Async>
        </div>
    )
}
