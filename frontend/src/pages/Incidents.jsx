import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { USE_MOCK, getFilters, getIncidentList } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import { money } from '../lib/format'

const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const ST = { Active: ['#dc1328', '▲'], Acknowledged: ['#e3a90b', '✓'], Recovering: ['#f2762e', '↗'], Resolved: ['#6b7280', '●'], Dismissed: ['#9ca3af', '✕'] }
const LEVELS = Object.keys(LV), STATUSES = Object.keys(ST)
const TYPES = ['sudden_drop', 'surge', 'rejection_rise', 'interruption', 'atypical', 'gradual_decline']

export default function Incidents() {
    const f = useFilters()
    const { t, lang, locale } = useLang()
    const nav = useNavigate()
    const [sp] = useSearchParams()
    const focus = sp.get('focus') || '' // incident opened from a chart point (e.g. the Forecast page)
    const I = t.inc2
    // The cards and the dropdowns below share the SAME state, so they always filter together
    const [level, setLevel] = useState('')
    const [type, setType] = useState('')
    const [status, setStatus] = useState('')
    const [date, setDate] = useState('')
    const [min, setMin] = useState(0)
    const [low, setLow] = useState(false)
    const [open, setOpen] = useState({})
    const opts = useQuery({ queryKey: ['filters'], queryFn: getFilters })
    const p = { ...f.params, lang }
    const q = useQuery({ queryKey: ['incidents-all', p], queryFn: () => getIncidentList(p), enabled: f.ready })

    // when arriving with ?focus=i_033: expand that incident and scroll it into view
    useEffect(() => {
        if (!focus || !q.data) return
        setOpen(o => ({ ...o, [focus]: true }))
        const id = setTimeout(() => document.getElementById('inc-' + focus)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 150)
        return () => clearTimeout(id)
    }, [focus, !!q.data]) // eslint-disable-line react-hooks/exhaustive-deps

    const fmtD = (d) => new Date(d).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const val = (metric, v) => (metric === 'rate' ? `\u200E${t.pct(Math.round(v * 100))}` : v.toLocaleString(locale))
    const lvName = (k) => (k === 'Low' ? I.low : t.level[k])
    // skip = the dimension a card group counts over, so its numbers stay visible while you filter on it
    const pass = (items, skip) => items.filter(i =>
        (!f.merchant || i.merchants.includes(f.merchant)) &&
        (skip === 'level' || !level || i.level === level) &&
        (!type || i.type === type) &&
        (skip === 'status' || !status || i.status === status) &&
        (!date || (i.start_date <= date && date <= i.end_date)) &&
        i.score >= min &&
        (skip === 'level' || low || level === 'Low' || i.level !== 'Low' || i.id === focus))

    const all = q.data?.items ?? []
    const shown = pass(all).sort((a, b) => a.rank - b.rank)
    const lvItems = pass(all, 'level'), stItems = pass(all, 'status')
    const dates = [...new Set(all.map(i => i.start_date))].sort().reverse()
    const active = level || type || status || date || min > 0 || low || f.merchant || f.category || f.channel
    const reset = () => { setLevel(''); setType(''); setStatus(''); setDate(''); setMin(0); setLow(false); f.clear() }

    const exportCsv = () => {
        if (!USE_MOCK) {
            const u = new URLSearchParams()
            Object.entries({ ...f.params, level, type, status, min_score: min || '' }).forEach(([k, v]) => v && u.set(k, v))
            window.location.href = `/api/export/anomalies.csv?${u}`
            return
        }
        const esc = (v) => `"${String(v).replace(/"/g, '""')}"`
        const rows = [['rank', 'level', 'type', 'title', 'merchants', 'start', 'end', 'impact_dzd', 'status', 'who_acts', 'score'],
        ...shown.map(i => [i.rank, i.level, i.type, i.title, i.merchants.join(' '), i.start_date, i.end_date, i.impact, i.status, i.who_acts, i.score])]
        const blob = new Blob(['\ufeff' + rows.map(r => r.map(esc).join(',')).join('\n')], { type: 'text/csv;charset=utf-8' })
        const a = document.createElement('a')
        a.href = URL.createObjectURL(blob); a.download = 'incidents.csv'; a.click(); URL.revokeObjectURL(a.href)
    }

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[2]}</h2><p>{I.sub}</p></div>
                <button className="ask" onClick={exportCsv}>⬇ {I.export}</button>
            </section>

            <Async q={q} h={520}>{() => <>
                <div className="lvls">{LEVELS.map(k => {
                    const it = lvItems.filter(i => i.level === k), imp = it.reduce((a, i) => a + i.impact, 0)
                    return (
                        <button key={k} className={'lvl' + (level === k ? ' sel' : '')} style={{ '--c': LV[k][0] }} onClick={() => setLevel(l => (l === k ? '' : k))}>
                            <span className="hd2"><span className="ico">{LV[k][1]}</span><b>{lvName(k)}</b></span>
                            <span className="num">{it.length}</span>
                            <small>{t.inc.impact} <b>{money(imp, t)}</b></small>
                            <span className="pbar"><i style={{ width: `${(it.length / (lvItems.length || 1)) * 100}%` }} /></span>
                        </button>)
                })}</div>

                <div className="sts">{STATUSES.map(k => (
                    <button key={k} className={'stc' + (status === k ? ' sel' : '')} onClick={() => setStatus(s => (s === k ? '' : k))}>
                        <span className="ico">{ST[k][1]}</span>
                        <span><b>{stItems.filter(i => i.status === k).length}</b><small>{I.statuses[k]}</small></span>
                    </button>))}</div>

                <section className="card">
                    <div className="hd">
                        <h3>{I.f.title}</h3>
                        <div className="ctl"><span className="cnt">{I.remain(shown.length)}</span>{active && <button className="rst" onClick={reset}>↺ {I.reset}</button>}</div>
                    </div>
                    <div className="fgrid">
                        <label><small>{I.f.level}</small>
                            <select className="fsel" value={level} onChange={e => setLevel(e.target.value)}><option value="">{I.f.allLevels}</option>{LEVELS.map(k => <option key={k} value={k}>{lvName(k)}</option>)}</select></label>
                        <label><small>{I.f.type}</small>
                            <select className="fsel" value={type} onChange={e => setType(e.target.value)}><option value="">{I.f.allTypes}</option>{TYPES.map(k => <option key={k} value={k}>{I.types[k]}</option>)}</select></label>
                        <label><small>{I.f.status}</small>
                            <select className="fsel" value={status} onChange={e => setStatus(e.target.value)}><option value="">{I.f.allStatuses}</option>{STATUSES.map(k => <option key={k} value={k}>{I.statuses[k]}</option>)}</select></label>
                        <label><small>{I.f.merchant}</small>
                            <select className="fsel" value={f.merchant} onChange={e => f.set('merchant', e.target.value)}><option value="">{I.f.allMerchants}</option>{opts.data?.merchants?.map(m => <option key={m}>{m}</option>)}</select></label>
                        <label><small>{I.f.date}</small>
                            <select className="fsel" value={date} onChange={e => setDate(e.target.value)}><option value="">{I.f.anyDate}</option>{dates.map(d => <option key={d} value={d}>{fmtD(d)}</option>)}</select></label>
                    </div>
                    <div className="frow">
                        <span>{I.f.min}</span>
                        <input type="range" min="0" max="1" step="0.01" value={min} onChange={e => setMin(+e.target.value)} />
                        <b>{min.toFixed(2)}</b>
                        <label className="tgl"><input type="checkbox" checked={low} onChange={e => setLow(e.target.checked)} /><i /><span>{I.f.showLow}</span></label>
                    </div>
                </section>

                {shown.length === 0 ? (
                    <section className="card empty"><h3>{I.empty.title}</h3><p className="mu">{I.empty.text}</p><button className="ask" onClick={reset}>{I.empty.clear}</button></section>
                ) : shown.map(i => {
                    const [c, ic] = LV[i.level], sc = ST[i.status][0], isOpen = !!open[i.id]
                    return (
                        <div key={i.id} id={'inc-' + i.id} className={'iw' + (i.id === focus ? ' foc' : '')}>
                            <article className={'irow' + (isOpen ? ' open' : '')} style={{ '--c': c }} onClick={() => nav(`/incidents/${i.id}`)}>
                                <span className="irank">{i.rank}</span>
                                <div className="imid">
                                    <div className="ibadges"><span className="lb">{ic} {lvName(i.level)}</span><span className="tp">{I.types[i.type]}</span></div>
                                    <h4>{i.title}</h4>
                                    <small>{i.ongoing ? t.inc.ongoing : i.start_date === i.end_date ? fmtD(i.start_date) : `${fmtD(i.start_date)} – ${fmtD(i.end_date)}`} &nbsp; {t.inc.impact} <b>{money(i.impact, t)}</b> &nbsp; {t.inc.acts} <b>{i.who_acts}</b></small>
                                    <div className="mchips">{i.merchants.map(m => <span key={m} className="mc">{m}</span>)}</div>
                                </div>
                                <div className="iside">
                                    <span className="sp" style={{ '--s': sc }}>{I.statuses[i.status]}</span>
                                    <button className="mb" aria-expanded={isOpen} onClick={e => { e.stopPropagation(); setOpen(o => ({ ...o, [i.id]: !o[i.id] })) }}>{isOpen ? '▲' : '▼'} {I.members(i.members.length)}</button>
                                </div>
                                {isOpen && (
                                    <div className="mem tw" onClick={e => e.stopPropagation()}><table className="tbl nohv memt">
                                        <thead><tr>{[I.cols.merchant, I.cols.date, t.inc3.measure[i.metric], t.inc3.cols.usual, I.cols.score].map(h => <th key={h} className="ns">{h}</th>)}</tr></thead>
                                        <tbody>{i.members.map(m => (
                                            <tr key={m.id} className="go" tabIndex={0} onClick={() => nav(`/incidents/${m.id}`)} onKeyDown={e => e.key === 'Enter' && nav(`/incidents/${m.id}`)}>
                                                <td>{m.merchant}</td><td>{fmtD(m.date)}</td><td>{val(i.metric, m.observed)}</td><td>{val(i.metric, m.usual)}</td><td>{m.score.toFixed(2)}</td>
                                            </tr>))}</tbody>
                                    </table></div>)}
                            </article>
                        </div>)
                })}
            </>}</Async>
        </div>
    )
}