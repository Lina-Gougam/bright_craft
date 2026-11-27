# AI decision log (operational anomalies)

Numbers come from the executed notebooks; see `reports/`.

| Decision | Choice and evidence | Rejected / limitation |
|---|---|---|
| Detection unit | Merchant-day: it is the unit of the labels and of the 711-row template. | Hourly features are built but not used by the detector (about 13 transactions per merchant-day). |
| Features | 32 scale-free indicators relative to the merchant's own past, so they transfer across merchant sizes. | No merchant id, raw date or card number as input. |
| Baselines | Expanding median/MAD of prior days; pooled smoothed rates. A short window would absorb week-long episodes. | Slow to adapt to a genuine lasting change. |
| New merchants | Under 7 prior days: same-category peers, else network, earlier dates only. Affects MER-6060. | Peer references are rough; treat its early flags cautiously. |
| Leakage | Features use day d and earlier; checked by recomputing with the future removed (test + notebook 01). | Leave-one-merchant-out is not a strict time split. |
| Validation | Leave-one-merchant-out with nested settings (primary); forward chaining 19-24 Oct (secondary). All labelled anomalies are in 17-24 Oct, so a single chronological split has no early positives. | 7 episodes only; bootstrap F1 interval about 0.33-0.79. |
| Supervised model | Gradient Boosting: with rules, F1 0.65 and best AP among hybrids (0.83). Alone: precision 1.00, recall 0.39. | Random Forest F1 0.43, logistic 0.51, HistGradientBoosting 0.26. XGBoost/LightGBM not installed. |
| Rules in the final detector | Needed to find types the model has not seen. Rules alone give the same nested decisions as the hybrid: the model has not been shown to add detections. | Indicator design informed by training anomalies. |
| Thresholds | Model 0.80 (best F1, out of fold); rule quantile 0.999 of 8-Sep to 16-Oct (chosen in 27 of 35 folds). | Sensitive: quantile 0.995 gives recall 0.94 but precision 0.39. |
| Score | max(model score mapped so threshold = 0.5, rule score). Flag if >= 0.5. | Ranking score, not a probability. |
| Isolation Forest | Close competitor: nested F1 0.61-0.74 over 5 seeds (all-days fit). Not chosen: episode recall varies 4/7 to 7/7. | Judgement on a small sample; revisit with more labels. |
| Forecasting | Selected by rolling-origin backtest: pooled boosting (merchant count, amount), ridge AR (network count, amount), damped Holt (merchant declined share), expanding mean (network declined share). | Gains over expanding mean are small except network counts; amounts were not confirmed on holdout. Prophet/statsmodels unavailable. |
| Intervals | Empirical 80% backtest errors; holdout coverage 65-79%. | Slightly too narrow. |
