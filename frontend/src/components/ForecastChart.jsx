import { useLang } from '../i18n/LanguageContext'

// data = { history:[{date,value}], yhat:[{date,value}], lower:[], upper:[],
//          markers:[{ date, incident_id | null, kind }] }
// onOpen(marker) is called when a white marker is clicked (or Enter is pressed on it).
export default function ForecastChart({ data, onOpen }) {
    const { t, locale } = useLang()
    const hist = data.history || [], est = data.yhat || [], all = [...hist, ...est], n = all.length, h = hist.length
    if (h === 0) return <p className="mu">—</p>
    const W = 1000, H = 360, L = 64, R = 22, T = 26, B = 46
    const x = (i) => L + (n < 2 ? 0 : i / (n - 1)) * (W - L - R)
    const lo = est.map((p, k) => data.lower?.[k] ?? p.value), hi = est.map((p, k) => data.upper?.[k] ?? p.value)
    const maxV = Math.max(...all.map((p) => p.value), ...hi, 1e-9) * 1.12
    const y = (v) => T + (1 - v / maxV) * (H - T - B)
    const fmt = (v) => (v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : v >= 1e3 ? `${(v / 1e3).toFixed(1)}K` : String(Math.round(v)))
    const lbl = (p) => new Date(p.date).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const show = (i) => (n - 1 - i) % 3 === 0
    const last = hist[h - 1]
    const pts = (a) => a.map(([px, py]) => `${px},${py}`).join(' ')

    // the estimate starts from the last observed point; the band opens slightly there
    const line = [[x(h - 1), y(last.value)], ...est.map((p, k) => [x(h + k), y(p.value)])]
    const up = [[x(h - 1), y(last.value * 1.03)], ...est.map((_, k) => [x(h + k), y(hi[k])])]
    const dn = [[x(h - 1), y(last.value * 0.97)], ...est.map((_, k) => [x(h + k), y(lo[k])])].reverse()
    const marks = (data.markers || []).map((m) => ({ ...m, i: all.findIndex((p) => p.date === m.date) })).filter((m) => m.i >= 0)

    return (
        <>
            <svg className="tc" viewBox={`0 0 ${W} ${H}`}>
                {[0, 1, 2, 3, 4].map((k) => { const v = (maxV * k) / 4; return <g key={k}><line className="tc-grid" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text className="tc-lbl" x={L - 12} y={y(v) + 5} textAnchor="end">{fmt(v)}</text></g> })}
                {est.length > 0 && <polygon className="tc-band" points={pts([...up, ...dn])} />}
                <line className="fc-cut" x1={x(h - 1)} x2={x(h - 1)} y1={T} y2={H - B} />
                <polyline points={pts(hist.map((p, i) => [x(i), y(p.value)]))} fill="none" stroke="#e11d2e" strokeWidth="4.5" strokeLinejoin="round" strokeLinecap="round" />
                {est.length > 0 && <polyline className="fc-dash" points={pts(line)} />}
                {all.map((p, i) => <circle key={i} cx={x(i)} cy={y(p.value)} r="10" fill="transparent"><title>{`${lbl(p)}: ${fmt(p.value)}${i >= h ? ' ≈' : ''}`}</title></circle>)}
                {marks.map((m, k) => {
                    const actionLabel = m.incident_id ? t.fc2.openIncident : t.fc2.openWarning
                    return (
                        <circle key={k} className="tc-mk" cx={x(m.i)} cy={y(all[m.i].value)} r="9" tabIndex={0} role="button"
                            aria-label={actionLabel} onClick={() => onOpen(m)} onKeyDown={(e) => e.key === 'Enter' && onOpen(m)}>
                            <title>{`${lbl(all[m.i])} · ${actionLabel}`}</title>
                        </circle>
                    )
                })}
                {all.map((p, i) => show(i) && <text key={i} className="tc-lbl" x={x(i)} y={H - 14} textAnchor="middle">{lbl(p)}</text>)}
            </svg>
            <div className="legend"><span><i className="bd" />{t.ov.trend.normal}</span><span><i className="td" />{t.ov.trend.actual}</span><span><i className="un" />{t.fc2.warningLegend}</span></div>
        </>
    )
}