# Operational anomaly intelligence: full documentation (AI part)

These are **operational anomalies** per merchant and per day.

## 1. Data
| File | Rows | Content |
|---|---|---|
| X_train_transactions.csv | 24,582 | 35 merchants, 1 Sep to 24 Oct 2026 |
| y_train_labels.csv | 1,890 | one row per merchant-day, 31 anomalous (7 merchants, 17 to 24 Oct) |
| X_test_transactions.csv | 8,790 | 36 merchants, 25 Oct to 13 Nov, no labels |
| y_pred_template.csv | 711 | merchant-days to predict (includes new merchant MER-6060) |

Columns: merchant_id, masked_pan, transaction_date, amount, payment_channel, transaction_status,
merchant_category.

## 2. Process
```
raw CSV -> clean -> merchant-day table -> 5 signals -> 7 inputs -> One-Class SVM -> flag + score -> explanation
              \-> daily features (dashboard)   \-> forecasting -> Look Ahead
```

## 3. Preprocessing (`clean.py`)
| Problem | Train | Test | What we do |
|---|---|---|---|
| Exact duplicate rows | 153 | 58 | removed |
| Negative amounts | 35 | 8 | kept as transactions, not used as money |
| Zero amounts | 32 | 11 | not used for the typical amount |
| Missing amount | 44 | 22 | transaction counted, no amount |
| Missing channel | 195 | 71 | "Unknown" |
| Missing category | 475 | 192 | merchant's most frequent category |

(Counts of negative, zero and missing values are after removing duplicates.)
`masked_pan` is used only to recognise exact duplicate rows (and a distinct-card count among the
dashboard features). It is never a model input and never exported. Days without transactions are kept
as zero rows; an empty day is not assumed to be an outage.

## 4. Feature extraction: transactions to merchant-day (`signals.py`)
Group the cleaned transactions by merchant and date:
- `n` = number of transactions
- `k` = number with status Declined
- `med` = median of amounts above 0

Join onto the full list of merchant-days, so empty days get n = 0.

### Usual values (from the training period, no labels)
- `usual_n`, `usual_amount`: median of `n` and of `med` per merchant
- `declined_share` p = all declines / all transactions (about 2.9%)
- `amount_spread` s = 1.4826 x median of |log(med / usual_amount) x sqrt(n)|
- `day_factor` = median over known merchants of n / usual_n on that date (weekends, network-wide effects)
- `expected_n` = max(usual_n x day_factor, 0.5)
- New merchant: usual values = median of its own days up to the scored day.

## 5. Feature engineering: the five signals
| Signal | Formula | Time used |
|---|---|---|
| surge | max(0, (n - expected) / sqrt(expected)) | same day |
| drop | max(0, (E - N) / sqrt(E)), N and E summed over day-2 to day+2 | 2 days ahead |
| amount | max(0, log(med / usual_amount) x sqrt(n) / s) | same day |
| declined | -log10 of P(Binomial(n, p) >= k) | same day |
| run | z = (expected - n)/sqrt(expected); if z > 0: max(0, previous + z - 1), else 0 | past and same day |

Why these: each answers one operational question. `run` was added to catch long, moderate shortages
that a single day does not show.

## 6. Model inputs (`model.py`)
1. Normal limit of each signal = 98th percentile on days labelled normal (training rows only).
2. z = signal / limit.
3. Seven inputs: log(1+z) for the 5 signals, log(1+largest z), log(1+sum of the two largest).
4. Standardise (mean 0, spread 1), fitted on training rows.

## 7. Model
**One-Class SVM** (nu 0.02, RBF kernel, gamma "scale"), fitted on normal days only. Labels are used to
remove anomalies from fitting, to set the limits and to choose the threshold. So the pipeline is
machine learning built on hand-designed statistical features.
- Threshold: best F1 on 5-fold predictions where each merchant is scored by a model that did not see it,
  placed halfway to the next lower score (about 0.795).
- `anomaly_score` from 0 to 1, 0.5 = threshold. It is not a probability.

The code also keeps a signal-limit model as a second opinion for the `confidence` label.

## 8. Validation
| | Train F1 | Unseen merchant F1 | Repeated splits | Worst | Found | False alarms |
|---|---|---|---|---|---|---|
| One-Class SVM | 0.917 | 0.900 | 0.881 | 0.767 | 27/31 | 2 |

Found by type: declined 6/6, amount 4/4, interruption 6/6, surge 4/4, volume drop 7/11.
Test output: 44 of 711 merchant-days flagged (accuracy unknown: no test labels).
All other models and hybrids: `MODEL_COMPARISON.md`.

## 9. Explainability (`explain.py`)
For each flagged day: main signal (largest z, if at least 1), observed against usual in plain words,
other signals above their limit, and the model effect (score change when a signal is set to 0).
`confidence` = high if the second model agrees, review otherwise. If no signal is above its limit, the
text says it is an unusual combination. Explanations describe the deviation, not its cause.

## 10. Clusters
Used for exploration only. Declines, amounts and surges separate cleanly; volume drop and interruption
mix. See `CLUSTERING.md`.

## 11. Forecasting and Look Ahead
Daily activity forecasts for 7 days with intervals, backtest and watch-list alerts. See `LOOK_AHEAD.md`
and notebooks 06 and 10.

## 12. What was tried and not kept
- First version with 32 daily features and rules: unseen F1 0.65.
- Supervised boosting on those features: train 1.00, validation 0.56 (overfitting).
- Raw signals with most models: unseen F1 below 0.60 for most; dividing by normal limits and adding the
  strongest signals raised them strongly (Random Forest 0.33 to 0.90).
- SMOTE and other imbalance methods: no average gain.
- An adapted external file (no anomaly labels, assigned merchant ids): lowered scores, not used.
- A second 2024 training file: no matching labels; replacing the 2026 file broke the predictions.
- A shortage counter that never resets: good validation but kept flagging recovered merchants.

## 13. Limits
- 31 anomalous days, 7 merchants, one week.
- Signals were designed after studying those anomalies; hundreds of setups were compared. Scores are
  likely optimistic.
- Validation leaves merchants out, not later time periods.
- `drop` needs 2 later days, so the last 2 days of a live feed are provisional.
- New merchants are compared with very little history.
- Public holidays are not modelled.

## 14. Reproduce
From `backend/`: `python -m pipeline.train`, `python -m pipeline.run_all`,
`python -m pytest tests/test_pipeline.py -q`; optional `python -m pipeline.clustering`,
`python -m pipeline.compare_models`.
