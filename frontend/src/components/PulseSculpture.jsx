import { useEffect, useRef } from 'react'

// A 3D sculpture made of particles (plain canvas, no library).
// It morphs between shapes, follows the mouse slowly, can be spun by dragging and ripples on click.
const N = 2800
const MORPH = 1.5 // seconds for one particle to reach the next shape
const STAY = 8 // seconds on each shape
const SWING = [.8, .45, .6, .45, .22] // how far each shape turns by itself

// same "random" numbers on every visit
const seeded = (s) => () => ((s = (s * 16807) % 2147483647) - 1) / 2147483646

const CUBES = [[-.86, -.5, .1, .44], [-.38, -.74, -.2, .4], [-.34, -.2, .25, .46], [.14, -.44, -.3, .42], [.52, -.64, .15, .36], [-.84, .08, -.15, .46],
[.16, .1, .1, .5], [.7, -.16, -.1, .44], [-.38, .38, -.3, .42], [.52, .4, .3, .4], [-.1, .68, .15, .46], [.94, .22, -.2, .36], [.72, .76, -.1, .4]]
const CORNERS = [0, 1, 2, 3, 4, 5, 6, 7].map((n) => [n & 1 ? .5 : -.5, n & 2 ? .5 : -.5, n & 4 ? .5 : -.5])
const EDGES = [[0, 1], [2, 3], [4, 5], [6, 7], [0, 2], [1, 3], [4, 6], [5, 7], [0, 4], [1, 5], [2, 6], [3, 7]]

