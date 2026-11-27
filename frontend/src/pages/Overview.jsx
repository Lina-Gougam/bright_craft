import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { getBreakdown, getFilters, getKpis, getMerchants, getTrend } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import Kpi from '../components/Kpi'
import TrendChart from '../components/TrendChart'
import { Mini } from '../components/Charts'
import { money, mStatus } from '../lib/format'

const LRM = '\u200E'
const COLS = [['merchant', 'id'], ['category', 'category'], ['trend', null], ['health', 'health'], ['anomalies', 'active_anomalies']]

export default function Overview() {
    const f = useFilters()
    const { t, lang, locale } = useLang()
    const [metric, setMetric] = useState('count')
    const [gran, setGran] = useState('day')
    const [picked, setPicked] = useState('')
    const [sort, setSort] = useState({ key: 'health', dir: 1 })
    const opts = useQuery({ queryKey: ['filters'], queryFn: getFilters })

    const day = picked || f.asOf
    const dMin = opts.data?.date_min, dMax = opts.data?.date_max || f.asOf
    const shift = (d) => {
        const n = new Date(new Date(day).getTime() + d * 864e5).toISOString().slice(0, 10)
        if ((dMin && n < dMin) || (dMax && n > dMax)) return
        setPicked(n)
    }
    const toggle = (key, val) => f.set(key, f[key] === val ? '' : val)
    const pct = (v) => String(+(v * 100).toFixed(1)).replace('.', t.dec)
    const on = { enabled: f.ready }

    const kp = { ...f.params, from: f.asOf, to: f.asOf } // KPI cards are "today"
    const kpis = useQuery({ queryKey: ['kpis', kp], queryFn: () => getKpis(kp), ...on })
    const tp = gran === 'hour' ? { ...f.params, from: day, to: day } : f.params
    const trend = useQuery({ queryKey: ['trend', tp, metric, gran], queryFn: () => getTrend({ ...tp, metric, granularity: gran }), enabled: f.ready && !!day })
    const byCh = useQuery({ queryKey: ['bd-ch', f.params], queryFn: () => getBreakdown({ ...f.params, by: 'channel' }), ...on })
    const byCat = useQuery({ queryKey: ['bd-cat', f.params], queryFn: () => getBreakdown({ ...f.params, by: 'category' }), ...on })
    const fm = { category: f.params.category, channel: f.params.channel, merchant: f.params.merchant }
    const mer = useQuery({ queryKey: ['merchants', fm], queryFn: () => getMerchants(fm) })
    const ids = mer.data ? new Set(mer.data.items.map(i => i.id)) : null
    const heat = useQuery({ queryKey: ['bd-heat', f.params], queryFn: () => getBreakdown({ ...f.params, by: 'merchant_day' }), ...on })

    return (
        <div className="page">
            <section className="banner"><div><h2>{t.nav[1]}</h2><p>{t.ov.sub}</p></div></section>


            <div className="kpis three">
                <Async q={kpis} h={130}>{k => <>
                    <Kpi label={t.ov.tx} big={k.count.value.toLocaleString(locale)} sub={t.ov.vs(k.count.vs_usual)} v={k.count.spark} />
                    <Kpi label={t.ov.amt} big={money(k.amount.value, t)} sub={t.ov.vs(k.amount.vs_usual)} v={k.amount.spark} />
                    <Kpi label={t.ov.rej} big={`${LRM}${t.pct(pct(k.rejection_rate.value))}`} sub={t.ov.vsPts(k.rejection_rate.vs_usual)} v={k.rejection_rate.spark} />
                </>}</Async>
            </div>

            <section className="card">
                <div className="hd tr-hd">
                    <div><h3>{t.ov.trend.title}</h3><p className="mu">{t.ov.trend.hint}</p></div>
                    <div className="ctl">
                        <div className="seg">{['count', 'amount', 'rate'].map(m => <button key={m} className={m === metric ? 'on' : ''} onClick={() => setMetric(m)}>{t.ov.trend[m]}</button>)}</div>
                        <div className="seg">{['day', 'hour'].map(g => <button key={g} className={g === gran ? 'on' : ''} onClick={() => setGran(g)}>{t.ov.trend[g]}</button>)}</div>
                        {gran === 'hour' && (
                            <div className="pill daypick">
                                <button onClick={() => shift(-1)} disabled={!!dMin && day <= dMin} aria-label={t.ov.trend.prev}>{lang === 'ar' ? '›' : '‹'}</button>
                                <span>🗓</span>
                                <input type="date" value={day || ''} min={dMin} max={dMax} aria-label={t.ov.trend.pick} onChange={e => e.target.value && setPicked(e.target.value)} />
                                <button onClick={() => shift(1)} disabled={!!dMax && day >= dMax} aria-label={t.ov.trend.next}>{lang === 'ar' ? '‹' : '›'}</button>
                            </div>)}
                    </div>
                </div>
                <Async q={trend} h={400}>{d => <TrendChart data={d} metric={metric} gran={gran} />}</Async>
            </section>

            <div className="grid two">
                <section className="card">
                    <h3>{t.ov.channel.title}</h3><p className="mu">{t.ov.channel.hint}</p>
                    <Async q={byCh} h={150}>{d => {
                        const its = d.items.filter(i => !f.channel || i.key === f.channel); const mx = Math.max(...its.map(i => i.count), 1); return <>
                            {its.map(i => (
                                <button key={i.key} className={'brow ch' + (f.channel === i.key ? ' sel' : '')} onClick={() => toggle('channel', i.key)}>
                                    <span className="bl">{t.chan[i.key] ?? i.key}</span>
                                    <span className="btrack"><span className="bfill" style={{ width: `${(i.count / mx) * 100}%` }}>
                                        <i className="s" style={{ flex: i.success }} /><i className="r" style={{ flex: i.rejected }} /><i className="c" style={{ flex: i.cancelled }} />
                                    </span></span>
                                    <b>{i.count.toLocaleString(locale)}</b>
                                </button>))}
                            <div className="legend lg2"><span><i className="ls" />{t.ov.channel.success}</span><span><i className="lr" />{t.ov.channel.rejected}</span><span><i className="lc" />{t.ov.channel.cancelled}</span></div>
                        </>
                    }}</Async>
                </section>
                <section className="card">
                    <h3>{t.ov.category.title}</h3><p className="mu">{t.ov.category.hint}</p>
                    <Async q={byCat} h={150}>{d => {
                        const its = d.items.filter(i => !f.category || i.key === f.category); const mx = Math.max(...its.map(i => i.amount), 1); return its.map(i => (
                            <button key={i.key} className={'brow cat' + (f.category === i.key ? ' sel' : '')} onClick={() => toggle('category', i.key)}>
                                <span className="bl">{t.cat[i.key] ?? i.key}</span>
                                <span className="btrack"><span className="bfill one" style={{ width: `${(i.amount / mx) * 100}%` }} /></span>
                                <b>{money(i.amount, t)}</b>
                            </button>))
                    }}</Async>
                </section>
            </div>

            <section className="card">
                <h3>{t.ov.merchants.title}</h3><p className="mu">{t.ov.merchants.hint}</p>
                <Async q={mer} h={300}>{d => {
                    const rows = d.items.filter(m => (!f.category || m.category === f.category) && (!f.merchant || m.id === f.merchant)).sort((a, b) => {
                        const k = COLS.find(c => c[0] === sort.key)[1]
                        return (typeof a[k] === 'number' ? a[k] - b[k] : String(a[k]).localeCompare(String(b[k]))) * sort.dir
                    })
                    return (
                        <div className="tw"><table className="tbl">
                            <thead><tr>{COLS.map(([c, k]) => (
                                <th key={c} className={k ? '' : 'ns'} onClick={() => k && setSort(s => ({ key: c, dir: s.key === c ? -s.dir : 1 }))}>
                                    {t.ov.merchants[c]}{sort.key === c ? (sort.dir > 0 ? ' ▲' : ' ▼') : ''}
                                </th>))}</tr></thead>
                            <tbody>{rows.map(m => {
                                const [k, c, ic] = mStatus(m); return (
                                    <tr key={m.id} className={f.merchant === m.id ? 'sel' : ''} onClick={() => toggle('merchant', m.id)}>
                                        <td>{m.id}</td><td>{t.cat[m.category] ?? m.category}</td><td><Mini v={m.spark} /></td>
                                        <td><span style={{ color: c }}><b>{m.health}</b> {ic} {t.mStatus[k]}</span></td><td>{m.active_anomalies}</td>
                                    </tr>)
                            })}</tbody>
                        </table></div>)
                }}</Async>
            </section>

            <section className="card">
                <h3>{t.ov.heat.title}</h3><p className="mu">{t.ov.heat.hint}</p>
                <Async q={heat} h={300}>{d => (
                    <div className="heat" style={{ '--cols': d.days.length }}>
                        {d.merchants.map((m, r) => (ids && !ids.has(m) ? null : (
                            <div key={m} className={'hrow' + (f.merchant === m ? ' sel' : '')}><span className="hl">{m}</span>
                                <div className="hcells">{d.cells[r].map((v, c) => <i key={c} className="hc" style={{ '--v': `${Math.round(v * 100)}%` }} title={`${m} · ${new Date(d.days[c]).toLocaleDateString(locale, { day: 'numeric', month: 'short', timeZone: 'UTC' })} · ${v.toFixed(2)}`} />)}</div>
                            </div>)))}
                        <div className="hrow"><span className="hl" /><div className="hcells hx">{d.days.map((x, c) => <span key={c}>{new Date(x).getUTCDate()}</span>)}</div></div>
                    </div>)}</Async>
            </section>
        </div>
    )
}