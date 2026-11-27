# Clustering

The model that makes predictions does **not** use clusters. Clustering was used to look at the data.
Input: each signal divided by its normal limit, then log(1 + value). Reproduce: `python -m pipeline.clustering`.
Picture: notebook 03, section 6.

## Production anomaly clusters

The database pipeline also clusters persisted anomaly rows after enrichment and holiday-effect
calculation, before incidents are prioritized. Run the step through `python -m pipeline.run_all`.

The production step standardizes numeric anomaly/context features, one-hot encodes the available
categorical features, and selects K-means `k` by silhouette over valid values from 2 through 6.
The primary seed is fixed; ARI compares a second seed as a stability check. Cluster names are
derived from the largest centroid-vs-global-mean feature differences.

Assignments and metadata are stored in `anomalies.cluster_id` and `anomaly_clusters`. The JSON
metadata stores silhouette, ARI, low-quality status, defining features, member/outlier anomaly
IDs, and recurrence weeks. Clusters with fewer than three members are marked as small; distance
outliers remain assigned but are explicitly listed. `holiday_lift` compares each cluster's
`holiday_related` share with the overall share and is `null` when the overall share is zero.
The API exposes `GET /api/clusters`, `GET /api/clusters/{id}`, and the cluster summary in
`GET /api/anomalies/{id}`.

## 1. DBSCAN on all 1,890 merchant-days
DBSCAN groups crowded points. Days outside every group are "noise"; we checked whether noise = anomaly.

| eps | min_samples | groups | noise_days | anomalies_in_noise | normal_in_noise | F1_noise_as_anomaly |
|---|---|---|---|---|---|---|
| 0.300 | 5 | 1 | 41 | 25 | 16 | 0.694 |
| 0.300 | 10 | 1 | 46 | 25 | 21 | 0.649 |
| 0.300 | 20 | 1 | 74 | 29 | 45 | 0.552 |
| 0.400 | 5 | 2 | 21 | 19 | 2 | 0.731 |
| 0.400 | 10 | 1 | 28 | 25 | 3 | 0.847 |
| 0.400 | 20 | 1 | 37 | 28 | 9 | 0.824 |
| 0.500 | 5 | 2 | 8 | 8 | 0 | 0.410 |
| 0.500 | 10 | 1 | 23 | 23 | 0 | 0.852 |
| 0.500 | 20 | 1 | 24 | 24 | 0 | 0.873 |
| 0.600 | 5 | 2 | 4 | 4 | 0 | 0.229 |
| 0.600 | 10 | 1 | 14 | 14 | 0 | 0.622 |
| 0.600 | 20 | 1 | 20 | 20 | 0 | 0.784 |
| 0.700 | 5 | 1 | 0 | 0 | 0 | 0.000 |
| 0.700 | 10 | 1 | 11 | 11 | 0 | 0.524 |
| 0.700 | 20 | 1 | 17 | 17 | 0 | 0.708 |
| 0.800 | 5 | 1 | 0 | 0 | 0 | 0.000 |
| 0.800 | 10 | 1 | 4 | 4 | 0 | 0.229 |
| 0.800 | 20 | 1 | 11 | 11 | 0 | 0.524 |

- Best: eps 0.5, min_samples 20: 24 noise days, all real anomalies (7 missed), F1 0.87.
- Results change a lot with the settings (F1 0.00 to 0.87), and the settings were compared **using the labels**
  on the same data. So 0.87 is not an estimate of future performance.

## 2. K-means on the 31 anomalous days only
Question: do anomalies form groups by themselves, and do they match the labelled types?

| k | silhouette | agreement_with_types |
|---|---|---|
| 2 | 0.513 | 0.351 |
| 3 | 0.602 | 0.522 |
| 4 | 0.710 | 0.656 |
| 5 | 0.618 | 0.544 |
| 6 | 0.594 | 0.636 |
| 7 | 0.577 | 0.593 |

(silhouette: how separated the groups are; agreement: 1 = same grouping as the labels)

With 5 groups:

| Anomaly type | Group 0 | Group 1 | Group 2 | Group 3 | Group 4 |
|---|---|---|---|---|---|
| ATYPICAL_SURGE | 0 | 0 | 4 | 0 | 0 |
| DROP_VOLUME | 0 | 5 | 0 | 0 | 6 |
| INTERRUPTION | 0 | 1 | 0 | 0 | 5 |
| SPIKE_AMOUNT | 0 | 0 | 0 | 4 | 0 |
| SPIKE_DECLINED | 6 | 0 | 0 | 0 | 0 |

- Declined spikes, amount spikes and surges each form their own clean group.
- **Volume drop and interruption mix together**: both are a lack of transactions, so on these signals they look alike.
- The best separation is 4 groups, which matches this: four behaviours are visible, not five.
