import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useLang } from '../i18n/LanguageContext'
import Async from '../components/Async'
import {
  getNewMerchantBaseline, getContactlessAlerts, getSharedIncidents,
  getSlowDegradation, getThresholdSimulation, getBankReport,
  submitAnomalyFeedback,
} from '../api/aiFeatures'

// AI-feature insights page: surfaces the additive AI merge (Tasks A, B, D, F, G, I)
// that is not yet part of the hand-built Overview / Incidents / Merchants pages.
// Ask SATIM (the chat drawer, unchanged) already answers the same new intents
// (contactless watch list, shared incidents, similar past incidents, slow
// degradation) without any page-specific wiring, since it just posts free text.
// Texts live in i18n/aiInsightsT.js, following the same per-page-module pattern
// as the Clustering / Compare pages (see i18n/LanguageContext.jsx).

export default function AiInsights() {
  const { lang, t } = useLang()
  const T = t.ai
  const qc = useQueryClient()

  const [merchantId, setMerchantId] = useState('MER-6060')
  const [lookupId, setLookupId] = useState('MER-6060')
  const [anomalyId, setAnomalyId] = useState('')
  const [feedbackMsg, setFeedbackMsg] = useState('')

  const baseline = useQuery({ queryKey: ['ai-new-merchant', lookupId], queryFn: () => getNewMerchantBaseline(lookupId, lang), enabled: !!lookupId })
  const contactless = useQuery({ queryKey: ['ai-contactless'], queryFn: () => getContactlessAlerts(20) })
  const shared = useQuery({ queryKey: ['ai-shared-incidents'], queryFn: () => getSharedIncidents() })
  const degradation = useQuery({ queryKey: ['ai-degradation'], queryFn: () => getSlowDegradation() })
  const threshold = useQuery({ queryKey: ['ai-threshold-sim'], queryFn: () => getThresholdSimulation() })
  const report = useQuery({ queryKey: ['ai-bank-report', lookupId], queryFn: () => getBankReport(lookupId), enabled: !!lookupId })

  const act = async (action) => {
    if (!anomalyId) return
    await submitAnomalyFeedback(anomalyId, action)
    setFeedbackMsg(T.feedbackSaved)
    qc.invalidateQueries({ queryKey: ['ai-feedback-log'] })
  }

  return (
    <div className="page">
      <section className="banner"><div><h2>{T.title}</h2><p>{T.sub}</p></div></section>

      <section className="card">
        <h3>{T.newMerchant} / {T.bankReport}</h3>
        <form onSubmit={(e) => { e.preventDefault(); setLookupId(merchantId) }} style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
          <input className="pill search" placeholder={T.merchantIdPlaceholder} value={merchantId} onChange={(e) => setMerchantId(e.target.value)} />
          <button className="pill" type="submit">{T.load}</button>
        </form>
        <Async q={baseline} h={60}>{(d) => (
          d.estimates?.length ? d.estimates.map((e, i) => (
            <p key={i}><b>{e.merchant_id}</b> -- {e.method}: ~{Math.round(e.usual_count)} txns / {Math.round(e.usual_amount).toLocaleString()} DZD usual. {e.explanation}</p>
          )) : <p>{T.noData}</p>
        )}</Async>
        <Async q={report} h={120}>{(d) => (
          <pre style={{ whiteSpace: 'pre-wrap', fontSize: 13 }}>{d.markdown}</pre>
        )}</Async>
      </section>

      <section className="card">
        <h3>{T.contactless}</h3>
        <Async q={contactless} h={100}>{(d) => (
          !d.items?.length ? <p>{T.noData}</p> : (
            <table className="tbl"><thead><tr><th>Merchant</th><th>Status</th><th>Recent payments</th><th>Limit (DZD)</th></tr></thead>
              <tbody>{d.items.map((it) => (
                <tr key={it.merchant_id}><td>{it.merchant_id}</td><td>{it.status}</td><td>{it.recent_payments}</td><td>{it.limit_dzd}</td></tr>
              ))}</tbody>
            </table>
          )
        )}</Async>
      </section>

      <section className="card">
        <h3>{T.shared}</h3>
        <Async q={shared} h={100}>{(d) => (
          !d.items?.length ? <p>{T.noData}</p> : (
            <table className="tbl"><thead><tr><th>Date</th><th>Scope</th><th>Value</th><th>Affected</th><th>Active</th></tr></thead>
              <tbody>{d.items.map((it) => (
                <tr key={it.id}><td>{it.date}</td><td>{it.scope}</td><td>{it.value}</td><td>{it.n_affected}</td><td>{it.n_active_merchants}</td></tr>
              ))}</tbody>
            </table>
          )
        )}</Async>
      </section>

      <section className="card">
        <h3>{T.degradation}</h3>
        <Async q={degradation} h={60}>{(d) => (
          !d.items?.length ? <p>{T.noData}</p> : (
            <table className="tbl"><thead><tr><th>Merchant</th><th>Since</th><th>Signal</th><th>Ratio now</th></tr></thead>
              <tbody>{d.items.map((it) => (
                <tr key={it.id}><td>{it.merchant_id}</td><td>{it.start_date}</td><td>{it.worst_signal}</td><td>{(it.ratio_now * 100).toFixed(0)}%</td></tr>
              ))}</tbody>
            </table>
          )
        )}</Async>
      </section>

      <section className="card">
        <h3>{T.threshold}</h3>
        <Async q={threshold} h={100}>{(d) => (
          <table className="tbl"><thead><tr><th></th><th>Unit</th><th>Alerts</th><th>Precision</th><th>Recall</th></tr></thead>
            <tbody>
              {(d.real || []).map((r, i) => (
                <tr key={i}><td>{r.is_saved_threshold ? `★ ${T.savedThreshold}` : T.real}</td><td>{r.unit_threshold}</td><td>{r.alerts}</td><td>{(r.precision * 100).toFixed(0)}%</td><td>{(r.recall * 100).toFixed(0)}%</td></tr>
              ))}
            </tbody>
          </table>
        )}</Async>
      </section>

      <section className="card">
        <h3>{T.feedback}</h3>
        <form onSubmit={(e) => e.preventDefault()} style={{ display: 'flex', gap: 8 }}>
          <input className="pill search" placeholder={T.anomalyIdPlaceholder} value={anomalyId} onChange={(e) => setAnomalyId(e.target.value)} />
          <button type="button" className="pill" onClick={() => act('confirm')}>{T.confirm}</button>
          <button type="button" className="pill" onClick={() => act('dismiss')}>{T.dismiss}</button>
          <button type="button" className="pill" onClick={() => act('undo')}>{T.undo}</button>
        </form>
        {feedbackMsg && <p>{feedbackMsg}</p>}
      </section>
    </div>
  )
}