// each builder returns one point [x, y, z, highlighted] for particle number i
function cubes(i, r) {
    const [cx, cy, cz, s] = CUBES[i % CUBES.length]
    const p = [r() - .5, r() - .5, r() - .5]
    if (r() < .82) p[Math.floor(r() * 3)] = r() < .5 ? -.5 : .5
    return [cx + p[0] * s, cy + p[1] * s, cz + p[2] * s, r() < .08]
}
function card(i, r) {
    const W = 1.2, H = .76, R = .13, u = i / N
    const z = () => (r() - .5) * .05
    if (u < .17) { // outline
        const a = r() * Math.PI * 2, c = Math.cos(a), s = Math.sin(a)
        if (r() < .7) return r() < .6 ? [(r() * 2 - 1) * (W - R), r() < .5 ? -H : H, z(), 1] : [r() < .5 ? -W : W, (r() * 2 - 1) * (H - R), z(), 1]
        return [Math.sign(c) * (W - R) + c * R, Math.sign(s) * (H - R) + s * R, z(), 1]
    }
    if (u < .31) { // chip
        const x = r(), y = r(), line = r()
        const px = line < .35 ? Math.round(x * 3) / 3 : x, py = line > .65 ? Math.round(y * 3) / 3 : y
        return [-.92 + px * .42, -.34 + py * .32, .07, 1]
    }
    if (u < .36) { // contactless waves
        const k = 1 + Math.floor(r() * 3), a = (r() - .5) * 1.5
        return [-.38 + Math.cos(a) * k * .09, -.18 + Math.sin(a) * k * .09, .06, 1]
    }
    if (u < .56) { // card number
        const g = Math.floor(r() * 4), d = Math.floor(r() * 4), a = r() * 6.28, q = Math.sqrt(r()) * .036
        return [-.9 + g * .5 + d * .1 + Math.cos(a) * q, .26 + Math.sin(a) * q, .07, 1]
    }
    if (u < .63) return [-.9 + r() * .75, .5 + r() * .07, .06, 0] // name
    let x, y
    do { x = (r() * 2 - 1) * W; y = (r() * 2 - 1) * H } while (Math.hypot(Math.max(Math.abs(x) - W + R, 0), Math.max(Math.abs(y) - H + R, 0)) > R)
    return [x, y, z(), 0]
}
function globe(i, r) {
    if (i < N * .72) {
        const n = N * .72, y = 1 - (2 * (i + .5)) / n, q = Math.sqrt(1 - y * y), a = i * 2.39996
        return [Math.cos(a) * q * .98, y * .98, Math.sin(a) * q * .98, r() < .07]
    }
    const a = r() * 6.283, ring = i % 2, d = 1.28 + (r() - .5) * .05
    return ring ? [Math.cos(a) * d, Math.cos(a) * d * .34 + Math.sin(a) * .1, Math.sin(a) * d, 1] : [Math.cos(a) * d, Math.sin(a) * d * .42, -Math.sin(a) * d * .9, 0]
}
const BEAT = [[-1.4, 0], [-.85, 0], [-.68, -.22], [-.52, 0], [-.3, 0], [-.14, -.86], [.1, .82], [.3, -.28], [.4, 0], [.68, 0], [.86, -.34], [1.06, 0], [1.4, 0]]
const LENGTHS = BEAT.slice(1).map((p, k) => Math.hypot(p[0] - BEAT[k][0], p[1] - BEAT[k][1]))
const TOTAL = LENGTHS.reduce((a, b) => a + b, 0)
function pulse(i, r) {
    let d = r() * TOTAL, k = 0
    while (d > LENGTHS[k]) d -= LENGTHS[k++]
    const f = d / LENGTHS[k], a = BEAT[k], b = BEAT[k + 1], strand = Math.floor(r() * 5) - 2, main = strand === 0
    return [a[0] + (b[0] - a[0]) * f + (r() - .5) * .025, (a[1] + (b[1] - a[1]) * f) * (1 - Math.abs(strand) * .16) + (r() - .5) * .035, strand * .19, main]
}
function wordPoints() {
    const c = document.createElement('canvas')
    c.width = 360; c.height = 90
    const x = c.getContext('2d', { willReadFrequently: true })
    x.font = '900 80px "Segoe UI", Inter, Arial, sans-serif'
    x.textAlign = 'center'; x.textBaseline = 'middle'
    x.fillText('SATIM', 180, 47)
    const px = x.getImageData(0, 0, 360, 90).data, out = []
    for (let j = 0; j < 90; j += 2) for (let k = 0; k < 360; k += 2) if (px[(j * 360 + k) * 4 + 3] > 128) out.push([(k - 180) / 118, (j - 45) / 118])
    return out
}
function build() {
    const r = seeded(7), text = wordPoints()
    const word = (i) => {
        const p = text[Math.floor((i * text.length) / N)] || [0, 0]
        return [p[0] + (r() - .5) * .01, p[1] + (r() - .5) * .01, (r() - .5) * .16, r() < .12]
    }
    return [cubes, card, globe, pulse, word].map((make) => {
        const pos = new Float32Array(N * 3), hot = new Uint8Array(N)
        for (let i = 0; i < N; i++) { const [x, y, z, h] = make(i, r); pos.set([x, y, z], i * 3); hot[i] = h ? 1 : 0 }
        return { pos, hot }
    })
}

