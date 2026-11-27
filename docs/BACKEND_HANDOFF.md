# Backend handoff: database tables

Generate (from the `backend` folder): `python -m pipeline.run_all` -> `data/processed/db/*.csv`
Names follow the team Full Build Specification, section 3.3. Amounts in DZD. Dates YYYY-MM-DD.

## transactions_clean (33161 rows) — key: none
merchant_id TEXT, ts DATETIME, date DATE, amount REAL (as received, may be negative or empty),
channel TEXT, status_group TEXT (success|rejected|cancelled|other), status_raw TEXT,
category TEXT, is_refund INT (1 = negative amount; exclude from money sums)

## merchant_day (2601 rows) — key: merchant_id, date
split (train|test), category, txn_count, success_count, rejected_count, cancelled_count,
refunded_count, rejection_rate (0-1, empty if no transaction), total_amount (all statuses,
negatives excluded), success_amount, mean_amount, share_ecom, share_pos, share_mobile,
share_nfc, share_transfer, share_unknown, n_channels, zero_day, longest_gap_hours (empty if
fewer than 2 transactions), weekday (0=Monday), is_weekend (Fri/Sat), days_since_first_seen,
expected_txn_count, expected_amount, expected_rejection_rate (usual values from earlier days),
uses_peer_reference (1 = short history)

## merchant_channel_day (9470) — key: merchant_id, date, channel
txn_count, rejected_count, amount

## network_day (74) — key: date
txn_count, amount, merchants_active, rejection_rate

## anomalies (44, test period, flagged days only) — key: id; unique merchant_id+date
id, merchant_id, date,
score (0-1, 0.5 = threshold, not a probability),
type (surge|drop|amount|declined|run|combined: the main signal, NOT the training anomaly_type),
indicator (unit of observed/expected), observed, expected, ratio (all empty for `combined`),
factors_json (list: signal, label, times_normal_limit, observed, expected, unit, text,
model_effect, decision_changes_without_it),
explanation (sentence to display), is_flagged,
confidence (high = ML and rules agree; review = ML only; not a probability)

## forecasts (777) — key: scope, merchant_id, target, date
scope (network|merchant), merchant_id (empty for network), target (transaction_count|
total_amount|rejection_rate), date, yhat, lower, upper, method, low_history, generated_at
(date of the last data used). `target` is an addition to the spec: three metrics are forecast.

## look_ahead (518) — key: scope, merchant_id, target, date
scope, merchant_id (empty for network), target (transaction_count|total_amount), date, expected, lower,
upper, normal_low, normal_high, p_below_normal, p_above_normal (empty if short history),
alert (none|expected_drop|capacity_peak), alert_level (watch|likely, empty if none), low_history, message,
generated_from (last day of data). Backtest numbers for the screen: docs/reports/look_ahead_*.csv.
Alerts are a weak signal: show them as a watch list. Function: `pipeline.look_ahead.run(tx)`.

## config (4) — key, value
detector, flag_threshold, signal_limits (JSON), trained_through

## Not provided yet
- anomalies.level, impact_dzd, impact_txn
- tables incidents, incident_anomalies, status_events (backend-owned), signatures
- merchant_day.is_holiday (needs a cited public holiday calendar)

## Changed since the previous version
`anomalies` has the new column `confidence`; the values of `type` and the keys inside
`factors_json` changed; config keys rule_quantile and rule_thresholds were replaced by signal_limits.

## Where the AI differs from the specification
Detector: One-Class SVM on five engineered signals (no LightGBM). Signal baselines are
training-period medians per merchant; `drop` uses a centred 5-day window, so the last 2 days of
a live feed are provisional. Validation leaves merchants out; it does not test later time periods.
Agree on this as a team and update one of the two.
