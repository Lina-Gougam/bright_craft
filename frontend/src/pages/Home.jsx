import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { getHomeForecast, getHomeHourly, getHomeIncidents, getHomeMerchants, getHomeSummary } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import { ForecastChart, pulseInfo, Radar } from '../components/Charts'
import Async from '../components/Async'
import Kpi from '../components/Kpi'
import HomeClusters from '../components/HomeClusters'
import { money, mStatus } from '../lib/format'

const bold = (s) => s.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x))
const pad = (h) => String(h).padStart(2, '0')
const LRM = '\u200E'
const number = (value, locale, options) => Number(value).toLocaleString(locale, options)

const LV = { Critical: ['#e11d2e', '●'], High: ['#f2762e', '▲'], Medium: ['#e3a90b', '◆'], Low: ['#8b8b8b', '▽'] }

function summaryBody(summary, t, locale) {
  if (!summary.date) return t.homeSummary.noData
  const date = new Date(`${summary.date}T12:00:00`).toLocaleDateString(locale, {
    weekday: 'long',
    day: 'numeric',
    month: 'short',
  })
  const health = summary.network_health.value == null ? '—' : number(summary.network_health.value, locale, { minimumFractionDigits: 1, maximumFractionDigits: 1 })
  const delta = summary.network_health.delta
  const deltaLabel = delta == null ? null : number(Math.abs(delta), locale, { maximumFractionDigits: 1 })
  return [
    t.homeSummary.active(date, summary.active_incidents.value, summary.active_incidents.critical),
    t.homeSummary.money(money(summary.money_at_risk.value, t)),
    t.homeSummary.health(health, delta, deltaLabel),
  ].join(' ')
}

const incidentTitle = (incident, t) => {
  const subject = incident.merchants?.join(', ') || incident.shared_factor || ''
  const type = t.inc2.types[incident.type] || incident.type
  return subject ? `${subject}: ${type}` : type
}

