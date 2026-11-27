import { useState } from 'react'

const W = 1000, H = 320, L = 62, R = 14, T = 16, B = 30

// two overlaid series (A solid, B dashed) with anomaly dots and holiday shading
export default function CompareChart({ d, metric, indexed, fmt, date, holidayLabel }) {
    const [at, setAt] = useState(null)
    const scale = (v) => {
        const present = v.filter((value) => value != null)
        const m = present.reduce((sum, value) => sum + value, 0) / (present.length || 1)
        return indexed ? v.map((value) => value == null ? null : (m ? (value / m) * 100 : 0)) : v
    }
    const a = scale(d.series[metric].a), b = scale(d.series[metric].b)
    const n = Math.max(a.length, b.length), max = Math.max(...a.filter((value) => value != null), ...b.filter((value) => value != null), 1e-9) * 1.1
    const x = (i) => L + (i / Math.max(1, n - 1)) * (W - L - R)
    const y = (v) => H - B - (v / max) * (H - T - B)
    const path = (values) => values.reduce((result, value, i) => {
        if (value == null) return { d: result.d, started: false }
        return { d: `${result.d}${result.started ? 'L' : 'M'}${x(i)},${y(value)}`, started: true }
    }, { d: '', started: false }).d
    const show = (v) => v == null ? '–' : indexed ? String(Math.round(v)) : fmt(v)
    const dots = (side, v) => d.dates[side].map((day, i) => {
        const next = d.dates[side][i + 1]
        const hit = d.anomalies[side].some((q) => (d.step === 1 ? q.date === day : q.date >= day && (!next || q.date < next)))
        if (!hit) return null
        const pointY = y(v[i] ?? 0)
        return side === 'a' ? <circle key={i} className="cm-dot a" cx={x(i)} cy={pointY} r="4.5" />
            : <rect key={i} className="cm-dot b" x={x(i) - 4} y={pointY - 4} width="8" height="8" transform={`rotate(45 ${x(i)} ${pointY})`} />
    })
    const inHoliday = (day) => day && d.holidays.find((h) => (d.step === 1 ? h.from <= day && day <= h.to : Math.abs(Date.parse(h.from) - Date.parse(day)) < 3.5 * 864e5))
    const step = (W - L - R) / Math.max(1, n - 1)
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((k) => Math.round(k * (n - 1)))
    const move = (e) => {
        const r = e.currentTarget.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W
        setAt(Math.min(n - 1, Math.max(0, Math.round((px - L) / step))))
    }
    const label = (i) => { const da = d.dates.a[i], db = d.dates.b[i]; return da && db && da !== db ? `${date(da)} / ${date(db)}` : date(da || db) }

    return (
        <div className="cm-chart">
            <svg viewBox={`0 0 ${W} ${H}`} onPointerMove={move} onPointerLeave={() => setAt(null)}>
                {Array.from({ length: n }, (_, i) => {
                    const h = inHoliday(d.dates.a[i]) || inHoliday(d.dates.b[i])
                    return h && <rect key={'h' + i} className="cm-hol" x={x(i) - step / 2} y={T} width={step} height={H - T - B}><title>{`${holidayLabel}: ${h.name}`}</title></rect>
                })}
                {[0, 0.5, 1].map((k) => <g key={k}><line className="cm-line" x1={L} x2={W - R} y1={y(max * k)} y2={y(max * k)} /><text className="cm-tick" x={L - 8} y={y(max * k) + 4} textAnchor="end">{show(max * k)}</text></g>)}
                {[...new Set(ticks)].map((i) => <text key={i} className="cm-tick" x={x(i)} y={H - 8} textAnchor={i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}>{date(d.dates.a[i] || d.dates.b[i])}</text>)}
                <path className="cm-path a" d={path(a)} /><path className="cm-path b" d={path(b)} />
                {dots('a', a)}{dots('b', b)}
                {at !== null && <line className="cm-cursor" x1={x(at)} x2={x(at)} y1={T} y2={H - B} />}
            </svg>
            {at !== null && (
                <div className={'cm-tip' + (x(at) > W * 0.6 ? ' flip' : '')} style={{ left: `${(x(at) / W) * 100}%` }}>
                    <b>{label(at)}</b>
                    <span className="a">● {d.names.a}: {a[at] === undefined ? '–' : show(a[at])}</span>
                    <span className="b">◆ {d.names.b}: {b[at] === undefined ? '–' : show(b[at])}</span>
                </div>)}
        </div>
    )
}