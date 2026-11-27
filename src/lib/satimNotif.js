// SATIM look for system notifications. Windows draws the notification frame itself (it follows the PC theme);
// a website can only choose the pictures, so the white and red design is drawn here as images.
const RED = '#dc1328', DARK = '#1f0d10', MUTED = '#7a6367'
const FONT = '"Segoe UI", Tahoma, Arial, sans-serif'

function canvas(w, h) {
    const c = document.createElement('canvas')
    c.width = w; c.height = h
    return [c, c.getContext('2d')]
}
function box(x, left, top, w, h, r, color) {
    x.fillStyle = color
    x.beginPath()
    x.moveTo(left + r, top)
    x.arcTo(left + w, top, left + w, top + h, r)
    x.arcTo(left + w, top + h, left, top + h, r)
    x.arcTo(left, top + h, left, top, r)
    x.arcTo(left, top, left + w, top, r)
    x.fill()
}
function write(x, text, left, top, size, color, weight = 400, align = 'left') {
    x.font = `${weight} ${size}px ${FONT}`
    x.fillStyle = color
    x.textAlign = align
    x.fillText(text, left, top)
}
// cuts a long title into at most two lines
function lines(x, text, max) {
    const out = ['']
    text.split(' ').forEach((word) => {
        const next = (out[out.length - 1] + ' ' + word).trim()
        if (x.measureText(next).width <= max || !out[out.length - 1]) out[out.length - 1] = next
        else out.push(word)
    })
    if (out.length > 2) { out.length = 2; out[1] += '…' }
    return out
}

// the small square logo
export function satimIcon() {
    const [c, x] = canvas(192, 192)
    box(x, 0, 0, 192, 192, 44, RED)
    write(x, 'S', 96, 138, 124, '#fff', 800, 'center')
    return c.toDataURL('image/png')
}

// the large banner: red header, white body
export function satimCard({ level, title, impact, check, rtl }) {
    const W = 728, H = 360
    const [c, x] = canvas(W, H)
    x.direction = rtl ? 'rtl' : 'ltr'
    const side = (d) => (rtl ? W - d : d)
    const start = rtl ? 'right' : 'left', end = rtl ? 'left' : 'right'

    x.fillStyle = '#fff'; x.fillRect(0, 0, W, H)
    const g = x.createLinearGradient(0, 0, W, 0)
    g.addColorStop(0, RED); g.addColorStop(1, '#8f0c1c')
    x.fillStyle = g; x.fillRect(0, 0, W, 96)

    box(x, rtl ? W - 88 : 32, 20, 56, 56, 15, '#fff')
    write(x, 'S', side(60), 62, 38, RED, 800, 'center')
    write(x, 'SATIM', side(104), 60, 30, '#fff', 800, start)
    write(x, level, side(W - 32), 59, 24, '#fff', 700, end)

    x.font = `700 36px ${FONT}`
    const rows = lines(x, title, W - 80)
    rows.forEach((row, n) => write(x, row, side(40), 160 + n * 46, 36, DARK, 700, start))
    write(x, impact, side(40), rows.length > 1 ? 262 : 222, 28, MUTED, 400, start)

    x.font = `700 24px ${FONT}`
    const w = x.measureText(check).width + 48
    box(x, rtl ? W - 40 - w : 40, 290, w, 48, 24, RED)
    write(x, check, side(40 + w / 2), 322, 24, '#fff', 700, 'center')
    x.fillStyle = RED; x.fillRect(rtl ? W - 8 : 0, 96, 8, H - 96)
    return c.toDataURL('image/png')
}