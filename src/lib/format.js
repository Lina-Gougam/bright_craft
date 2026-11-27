export const money = (n, t) => {
    const u = t.units, f = (x, d) => (d ? x.toFixed(d) : String(Math.round(x))).replace('.', t.dec)
    return n >= 1e6 ? `${f(n / 1e6, 1)}${u.M} ${u.cur}` : n >= 1e3 ? `${f(n / 1e3)}${u.K} ${u.cur}` : `${n} ${u.cur}`
}
export const mStatus = (m) => m.health >= 80 ? ['Healthy', 'var(--tx)', '●'] : m.health >= 50 ? ['Watch', '#e3a90b', '◆'] : ['Risk', '#e11d2e', '▲']