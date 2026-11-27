# Look Ahead (extension E1): the next 7 days

A creativity feature from the specification (not required). It forecasts **activity** for the network and each
merchant (transaction count and amount) and raises early alerts. It does not predict failures or anomaly labels.

## How it works (`backend/pipeline/look_ahead.py`)
1. Daily series per merchant and for the network (`forecast.py`; days without transactions count as 0).
2. Point forecast for 7 days: pooled gradient boosting for merchants, ridge autoregression (count) or the
   configured method (amount) for the network. Methods were selected in notebook 06.
3. 80% uncertainty interval from past forecast errors.
4. Normal range = 10th to 90th percentile of the previous 28 days.
5. Chance of leaving the normal range = share of past errors that would put the day outside it.
6. Alert if that chance is at least 25% (`watch`; 50% or more = `likely`). The 25% was fixed beforehand.
7. Merchants with under 14 days of history get a plain average and no alert.

## Backtest
6 weekly starting points; each forecast uses only earlier data. The first 2 provide errors; the last 4 weeks
are scored (1,008 merchant and network day-rows per target).

### Forecast accuracy
| target | level | days_scored | MAPE_% | WAPE_% | interval_coverage_% |
|---|---|---|---|---|---|
| transaction_count | merchant | 980 | 39.1 | 28.7 | 75.2 |
| transaction_count | network | 28 | 8.2 | 7.2 | 67.9 |
| total_amount | merchant | 980 | 48.4 | 36.2 | 76.2 |
| total_amount | network | 28 | 14.8 | 13.7 | 57.1 |

The interval aims at 80% and covers less, so it is too narrow, mostly for the network.

### Alert accuracy
| target | level | alert | days_scored | events | event_rate_% | alerts | correct | precision_% | recall_% | brier | brier_no_skill |
|---|---|---|---|---|---|---|---|---|---|---|---|
| transaction_count | merchant | expected_drop | 980 | 147 | 15 | 122 | 25 | 20.492 | 17.007 | 0.126 | 0.129 |
| transaction_count | merchant | capacity_peak | 980 | 100 | 10.204 | 113 | 22 | 19.469 | 22 | 0.094 | 0.092 |
| transaction_count | network | expected_drop | 28 | 5 | 17.857 | 4 | 0 | 0.000 | 0.000 | 0.178 | 0.155 |
| transaction_count | network | capacity_peak | 28 | 4 | 14.286 | 6 | 3 | 50 | 75 | 0.067 | 0.126 |
| total_amount | merchant | expected_drop | 980 | 153 | 15.612 | 137 | 37 | 27.007 | 24.183 | 0.130 | 0.133 |
| total_amount | merchant | capacity_peak | 980 | 113 | 11.531 | 51 | 10 | 19.608 | 8.850 | 0.100 | 0.102 |
| total_amount | network | expected_drop | 28 | 3 | 10.714 | 2 | 0 | 0.000 | 0.000 | 0.124 | 0.105 |
| total_amount | network | capacity_peak | 28 | 6 | 21.429 | 4 | 2 | 50 | 33.333 | 0.168 | 0.173 |

**Honest reading**
- Merchant alerts are right about 20 to 27% of the time, against 10 to 16% for a random day: a weak signal.
- The Brier scores are about equal to "no skill" for merchants (lower is better).
- Network results rest on 28 days and a handful of events: no conclusion.
- Method choice in notebook 06 used overlapping weeks, so these numbers may be slightly optimistic.
- Show the alerts as a **watch list**, never as a confirmed warning.

## Current output
`outputs/look_ahead.csv`: 518 rows, from 2026-11-14 to 2026-11-20; 131 alerts
(129 watch, 2 likely).
The live interval is the same as in the `forecasts` table (notebook 06 errors); the backtest builds its
intervals from earlier weeks only.

## Dashboard (page P8)
Chart: `expected`, `lower`, `upper`. Alert table: rows where `alert` is not `none`, with `message`,
highest probability first. Backtest panel: the two report files in `docs/reports`. Label it "estimate".
