import { useNavigate } from 'react-router-dom'
import { useLang } from '../i18n/LanguageContext'

// data = { points:[{ts,value}], expected_band:[{ts,lower,upper,expected?}], anomaly_markers:[{ts, incident_id|anomaly_id}] }
export default function TrendChart({ data, metric, gran, every }) {
    const { t, locale } = useLang()
    const nav = useNavigate()
    const pts = data.points || [], band = data.expected_band || [], n = pts.length
    if (n === 0) return <p className="mu">—</p>
    const expected = data.expected?.length === n
        ? data.expected
        : band.map((b) => b.expected ?? (b.lower + b.upper) / 2)
    const W = 1000, H = 360, L = 64, R = 22, T = 26, B = 46
    const x = (i) => L + (n < 2 ? 0 : i / (n - 1)) * (W - L - R)
    const maxV = Math.max(...pts.map((p) => p.value), ...band.map((b) => b.upper), ...expected, 1e-9) * 1.12
    const y = (v) => T + (1 - v / maxV) * (H - T - B)
    const fmt = (v) => metric === 'rate' ? `${Math.round(v * 100)}%`
        : v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : v >= 1e3 ? `${(v / 1e3).toFixed(1)}K` : String(Math.round(v))
    const lbl = (p) => gran === 'hour' ? p.ts.slice(11, 16) : new Date(p.ts).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const step = gran === 'hour' ? 3 : every || Math.max(1, Math.ceil(n / 6)) // every = one date label out of N
    const show = (i) => (gran === 'hour' ? i % step === 0 : (n - 1 - i) % step === 0)
    const bn = Math.min(n, band.length)
    const upper = band.slice(0, bn).map((b, i) => `${x(i)},${y(b.upper)}`)
    const lower = band.slice(0, bn).map((b, i) => `${x(i)},${y(b.lower)}`).reverse()
    const exp = expected.map((value, i) => `${x(i)},${y(value)}`).join(' ')
    const cut = gran === 'hour' ? 13 : 10
    const marks = (data.anomaly_markers || []).map((m) => ({ ...m, i: pts.findIndex((p) => p.ts.slice(0, cut) === m.ts.slice(0, cut)) })).filter((m) => m.i >= 0)
    const open = (m) => nav(`/incidents/${m.incident_id || m.anomaly_id}`)

    return (
        <>
            <svg className="tc" viewBox={`0 0 ${W} ${H}`}>
                {[0, 1, 2, 3, 4].map((k) => { const v = (maxV * k) / 4; return <g key={k}><line className="tc-grid" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text className="tc-lbl" x={L - 12} y={y(v) + 5} textAnchor="end">{fmt(v)}</text></g> })}
                {bn > 1 && <polygon className="tc-band" points={[...upper, ...lower].join(' ')} />}
                {expected.length > 1 && <polyline className="tc-exp" points={exp} />}
                <polyline points={pts.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')} fill="none" stroke="#e11d2e" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
                {pts.map((p, i) => <circle key={i} cx={x(i)} cy={y(p.value)} r="10" fill="transparent"><title>{`${lbl(p)}: ${fmt(p.value)}`}</title></circle>)}
                {marks.map((m, k) => <circle key={k} className="tc-mk" cx={x(m.i)} cy={y(pts[m.i].value)} r="9" tabIndex={0} role="button" onClick={() => open(m)} onKeyDown={(e) => e.key === 'Enter' && open(m)} />)}
                {pts.map((p, i) => show(i) && <text key={i} className="tc-lbl" x={every && i === n - 1 ? x(i) - 24 : x(i)} y={H - 14} textAnchor="middle">{lbl(p)}</text>)}
            </svg>
            <div className="legend">
                {bn > 1 && <span><i className="bd" />{t.ov.trend.normal}</span>}
                {bn <= 1 && expected.length > 1 && <span><i className="bd" />{t.ov.trend.expected}</span>}
                <span><i className="td" />{t.ov.trend.actual}</span>
                {marks.length > 0 && <span><i className="un" />{t.ov.trend.anomaly}</span>}
            </div>
        </>
    )
}