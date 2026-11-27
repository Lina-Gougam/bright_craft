import { useQuery } from '@tanstack/react-query'
import { getBackendEvaluation } from '../api/home'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import PrCurve from '../components/PrCurve'

const LRM = '\u200E'

function adaptEvaluation(data) {
    const table = data.metrics?.tables?.model_validation
    const columns = table?.columns ?? []
    const models = (table?.rows ?? []).map((values) =>
        Object.fromEntries(columns.map((column, index) => [column, values[index]])))
    const primary = models.find((model) => model.model === 'ocsvm') ?? models[0]
    const qualityCards = data.quality?.cards ?? []
    const rowsAffected = (ruleId) => qualityCards.find((card) => card.rule_id === ruleId)?.rows_affected ?? null
    const ratio = (numerator, denominator) => (
        Number.isFinite(numerator) && Number.isFinite(denominator) && denominator > 0
            ? numerator / denominator
            : null
    )
    const threshold = data.config?.threshold
    const bands = data.config?.bands ?? {}
    const costs = data.config?.costs ?? {}
    const margin = bands.low_watch_margin

    return {
        metrics: {
            precision: ratio(primary?.found, primary?.found + primary?.false_alarms),
            recall: ratio(primary?.found, primary?.anomalies),
            f1: primary?.test1_F1 ?? null,
            f1_model: primary?.model ?? null,
            false_positive_rate: ratio(primary?.false_alarms, primary?.normal_days),
        },
        quality: {
            duplicates_removed: rowsAffected('CLN-09'),
            missing_merchant_or_date: null,
            invalid_dates: null,
            missing_amounts: rowsAffected('CLN-02'),
            negative_amounts: rowsAffected('CLN-03'),
            zero_amounts: rowsAffected('CLN-04'),
        },
        pr_curve: data.pr_curve,
        comparison: {
            models: models.map((model) => ({
                name: model.model,
                train_f1: model.train_F1,
                test1_f1: model.test1_F1,
                test2_worst: model.test2_worst,
                average_precision: model.average_precision,
                test2_f1: model.test2_F1,
                found: model.found,
                anomalies: model.anomalies,
                false_alarms: model.false_alarms,
            })),
            episode_precision: null,
            note: data.metrics?.note,
        },
        thresholds: {
            detection: threshold,
            critical: bands.critical_score == null || bands.critical_impact_top_pct == null
                ? null
                : { score: bands.critical_score, top_impact_pct: bands.critical_impact_top_pct },
            high: bands.high_score ?? null,
            medium: null,
            low: threshold == null || margin == null ? null : [Math.max(0, threshold - margin), threshold],
            review_minutes: costs.review_minutes_per_alert ?? null,
            analyst_cost_per_minute: costs.analyst_cost_per_minute ?? null,
        },
        blind_spots: data.blind_spots?.items ?? [],
        backtest: { mape: null, coverage: null },
    }
}

