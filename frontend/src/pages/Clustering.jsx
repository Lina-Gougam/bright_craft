import { useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { USE_MOCK } from '../api/home'
import { getClusters } from '../api/clustering'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Cluster3D, { Glyph, SHAPES } from '../components/Cluster3D'
import { money } from '../lib/format'

const COLORS = {
    night: '#6d3fb0', morning: '#0f9d8a', midday: '#f08a1d', evening: '#c2185b', holiday: '#dc1328',
    grocery: '#0f9d8a', pharmacy: '#3b6fd8', fuel: '#f08a1d', restaurant: '#c2185b', retail: '#6d3fb0',
}
const FALLBACK = ['#dc1328', '#f08a1d', '#6d3fb0', '#0f9d8a', '#3b6fd8']
const LRM = '‎'
const sum = (a) => a.reduce((x, y) => x + y, 0)
const median = (a) => { const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return !s.length ? 0 : s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2 }
const mode = (a) => Object.entries(a.reduce((o, k) => ({ ...o, [k]: (o[k] || 0) + 1 }), {})).sort((x, y) => y[1] - x[1])
const span = (v) => -0.92 + Math.min(1, v) * 1.84   // 0..1 -> inside the 3D cube

export default function Clustering() {
    const f = useFilters()
    const { t, lang } = useLang()
    const C = t.cl
    const [by, setBy] = useState('time')
    const [selected, setSelected] = useState(null)
    // clustering needs the whole history, so the period filter is not sent
    const p = { mode: by, merchant: f.merchant || undefined, category: f.category || undefined, channel: f.channel || undefined, lang }
    const q = useQuery({ queryKey: ['clusters', p], queryFn: () => getClusters(p), placeholderData: (prev) => prev })
    const change = (k) => { setBy(k); setSelected(null) }

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{C.nav}</h2><p>{C.sub}</p></div>
                <div className="seg cl-mode">{[['time', '◷', C.byTime], ['category', '▦', C.byCategory]].map(([k, ic, l]) =>
                    <button key={k} className={k === by ? 'on' : ''} aria-pressed={k === by} onClick={() => change(k)}>{ic} {l}</button>)}</div>
            </section>

            <Async q={q} h={640}>{(d) => d.points.length === 0
                ? <section className="card empty"><h3>{t.inc2.empty.title}</h3><p className="mu">{C.empty}</p></section>
                : <Board d={d} by={by} selected={selected} onSelect={setSelected} />}</Async>

            {USE_MOCK && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}

function Board({ d, by, selected, onSelect }) {
    const { t, locale } = useLang()
    const C = t.cl
    const { search } = useLocation()
    const date = (s, o = { day: 'numeric', month: 'short', year: 'numeric' }) => new Date(s).toLocaleDateString(locale, { ...o, timeZone: 'UTC' })

    const view = useMemo(() => {
        const total = d.points.length
        const max = Math.max(...d.points.map((x) => x.impact), 1)
        const timeAxes = by === 'time' || d.points.every((x) => ['night', 'morning', 'midday', 'evening', 'holiday'].includes(x.cluster))
        const points = d.points.map((x) => ({
            ...x,
            pos: timeAxes
                ? [span((x.hour + 0.5) / 24), span(Math.sqrt(x.impact / max)), span(x.duration / 24)]
                : [span(x.duration / 24), span(Math.sqrt(x.impact / max)), span(x.deviation / 0.9)],
        }))
        const clusters = d.clusters.map((c, i) => {
            const mine = d.points.filter((x) => x.cluster === c.id)
            const inHol = mine.filter((x) => x.holiday).length, out = mine.length - inHol
            const normalDays = d.total_days - d.holiday_days
            const ratio = out && normalDays && d.holiday_days ? (inHol / d.holiday_days) / (out / normalDays) : null
            const hours = Array.from({ length: 24 }, (_, h) => mine.filter((x) => x.hour === h).length)
            return {
                ...c, name: c.name || C.bands[c.key] || t.cat[c.key] || c.key,
                color: COLORS[c.key] || FALLBACK[i % FALLBACK.length], shape: SHAPES[i % SHAPES.length],
                mine, size: mine.length, share: Math.round((mine.length / total) * 100),
                impact: mine.length ? Math.round(sum(mine.map((x) => x.impact)) / mine.length) : 0,
                duration: +median(mine.map((x) => x.duration)).toFixed(1),
                ratio, onlyHoliday: inHol > 0 && out === 0, hours, peak: hours.indexOf(Math.max(...hours)),
                type: mode(mine.map((x) => x.type))[0]?.[0], merchants: mode(mine.map((x) => x.merchant)),
            }
        })
        const axes = timeAxes
            ? { x: [C.axis.hour, ['00', '12', '24']], z: [C.axis.duration, [C.h(0), C.h(12), C.h(24)]] }
            : { x: [C.axis.duration, [C.h(0), C.h(12), C.h(24)]], z: [C.axis.deviation, ['0%', '45%', '90%']] }
        const ticks = (labels) => labels.map((s, i) => [[-0.92, 0, 0.92][i], s])
        return {
            points, clusters, total,
            axes: {
                x: { label: axes.x[0], ticks: ticks(axes.x[1]) },
                z: { label: axes.z[0], ticks: ticks(axes.z[1]) },
                y: { label: C.axis.impact, ticks: [[0, money(Math.round(max / 4), t)], [0.92, money(max, t)]] },
            },
        }
    }, [d, by, t]) // eslint-disable-line react-hooks/exhaustive-deps

    const { points, clusters, total, axes } = view
    const largest = clusters.reduce((a, c) => (c.size > a.size ? c : a), clusters[0])
    const picked = clusters.find((c) => c.id === selected)
    const cur = picked || largest
    const impact = sum(d.points.map((x) => x.impact))
    const inHol = d.points.filter((x) => x.holiday).length

    const months = [...new Set([d.from, ...d.points.map((x) => x.date), d.to].map((s) => s.slice(0, 7)))].sort().slice(-12)
    const cell = (c, m) => c.mine.filter((x) => x.date.startsWith(m)).length
    const cellMax = Math.max(1, ...clusters.flatMap((c) => months.map((m) => cell(c, m))))
    const holidaysIn = (m) => d.holidays.filter((h) => h.from.slice(0, 7) <= m && m <= h.to.slice(0, 7)).map((h) => h.name)
    const merchantTo = (id) => { const s = new URLSearchParams(search); s.delete('merchant'); const qs = s.toString(); return { pathname: `/merchants/${id}`, search: qs ? `?${qs}` : '' } }

    const kpis = [
        [C.kpi.total, total, C.kpiSub.total(date(d.from, { month: 'short', year: 'numeric' }), date(d.to, { month: 'short', year: 'numeric' }))],
        [C.kpi.clusters, clusters.length, C.kpiSub.clusters(largest.name)],
        [C.kpi.impact, money(impact, t), C.kpiSub.impact(money(Math.round(impact / total), t))],
        [C.kpi.holiday, LRM + t.pct(Math.round((inHol / total) * 100)), C.kpiSub.holiday(inHol, d.holiday_days)],
    ]

    return <>
        <div className="kpis">{kpis.map(([label, big, sub]) =>
            <div key={label} className="card kpi cl-kpi"><small>{label}</small><b>{big}</b><span>{sub}</span></div>)}</div>

        <div className="cl-grid">
            <section className="card cl-space">
                <div className="hd">
                    <h3>{C.space}</h3>
                    {picked && <button className="rst" onClick={() => onSelect(null)}>✕ {C.showAll}</button>}
                </div>
                <p className="mu">{C.hint}</p>
                <Cluster3D points={points} clusters={clusters} selected={picked?.id ?? null} onSelect={onSelect} axes={axes}
                    labels={{ title: C.space, play: C.play, pause: C.pause, zoomIn: C.zoomIn, zoomOut: C.zoomOut, resetView: C.resetView }}
                    tip={(x) => <>
                        <b>{x.merchant} · {t.cat[x.category] ?? x.category}</b>
                        <span>{t.inc2.types[x.type] ?? x.type}</span>
                        <span>{date(x.date)} · <bdi>{String(x.hour).padStart(2, '0')}:00</bdi></span>
                        <span>{C.axis.impact}: <b>{money(x.impact, t)}</b></span>
                        <span>{C.axis.duration}: <b>{C.h(x.duration)}</b></span>
                        {x.holiday && <em>★ {x.holiday}</em>}
                    </>} />
            </section>

            <aside className="card cl-detail" style={{ '--c': cur.color }} key={cur.id}>
                <div className="cl-title">
                    <span className="cl-ico"><Glyph shape={cur.shape} color="#fff" size={22} /></span>
                    <div><h3>{cur.name}</h3><small>{C.count(cur.size)} · {C.share(cur.share)}</small></div>
                </div>
                <div className="cl-stats">
                    <div><b>{money(cur.impact, t)}</b><span>{C.meanImpact}</span></div>
                    <div><b>{C.h(cur.duration)}</b><span>{C.medDuration}</span></div>
                </div>
                <p className={'cl-hol' + (cur.onlyHoliday || cur.ratio >= 1.2 ? ' hot' : '')}>
                    {cur.onlyHoliday ? C.holidayOnly : cur.ratio >= 1.2 ? C.holidayX(+cur.ratio.toFixed(1)) : C.holidayLow}
                </p>
                <h4>{C.hours}</h4>
                <div className="cl-hours">{cur.hours.map((n, h) =>
                    <i key={h} className={h === cur.peak ? 'pk' : ''} title={`${h}:00 · ${C.count(n)}`} style={{ height: `${6 + (n / Math.max(1, ...cur.hours)) * 94}%` }} />)}</div>
                <div className="cl-scale"><span>00</span><span>{C.peak(String(cur.peak).padStart(2, '0'))}</span><span>23</span></div>
                <h4>{C.mainType}</h4>
                <span className="tp">{t.inc2.types[cur.type] ?? cur.type}</span>
                <h4>{C.merchants}</h4>
                <div className="mchips">{cur.merchants.map(([m, n]) => <Link key={m} to={merchantTo(m)} className="mc mlink">{m} · {n}</Link>)}</div>
            </aside>
        </div>

        <div className="cl-cards">{clusters.map((c) =>
            <button key={c.id} className={'cl-card' + (picked?.id === c.id ? ' sel' : '')} style={{ '--c': c.color }}
                aria-pressed={picked?.id === c.id} onClick={() => onSelect(picked?.id === c.id ? null : c.id)}>
                <span className="cl-name"><Glyph shape={c.shape} color={c.color} /> {c.name}</span>
                <span className="cl-num">{c.size}</span>
                <small>{C.meanImpact} <b>{money(c.impact, t)}</b></small>
                <small>{C.medDuration} <b>{C.h(c.duration)}</b></small>
                <span className="cl-bar"><i style={{ width: `${c.share}%` }} /></span>
            </button>)}</div>

        <section className="card">
            <h3>{C.calendar}</h3>
            <p className="mu">{C.calendarHint}</p>
            <div className="tw"><table className="cl-cal">
                <thead><tr><th>{C.cluster}</th>{months.map((m) => {
                    const h = holidaysIn(m)
                    return <th key={m} title={h.join(', ')}>{date(m + '-01', { month: 'short' })}<small>{date(m + '-01', { year: '2-digit' })}</small><em>{h.length ? '★' : ' '}</em></th>
                })}</tr></thead>
                <tbody>{clusters.map((c) =>
                    <tr key={c.id} className={picked && picked.id !== c.id ? 'dim' : ''} style={{ '--c': c.color }} onClick={() => onSelect(picked?.id === c.id ? null : c.id)}>
                        <td><Glyph shape={c.shape} color={c.color} size={12} /> {c.name}</td>
                        {months.map((m) => {
                            const n = cell(c, m), k = n / cellMax
                            return <td key={m}><span className={k > 0.55 ? 'deep' : ''} style={{ '--k': `${n ? 12 + k * 88 : 0}%` }}>{n}</span></td>
                        })}
                    </tr>)}</tbody>
            </table></div>
        </section>
    </>
}