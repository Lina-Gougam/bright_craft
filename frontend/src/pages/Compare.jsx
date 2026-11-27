import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getCompare, getCompareOptions, getPeers } from '../api/compare'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import CompareChart from '../components/CompareChart'
import { money } from '../lib/format'

const MODES = [['merchant', '⌂'], ['category', '▦'], ['cluster', '❖'], ['period', '◷']]
const CHANNEL_COLORS = ['#8d1d3b', '#e0701b', '#0f8a79', '#5b66c8', '#7b4aa1', '#667085']
const shift = (d, n) => new Date(Date.parse(d) + n * 864e5).toISOString().slice(0, 10)
const rowHasData = (matrix) => matrix?.some((row) => row.some((value) => value > 0))

export default function Compare() {
    const { t, locale } = useLang()
    const M = t.cm
    const [sp, setSp] = useSearchParams()
    const opts = useQuery({ queryKey: ['compare-options'], queryFn: getCompareOptions })
    const o = opts.data
    const mode = MODES.some(([k]) => k === sp.get('mode')) ? sp.get('mode') : 'merchant'
    // everything lives in the URL, e.g. /compare?mode=merchant&a=M017&b=M003
    const set = (changes) => { const n = new URLSearchParams(sp); Object.entries(changes).forEach(([k, v]) => (v ? n.set(k, v) : n.delete(k))); setSp(n, { replace: true }) }
    const end = o?.date_max
    const merchants = o?.merchants ?? []
    const categories = o?.categories ?? []
    const clusters = o?.clusters ?? []
    const defaults = {
        merchant: [merchants[0] ?? '', merchants[1] ?? merchants[0] ?? ''],
        category: [categories[0] ?? '', categories[1] ?? categories[0] ?? ''],
        cluster: [clusters[0] ?? '', clusters[1] ?? clusters[0] ?? ''],
        period: end ? [`${shift(end, -27)}_${end}`, `${shift(end, -55)}_${shift(end, -28)}`] : ['', ''],
    }
    const a = sp.get('a') || defaults[mode][0], b = sp.get('b') || defaults[mode][1]
    const m = sp.get('m') || 'all'
    const same = !!a && a === b
    const p = { mode, a, b, m: mode === 'period' ? m : undefined }
    const q = useQuery({ queryKey: ['compare', p], queryFn: () => getCompare(p), enabled: !!o && !!a && !!b && !same })
    const peers = useQuery({ queryKey: ['peers', a], queryFn: () => getPeers({ merchant: a }), enabled: mode === 'merchant' && !!a })

    const list = mode === 'merchant' ? o?.merchants : mode === 'category' ? o?.categories : o?.clusters
    const label = (v) => (mode === 'category' ? t.cat[v] : mode === 'cluster' ? o?.cluster_names?.[v] : v) ?? v
    const pick = (side, value) => {
        if (mode !== 'period') return (
            <select className="fsel" value={value} onChange={(e) => set({ [side]: e.target.value })} aria-label={side.toUpperCase()}>
                {(list ?? [value]).map((v) => <option key={v} value={v}>{label(v)}</option>)}
            </select>)
        const [from, to] = value.split('_')
        const change = (f, u) => f && u && f <= u && set({ [side]: `${f}_${u}` })
        return (
            <div className="cm-dates">
                <label><small>{M.from}</small><input type="date" className="fsel" value={from || ''} min={o?.date_min} max={to} onChange={(e) => change(e.target.value, to)} /></label>
                <label><small>{M.to}</small><input type="date" className="fsel" value={to || ''} min={from} max={o?.date_max} onChange={(e) => change(from, e.target.value)} /></label>
            </div>)
    }
    const notice = (icon, title, text) => <section className="card empty cm-note"><span>{icon}</span><h3>{title}</h3><p className="mu">{text}</p></section>

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{M.nav}</h2><p>{M.sub}</p></div>
                <div className="seg cm-mode">{MODES.map(([k, ic]) => <button key={k} className={k === mode ? 'on' : ''} aria-pressed={k === mode} onClick={() => set({ mode: k, a: '', b: '' })}>{ic} {M.modes[k]}</button>)}</div>
            </section>

            <section className="cm-arena">
                <div className="cm-side a"><span className="cm-letter">A</span>{pick('a', a)}</div>
                <button className="cm-vs" title={M.swap} aria-label={M.swap} onClick={() => set({ a: b, b: a })}><b>VS</b><span>⇆</span></button>
                <div className="cm-side b"><span className="cm-letter">B</span>{pick('b', b)}</div>
            </section>

            {mode === 'period' && (
                <div className="cm-row"><select className="pill sel" value={m} onChange={(e) => set({ m: e.target.value === 'all' ? '' : e.target.value })}>
                    <option value="all">{M.network}</option>{o?.merchants.map((x) => <option key={x}>{x}</option>)}</select></div>)}
            {mode === 'merchant' && peers.data?.items.length > 0 && (
                <div className="cm-row"><span>{M.peers}</span>{peers.data.items.map((x) =>
                    <button key={x.id} className={'mc' + (x.id === b ? ' on' : '')} onClick={() => set({ b: x.id })}>{x.id} · {t.cat[x.category] ?? x.category} · ♥ {x.health}</button>)}</div>)}

            {!o ? <Async q={opts} h={260}>{() => null}</Async>
                : !a || !b ? notice('◔', M.noOptions, M.noOptionsText)
                    : same ? notice('⚠', M.same, M.sameText)
                : <Async q={q} h={640}>{(d) => d.status === 'not_enough_history'
                    ? notice('◔', M.short, M.shortText(d.days.a, d.days.b, d.min_days))
                    : <Result key={`${mode}${a}${b}${m}`} d={d} mode={mode} indexed={sp.get('idx') === '1'} setIndexed={(v) => set({ idx: v ? '1' : '' })} locale={locale} />}</Async>}
        </div>
    )
}

