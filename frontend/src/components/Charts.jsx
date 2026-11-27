import { useLang } from '../i18n/LanguageContext'

export const Spark = ({ v = [] }) => {
    if (v.length < 2) return <div style={{ height: 54 }} />
    const mn = Math.min(...v), mx = Math.max(...v), W = 240, H = 40
    const xy = v.map((y, i) => `${(i / (v.length - 1)) * W},${H - 4 - ((y - mn) / (mx - mn || 1)) * (H - 10)}`)
    return <svg className="spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none"><polygon points={`0,${H} ${xy.join(' ')} ${W},${H}`} fill="rgba(255,90,100,.22)" /><polyline points={xy.join(' ')} fill="none" stroke="#ff5a64" strokeWidth="1.5" /></svg>
}

const smooth = (p) => {
    const n = p.length; let d = `M${p[0]}`
    for (let i = 0; i < n; i++) {
        const a = p[(i - 1 + n) % n], b = p[i], c = p[(i + 1) % n], e = p[(i + 2) % n]
        d += `C${b[0] + (c[0] - a[0]) / 6},${b[1] + (c[1] - a[1]) / 6} ${c[0] - (e[0] - b[0]) / 6},${c[1] - (e[1] - b[1]) / 6} ${c}`
    }
    return d + 'Z'
}

export function pulseInfo(points, band) {
    const hr = (ts) => +ts.slice(11, 13)
    const H = Array.from({ length: 24 }, (_, h) => {
        const p = points.find(x => hr(x.ts) === h), b = band.find(x => hr(x.ts) === h)
        return { h, v: p?.value ?? 0, lo: b?.lower ?? 0, hi: b?.upper ?? 0 }
    })
    const low = H.filter(x => x.v < x.lo)
    let run = [], cur = []
    H.forEach(x => { if (x.v < x.lo) { cur.push(x); if (cur.length > run.length) run = [...cur] } else cur = [] })
    const exp = run.reduce((s, x) => s + (x.lo + x.hi) / 2, 0), obs = run.reduce((s, x) => s + x.v, 0)
    return { H, low, run, pct: exp ? Math.round((1 - obs / exp) * 100) : 0 }
}

export function Radar({ points, band, health, delta }) {
    const { t } = useLang()
    const { H, low } = pulseInfo(points, band)
    const hasBand = band.length > 0
    const C = 200, R = 150, r0 = 38, mx = Math.max(...H.map(x => Math.max(x.v, x.hi)), 1)
    const pt = (h, v) => { const a = (h / 24) * 2 * Math.PI - Math.PI / 2, r = r0 + (v / mx) * (R - r0); return [C + r * Math.cos(a), C + r * Math.sin(a)] }
    const today = smooth(H.map(x => pt(x.h, x.v))), hi = smooth(H.map(x => pt(x.h, x.hi))), lo = smooth(H.map(x => pt(x.h, x.lo)))
    return (
        <div className="radar-wrap">
            <svg className="radar" viewBox="0 0 400 400">
                <defs><filter id="glow"><feGaussianBlur stdDeviation="14" /></filter></defs>
                {[0.25, 0.5, 0.75, 1].map(k => <circle key={k} cx={C} cy={C} r={r0 + k * (R - r0)} fill="none" className="rg-ring" stroke="#e8a7ac" strokeDasharray="2 4" opacity=".7" />)}
                {H.map(x => { const [a, b] = pt(x.h, mx); return <line className="rg-spoke" key={x.h} x1={C} y1={C} x2={a} y2={b} stroke="#e3b9bc" opacity=".6" /> })}
                {hasBand && <path d={hi + lo} fillRule="evenodd" fill="#ff5a64" opacity=".55" filter="url(#glow)" />}
                {hasBand && <path className="rg-band" d={hi + lo} fillRule="evenodd" fill="#f8b4b9" opacity=".6" stroke="#e9747d" strokeDasharray="3 3" />}
                <path d={today} fill="rgba(225,29,46,.42)" stroke="#dc1328" strokeWidth="2.5" />
                {low.map(x => { const [a, b] = pt(x.h, x.v); return <circle className="dot" key={x.h} cx={a} cy={b} r="6" fill="#fff" stroke="#dc1328" strokeWidth="2.5" /> })}
                {[0, 3, 6, 9, 12, 15, 18, 21].map(h => { const [a, b] = pt(h, mx * 1.12); return <text key={h} x={a} y={b} textAnchor="middle" dominantBaseline="middle" fontSize="11" fill="var(--mu)">{String(h).padStart(2, '0')}h</text> })}
                <text x={C} y={C - 22} textAnchor="middle" fontSize="12" fill="var(--mu)">{t.pulse.center}</text>
                <text x={C} y={C + 12} textAnchor="middle" fontSize="42" fontWeight="800" fill="var(--tx)">{health}</text>
                {Number.isFinite(delta) && <text x={C} y={C + 32} textAnchor="middle" fontSize="12" fill="var(--mu)">{delta < 0 ? '▼' : '▲'} {t.vsLast(Math.abs(delta))}</text>}
            </svg>
            <div className="sweep" />
        </div>
    )
}

export function ForecastChart({ f }) {
    const { t, locale } = useLang()
    const n = f.yhat.length, W = 400, Hh = 130, mn = Math.min(...f.lower), mx = Math.max(...f.upper)
    const x = (i) => 14 + (i / (n - 1)) * (W - 28), y = (v) => 12 + (1 - (v - mn) / (mx - mn || 1)) * (Hh - 40)
    const line = f.yhat.map((p, i) => `${x(i)},${y(p.value)}`).join(' ')
    const area = f.upper.map((v, i) => `${x(i)},${y(v)}`).concat([...f.lower].map((v, i) => `${x(i)},${y(v)}`).reverse()).join(' ')
    const ai = f.alerts[0] ? f.yhat.findIndex(p => p.date === f.alerts[0].date) : -1
    return (
        <svg viewBox={`0 0 ${W} 170`} className="fc">
            <polygon points={area} fill="rgba(255,90,100,.22)" /><polyline points={line} fill="none" stroke="#dc1328" strokeWidth="2.5" />
            {ai >= 0 && <><circle className="fc-dot" cx={x(ai)} cy={y(f.yhat[ai].value)} r="5.5" fill="#fff" stroke="#dc1328" strokeWidth="2.5" /><text x={x(ai)} y={y(f.yhat[ai].value) + 20} textAnchor="middle" fontSize="10" fill="#e8636c">{f.alerts[0].type === 'expected_drop' ? t.fc.drop : t.fc.peak}</text></>}
            {f.yhat.map((p, i) => <text key={i} x={x(i)} y={160} textAnchor="middle" fontSize="10" fill="var(--mu)">{new Date(p.date).toLocaleDateString(locale, { weekday: 'short' })}</text>)}
        </svg>
    )
}

export const Mini = ({ v = [] }) => {
    if (v.length < 2) return null
    const mn = Math.min(...v), mx = Math.max(...v), W = 176, H = 30
    const xy = v.map((y, i) => `${(i / (v.length - 1)) * W},${H - 3 - ((y - mn) / (mx - mn || 1)) * (H - 8)}`)
    return <svg className="mini" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none"><polygon points={`0,${H} ${xy.join(' ')} ${W},${H}`} fill="rgba(255,90,100,.25)" /><polyline points={xy.join(' ')} fill="none" stroke="#ff5a64" strokeWidth="1.5" /></svg>
}