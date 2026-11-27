import { useMemo, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getBackendClusters } from '../api/clustering'
import Async from '../components/Async'
import Cluster3D, { Glyph, SHAPES } from '../components/Cluster3D'
import { money } from '../lib/format'
import { useLang } from '../i18n/LanguageContext'

const COLORS = ['#6d3fb0', '#0f9d8a', '#f08a1d', '#c2185b', '#3b6fd8', '#dc1328']
const span = (value) => -0.92 + Math.max(0, Math.min(1, value)) * 1.84
const sum = (values) => values.reduce((total, value) => total + value, 0)
const commonValues = (values) => {
    const counts = new Map()
    values.forEach((value) => counts.set(value, (counts.get(value) || 0) + 1))
    return [...counts.entries()].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])))
}
const weekdayIndex = (date) => (new Date(`${date}T00:00:00Z`).getUTCDay() + 6) % 7
const formatDate = (value, locale, options = { day: 'numeric', month: 'short', year: 'numeric' }) =>
    new Date(`${value}T00:00:00Z`).toLocaleDateString(locale, { ...options, timeZone: 'UTC' })

export default function Clustering() {
    const { t } = useLang()
    const C = t.cl
    const [by, setBy] = useState('cluster')
    const [selected, setSelected] = useState(null)
    const query = useQuery({
        queryKey: ['backend-clusters', 'with-anomalies'],
        queryFn: getBackendClusters,
    })
    const hasAssignments = query.data?.anomalies?.some((anomaly) => anomaly.cluster_id != null)
    const activeMode = !hasAssignments && query.data ? 'category' : by
    const changeMode = (mode) => {
        setBy(mode)
        setSelected(null)
    }

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{C.nav}</h2><p>{C.sub}</p></div>
                <div className="seg cl-mode">
                    {[['cluster', '❖', C.byCluster], ['category', '▦', C.byCategory]].map(([key, icon, label]) => (
                        <button key={key} className={key === activeMode ? 'on' : ''}
                            aria-pressed={key === activeMode} onClick={() => changeMode(key)}>
                            {icon} {label}
                        </button>
                    ))}
                </div>
            </section>

            <Async q={query} h={640}>{(data) => data.anomalies.length
                ? <Board data={data} by={activeMode} selected={selected} onSelect={setSelected} />
                : <section className="card empty"><h3>{C.resultTitle}</h3><p className="mu">{C.empty}</p></section>
            }</Async>
        </div>
    )
}

