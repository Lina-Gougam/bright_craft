import { useQuery } from '@tanstack/react-query'
import { getEvaluation, USE_MOCK } from '../api/home'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import PrCurve from '../components/PrCurve'

const LRM = '\u200E'

export default function Evaluation() {
    const { t, lang, locale } = useLang()
    const E = t.ev
    const q = useQuery({ queryKey: ['evaluation', lang], queryFn: () => getEvaluation(lang), placeholderData: (prev) => prev })

    const f2 = (v) => v.toFixed(2).replace('.', t.dec)
    const pct = (v) => LRM + t.pct(String(+(v * 100).toFixed(1)).replace('.', t.dec))

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[7]}</h2><p>{E.sub}</p></div>
                <span className="achip">{E.chip}</span>
            </section>

            <Async q={q} h={640}>{(d) => {
                const M = d.metrics, C = d.comparison, H = d.thresholds
                const kpis = [[E.precision, f2(M.precision)], [E.recall, f2(M.recall)], [E.f1, f2(M.f1)], [E.fpr, pct(M.false_positive_rate)]]
                const rows = [
                    [E.detection, f2(H.detection)],
                    [t.level.Critical, E.critical(f2(H.critical.score), H.critical.top_impact_pct)],
                    [t.level.High, E.score(f2(H.high))],
                    [t.level.Medium, E.score(f2(H.medium))],
                    [E.low, `${f2(H.low[0])} – ${f2(H.low[1])}`],
                    [E.review, E.minutes(H.review_minutes)],
                    [E.cost, `${H.analyst_cost_per_minute} ${t.units.cur}`],
                ]
                return <>
                    <div className="kpis">
                        {kpis.map(([label, value]) => (
                            <div key={label} className="card kpi tk"><small>{label}</small><b>{value}</b><span>{E.sample}</span></div>))}
                    </div>

                    <div className="evgrid">
                        <section className="card">
                            <h3>{E.dqTitle}</h3>
                            <p className="mu">{E.dqHint}</p>
                            <div className="tw"><table className="tbl evt evkv"><tbody>
                                {Object.keys(E.dq).map((k) => (
                                    <tr key={k}><td>{E.dq[k]}</td><td>{d.quality[k].toLocaleString(locale)}</td></tr>))}
                            </tbody></table></div>
                        </section>
                        <section className="card">
                            <h3>{E.prTitle}</h3>
                            <p className="mu">{E.prHint}</p>
                            <PrCurve data={d.pr_curve} />
                        </section>
                    </div>

                    <section className="card">
                        <h3>{E.cmpTitle}</h3>
                        <div className="tw"><table className="tbl evt evcmp">
                            <thead><tr><th className="ns" /><th className="ns">{E.chosen}: {C.chosen.name}</th><th className="ns">{E.rejected}: {C.rejected.name}</th></tr></thead>
                            <tbody>
                                <tr><td>{E.prauc}</td><td><b>{f2(C.chosen.pr_auc)}</b></td><td>{f2(C.rejected.pr_auc)}</td></tr>
                                <tr><td>{E.episode}</td><td><b>{f2(C.chosen.episode_precision)}</b></td><td>{f2(C.rejected.episode_precision)}</td></tr>
                            </tbody>
                        </table></div>
                        <p className="how evwhy">{E.why} {E.whyText}</p>
                    </section>

                    <div className="evgrid">
                        <section className="card">
                            <h3>{E.thTitle}</h3>
                            <p className="mu">{E.thHint}</p>
                            <div className="tw"><table className="tbl evt evkv"><tbody>
                                {rows.map(([label, value]) => <tr key={label}><td>{label}</td><td><bdi>{value}</bdi></td></tr>)}
                            </tbody></table></div>
                        </section>
                        <section className="card">
                            <h3>{E.blindTitle}</h3>
                            <ul className="evbl">{E.blind.map((x) => <li key={x}>{x}</li>)}</ul>
                        </section>
                    </div>

                    <section className="card">
                        <h3>{E.btTitle}</h3>
                        <p className="mu">{E.btHint}</p>
                        <div className="tw"><table className="tbl evt evkv"><tbody>
                            <tr><td>{E.mape}</td><td>{pct(d.backtest.mape)}</td></tr>
                            <tr><td>{E.coverage}</td><td>{pct(d.backtest.coverage)}</td></tr>
                        </tbody></table></div>
                    </section>
                </>
            }}</Async>

            {USE_MOCK && <p className="txnote">{t.tx.note}</p>}
        </div>
    )
}