export default function Evaluation() {
    const { t, locale } = useLang()
    const E = t.ev
    const q = useQuery({
        queryKey: ['evaluation-backend'],
        queryFn: async () => adaptEvaluation(await getBackendEvaluation()),
        placeholderData: (prev) => prev,
    })

    const f2 = (value) => value == null ? E.notAvailable : value.toFixed(2).replace('.', t.dec)
    const pct = (value) => value == null
        ? E.notAvailable
        : LRM + t.pct(String(+(value * 100).toFixed(1)).replace('.', t.dec))

    return (
        <div className="page">
            <section className="banner">
                <div><h2>{t.nav[7]}</h2><p>{E.sub}</p></div>
                <span className="achip">{E.chip}</span>
            </section>

            <Async q={q} h={640}>{(d) => {
                const M = d.metrics, C = d.comparison, H = d.thresholds
                const kpis = [
                    [E.precision, f2(M.precision), E.notAvailable],
                    [E.recall, f2(M.recall), E.notAvailable],
                    [E.f1, f2(M.f1), M.f1_model ? E.modelTest1F1(M.f1_model) : E.notAvailable],
                    [E.fpr, pct(M.false_positive_rate), E.notAvailable],
                ]
                const rows = [
                    [E.detection, f2(H.detection)],
                    [t.level.Critical, H.critical ? E.critical(f2(H.critical.score), H.critical.top_impact_pct) : E.notAvailable],
                    [t.level.High, H.high == null ? E.notAvailable : E.score(f2(H.high))],
                    [t.level.Medium, H.medium == null ? E.notAvailable : E.score(f2(H.medium))],
                    [E.low, H.low ? `${f2(H.low[0])} – ${f2(H.low[1])}` : E.notAvailable],
                    [E.review, H.review_minutes == null ? E.notAvailable : E.minutes(H.review_minutes)],
                    [E.cost, H.analyst_cost_per_minute == null ? E.notAvailable : `${H.analyst_cost_per_minute} ${t.units.cur}`],
                ]
                const first = C.models[0] ?? {}
                const second = C.models[1] ?? {}
                const count = (value) => value == null ? E.notAvailable : value.toLocaleString(locale)
                const comparisonRows = [
                    [E.trainF1, f2(first.train_f1), f2(second.train_f1)],
                    [E.test1F1, f2(first.test1_f1), f2(second.test1_f1)],
                    [E.test2F1, f2(first.test2_f1), f2(second.test2_f1)],
                    [E.worstTest2F1, f2(first.test2_worst), f2(second.test2_worst)],
                    [E.averagePrecision, f2(first.average_precision), f2(second.average_precision)],
                    [E.detectedAnomalies, `${count(first.found)} / ${count(first.anomalies)}`, `${count(second.found)} / ${count(second.anomalies)}`],
                    [E.falseAlarms, count(first.false_alarms), count(second.false_alarms)],
                    [E.episodePrecision, f2(C.episode_precision), f2(C.episode_precision)],
                ]
                return <>
                    <div className="kpis">
                        {kpis.map(([label, value, note]) => (
                            <div key={label} className="card kpi tk"><small>{label}</small><b>{value}</b><span>{note}</span></div>))}
                    </div>

                    <div className="evgrid">
                        <section className="card">
                            <h3>{E.dqTitle}</h3>
                            <p className="mu">{E.dqHint}</p>
                            <div className="tw"><table className="tbl evt evkv"><tbody>
                                {Object.keys(E.dq).map((key) => (
                                    <tr key={key}><td>{E.dq[key]}</td><td>{d.quality[key] == null ? E.notAvailable : d.quality[key].toLocaleString(locale)}</td></tr>))}
                            </tbody></table></div>
                        </section>
                        <section className="card">
                            <h3>{E.prTitle}</h3>
                            <p className="mu">{E.prHint}</p>
                            {d.pr_curve?.chosen?.length && d.pr_curve?.rejected?.length
                                ? <PrCurve data={d.pr_curve} />
                                : <div className="mu pr-placeholder">{E.prUnavailable}</div>}
                        </section>
                    </div>

                    <section className="card">
                        <h3>{E.cmpTitle}</h3>
                        <div className="tw"><table className="tbl evt evcmp">
                            <thead><tr><th className="ns" /><th className="ns">{E.primaryModel(first.name ?? E.notAvailable)}</th><th className="ns">{E.alternativeModel(second.name ?? E.notAvailable)}</th></tr></thead>
                            <tbody>
                                {comparisonRows.map(([label, firstValue, secondValue]) => (
                                    <tr key={label}>
                                        <td>{label}</td>
                                        <td><b>{firstValue}</b></td>
                                        <td>{secondValue}</td>
                                    </tr>
                                ))}
                            </tbody>
                        </table></div>
                        <p className="how evwhy">{C.note || E.modelReportNote}</p>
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
                            <ul className="evbl">{d.blind_spots.length
                                ? d.blind_spots.map((item) => <li key={item}>{E.blindTranslations[item] ?? item}</li>)
                                : <li>{E.blindUnavailable}</li>}
                            </ul>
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

            <p className="txnote">{E.liveNote}</p>
        </div>
    )
}
