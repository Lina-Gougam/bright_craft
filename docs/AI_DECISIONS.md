# AI decision log (operational anomalies)

Numbers come from the executed notebooks; see `docs/reports/`.

| Decision | Choice and evidence | Rejected / limitation |
|---|---|---|
| Detection unit | Merchant-day: it is the unit of the labels and of the 711-row template. | Hourly features are built but not used by the detector (about 13 transactions per merchant-day). |
| Features for detection | Five signals per merchant-day (surge, drop, amount, declined, run), each tied to a visible behaviour. The earlier 32 indicators remain only for dashboard and database columns. | Signals were designed after studying the labelled anomalies. No merchant id, date or card number as input. |
| Preprocessing | Exact duplicates removed; negative amounts excluded from money values; zero amounts excluded from typical amounts; days without transactions kept as zero. | An absent transaction is not assumed to be an outage. |
| Usual values | Merchant median over the training period; times a network day factor. New merchant (MER-6060): median of its own days up to the scored day, and left out of the day factor. | Its first days are compared with very little history. |
| Leakage | `drop` reads up to 2 days ahead; everything else uses past and same day (all merchants for the day factor). Checked by a test that removes later days. | Last 2 days of a live feed are provisional. |
| Final detector | One-Class SVM on 7 inputs built from the signals (team choice: machine learning). F1 held-out 0.90, 27/31 found, 2 false alarms. | Rule model scores higher (0.93, 0 false alarms) and is shipped as second opinion. |
| Validation | Leave one merchant out; random fifths of merchants repeated 15 times (ML 0.88, worst 0.77; rules 0.92, worst 0.90). `reports/model_validation.csv`. | Not a time split. 31 positives, 7 merchants, one week; many alternatives tried on the same data. |
| Overfitting | Train vs held-out F1: ML 0.92 / 0.90, rules 0.93 / 0.93. Small gap, not proof of future accuracy. | Test days are unlabelled. |
| Rejected | Random Forest and boosted/bagged trees (held-out about 0.84 in repeated splits); external adapted data (lowered scores); SMOTE not used in final models. | Tuning stopped: more search on 31 positives would add overfitting. |
| Test flags | ML 44 of 711, rules 30; every rule flag is also an ML flag. `confidence` = high if both, review otherwise. | One-Class SVM is the more sensitive to small input changes. |
| Explainability | Main signal, observed vs usual, sentence from templates, model effect when a signal is set to 0. | Describes the deviation, not its cause. Not SHAP. |
| Forecasting | Selected by rolling-origin backtest: pooled boosting (merchant count, amount), ridge AR (network count, amount), damped Holt (merchant declined share), expanding mean (network declined share). | Gains over expanding mean are small except network counts; amounts were not confirmed on holdout. Prophet/statsmodels unavailable. |
| Intervals | Empirical 80% backtest errors; holdout coverage 65-79%. | Slightly too narrow. |
| Look Ahead (E1) | Existing forecasts plus normal range (previous 28 days P10/P90) and alert when chance of leaving it is at least 25% (fixed beforehand). `LOOK_AHEAD.md`. | Merchant alerts right 20-27% vs 10-16% by chance; interval coverage 57-76% for an 80% target. Watch list only. |
