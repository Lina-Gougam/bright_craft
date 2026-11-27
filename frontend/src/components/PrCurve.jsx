import { useLang } from '../i18n/LanguageContext'

// data = { chosen:[{recall, precision}], rejected:[{recall, precision}] }  (both axes 0-1, recall ascending)
// Solid red line + soft fill = chosen model, dashed grey line = rejected alternative. Axes have no tick numbers (as in the design).
const W = 480, H = 270, L = 40, R = 8, T = 12, B = 34

const smooth = (p) => {
    let d = `M${p[0]}`
    for (let i = 0; i < p.length - 1; i++) {
        const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c
        d += `C${b[0] + (c[0] - a[0]) / 6},${b[1] + (c[1] - a[1]) / 6} ${c[0] - (e[0] - b[0]) / 6},${c[1] - (e[1] - b[1]) / 6} ${c}`
    }
    return d
}

export default function PrCurve({ data }) {
    const { t } = useLang()
    const x = (v) => L + v * (W - L - R), y = (v) => T + (1 - v) * (H - T - B)
    const pts = (a) => a.map((p) => [x(p.recall), y(p.precision)])
    const ch = pts(data.chosen), rj = pts(data.rejected)
    const line = smooth(ch)
    const base = y(0)
    return (
        <svg className="prc" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t.ev.prAria}>
            <path className="pr-area" d={`${line}L${ch[ch.length - 1][0]},${base}L${ch[0][0]},${base}Z`} />
            <path className="pr-alt" d={smooth(rj)} />
            <path className="pr-line" d={line} />
            <line className="pr-axis" x1={L} y1={T} x2={L} y2={base} />
            <line className="pr-axis" x1={L} y1={base} x2={W - R} y2={base} />
            <text className="pr-lbl" x={12} y={(T + base) / 2} textAnchor="middle" transform={`rotate(-90 12 ${(T + base) / 2})`}>{t.ev.precision}</text>
            <text className="pr-lbl" x={(L + W - R) / 2} y={H - 8} textAnchor="middle">{t.ev.recall}</text>
        </svg>
    )
}