function Board({ data, by, selected, onSelect }) {
    const { t, locale } = useLang()
    const C = t.cl
    const { search } = useLocation()

    const view = useMemo(() => {
        const categories = new Map()
        if (by === 'category') {
            data.anomalies.forEach((anomaly) => {
                const key = anomaly.category || 'Unknown'
                if (!categories.has(key)) categories.set(key, [])
                categories.get(key).push(anomaly)
            })
        }
        const definitions = by === 'cluster'
            ? data.items.map((cluster) => ({
                id: cluster.id,
                key: cluster.id,
                name: cluster.name,
                holiday_lift: cluster.holiday_lift,
                members: data.anomalies.filter((anomaly) => anomaly.cluster_id === cluster.id),
            }))
            : [...categories.entries()].map(([key, members]) => ({
                id: key,
                key,
                name: t.cat[key] ?? key,
                holiday_lift: null,
                members,
            }))
        const groups = definitions.filter((group) => group.members.length > 0)
        const total = groups.reduce((count, group) => count + group.members.length, 0)
        const maxImpact = Math.max(1, ...data.anomalies.map((anomaly) => anomaly.impact_dzd))
        const dateValues = data.anomalies.map((anomaly) => Date.parse(`${anomaly.date}T00:00:00Z`))
        const minDate = Math.min(...dateValues)
        const maxDate = Math.max(...dateValues)
        const dateSpan = maxDate - minDate || 1
        const ticks = (values) => {
            const positions = values.length === 2 ? [-0.92, 0.92] : [-0.92, 0, 0.92]
            return values.map((label, index) => [positions[index], label])
        }
        const clusters = groups.map((group, index) => {
            const weekdays = Array(7).fill(0)
            group.members.forEach((anomaly) => { weekdays[weekdayIndex(anomaly.date)] += 1 })
            const holidayCount = group.members.filter((anomaly) => anomaly.holiday_window).length
            const types = commonValues(group.members.map((anomaly) => anomaly.type))
            const merchants = commonValues(group.members.map((anomaly) => anomaly.merchant_id))
            return {
                ...group,
                name: group.name || group.key,
                color: COLORS[index % COLORS.length],
                shape: SHAPES[index % SHAPES.length],
                size: group.members.length,
                share: total ? Math.round((group.members.length / total) * 100) : 0,
                impact: group.members.length
                    ? Math.round(sum(group.members.map((anomaly) => anomaly.impact_dzd)) / group.members.length)
                    : 0,
                score: group.members.length
                    ? sum(group.members.map((anomaly) => anomaly.score)) / group.members.length
                    : 0,
                holidayCount,
                holidayPct: group.members.length ? Math.round((holidayCount / group.members.length) * 100) : 0,
                onlyHoliday: holidayCount > 0 && holidayCount === group.members.length,
                weekdays,
                peak: weekdays.indexOf(Math.max(...weekdays)),
                type: types[0]?.[0],
                merchants,
            }
        })
        const points = groups.flatMap((group) => group.members.map((anomaly) => ({
            ...anomaly,
            cluster: group.id,
            merchant: anomaly.merchant_id,
            impact: anomaly.impact_dzd,
            holiday: anomaly.holiday_window,
            pos: [
                span(anomaly.score),
                span(anomaly.impact_dzd / maxImpact),
                span((Date.parse(`${anomaly.date}T00:00:00Z`) - minDate) / dateSpan),
            ],
        })))
        const totalImpact = sum(points.map((point) => point.impact))
        const holidayCount = points.filter((point) => point.holiday_window).length
        const largest = clusters.reduce((best, cluster) => cluster.size > best.size ? cluster : best, clusters[0])
        const months = [...new Set(points.map((point) => point.date.slice(0, 7)))].sort().slice(-12)
        const cell = (cluster, month) => cluster.members.filter((point) => point.date.startsWith(month)).length
        const cellMax = Math.max(1, ...clusters.flatMap((cluster) => months.map((month) => cell(cluster, month))))
        const holidayMonths = new Set(points.filter((point) => point.holiday_window).map((point) => point.date.slice(0, 7)))
        const axes = {
            x: { label: C.axis.score, ticks: ticks(['0', '0.5', '1']) },
            y: { label: C.axis.impact, ticks: ticks([money(0, t), money(maxImpact, t)]) },
            z: { label: C.axis.date, ticks: ticks([formatDate(new Date(minDate).toISOString().slice(0, 10), locale, { month: 'short', day: 'numeric' }),
                formatDate(new Date(minDate + dateSpan / 2).toISOString().slice(0, 10), locale, { month: 'short', day: 'numeric' }),
                formatDate(new Date(maxDate).toISOString().slice(0, 10), locale, { month: 'short', day: 'numeric' })]) },
        }
        return {
            points, clusters, axes, total, totalImpact, holidayCount, largest, months, cell, cellMax, holidayMonths,
            from: new Date(minDate).toISOString().slice(0, 10),
            to: new Date(maxDate).toISOString().slice(0, 10),
        }
    }, [data, by, t, locale, C])

    const { points, clusters, axes, total, totalImpact, holidayCount, largest, months, cell, cellMax, holidayMonths, from, to } = view
    const picked = clusters.find((cluster) => cluster.id === selected)
    const cur = picked || largest
    const fmtMonth = (month) => formatDate(`${month}-01`, locale, { month: 'short' })
    const merchantTo = (id) => {
        const params = new URLSearchParams(search)
        params.delete('merchant')
        const qs = params.toString()
        return { pathname: `/merchants/${id}`, search: qs ? `?${qs}` : '' }
    }
    const kpis = [
        [C.kpi.total, total, C.kpiSub.total(formatDate(from, locale, { month: 'short', year: 'numeric' }),
            formatDate(to, locale, { month: 'short', year: 'numeric' }))],
        [C.kpi.clusters, clusters.length, C.kpiSub.clusters(largest.name)],
        [C.kpi.impact, money(totalImpact, t), C.kpiSub.impact(money(total ? Math.round(totalImpact / total) : 0, t))],
        [C.kpi.holiday, t.pct(total ? Math.round((holidayCount / total) * 100) : 0), C.kpiSub.holiday(holidayCount)],
    ]

    if (!cur) return <section className="card empty"><p className="mu">{C.empty}</p></section>

    return <>
        <div className="kpis">{kpis.map(([label, big, sub]) => (
            <div key={label} className="card kpi cl-kpi"><small>{label}</small><b>{big}</b><span>{sub}</span></div>
        ))}</div>

        <div className="cl-grid">
            <section className="card cl-space">
                <div className="hd">
                    <h3>{C.space}</h3>
                    {picked && <button className="rst" onClick={() => onSelect(null)}>✕ {C.showAll}</button>}
                </div>
                <p className="mu">{C.hint}</p>
                <Cluster3D points={points} clusters={clusters} selected={picked?.id ?? null} onSelect={onSelect} axes={axes}
                    labels={{ title: C.space, play: C.play, pause: C.pause, zoomIn: C.zoomIn, zoomOut: C.zoomOut, resetView: C.resetView }}
                    tip={(point) => <>
                        <b>{point.merchant} · {t.cat[point.category] ?? point.category}</b>
                        <span>{t.inc2.types[point.type] ?? point.type}</span>
                        <span>{formatDate(point.date, locale)}</span>
                        <span>{C.axis.score}: <b>{point.score.toFixed(3)}</b></span>
                        <span>{C.axis.impact}: <b>{money(point.impact, t)}</b></span>
                        {point.holiday && <em>★ {C.holidayWindow}</em>}
                    </>} />
            </section>

            <aside className="card cl-detail" style={{ '--c': cur.color }} key={cur.id}>
                <div className="cl-title">
                    <span className="cl-ico"><Glyph shape={cur.shape} color="#fff" size={22} /></span>
                    <div><h3>{cur.name}</h3><small>{C.count(cur.size)} · {C.share(cur.share)}</small></div>
                </div>
                <div className="cl-stats">
                    <div><b>{money(cur.impact, t)}</b><span>{C.meanImpact}</span></div>
                    <div><b>{cur.score.toFixed(2)}</b><span>{C.meanScore}</span></div>
                </div>
                <p className={'cl-hol' + (cur.onlyHoliday || cur.holiday_lift >= 1.2 ? ' hot' : '')}>
                    {by === 'category'
                        ? C.holidayShare(cur.holidayCount, cur.holidayPct)
                        : cur.onlyHoliday ? C.holidayOnly
                            : cur.holiday_lift == null ? `${C.holidayLift}: ${C.noLift}`
                                : cur.holiday_lift >= 1.2 ? C.holidayX(+cur.holiday_lift.toFixed(1)) : C.holidayLow}
                </p>
                <h4>{C.hours}</h4>
                <div className="cl-hours">{cur.weekdays.map((count, day) => (
                    <i key={day} className={day === cur.peak ? 'pk' : ''} title={`${C.weekdayNames[day]} · ${C.count(count)}`}
                        style={{ height: `${6 + (count / Math.max(1, ...cur.weekdays)) * 94}%` }} />
                ))}</div>
                <div className="cl-scale">
                    <span>{C.weekdayNames[0]}</span><span>{C.peakDay(C.weekdayNames[cur.peak])}</span><span>{C.weekdayNames[6]}</span>
                </div>
                <h4>{C.mainType}</h4>
                <span className="tp">{cur.type ? (t.inc2.types[cur.type] ?? cur.type) : '-'}</span>
                <h4>{C.merchants}</h4>
                <div className="mchips">{cur.merchants.slice(0, 8).map(([merchant, count]) => (
                    <Link key={merchant} to={merchantTo(merchant)} className="mc mlink">{merchant} · {count}</Link>
                ))}</div>
            </aside>
        </div>

        <div className="cl-cards">{clusters.map((cluster) => (
            <button key={cluster.id} className={'cl-card' + (picked?.id === cluster.id ? ' sel' : '')}
                style={{ '--c': cluster.color }} aria-pressed={picked?.id === cluster.id}
                onClick={() => onSelect(picked?.id === cluster.id ? null : cluster.id)}>
                <span className="cl-name"><Glyph shape={cluster.shape} color={cluster.color} /> {cluster.name}</span>
                <span className="cl-num">{cluster.size}</span>
                <small>{C.meanImpact} <b>{money(cluster.impact, t)}</b></small>
                <small>{C.meanScore} <b>{cluster.score.toFixed(2)}</b></small>
                <span className="cl-bar"><i style={{ width: `${cluster.share}%` }} /></span>
            </button>
        ))}</div>

        <section className="card">
            <h3>{C.calendar}</h3>
            <p className="mu">{C.calendarHint}</p>
            <div className="tw"><table className="cl-cal">
                <thead><tr><th>{C.cluster}</th>{months.map((month) => (
                    <th key={month}>{fmtMonth(month)}<small>{month.slice(2, 4)}</small><em>{holidayMonths.has(month) ? '★' : ' '}</em></th>
                ))}</tr></thead>
                <tbody>{clusters.map((cluster) => (
                    <tr key={cluster.id} className={picked && picked.id !== cluster.id ? 'dim' : ''}
                        style={{ '--c': cluster.color }} onClick={() => onSelect(picked?.id === cluster.id ? null : cluster.id)}>
                        <td><Glyph shape={cluster.shape} color={cluster.color} size={12} /> {cluster.name}</td>
                        {months.map((month) => {
                            const count = cell(cluster, month), ratio = count / cellMax
                            return <td key={month}><span className={ratio > 0.55 ? 'deep' : ''}
                                style={{ '--k': `${count ? 12 + ratio * 88 : 0}%` }}>{count}</span></td>
                        })}
                    </tr>
                ))}</tbody>
            </table></div>
        </section>
    </>
}