export default function Home() {
  const f = useFilters({ backend: true })
  const { t, locale } = useLang()
  const on = { enabled: f.ready }
  const incidentFilters = { from: f.from, to: f.to, merchant: f.merchant || undefined }
  const hourlyFilters = {
    date: f.asOf,
    merchant: f.merchant || undefined,
    category: f.category || undefined,
    channel: f.channel || undefined,
  }
  const summary = useQuery({
    queryKey: ['home-summary', f.asOf],
    queryFn: () => getHomeSummary(f.asOf),
    ...on,
  })
  const incidents = useQuery({
    queryKey: ['home-incidents', incidentFilters],
    queryFn: () => getHomeIncidents(incidentFilters),
    ...on,
  })
  const hourly = useQuery({
    queryKey: ['home-hourly', hourlyFilters],
    queryFn: () => getHomeHourly(hourlyFilters),
    ...on,
  })
  const forecast = useQuery({ queryKey: ['home-forecast'], queryFn: getHomeForecast, ...on })
  const merchants = useQuery({
    queryKey: ['home-merchants', f.merchant, f.category],
    queryFn: () => getHomeMerchants({ merchant: f.merchant || undefined, category: f.category || undefined }),
    ...on,
  })
  const categoryFilters = {
    from: f.from,
    to: f.to,
    merchant: f.merchant || undefined,
    category: f.category || undefined,
    channel: f.channel || undefined,
  }

  return (
    <div className="page">
      {f.health.isError && <div className="err">{t.error} <button onClick={() => f.health.refetch()}>{t.retry}</button></div>}
      <Async q={summary} h={110}>{s => (
        <section className="banner">
          <div><h2>{t.title}</h2><p>{bold(summaryBody(s, t, locale))}</p></div>
          {s.status && <span className="chip">{s.status === 'Stable' ? '●' : s.status === 'Watch' ? '◆' : '▲'} {t.status[s.status]}</span>}
        </section>)}</Async>

      <div className="kpis">
        <Async q={summary} h={130}>{s => <>
          <Kpi
            label={t.kpi.health}
            big={s.network_health.value == null ? '—' : number(s.network_health.value, locale, { maximumFractionDigits: 1 })}
            sub={Number.isFinite(s.network_health.delta) ? `${s.network_health.delta < 0 ? '▼' : '▲'} ${t.pts(number(Math.abs(s.network_health.delta), locale, { maximumFractionDigits: 1 }))}` : t.homeSummary.noComparison}
            v={s.network_health.spark}
          />
          <Kpi label={t.kpi.incidents} big={String(s.active_incidents.value)} sub={t.critical(s.active_incidents.critical)} v={s.active_incidents.spark} />
          <Kpi
            label={t.kpi.money}
            big={money(s.money_at_risk.value, t)}
            sub={Number.isFinite(s.money_at_risk.delta) ? `${s.money_at_risk.delta >= 0 ? '▲' : '▼'} ${t.moneySub(Math.abs(s.money_at_risk.delta))}` : t.homeSummary.noComparison}
            v={s.money_at_risk.spark}
          />
          <Kpi
            label={t.kpi.txn}
            big={Number.isFinite(s.txn_vs_usual.value) ? `${LRM}${s.txn_vs_usual.value < 0 ? '−' : '+'}${t.pct(number(Math.abs(s.txn_vs_usual.value), locale, { maximumFractionDigits: 2 }))}` : '—'}
            sub={Number.isFinite(s.txn_vs_usual.value) ? (s.txn_vs_usual.value < 0 ? t.kpi.below : t.kpi.above) : t.homeSummary.noComparison}
            v={s.txn_vs_usual.spark}
          />
        </>}</Async>
      </div>

      <div className="grid a">
        <section className="card">
          <h3>{t.pulse.title}</h3>
          <p className="mu">{t.pulse.hint}</p>
          <Link to="/overview" className="lnk">{t.pulse.open}</Link>
          <Async q={hourly} h={420}>{h => {
            const info = pulseInfo(h.points, h.expected_band), r = info.run
            return <>
              <Radar points={h.points} band={h.expected_band} health={summary.data?.network_health.value ?? '—'} delta={summary.data?.network_health.delta ?? null} />
              <div className="legend">
                {h.expected_band.length > 0 && <span><i className="bd" />{t.pulse.normal}</span>}
                <span><i className="td" />{t.pulse.today}</span>
                {h.expected_band.length > 0 ? <span><i className="un" />{t.pulse.unusual}</span> : <span className="mu">{t.pulse.bandUnavailable}</span>}
              </div>
              {h.expected_band.length > 0 && <div className="how"><b>{t.pulse.how}</b> {t.pulse.howText}
                {r.length > 0 && <> {t.pulse.between(`${pad(r[0].h)}:00`, `${pad(r[r.length - 1].h)}:00`, info.pct)}</>}</div>}
            </>
          }}</Async>
        </section>
        <section className="hm-side">
          <div className="hd"><h3 className="big">{t.inc.title}</h3><Link to="/incidents" className="lnk">{t.inc.all}</Link></div>
          <Async q={incidents} h={300}>{d => <>{d.items.map(i => (
            <Link key={i.id} to={`/incidents/${i.id}`} className="inc" style={{ borderInlineStartColor: LV[i.level][0] }}>
              <span className="rank" style={{ color: LV[i.level][0] }}>{i.rank}</span>
              <div>
                <span className="lv" style={{ color: LV[i.level][0], borderColor: LV[i.level][0] }}>{LV[i.level][1]} {t.level[i.level]}</span>
                <h4>{incidentTitle(i, t)}</h4>
                <small>{t.inc.impact} <b>{money(i.impact, t)}</b> &nbsp; {i.ongoing ? t.inc.ongoing : `${t.inc.since} ${new Date(i.start_date).toLocaleDateString(locale, { day: 'numeric', month: 'short' })}`} &nbsp; {t.inc.acts} <b>{i.who_acts}</b></small>
              </div>
            </Link>))}</>}</Async>
          <HomeClusters params={categoryFilters} enabled={f.ready} />
        </section>
      </div>

      <div className="grid b">
        <section className="card">
          <div className="hd"><h3>{t.fc.title}</h3><Link to="/forecast" className="lnk">{t.fc.link}</Link></div>
          <p className="mu">{t.fc.hint}</p>
          <Async q={forecast} h={170}>{d => <>
            {d.yhat.length ? <>
              <ForecastChart f={d} />
              {d.alerts[0] && <p className="warn">▼ {t.fc.alerts[d.alerts[0].type]?.(new Date(`${d.alerts[0].date}T12:00:00`).toLocaleDateString(locale, { weekday: 'long' }))}</p>}
            </> : <p className="mu">{t.fc.empty}</p>}</>}</Async>
        </section>
        <section className="card">
          <div className="hd"><h3>{t.mh.title}</h3><Link to="/merchants" className="lnk">{t.mh.all}</Link></div>
          <p className="mu">{t.mh.hint}</p>
          <Async q={merchants} h={200}>{d => (
            <div className="tiles">{[...d.items].sort((a, b) => (a.health ?? Infinity) - (b.health ?? Infinity)).map(m => {
              const [k, c, ic] = Number.isFinite(m.health) ? mStatus(m) : ['Risk', '#8b8b8b', '—']; return (
                <Link key={m.id} to={`/merchants/${m.id}`} className="tile" style={{ borderBottomColor: c }}>
                  <b style={{ color: c }}>{Number.isFinite(m.health) ? m.health : '—'}</b><small>{m.id} · {t.cat[m.category] ?? m.category}</small><em style={{ color: c }}>{ic} {t.mStatus[k]}</em>
                </Link>)
            })}</div>)}</Async>
        </section>
      </div>
    </div>
  )
}