export default function PulseSculpture({ hint, done, errors }) {
    const stage = useRef(null)
    const canvas = useRef(null)
    const live = useRef({ done, errors })
    live.current = { done, errors }

    useEffect(() => {
        const el = canvas.current, area = stage.current, ctx = el.getContext('2d')
        if (!ctx) return
        const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches
        const shapes = build(), r = seeded(99)
        const seed = Float32Array.from({ length: N * 4 }, () => r())
        const cur = Float32Array.from({ length: N * 3 }, () => (r() - .5) * 5) // starts scattered, then assembles
        const from = cur.slice(), push = new Float32Array(N * 2)
        const mouse = { x: 0, y: 0, in: false }, follow = { x: 0, y: 0, yaw: 0, pitch: 0 }
        const spin = { yaw: 0, pitch: 0, vy: 0, vp: 0 }
        let drag = null, waves = [], shape = 0, t = 0, start = 0, next = STAY, frame, last = performance.now(), swing = SWING[0], edges = 0, burst = 0, seen = live.current.errors

        const go = (n) => { // starts the change to shape n
            from.set(cur); shape = n; start = t; next = t + STAY
        }

        const move = (e) => {
            mouse.x = e.clientX; mouse.y = e.clientY; mouse.in = true
            if (!drag) return
            const dx = e.clientX - drag.x, dy = e.clientY - drag.y
            drag.x = e.clientX; drag.y = e.clientY; drag.far += Math.abs(dx) + Math.abs(dy)
            spin.vy = dx * .006; spin.vp = dy * .004
            spin.yaw += spin.vy; spin.pitch += spin.vp
        }
        const down = (e) => {
            drag = { x: e.clientX, y: e.clientY, far: 0 }; mouse.x = e.clientX; mouse.y = e.clientY; mouse.in = true
            area.classList.add('grab')
        }
        const up = () => {
            if (drag && drag.far < 6) waves.push({ x: mouse.x, y: mouse.y, at: t })
            drag = null; area.classList.remove('grab')
        }
        const leave = () => { mouse.in = false }
        area.addEventListener('pointerdown', down)
        window.addEventListener('pointermove', move)
        window.addEventListener('pointerup', up)
        window.addEventListener('pointercancel', up)
        document.documentElement.addEventListener('pointerleave', leave)

        // particles are grouped by colour and depth so each group is painted in one go
        const groups = Array.from({ length: 12 }, () => [])

        const draw = (now) => {
            const dt = Math.max(0, Math.min((now - last) / 1000, .1))
            last = now; t += dt
            const ease = (k) => 1 - Math.pow(1 - k, dt * 60)
            const dpr = Math.min(window.devicePixelRatio || 1, 1.75), W = window.innerWidth, H = window.innerHeight
            if (el.width !== Math.round(W * dpr) || el.height !== Math.round(H * dpr)) { el.width = Math.round(W * dpr); el.height = Math.round(H * dpr) }
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
            ctx.clearRect(0, 0, W, H)
            const box = area.getBoundingClientRect()
            const S = Math.min(box.width * .36, box.height * .31), size = Math.min(1, S / 200)
            const bx = box.left + box.width / 2, by = box.top + box.height / 2

            if (!calm && !drag && t > next) go((shape + 1) % shapes.length)
            if (live.current.errors !== seen) { // wrong password: a shock goes through the sculpture
                seen = live.current.errors
                if (seen) waves.push({ x: bx, y: by, at: t, alarm: true })
            }
            if (live.current.done) burst += dt * 1.6

            // slow follow of the mouse
            const nx = mouse.in && !calm ? Math.max(-1, Math.min(1, (mouse.x - bx) / (W * .5))) : 0
            const ny = mouse.in && !calm ? Math.max(-1, Math.min(1, (mouse.y - by) / (H * .5))) : 0
            follow.x += (nx * Math.min(60, box.width * .1) - follow.x) * ease(.018)
            follow.y += (ny * 70 - follow.y) * ease(.018)
            follow.yaw += (nx * .75 - follow.yaw) * ease(.022)
            follow.pitch += (ny * .5 - follow.pitch) * ease(.022)
            if (!drag) { // keeps spinning after a drag, then comes back gently
                spin.yaw += spin.vy; spin.pitch += spin.vp
                spin.vy *= Math.pow(.94, dt * 60); spin.vp *= Math.pow(.9, dt * 60)
                spin.yaw = Math.atan2(Math.sin(spin.yaw), Math.cos(spin.yaw)) * (1 - ease(.008))
                spin.pitch *= 1 - ease(.012)
            }
            swing += (SWING[shape] - swing) * ease(.03)
            const clock = calm ? 0 : t
            const yaw = Math.sin(clock * .28) * swing + follow.yaw + spin.yaw
            const pitch = -.2 + Math.sin(clock * .2) * .12 + follow.pitch + spin.pitch
            const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch)
            const cx0 = bx + follow.x, cy0 = by + follow.y + (calm ? 0 : Math.sin(t * .7) * 7)
            const project = (x, y, z) => {
                const x1 = x * cy + z * sy, z1 = z * cy - x * sy
                const y1 = y * cp - z1 * sp, z2 = y * sp + z1 * cp
                const k = 3.8 / Math.max(.6, 3.8 + z2 - burst * 2.6)
                return [cx0 + x1 * S * k, cy0 + y1 * S * k, z2, k]
            }

            const dark = document.documentElement.dataset.theme === 'dark'
            const ink = dark ? '255,214,219' : '158,10,32', glow = dark ? '255,62,82' : '233,25,50'
            ctx.globalCompositeOperation = dark ? 'lighter' : 'source-over'

            // soft light behind the sculpture
            const halo = ctx.createRadialGradient(cx0, cy0, 0, cx0, cy0, S * 1.9)
            halo.addColorStop(0, dark ? 'rgba(220,19,40,.22)' : 'rgba(255,255,255,.8)')
            halo.addColorStop(1, 'rgba(255,255,255,0)')
            ctx.fillStyle = halo
            ctx.fillRect(cx0 - S * 2, cy0 - S * 2, S * 4, S * 4)

            // wire frames of the cubes
            edges += ((shape === 0 && t - start > 1 ? 1 : 0) - edges) * ease(.05)
            if (edges > .02 && !burst) {
                ctx.lineWidth = 1
                CUBES.forEach(([x, y, z, s], n) => {
                    const pts = CORNERS.map((c) => project(x + c[0] * s, y + c[1] * s, z + c[2] * s))
                    ctx.strokeStyle = `rgba(${ink},${.2 * edges})`
                    ctx.beginPath()
                    EDGES.forEach(([a, b]) => { ctx.moveTo(pts[a][0], pts[a][1]); ctx.lineTo(pts[b][0], pts[b][1]) })
                    ctx.stroke()
                    pts.forEach((p, m) => {
                        const blink = .5 + .5 * Math.sin(t * 2 + n * 1.7 + m)
                        ctx.fillStyle = `rgba(${glow},${edges * (.1 + .14 * blink)})`
                        ctx.beginPath(); ctx.arc(p[0], p[1], 6 * p[3] * size, 0, 7); ctx.fill()
                        ctx.fillStyle = dark ? `rgba(255,255,255,${edges})` : `rgba(${glow},${edges})`
                        ctx.beginPath(); ctx.arc(p[0], p[1], 1.9 * p[3] * size, 0, 7); ctx.fill()
                    })
                })
            }

            waves = waves.filter((w) => t - w.at < 1.4)
            groups.forEach((g) => { g.length = 0 })
            const { pos, hot } = shapes[shape]
            const turn = clock * .3, ct = Math.cos(turn), st = Math.sin(turn)
            for (let i = 0; i < N; i++) {
                const j = i * 3, s0 = seed[i * 4], s1 = seed[i * 4 + 1], s2 = seed[i * 4 + 2]
                let tx = pos[j], ty = pos[j + 1], tz = pos[j + 2]
                if (shape === 2) { const x = tx; tx = x * ct + tz * st; tz = tz * ct - x * st } // the globe turns
                if (shape === 3 && !calm) ty += Math.sin(tx * 4 - t * 3 + tz * 5) * .035 // the pulse ripples
                const k = calm ? 1 : Math.max(0, Math.min(1, (t - start - s0 * .8) / MORPH))
                const m = k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2
                const swirl = Math.sin(Math.PI * m) * .55
                cur[j] = from[j] + (tx - from[j]) * m + Math.cos(s1 * 6.28 + t) * swirl * s2
                cur[j + 1] = from[j + 1] + (ty - from[j + 1]) * m + Math.sin(s2 * 6.28 + t) * swirl * s1
                cur[j + 2] = from[j + 2] + (tz - from[j + 2]) * m + Math.sin(s0 * 6.28 + t) * swirl
                const drift = calm ? 0 : .008, out = 1 + burst * burst * s0 * 1.4
                let [x, y, z, p] = project((cur[j] + Math.sin(t * 1.3 + s0 * 40) * drift) * out, (cur[j + 1] + Math.cos(t * 1.1 + s1 * 40) * drift) * out, cur[j + 2] * out)

                // particles move away from the pointer and from click waves
                let gx = 0, gy = 0, flash = false
                if (mouse.in) {
                    const dx = x - mouse.x, dy = y - mouse.y, d = Math.hypot(dx, dy)
                    if (d < 90 && d > .1) { const f = (1 - d / 90) ** 2 * 46; gx = (dx / d) * f; gy = (dy / d) * f; flash = d < 55 }
                }
                for (const w of waves) {
                    const dx = x - w.x, dy = y - w.y, d = Math.hypot(dx, dy) || 1, age = t - w.at, gap = Math.abs(d - age * 520)
                    if (gap < 55) { const f = (1 - gap / 55) * (1 - age / 1.4) * (w.alarm ? 55 : 38); gx += (dx / d) * f; gy += (dy / d) * f; flash = true }
                }
                push[i * 2] += (gx - push[i * 2]) * ease(.14)
                push[i * 2 + 1] += (gy - push[i * 2 + 1]) * ease(.14)
                x += push[i * 2]; y += push[i * 2 + 1]

                const depth = z < -.35 ? 2 : z < .35 ? 1 : 0
                const light = flash || hot[i] || (s2 > .992 && Math.sin(t * 3 + s1 * 30) > 0)
                const big = s1 > .97
                groups[(light ? 6 : 0) + depth * 2 + (big ? 1 : 0)].push(x, y, p * (big ? 3.3 : 1.35 + s2 * .8) * Math.max(.75, Math.min(1.25, S / 190)))
            }
            const fade = Math.max(0, 1 - burst * .7)
            groups.forEach((g, n) => {
                const light = n >= 6, depth = Math.floor((n % 6) / 2)
                const alpha = (dark ? [.28, .55, .9] : [.34, .62, .92])[depth] * fade
                ctx.fillStyle = `rgba(${light ? glow : ink},${light ? Math.min(1, alpha + .12) : alpha})`
                ctx.beginPath()
                for (let k = 0; k < g.length; k += 3) {
                    const s = g[k + 2]
                    if (n % 2) { ctx.moveTo(g[k] + s / 2, g[k + 1]); ctx.arc(g[k], g[k + 1], s / 2, 0, 7) } else ctx.rect(g[k] - s / 2, g[k + 1] - s / 2, s, s)
                }
                ctx.fill()
            })

            // visible rings for clicks and errors
            waves.forEach((w) => {
                const age = t - w.at
                ctx.strokeStyle = `rgba(${glow},${(1 - age / 1.4) * (w.alarm ? .8 : .45)})`
                ctx.lineWidth = w.alarm ? 2.5 : 1.5
                ctx.beginPath(); ctx.arc(w.x, w.y, age * 520, 0, 7); ctx.stroke()
            })
            frame = requestAnimationFrame(draw)
        }
        frame = requestAnimationFrame(draw)

        return () => {
            cancelAnimationFrame(frame)
            area.removeEventListener('pointerdown', down)
            window.removeEventListener('pointermove', move)
            window.removeEventListener('pointerup', up)
            window.removeEventListener('pointercancel', up)
            document.documentElement.removeEventListener('pointerleave', leave)
        }
    }, [])

    return (
        <div className="au-stage" ref={stage}>
            <canvas ref={canvas} className="au-canvas" aria-hidden="true" />
            <p className="au-tip">{hint}</p>
        </div>
    )
}