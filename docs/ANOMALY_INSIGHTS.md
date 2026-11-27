# What we learned about the anomalies

Labelled data: 31 anomalous merchant-days, 7 merchants, 17-24 October 2026.

## Each anomaly type has its own main signal

| Anomaly type | Days | Main signal (days) | Found by ML | Found by rules |
|---|---|---|---|---|
| Declined spike | 6 | declined 6 | 6 | 6 |
| Amount spike | 4 | amount 4 | 4 | 4 |
| Interruption | 6 | run 6 | 6 | 6 |
| Atypical surge | 4 | surge 4 | 4 | 4 |
| Volume drop | 11 | run 9, drop 2 | 7 | 7 |

Volume drop is the hardest. "Found" = predicted for merchants the model did not train on
(leave one merchant out).

## How this was obtained
1. Compute the five signals for every merchant-day.
2. Normal limit of a signal = its 98th percentile on days labelled normal.
3. On each anomaly day, divide each signal by its limit. The largest is the main signal.
4. Reproduce: `python -m pipeline.train` writes `reports/signals_by_anomaly_type.csv`;
   notebook 03 shows the heat map.

The main-signal columns describe the labelled data (in-sample). A clustering view (DBSCAN) gave
different counts (24 of 31 found); its settings were chosen with the labels, so it is exploration only.

## Limits
- Few examples, all in one week, from 7 merchants.
- The signals were designed after studying these anomalies, so held-out scores are likely optimistic.
- Test days are unlabelled: the accuracy of the test predictions is unknown.
