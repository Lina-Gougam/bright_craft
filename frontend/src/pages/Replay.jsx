import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getMerchants, getReplay, USE_MOCK } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Kpi from '../components/Kpi'

const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const ORDER = ['Critical', 'High', 'Medium', 'Low']
const SPEEDS = [0.5, 1, 2, 4]
const STEP = 1200 // milliseconds per day at 1×

function Player({ days }) {
    const { t, locale } = useLang()
    const R = t.rp
    const f = useFilters()
    const nav = useNavigate()
    const { search } = useLocation()
    const [sp, setSp] = useSearchParams()
    const last = days.length - 1
    // ?date= comes from "Replay this day" on an incident; without it the player starts on the latest day
    const found = days.findIndex((d) => d.date === sp.get('date'))
    const [i, setI] = useState(found >= 0 ? found : last)
    const [playing, setPlaying] = useState(false)
    const [speed, setSpeed] = useState(1)
    const merchants = useQuery({ queryKey: ['merchants-replay', f.merchant, f.category, f.channel], queryFn: () => getMerchants({ merchant: f.merchant || undefined, category: f.category || undefined, channel: f.channel || undefined }) })

    // the simulation: one day forward every STEP / speed, until the last day
    useEffect(() => {
        if (!playing) return
        if (i >= last) { setPlaying(false); return }
        const id = setTimeout(() => setI(i + 1), STEP / speed)
        return () => clearTimeout(id)
    }, [playing, i, speed, last])

    const toggle = () => {
        if (!playing && i >= last) setI(0) // finished: play again from the first day
        setPlaying(!playing)
    }

    const day = days[i]
    const fmt = (o) => new Date(day.date).toLocaleDateString(locale, { ...o, timeZone: 'UTC' })
    const shown = merchants.data?.items ?? []
    const filtered = !!(f.merchant || f.category || f.channel)
    const incidents = filtered ? day.incidents.filter((x) => x.merchants.some((m) => shown.some((s) => s.id === m))) : day.incidents
    const critical = incidents.filter((x) => x.level === 'Critical').length
    const fired = incidents.filter((x) => x.start_date === day.date).sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level))
    // the worst incident of a merchant on this day
    const stateOf = (m) => day.incidents.filter((x) => x.merchants.includes(m)).sort((a, b) => ORDER.indexOf(a.level) - ORDER.indexOf(b.level))[0]

    // remembers the day in the URL, so the browser's back button returns to the same day
    const open = (path) => {
        setPlaying(false)
        const s = new URLSearchParams(search); s.set('date', day.date)
        setSp(s, { replace: true })
        const next = new URLSearchParams(search); next.delete('date')
        const qs = next.toString()
        setTimeout(() => nav({ pathname: path, search: qs ? `?${qs}` : '' }))
    }
    // a merchant inside a group incident opens that incident with this merchant selected
    const pathOf = (x, m) => `/incidents/${m && x.merchants.length > 1 ? `a_${x.id}_${m}` : x.id}`

    return (
        <>
            <section className="card rpbar">
                <button className="ask" onClick={toggle}>{playing ? R.pause : R.play}</button>
                <input type="range" min="0" max={last} step="1" value={i} aria-label={R.timeline} aria-valuetext={fmt({ day: 'numeric', month: 'long' })}
                    onChange={(e) => { setPlaying(false); setI(+e.target.value) }} />
                <div className="seg" aria-label={R.speed}>{SPEEDS.map((s) => <button key={s} className={s === speed ? 'on' : ''} onClick={() => setSpeed(s)}><bdi dir="ltr">{s}×</bdi></button>)}</div>
            </section>

            <div className="kpis three rpk">
                <Kpi label={R.day} big={fmt({ day: 'numeric', month: 'short' })} sub={fmt({ weekday: 'short' })} />
                <Kpi label={R.health} big={String(day.health)} sub={R.onDay} v={days.slice(Math.max(0, i - 6), i + 1).map((d) => d.health)} />
                <Kpi label={R.active} big={String(incidents.length)} sub={t.critical(critical)} />
            </div>

            <div className="rpgrid">
                <section className="card">
                    <h3>{R.states}</h3>
                    <div className="rptiles">{shown.map((m) => {
                        const x = stateOf(m.id)
                        const [color, icon] = x ? LV[x.level] : ['var(--tx)', '●']
                        const body = <>
                            <span className="rpic" style={{ color }}>{icon}</span>
                            <small>{m.id} · {t.cat[m.category] ?? m.category}</small>
                            <em style={{ color }}>{x ? t.level[x.level] : R.normal}</em>
                        </>
                        // only a merchant with an anomaly is clickable
                        return x
                            ? <button key={m.id} className="tile rpt go" style={{ borderBottomColor: color }} title={R.open} onClick={() => open(pathOf(x, m.id))}>{body}</button>
                            : <div key={m.id} className="tile rpt" style={{ borderBottomColor: color }}>{body}</div>
                    })}</div>
                </section>

                <section className="card">
                    <h3>{R.alerts}</h3>
                    <p className="mu">{R.alertsHint}</p>
                    {fired.length === 0 ? <p className="mu">{R.none}</p> : (
                        <div className="tl rptl">{fired.map((x) => (
                            <Link key={x.id} to={pathOf(x)} className="tli" onClick={(e) => { e.preventDefault(); open(pathOf(x)) }}>
                                <span className="lb" style={{ '--c': LV[x.level][0] }}>{LV[x.level][1]} {t.level[x.level]}</span>
                                <span>{x.title}</span>
                            </Link>))}</div>)}
                </section>
            </div>
        </>
    )
}

export default function Replay() {
    const { t, lang } = useLang()
    const q = useQuery({ queryKey: ['replay', lang], queryFn: () => getReplay(lang), placeholderData: (prev) => prev })

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[6]}</h2><p>{t.rp.sub}</p></div>
            </section>
            <Async q={q} h={480}>{(d) => <Player days={d.days} />}</Async>
            {USE_MOCK && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}