function Result({ d, mode, indexed, setIndexed, locale }) {
    const { t } = useLang()
    const M = t.cm
    const [sp] = useSearchParams()
    const metrics = Object.keys(d.series)
    const [metric, setMetric] = useState(metrics[0])
    const [open, setOpen] = useState(null)
    const [copy, setCopy] = useState('')
    const channelKeys = [...new Set([...Object.keys(d.channels.a ?? {}), ...Object.keys(d.channels.b ?? {})])]
    const names = mode === 'category'
        ? { a: t.cat[d.names.a] ?? d.names.a, b: t.cat[d.names.b] ?? d.names.b }
        : d.names
    const cur = d.series[metric] ? metric : metrics[0]
    const date = (s) => new Date(s).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const num = (v) => (v >= 10000 ? money(Math.round(v), t).replace(` ${t.units.cur}`, '') : String(+v.toFixed(1)).replace('.', t.dec))
    const percentage = (v) => String(+v.toFixed(1)).replace('.', t.dec)
    const fmt = (format, v) => v == null ? '–' : format === 'pct' ? `\u200E${t.pct(String(+(v * 100).toFixed(1)).replace('.', t.dec))}`
        : format === 'money' ? money(Math.round(v), t) : format === 'days' ? M.days(v) : format === 'hours' ? t.cl.h(+v.toFixed(1)) : num(v)
    const axis = (v) => (cur === 'rate' ? fmt('pct', v) : num(v))
    const significant = d.kpis.some((k) => k.significant)
    const top = significant ? d.insights.find((insight) => insight.key) ?? d.insights[0] : null
    const to = (link) => {
        const s = new URLSearchParams(sp);['merchant', 'mode', 'a', 'b', 'm', 'idx'].forEach((k) => s.delete(k))
        const qs = s.toString()
        return { pathname: `/${link.type === 'merchant' ? 'merchants' : 'incidents'}/${link.id}`, search: qs ? `?${qs}` : '' }
    }
    const insightText = (insight) => {
        if (insight.id === 'channel') return M.mix(t.chan[insight.channel] ?? insight.channel, names.a, names.b, Math.round(Math.abs(insight.diff)), insight.diff > 0)
        if (insight.id === 'shared') return M.shared(insight.count)
        const kpi = d.kpis.find((item) => item.key === insight.key)
        if (!kpi) return insight.key
        return M.ins(M.metric[insight.key] ?? insight.key, names.a, names.b, Math.round(Math.abs(insight.diff) * 100), insight.diff > 0, fmt(kpi.format, insight.a), fmt(kpi.format, insight.b))
    }
    const insightNext = (insight) => M.next[insight.id] ?? M.next.shared
    const insightEvidence = (insight) => {
        const pValue = insight.p == null ? null : String(+insight.p.toFixed(4)).replace('.', t.dec)
        return [
            M.sample(d.days.a, d.days.b, mode === 'cluster'),
            ...(pValue == null ? [] : [M.test(pValue)]),
            ...(insight.id === 'channel' ? [`${Math.round(insight.share_a)}% / ${Math.round(insight.share_b)}%`] : []),
        ]
    }
    const summary = [`${M.nav}: ${names.a} / ${names.b}`, ...(significant ? [] : [M.none]), ...d.insights.map((insight, k) => `${k + 1}. ${insightText(insight)} ${M.nextStep} ${insightNext(insight)}`)].join('\n')
    const doCopy = () => navigator.clipboard?.writeText(summary).then(() => setCopy(M.copied), () => setCopy(M.copyFail)) ?? setCopy(M.copyFail)
    const length = Math.max(d.dates.a.length, d.dates.b.length)
    const place = (side, day) => { let i = 0; d.dates[side].forEach((x, k) => { if (x <= day) i = k }); return ((i + 0.5) / length) * 100 }
    const edge = (i) => { const x = date(d.dates.a.at(i)), y = date(d.dates.b.at(i)); return x === y ? x : `A ${x} · B ${y}` }

    return <>
        <section className={'card cm-head' + (top ? '' : ' calm')}>
            <div>
                <small>{top ? M.top : M.none}</small>
                <h3>{top ? insightText(top) : M.noneText}</h3>
                {top && <p><b>{M.nextStep}</b> {insightNext(top)}</p>}
            </div>
            <button className="ask" onClick={doCopy}>{copy || `⧉ ${M.copy}`}</button>
        </section>

        <div className="cm-kpis">{d.kpis.map((k) => {
            const max = Math.max(k.a, k.b) || 1
            return (
                <div key={k.key} className={'card cm-kpi' + (k.significant ? ' sig' : '')}>
                    <small>{M.metric[k.key]}</small>
                    {['a', 'b'].map((s) => <div key={s} className={'cm-val ' + s}><em>{s.toUpperCase()}</em><b>{fmt(k.format, k[s])}</b><span><i style={{ width: `${k[s] == null ? 0 : (k[s] / max) * 100}%` }} /></span></div>)}
                    <p title={M.vsB}>{k.diff === null ? '–' : <bdi>{k.diff > 0 ? '▲ +' : k.diff < 0 ? '▼ −' : '● '}{t.pct(Math.round(Math.abs(k.diff) * 100))}</bdi>}</p>
                    <span className="cm-sig">{k.significant ? M.sig : M.notSig}</span>
                </div>)
        })}</div>

        <section className="card">
            <div className="hd">
                <h3>{M.trend}</h3>
                <div className="cm-ctl">
                    <div className="seg">{metrics.map((k) => <button key={k} className={k === cur ? 'on' : ''} onClick={() => setMetric(k)}>{M.series[k]}</button>)}</div>
                    <div className="seg">{[[false, M.raw], [true, M.indexed]].map(([v, l]) => <button key={l} className={v === indexed ? 'on' : ''} onClick={() => setIndexed(v)}>{l}</button>)}</div>
                </div>
            </div>
            <p className="mu">{M.trendHint} {indexed && M.indexedHint}</p>
            <div className="cm-legend"><span className="a">● {names.a}</span><span className="b">◆ {names.b}</span></div>
            <CompareChart d={{ ...d, names }} metric={cur} indexed={indexed} fmt={axis} date={date} holidayLabel={M.holiday} />
        </section>

        <div className="cm-two">
            <section className="card">
                <h3>{M.channels}</h3>
                <div className="cm-mix">{['a', 'b'].map((s) => (
                    <div key={s} className={s}>
                        <div className="cm-stack">{channelKeys.map((c, i) => {
                            const share = d.channels[s][c] ?? 0
                            return <i key={c} style={{ height: `${share}%`, background: CHANNEL_COLORS[i % CHANNEL_COLORS.length] }} title={`${t.chan[c] ?? c}: ${t.pct(percentage(share))}`}>{share >= 8 && t.pct(percentage(share))}</i>
                        })}</div>
                        <b>{s.toUpperCase()} · {names[s]}</b>
                    </div>))}
                    {channelKeys.length > 0 ? <ul>{channelKeys.map((c, i) => {
                        return <li key={c}><i style={{ background: CHANNEL_COLORS[i % CHANNEL_COLORS.length] }} />{t.chan[c] ?? c}</li>
                    })}</ul> : <p className="mu">{M.noChannelData}</p>}
                </div>
            </section>
            <section className="card">
                <h3>{M.weekday}</h3>
                <p className="mu">{M.weekdayHint}</p>
                <div className="cm-heats">{['a', 'b'].map((s) => (
                    <div key={s} className={'cm-heat ' + s}>
                        <b>{s.toUpperCase()} · {names[s]}</b>
                        {rowHasData(d.weekday[s]) ? <div>
                            <span />{Array.from({ length: 7 }, (_, i) => <em key={i}>{new Date(Date.UTC(2026, 10, 1 + i)).toLocaleDateString(locale, { weekday: 'narrow', timeZone: 'UTC' })}</em>)}
                            {d.weekday[s].map((row, r) => [<em key={'l' + r}><bdi>{M.slots[r]}</bdi></em>, ...row.map((v, i) => <i key={`${r}-${i}`} style={{ '--k': `${6 + v * 94}%` }} title={t.pct(Math.round(v * 100))} />)])}
                        </div> : <p className="mu">{M.noHourly}</p>}
                    </div>))}</div>
            </section>
        </div>

        <section className="card">
            <h3>{M.timeline}</h3>
            <p className="mu">{M.timelineHint(d.shared.length)}</p>
            <div className="cm-time">
                {['a', 'b'].map((s) => (
                    <div key={s} className={'cm-lane ' + s}>
                        <b title={names[s]}>{s.toUpperCase()} · {names[s]}</b>
                        <div>
                            {d.shared.map((x) => <u key={x} style={{ left: `${place(s, x)}%` }} />)}
                            {d.anomalies[s].map((x, i) => {
                                const props = { className: d.shared.includes(x.date) ? 'both' : '', style: { left: `${place(s, x.date)}%` }, title: `${date(x.date)} · ${t.inc2.types[x.type] ?? x.type} · ${money(x.impact, t)}` }
                                return x.incident_id ? <Link key={i} {...props} to={to({ type: 'incident', id: x.incident_id })} aria-label={props.title} /> : <span key={i} {...props} />
                            })}
                        </div>
                    </div>))}
                <div className="cm-range"><span>{edge(0)}</span><span>{edge(-1)}</span></div>
            </div>
        </section>

        <section className="card">
            <h3>{M.insights}</h3>
            {d.insights.length === 0 ? <p className="mu">{M.noneText}</p> : <>
                <p className="mu">{M.insightsHint}</p>
                <ol className="cm-ins">{d.insights.map((x, k) => (
                    <li key={x.id} className={open === x.id ? 'open' : ''}>
                        <button aria-expanded={open === x.id} onClick={() => setOpen(open === x.id ? null : x.id)}><span>{k + 1}</span><b>{insightText(x)}</b><i>{open === x.id ? '▲' : '▼'}</i></button>
                        {open === x.id && (
                            <div>
                                <p><b>{M.nextStep}</b> {insightNext(x)}</p>
                                <small>{M.evidence}</small>
                                <ul>{insightEvidence(x).map((e) => <li key={e}>{e}</li>)}</ul>
                                <div className="mchips">{x.links.map((l) => <Link key={l.type + l.id} className="mc mlink" to={to(l)}>{l.type === 'merchant' ? M.openM(l.id) : M.openI} →</Link>)}</div>
                            </div>)}
                    </li>))}</ol>
            </>}
        </section>
    </>
}