import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { getForecast, getHourly, getIncidents, getMerchants, getSummary } from '../api/home'
import { useFilters } from '../hooks/useFilters'
import { useLang } from '../i18n/LanguageContext'
import { ForecastChart, pulseInfo, Radar, Spark } from '../components/Charts'

const money = (n, t) => {
  const u = t.units, f = (x, d) => (d ? x.toFixed(d) : String(Math.round(x))).replace('.', t.dec)
  return n >= 1e6 ? `${f(n / 1e6, 1)}${u.M} ${u.cur}` : n >= 1e3 ? `${f(n / 1e3)}${u.K} ${u.cur}` : `${n} ${u.cur}`
}
const bold = (s) => s.split(/\*\*(.+?)\*\*/g).map((x, i) => (i % 2 ? <b key={i}>{x}</b> : x))
const pad = (h) => String(h).padStart(2, '0')
const LRM = '\u200E'

function Async({ q, h = 120, children }) {
  const { t } = useLang()
  if (q.isLoading || (q.fetchStatus === 'idle' && !q.data && !q.isError)) return <div className="skel" style={{ height: h }} />
  if (q.isError || !q.data) return <div className="err">{t.error} <button onClick={() => q.refetch()}>{t.retry}</button></div>
  return <>{children(q.data)}</>
}

const LV = { Critical: ['#e11d2e', '●'], High: ['#f2762e', '▲'], Medium: ['#e3a90b', '◆'], Low: ['#8b8b8b', '▽'] }
const mStatus = (m) => m.health >= 80 ? ['Healthy', 'var(--tx)', '●'] : m.health >= 50 ? ['Watch', '#e3a90b', '◆'] : ['Risk', '#e11d2e', '▲']

const Kpi = ({ label, big, sub, v }) => (
  <div className="card kpi"><small>{label}</small><b>{big}</b><span>{sub}</span><Spark v={v} /></div>
)

export default function Home() {
  const f = useFilters()
  const { t, lang, locale } = useLang()
  const p = { ...f.params, lang }, on = { enabled: f.ready }
  const summary = useQuery({ queryKey: ['summary', p], queryFn: () => getSummary(p), ...on })
  const incidents = useQuery({ queryKey: ['incidents3', p], queryFn: () => getIncidents(p), ...on })
  const hourly = useQuery({ queryKey: ['hourly', f.asOf], queryFn: () => getHourly({ from: f.asOf, to: f.asOf }), ...on })
  const forecast = useQuery({ queryKey: ['forecast-net', lang], queryFn: () => getForecast({ lang }) })
  const merchants = useQuery({ queryKey: ['merchants'], queryFn: getMerchants })

  return (
    <div className="page">
      <Async q={summary} h={110}>{s => (
        <section className="banner">
          <div><h2>{s.title}</h2><p>{bold(s.body)}</p></div>
          <span className="chip">{s.status === 'Stable' ? '●' : s.status === 'Watch' ? '◆' : '▲'} {t.status[s.status]}</span>
        </section>)}</Async>

      <div className="kpis">
        <Async q={summary} h={130}>{s => <>
          <Kpi label={t.kpi.health} big={String(s.network_health.value)} sub={`${s.network_health.delta < 0 ? '▼' : '▲'} ${t.pts(Math.abs(s.network_health.delta))}`} v={s.network_health.spark} />
          <Kpi label={t.kpi.incidents} big={String(s.active_incidents.value)} sub={t.critical(s.active_incidents.critical)} v={s.active_incidents.spark} />
          <Kpi label={t.kpi.money} big={money(s.money_at_risk.value, t)} sub={`${s.money_at_risk.delta >= 0 ? '▲' : '▼'} ${t.moneySub(Math.abs(s.money_at_risk.delta))}`} v={s.money_at_risk.spark} />
          <Kpi label={t.kpi.txn} big={`${LRM}${s.txn_vs_usual.value < 0 ? '−' : '+'}${t.pct(Math.abs(s.txn_vs_usual.value))}`} sub={s.txn_vs_usual.value < 0 ? t.kpi.below : t.kpi.above} v={s.txn_vs_usual.spark} />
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
              <Radar points={h.points} band={h.expected_band} health={summary.data?.network_health.value ?? 0} delta={summary.data?.network_health.delta ?? 0} />
              <div className="legend"><span><i className="bd" />{t.pulse.normal}</span><span><i className="td" />{t.pulse.today}</span><span><i className="un" />{t.pulse.unusual}</span></div>
              <div className="how"><b>{t.pulse.how}</b> {t.pulse.howText}
                {r.length > 0 && <> {t.pulse.between(`${pad(r[0].h)}:00`, `${pad(r[r.length - 1].h)}:00`, info.pct)}</>}</div>
            </>
          }}</Async>
        </section>
        <section>
          <div className="hd"><h3 className="big">{t.inc.title}</h3><Link to="/incidents" className="lnk">{t.inc.all}</Link></div>
          <Async q={incidents} h={300}>{d => <>{d.items.map(i => (
            <Link key={i.id} to={`/incidents/${i.id}`} className="inc" style={{ borderInlineStartColor: LV[i.level][0] }}>
              <span className="rank" style={{ color: LV[i.level][0] }}>{i.rank}</span>
              <div>
                <span className="lv" style={{ color: LV[i.level][0], borderColor: LV[i.level][0] }}>{LV[i.level][1]} {t.level[i.level]}</span>
                <h4>{i.title}</h4>
                <small>{t.inc.impact} <b>{money(i.impact, t)}</b> &nbsp; {i.ongoing ? t.inc.ongoing : `${t.inc.since} ${new Date(i.start_date).toLocaleDateString(locale, { day: 'numeric', month: 'short' })}`} &nbsp; {t.inc.acts} <b>{i.who_acts}</b></small>
              </div>
            </Link>))}</>}</Async>
        </section>
      </div>

      <div className="grid b">
        <section className="card">
          <div className="hd"><h3>{t.fc.title}</h3><Link to="/forecast" className="lnk">{t.fc.link}</Link></div>
          <p className="mu">{t.fc.hint}</p>
          <Async q={forecast} h={170}>{d => <>
            <ForecastChart f={d} />
            {d.alerts[0] && <p className="warn">▼ {d.alerts[0].text}</p>}</>}</Async>
        </section>
        <section className="card">
          <div className="hd"><h3>{t.mh.title}</h3><Link to="/merchants" className="lnk">{t.mh.all}</Link></div>
          <p className="mu">{t.mh.hint}</p>
          <Async q={merchants} h={200}>{d => (
            <div className="tiles">{[...d.items].sort((a, b) => a.health - b.health).map(m => {
              const [k, c, ic] = mStatus(m); return (
                <Link key={m.id} to={`/merchants/${m.id}`} className="tile" style={{ borderBottomColor: c }}>
                  <b style={{ color: c }}>{m.health}</b><small>{m.id} · {t.cat[m.category] ?? m.category}</small><em style={{ color: c }}>{ic} {t.mStatus[k]}</em>
                </Link>)
            })}</div>)}</Async>
        </section>
      </div>
    </div>
  )
}