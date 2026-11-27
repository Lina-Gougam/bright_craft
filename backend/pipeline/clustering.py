"""Clustering the merchant-days on the five signals (exploration only, not used for predictions).

Run from backend/:  python -m pipeline.clustering
"""
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN, KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

from . import clean as data, predict, model as mdl
from .signals import SIGNALS


def prepare():
    raw = data.load_raw()
    table, _ = predict.training_table(raw["train"], raw["labels"])
    S, y = table[SIGNALS].to_numpy(float), table.is_anomaly.to_numpy()
    return table, np.log1p(S / mdl.limits(S, y)), y


def dbscan_grid(X, y):
    rows = []
    for eps in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8):
        for min_samples in (5, 10, 20):
            c = DBSCAN(eps=eps, min_samples=min_samples).fit_predict(X)
            noise = c == -1
            tp, fp = int((noise & (y == 1)).sum()), int((noise & (y == 0)).sum())
            rows.append({"eps": eps, "min_samples": min_samples, "groups": len(set(c)) - int(-1 in c),
                         "noise_days": int(noise.sum()), "anomalies_in_noise": tp, "normal_in_noise": fp,
                         "F1_noise_as_anomaly": 2 * tp / (tp + fp + y.sum())})
    return pd.DataFrame(rows)


def anomaly_groups(table, X, y):
    """K-means on the anomalous days only: do the groups match the labelled types?"""
    A, types = X[y == 1], table.anomaly_type.to_numpy()[y == 1]
    scores, labels = [], {}
    for k in range(2, 8):
        labels[k] = KMeans(k, n_init=50, random_state=0).fit_predict(A)
        scores.append({"k": k, "silhouette": silhouette_score(A, labels[k]),
                       "agreement_with_types": adjusted_rand_score(types, labels[k])})
    cross = pd.crosstab(pd.Series(types, name="anomaly_type"), pd.Series(labels[5], name="kmeans_group"))
    return pd.DataFrame(scores), cross


def main():
    table, X, y = prepare()
    out = data.ROOT / "docs" / "reports"
    grid = dbscan_grid(X, y); scores, cross = anomaly_groups(table, X, y)
    grid.to_csv(out / "clustering_dbscan.csv", index=False)
    scores.to_csv(out / "clustering_kmeans_scores.csv", index=False)
    cross.to_csv(out / "clustering_kmeans_vs_types.csv")
    print(grid.round(3).to_string(index=False)); print(scores.round(3).to_string(index=False)); print(cross)


if __name__ == "__main__":
    main()
