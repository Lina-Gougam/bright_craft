function escapeXml(value) {
    return String(value ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&apos;')
}

export function satimIcon() {
    return '/favicon.svg'
}

export function satimCard({ level, title, impact, check, rtl = false }) {
    const direction = rtl ? 'rtl' : 'ltr'
    const anchor = rtl ? 'end' : 'start'
    const textX = rtl ? 1112 : 88
    const svg = `
        <svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
            <rect width="1200" height="630" rx="36" fill="#101b2a"/>
            <rect x="44" y="44" width="1112" height="542" rx="28" fill="#17283c" stroke="#30455d" stroke-width="4"/>
            <text x="88" y="142" fill="#9bb6d2" font-family="Arial,sans-serif" font-size="38" font-weight="700">SATIM</text>
            <text x="${textX}" y="224" fill="#f2762e" font-family="Arial,sans-serif" font-size="34" direction="${direction}" text-anchor="${anchor}">${escapeXml(level)}</text>
            <text x="${textX}" y="322" fill="#ffffff" font-family="Arial,sans-serif" font-size="42" direction="${direction}" text-anchor="${anchor}">${escapeXml(title)}</text>
            <text x="${textX}" y="414" fill="#d4e0ed" font-family="Arial,sans-serif" font-size="32" direction="${direction}" text-anchor="${anchor}">${escapeXml(impact)}</text>
            <text x="${textX}" y="510" fill="#9bb6d2" font-family="Arial,sans-serif" font-size="28" direction="${direction}" text-anchor="${anchor}">${escapeXml(check)}</text>
        </svg>`
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`
}
