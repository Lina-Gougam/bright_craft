import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getBackendIncidentList, getBackendIncidentMembers, getHomeFilters } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import { money } from '../lib/format'

const LV = { Critical: ['#ef3340', '●'], High: ['#f58a30', '▲'], Medium: ['#e3b01e', '◆'], Low: ['#8e8e93', '○'] }
const ST = { Active: ['#dc1328', '▲'], Acknowledged: ['#e3a90b', '✓'], Recovering: ['#f2762e', '↗'], Resolved: ['#6b7280', '●'], Dismissed: ['#9ca3af', '✕'] }
const LEVELS = Object.keys(LV), STATUSES = Object.keys(ST)
const TYPES = ['sudden_drop', 'surge', 'rejection_rise', 'interruption', 'atypical', 'gradual_decline']

function IncidentMembers({ incidentId }) {
    const { t, locale } = useLang()
    const I = t.inc2
    const q = useQuery({
        queryKey: ['incident-members', incidentId],
        queryFn: () => getBackendIncidentMembers(incidentId),
    })
    const fmtD = (date) => new Date(date).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })

    return (
        <div className="mem" onClick={(event) => event.stopPropagation()}>
            <Async q={q} h={120}>{(data) => (
                <div className="tw"><table className="tbl nohv memt">
                    <thead><tr>{[I.cols.merchant, I.cols.date, I.cols.type, I.cols.score, I.cols.impact].map((heading) => <th key={heading} className="ns">{heading}</th>)}</tr></thead>
                    <tbody>{data.members.map((member) => (
                        <tr key={member.id}>
                            <td>{member.merchant_id}</td>
                            <td>{fmtD(member.date)}</td>
                            <td>{I.types[member.type]}</td>
                            <td>{member.score.toFixed(2)}</td>
                            <td>{money(member.impact_dzd, t)}</td>
                        </tr>
                    ))}</tbody>
                </table></div>
            )}</Async>
        </div>
    )
}

export default function Incidents() {
    const f = useFilters({ backend: true })
    const { t, locale } = useLang()
    const nav = useNavigate()
    const [sp, setSp] = useSearchParams()
    const focus = sp.get('focus') || '' // incident opened from a chart point (e.g. the Forecast page)
    const I = t.inc2
    // The cards and the dropdowns below share the SAME state, so they always filter together
    const [level, setLevel] = useState('')
    const [type, setType] = useState('')
    const [status, setStatus] = useState('')
    const [date, setDate] = useState('')
    const [min, setMin] = useState(0)
    const [minFilter, setMinFilter] = useState(0)
    const [low, setLow] = useState(false)
    const [open, setOpen] = useState({})
    const opts = useQuery({ queryKey: ['filters', true], queryFn: getHomeFilters })

    const p = {
        ...f.params,
        min_score: minFilter || undefined,
        include_low: true,
    }
    const q = useQuery({ queryKey: ['incidents-all', p], queryFn: () => getBackendIncidentList(p), enabled: f.ready })

    // when arriving with ?focus=i_033: expand that incident and scroll it into view
    useEffect(() => {
        if (!focus || !q.data) return
        setOpen(o => ({ ...o, [focus]: true }))
        const id = setTimeout(() => document.getElementById('inc-' + focus)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 150)
        return () => clearTimeout(id)
    }, [focus, !!q.data]) // eslint-disable-line react-hooks/exhaustive-deps

    const fmtD = (d) => new Date(d).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })
    const lvName = (k) => (k === 'Low' ? I.low : t.level[k])
    // skip = the dimension a card group counts over, so its numbers stay visible while you filter on it
    const pass = (items, skip) => items.filter(i =>
        (!f.merchant || i.merchants.includes(f.merchant)) &&
        (skip === 'level' || !level || i.level === level) &&
        (!type || i.type === type) &&
        (skip === 'status' || !status || i.status === status) &&
        (!date || (i.start_date <= date && date <= i.end_date)) &&
        (skip === 'level' || low || level === 'Low' || i.level !== 'Low' || i.id === focus))

    const all = q.data?.items ?? []
    const shown = pass(all).sort((a, b) => a.rank - b.rank)
    const lvItems = pass(all, 'level'), stItems = pass(all, 'status')
    const dates = [...new Set(all.map(i => i.start_date))].sort().reverse()
    const active = level || type || status || date || min > 0 || low || f.merchant || f.category || f.channel
    const reset = () => {
        setLevel(''); setType(''); setStatus(''); setDate(''); setMin(0); setMinFilter(0); setLow(false)
        const next = new URLSearchParams(sp)
        for (const key of ['merchant', 'category', 'channel']) next.delete(key)
        setSp(next, { replace: true })
    }

    const exportCsv = () => {
        const esc = (v) => `"${String(v).replace(/"/g, '""')}"`
        const rows = [['rank', 'level', 'type', 'merchants', 'start', 'end', 'impact_dzd', 'status', 'who_acts'],
        ...shown.map(i => [i.rank, i.level, i.type, i.merchants.join(' '), i.start_date, i.end_date, i.impact, i.status, i.who_acts])]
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
                        <input type="range" min="0" max="1" step="0.01" value={min}
                            onChange={e => setMin(+e.target.value)}
                            onPointerUp={e => setMinFilter(+e.currentTarget.value)}
                            onKeyUp={e => setMinFilter(+e.currentTarget.value)}
                            onBlur={e => setMinFilter(+e.currentTarget.value)} />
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
                                    <div className="ibadges"><span className="lb">{ic} {lvName(i.level)}</span></div>
                                    <h4>{i.title || I.types[i.type]}</h4>
                                    <small>{i.ongoing ? t.inc.ongoing : i.start_date === i.end_date ? fmtD(i.start_date) : `${fmtD(i.start_date)} – ${fmtD(i.end_date)}`} &nbsp; {t.inc.impact} <b>{money(i.impact, t)}</b> &nbsp; {t.inc.acts} <b>{i.who_acts}</b></small>
                                    <div className="mchips">{i.merchants.map(m => <span key={m} className="mc">{m}</span>)}</div>
                                </div>
                                <div className="iside">
                                    <span className="sp" style={{ '--s': sc }}>{I.statuses[i.status]}</span>
                                    <button className="mb" aria-expanded={isOpen} onClick={e => { e.stopPropagation(); setOpen(o => ({ ...o, [i.id]: !o[i.id] })) }}>{isOpen ? '▲' : '▼'} {I.members(i.member_count)}</button>
                                </div>
                                {isOpen && <IncidentMembers incidentId={i.id} />}
                            </article>
                        </div>)
                })}
            </>}</Async>
        </div>
    )
}