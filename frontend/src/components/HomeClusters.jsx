import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getHomeCategoryBreakdown } from '../api/home'
import { useLang } from '../i18n/LanguageContext'
import Async from './Async'
import { money } from '../lib/format'
import '../styles/homeClusters.css'

const TXT = {
    en: { title: 'Activity by category', sub: 'Transaction amount or detected anomaly count', amount: 'Transaction amount', count: 'Anomalies', by: 'Metric', empty: 'No category activity matches these filters.' },
    fr: { title: 'Activité par catégorie', sub: 'Montant des transactions ou nombre d’anomalies détectées', amount: 'Montant des transactions', count: 'Anomalies', by: 'Indicateur', empty: 'Aucune activité par catégorie ne correspond à ces filtres.' },
    ar: { title: 'النشاط حسب الفئة', sub: 'مبالغ المعاملات أو عدد الحالات الشاذة المكتشفة', amount: 'مبلغ المعاملات', count: 'الحالات الشاذة', by: 'المؤشر', empty: 'لا يوجد نشاط حسب الفئة يطابق عوامل التصفية.' },
}
// darkest = biggest: [light, main, text on it]
const SHADES = [
    ['#ab2132', '#8f0c1c', '#fff'],
    ['#e52c40', '#d01126', '#fff'],
    ['#ee6672', '#e44d5b', '#fff'],
    ['#f8a8af', '#f3919a', '#3d060d'],
    ['#fcd5d9', '#f9c3c8', '#3d060d'],
]
const ICONS = {
    grocery: 'M2 3h2l2 9h8l2-6H5M7 15.5h.1M13 15.5h.1',
    pharmacy: 'M9 4v10M4 9h10',
    fuel: 'M4 15V4h6v11M3 15h8M4 8h6M10 7h3v6h2V6l-2-2',
    restaurant: 'M5 3v5a2 2 0 0 0 4 0V3M7 3v12M13 15V3c-2 1-2.5 5 0 7',
    retail: 'M4 6h10l-1 9H5zM7 8V5a2 2 0 0 1 4 0v3',
}

// bubbles: bigger value = bigger bubble, each new one is placed against the others, as close to the middle as possible
function pack(items) {
    const max = Math.max(1, ...items.map((i) => i.value))
    const placed = []
    items.forEach((item) => {
        const r = Math.max(24, 60 * (item.value / max))
        let best = placed.length ? null : { x: 0, y: 0 }
        placed.forEach((a) => {
            for (let k = 0; k < 72; k++) {
                const ang = (k / 72) * Math.PI * 2, dist = (a.r + r) * 0.86
                const x = a.x + Math.cos(ang) * dist, y = a.y + Math.sin(ang) * dist
                if (placed.some((b) => Math.hypot(x - b.x, y - b.y) < (b.r + r) * 0.85)) continue
                const score = Math.hypot(x, y)
                if (!best || score < best.score) best = { x, y, score }
            }
        })
        placed.push({ ...item, r, x: best?.x ?? 0, y: best?.y ?? 0 })
    })
    const x0 = Math.min(...placed.map((c) => c.x - c.r)) - 3, y0 = Math.min(...placed.map((c) => c.y - c.r)) - 3
    const w = Math.max(...placed.map((c) => c.x + c.r)) + 3 - x0, h = Math.max(...placed.map((c) => c.y + c.r)) + 3 - y0
    return { placed, box: `${x0} ${y0} ${w} ${h}` }
}

export default function HomeClusters({ params = {}, enabled = true }) {
    const { t, lang } = useLang()
    const L = TXT[lang] || TXT.en
    const [metric, setMetric] = useState('amount')
    const [hover, setHover] = useState(null)
    const q = useQuery({
        queryKey: ['home-category-breakdown', params],
        queryFn: () => getHomeCategoryBreakdown(params),
        enabled,
    })

    return (
        <div className="card hm-impact">
            <div className="hm-head">
                <div><h3>{L.title}</h3><p>{L.sub}</p></div>
                <select value={metric} onChange={(e) => setMetric(e.target.value)} aria-label={L.by}>
                    <option value="amount">{L.amount}</option>
                    <option value="count">{L.count}</option>
                </select>
            </div>
            <Async q={q} h={170}>{(d) => {
                if (!d.items.length) return <p className="mu">{L.empty}</p>
                const items = d.items.map((item) => ({
                    id: item.key,
                    key: item.key,
                    name: t.cat[item.key] || item.label || item.key,
                    value: metric === 'count' ? item.anomalies : item.amount,
                })).sort((a, b) => b.value - a.value)
                const total = items.reduce((a, i) => a + i.value, 0) || 1
                const ranked = items.map((i, n) => ({
                    ...i, share: Math.round((i.value / total) * 100), rank: Math.min(n, SHADES.length - 1), shade: SHADES[Math.min(n, SHADES.length - 1)],
                    shown: metric === 'count' ? String(i.value) : money(i.value, t),
                }))
                const { placed, box } = pack(ranked)
                const dim = (id) => (hover && hover !== id ? ' dim' : '')
                const on = (id) => ({ onMouseEnter: () => setHover(id), onMouseLeave: () => setHover(null) })
                return (
                    <div className="hm-body">
                        <div className="hm-bubbles">
                            <svg viewBox={box} aria-hidden="true">
                                <defs>
                                    {SHADES.map(([light, main], n) => (
                                        <linearGradient key={n} id={`hm-fill-${n}`} x1="0" y1="0" x2="1" y2="1">
                                            <stop offset="0" stopColor={light} stopOpacity=".88" /><stop offset="1" stopColor={main} stopOpacity=".96" />
                                        </linearGradient>))}
                                    <linearGradient id="hm-gloss" x1="0" y1="0" x2="0" y2="1">
                                        <stop offset="0" stopColor="#fff" stopOpacity=".34" /><stop offset=".55" stopColor="#fff" stopOpacity="0" />
                                    </linearGradient>
                                </defs>
                                {placed.map((c) => (
                                    <g key={c.id} className={'hm-bubble' + dim(c.id)} {...on(c.id)}>
                                        <title>{`${c.name} · ${c.shown}`}</title>
                                        <circle className="hm-ball" cx={c.x} cy={c.y} r={c.r} fill={`url(#hm-fill-${c.rank})`} />
                                        <circle className="hm-rim" cx={c.x} cy={c.y} r={c.r - 2} fill="url(#hm-gloss)" />
                                        <text x={c.x} y={c.y} fill={c.shade[2]} style={{ fontSize: Math.max(11, c.r * 0.36) }} textAnchor="middle" dominantBaseline="central">{t.pct(c.share)}</text>
                                    </g>))}
                            </svg>
                        </div>
                        <ul className="hm-list">{ranked.map((c) => (
                            <li key={c.id} className={dim(c.id)} {...on(c.id)}>
                                <span className="hm-ico" style={{ background: c.shade[1], color: c.shade[2] }}>
                                    <svg width="14" height="14" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[c.key] || ICONS.retail} /></svg>
                                </span>
                                <div>
                                    <span className="hm-row"><span>{c.name}</span><b>{c.shown}</b></span>
                                    <span className="hm-bar"><i style={{ width: `${(c.value / ranked[0].value) * 100 || 0}%` }} /></span>
                                </div>
                            </li>))}</ul>
                    </div>)
            }}</Async>
        </div>
    )
}