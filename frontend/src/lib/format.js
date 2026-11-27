function localeFor(t) {
    if (t.units.cur === 'د.ج') return 'ar-DZ-u-nu-latn'
    if (t.dec === ',') return 'fr-FR'
    return 'en-GB'
}

export function money(value, t) {
    if (value == null || !Number.isFinite(Number(value))) return '—'

    const amount = Number(value)
    const locale = localeFor(t)
    const format = (number, digits) =>
        new Intl.NumberFormat(locale, { maximumFractionDigits: digits }).format(number)

    if (Math.abs(amount) >= 1_000_000) {
        return `${format(amount / 1_000_000, 1)}${t.units.M} ${t.units.cur}`
    }
    if (Math.abs(amount) >= 1_000) {
        return `${format(amount / 1_000, 0)}${t.units.K} ${t.units.cur}`
    }
    return `${format(amount, 0)} ${t.units.cur}`
}

export function mStatus(merchant) {
    if (merchant.health >= 80) return ['Healthy', 'var(--tx)', '●']
    if (merchant.health >= 50) return ['Watch', '#e3a90b', '◆']
    return ['Risk', '#e11d2e', '▲']
}
