import { useEffect, useRef, useState } from 'react'

// A small dependency-free 3D scatter: points live in a cube [-1, 1]^3 and are projected to SVG.
const W = 760, H = 540, CX = W / 2, CY = H / 2 - 18, SCALE = 142, CAM = 6
const HOME = { yaw: -0.62, pitch: 0.36, zoom: 1 }
const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches
const clamp = (v, a, b) => Math.min(b, Math.max(a, v))

// one shape per cluster, so clusters never rely on colour alone
export const SHAPES = ['circle', 'triangle', 'diamond', 'square', 'hexagon']
const POLY = {
    triangle: '0,-1.25 1.15,.8 -1.15,.8',
    diamond: '0,-1.3 1.1,0 0,1.3 -1.1,0',
    square: '-.92,-.92 .92,-.92 .92,.92 -.92,.92',
    hexagon: '0,-1.15 1,-.58 1,.58 0,1.15 -1,.58 -1,-.58',
}
export function Shape({ shape, r, ...rest }) {
    return POLY[shape]
        ? <polygon points={POLY[shape]} transform={`scale(${r})`} {...rest} />
        : <circle r={r} {...rest} />
}
export function Glyph({ shape, color, size = 14 }) {
    return <svg width={size} height={size} viewBox="-8 -8 16 16" aria-hidden="true"><Shape shape={shape} r={5.6} fill={color} /></svg>
}

export default function Cluster3D({ points, clusters, selected, onSelect, axes, tip, labels }) {
    const view = useRef({ ...HOME })
    const pos = useRef(new Map())      // current (animated) position of every point
    const target = useRef(points)
    const drag = useRef(null)
    const moved = useRef(false)
    const [auto, setAuto] = useState(() => !calm())
    const [hover, setHover] = useState(null)
    const [, setFrame] = useState(0)
    const redraw = () => setFrame((n) => (n + 1) % 1e6)
    target.current = points
    const paused = useRef(false)
    paused.current = !auto || !!hover

    // animation loop: slow rotation + points gliding to their new place when the grouping changes
    useEffect(() => {
        let id, last = performance.now()
        const still = calm()
        const tick = (now) => {
            const dt = Math.min(50, now - last); last = now
            let dirty = false
            if (!paused.current && !drag.current) { view.current.yaw += dt * 0.00012; dirty = true }
            const k = still ? 1 : 1 - Math.pow(0.992, dt)
            target.current.forEach((p) => {
                let c = pos.current.get(p.id)
                if (!c) { c = still ? [...p.pos] : [p.pos[0] * 0.2, -1, p.pos[2] * 0.2]; pos.current.set(p.id, c); dirty = true }
                for (let i = 0; i < 3; i++) {
                    const d = p.pos[i] - c[i]
                    if (Math.abs(d) > 0.001) { c[i] += d * k; dirty = true }
                }
            })
            if (dirty) redraw()
            id = requestAnimationFrame(tick)
        }
        id = requestAnimationFrame(tick)
        return () => cancelAnimationFrame(id)
    }, [])

    const { yaw, pitch, zoom } = view.current
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
    const proj = ([x, y, z]) => {
        const x1 = x * cy + z * sy, z1 = -x * sy + z * cy
        const y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp
        const s = (CAM / (CAM - z2)) * zoom
        return { x: CX + x1 * s * SCALE, y: CY - y2 * s * SCALE, z: z2, s }
    }

    const down = (e) => { drag.current = { x: e.clientX, y: e.clientY }; moved.current = false }
    const move = (e) => {
        const d = drag.current
        if (!d) return
        const dx = e.clientX - d.x, dy = e.clientY - d.y
        if (!moved.current && Math.hypot(dx, dy) < 4) return
        if (!moved.current) { moved.current = true; e.currentTarget.setPointerCapture(e.pointerId); setHover(null) }
        view.current.yaw += dx * 0.008
        view.current.pitch = clamp(view.current.pitch + dy * 0.006, -0.05, 1.25)
        drag.current = { x: e.clientX, y: e.clientY }
        redraw()
    }
    const up = () => { drag.current = null }
    const key = (e) => {
        const step = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, -0.08], ArrowDown: [0, 0.08] }[e.key]
        if (!step) return
        e.preventDefault()
        view.current.yaw += step[0]
        view.current.pitch = clamp(view.current.pitch + step[1], -0.05, 1.25)
        redraw()
    }
    const zoomBy = (k) => { view.current.zoom = clamp(view.current.zoom * k, 0.65, 1.7); redraw() }
    const reset = () => { view.current = { ...HOME }; onSelect(null); redraw() }
    const pick = (id) => { if (!moved.current) onSelect(selected === id ? null : id) }

    // which walls are at the back, and which floor edges are at the front
    const farX = -sy * cp < 0 ? 1 : -1, farZ = cy * cp < 0 ? 1 : -1
    const steps = [-1, -0.5, 0, 0.5, 1]
    const line = (a, b, cls, k) => { const p = proj(a), q = proj(b); return <line key={k} x1={p.x} y1={p.y} x2={q.x} y2={q.y} className={cls} /> }
    const face = (pts) => pts.map((v) => { const p = proj(v); return `${p.x},${p.y}` }).join(' ')
    const text = (v, str, cls, k) => { const p = proj(v); return <text key={k} x={p.x} y={p.y} className={cls} textAnchor="middle" dominantBaseline="middle">{str}</text> }

    const style = Object.fromEntries(clusters.map((c) => [c.id, c]))
    const gradientKeys = new Map(clusters.map((cluster, index) => [cluster.id, `cluster-${index}`]))
    const dots = points.map((p) => {
        const c = pos.current.get(p.id) ?? p.pos
        return { p, c, q: proj(c), floor: proj([c[0], -1, c[2]]) }
    }).sort((a, b) => a.q.z - b.q.z)

    const centres = clusters.map((cl) => {
        const mine = dots.filter((d) => d.p.cluster === cl.id)
        if (!mine.length) return null
        const mid = [0, 1, 2].map((i) => mine.reduce((a, d) => a + d.c[i], 0) / mine.length)
        const spread = Math.sqrt(mine.reduce((a, d) => a + d.c.reduce((s, v, i) => s + (v - mid[i]) ** 2, 0), 0) / mine.length)
        const q = proj(mid)
        return { ...cl, q, r: Math.max(34, spread * q.s * SCALE * 1.35) }
    }).filter(Boolean).sort((a, b) => a.q.z - b.q.z)

    // cluster labels float above their cloud and are pushed apart when they would overlap
    const tags = centres.map((c) => ({ ...c, w: c.name.length * 6.6 + 40, tx: c.q.x, ty: c.q.y - c.r * 0.8 })).sort((a, b) => a.ty - b.ty)
    tags.forEach((t, i) => {
        t.tx = clamp(t.tx, t.w / 2 + 6, W - t.w / 2 - 6)
        t.ty = clamp(t.ty, 18, H - 18)
        for (let j = 0; j < i; j++) {
            const o = tags[j]
            if (Math.abs(o.tx - t.tx) < (o.w + t.w) / 2 && Math.abs(o.ty - t.ty) < 27) t.ty = o.ty + 27
        }
    })

    const dim = (id) => selected && selected !== id
    const sel = centres.find((c) => c.id === selected)
    const hv = hover && dots.find((d) => d.p.id === hover)

    return (
        <div className="cl-stage">
            <svg viewBox={`0 0 ${W} ${H}`} tabIndex={0} role="group" aria-label={labels.title}
                onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
                onPointerLeave={() => { up(); setHover(null) }} onKeyDown={key}>
                <defs>
                    {clusters.map((c) => (
                        <radialGradient key={c.id} id={`cl-ball-${gradientKeys.get(c.id)}`} cx=".35" cy=".3" r=".8">
                            <stop offset="0" stopColor="#fff" /><stop offset=".35" stopColor={c.color} stopOpacity=".95" /><stop offset="1" stopColor={c.color} />
                        </radialGradient>))}
                    {clusters.map((c) => (
                        <radialGradient key={c.id} id={`cl-halo-${gradientKeys.get(c.id)}`}>
                            <stop offset="0" stopColor={c.color} stopOpacity=".34" /><stop offset=".6" stopColor={c.color} stopOpacity=".12" /><stop offset="1" stopColor={c.color} stopOpacity="0" />
                        </radialGradient>))}
                </defs>

                <polygon className="cl-floor" points={face([[-1, -1, -1], [1, -1, -1], [1, -1, 1], [-1, -1, 1]])} />
                <polygon className="cl-wall" points={face([[farX, -1, -1], [farX, -1, 1], [farX, 1, 1], [farX, 1, -1]])} />
                <polygon className="cl-wall" points={face([[-1, -1, farZ], [1, -1, farZ], [1, 1, farZ], [-1, 1, farZ]])} />
                {steps.map((v) => [
                    line([v, -1, -1], [v, -1, 1], 'cl-gridline', 'fx' + v), line([-1, -1, v], [1, -1, v], 'cl-gridline', 'fz' + v),
                    line([farX, v, -1], [farX, v, 1], 'cl-gridline', 'wx' + v), line([-1, v, farZ], [1, v, farZ], 'cl-gridline', 'wz' + v),
                    line([farX, -1, v], [farX, 1, v], 'cl-gridline', 'vx' + v), line([v, -1, farZ], [v, 1, farZ], 'cl-gridline', 'vz' + v),
                ])}

                {axes.x.ticks.map(([v, s]) => text([v, -1.1, -farZ * 1.12], s, 'cl-tick', 'tx' + v))}
                {text([0, -1.28, -farZ * 1.38], axes.x.label, 'cl-axis', 'lx')}
                {axes.z.ticks.map(([v, s]) => text([-farX * 1.12, -1.1, v], s, 'cl-tick', 'tz' + v))}
                {text([-farX * 1.38, -1.28, 0], axes.z.label, 'cl-axis', 'lz')}
                {axes.y.ticks.map(([v, s]) => text([-farX * 1.14, v, farZ * 1.06], s, 'cl-tick', 'ty' + v))}
                {text([-farX * 1.1, 1.22, farZ], axes.y.label, 'cl-axis', 'ly')}

                {dots.map(({ p, floor }) => <ellipse key={p.id} className="cl-shadow" cx={floor.x} cy={floor.y} rx={4.5 * floor.s} ry={1.8 * floor.s} opacity={dim(p.cluster) ? 0.25 : 1} />)}
                {centres.map((c) => <circle key={c.id} className="cl-halo" cx={c.q.x} cy={c.q.y} r={c.r} fill={`url(#cl-halo-${gradientKeys.get(c.id)})`} opacity={dim(c.id) ? 0.2 : 1} />)}
                {sel && dots.filter((d) => d.p.cluster === sel.id).map((d) => <line key={d.p.id} x1={sel.q.x} y1={sel.q.y} x2={d.q.x} y2={d.q.y} stroke={sel.color} strokeOpacity=".28" />)}

                {dots.map(({ p, q }) => (
                    <g key={p.id} className="cl-dot" transform={`translate(${q.x} ${q.y})`}
                        opacity={dim(p.cluster) ? 0.12 : clamp(0.72 + q.z * 0.25, 0.45, 1)}
                        onPointerEnter={() => !drag.current && setHover(p.id)} onPointerLeave={() => setHover(null)} onClick={() => pick(p.cluster)}>
                        <Shape shape={style[p.cluster]?.shape} r={(hover === p.id ? 9 : 5.4) * q.s} fill={`url(#cl-ball-${gradientKeys.get(p.cluster)})`} />
                    </g>))}

                {tags.map((t) => (
                    <g key={t.id} className="cl-tag" transform={`translate(${t.tx} ${t.ty})`} opacity={dim(t.id) ? 0.35 : 1}
                        role="button" tabIndex={0} onClick={() => pick(t.id)} onKeyDown={(e) => e.key === 'Enter' && onSelect(selected === t.id ? null : t.id)}>
                        <rect x={-t.w / 2} y={-12} width={t.w} height={24} rx={12} stroke={t.color} strokeWidth={selected === t.id ? 2.5 : 1.2} />
                        <g transform={`translate(${-t.w / 2 + 14} 0)`}><Shape shape={t.shape} r={5} fill={t.color} /></g>
                        <text x={8} y={1} textAnchor="middle" dominantBaseline="middle">{t.name}</text>
                    </g>))}
            </svg>

            {hv && (
                <div className={'cl-tip' + (hv.q.x > W * 0.62 ? ' flip' : '')} style={{ left: `${(hv.q.x / W) * 100}%`, top: `${(hv.q.y / H) * 100}%` }}>
                    {tip(hv.p)}
                </div>)}

            <div className="cl-tools">
                <button onClick={() => setAuto(!auto)} title={auto ? labels.pause : labels.play} aria-label={auto ? labels.pause : labels.play}>{auto ? '❚❚' : '▶'}</button>
                <button onClick={() => zoomBy(1.15)} title={labels.zoomIn} aria-label={labels.zoomIn}>+</button>
                <button onClick={() => zoomBy(1 / 1.15)} title={labels.zoomOut} aria-label={labels.zoomOut}>−</button>
                <button onClick={reset} title={labels.resetView} aria-label={labels.resetView}>↺</button>
            </div>
        </div>
    )
}