"""Compare machine learning models and hybrids for anomaly detection (leave one merchant out).

signals : the 5 signals (log scale), no help from any rule
inputs7 : the 5 signals divided by their normal limit, plus the strongest and the two strongest added
Hybrids : a model's score combined with the signal-limit score (stack, average, OR, AND)
SMOTE (where used) creates synthetic anomaly rows inside the training folds only.
Run from backend/ (takes several minutes):  python -m pipeline.compare_models
"""
import warnings
import numpy as np
import pandas as pd
from sklearn.covariance import LedoitWolf
from sklearn.discriminant_analysis import LinearDiscriminantAnalysis
from sklearn.ensemble import (AdaBoostClassifier, BaggingClassifier, ExtraTreesClassifier,
                              GradientBoostingClassifier, HistGradientBoostingClassifier, IsolationForest,
                              RandomForestClassifier)
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score
from sklearn.naive_bayes import GaussianNB
from sklearn.neighbors import KNeighborsClassifier, LocalOutlierFactor, NearestNeighbors
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC, OneClassSVM
from sklearn.tree import DecisionTreeClassifier

from . import clean as data, predict, model as mdl
from .signals import SIGNALS

MODELS = {
    "knn3": lambda: KNeighborsClassifier(3),
    "knn7": lambda: KNeighborsClassifier(7, weights="distance"),
    "knn15": lambda: KNeighborsClassifier(15, weights="distance"),
    "logreg": lambda: LogisticRegression(C=0.3, max_iter=3000),
    "svm_linear": lambda: SVC(kernel="linear", C=0.3, max_iter=200000),
    "svm_rbf": lambda: SVC(C=1.0, gamma="scale"),
    "naive_bayes": lambda: GaussianNB(),
    "lda": lambda: LinearDiscriminantAnalysis(solver="lsqr", shrinkage="auto"),
    "tree": lambda: DecisionTreeClassifier(max_depth=3, min_samples_leaf=5, random_state=0),
    "bagging_trees": lambda: BaggingClassifier(DecisionTreeClassifier(max_depth=4, min_samples_leaf=3),
                                               n_estimators=40, random_state=0),
    "random_forest": lambda: RandomForestClassifier(60, max_depth=4, min_samples_leaf=3, random_state=0),
    "extra_trees": lambda: ExtraTreesClassifier(60, max_depth=4, min_samples_leaf=3, random_state=0),
    "grad_boost": lambda: GradientBoostingClassifier(n_estimators=40, max_depth=2, learning_rate=0.08,
                                                     subsample=0.7, random_state=0),
    "hist_boost": lambda: HistGradientBoostingClassifier(max_iter=50, max_depth=2, learning_rate=0.05,
                                                         random_state=0),
    "adaboost": lambda: AdaBoostClassifier(n_estimators=50, learning_rate=0.5, random_state=0),
    "mlp": lambda: MLPClassifier((16,), alpha=1.0, max_iter=120, random_state=0),
}
UNSUPERVISED = ["one_class_svm", "isolation_forest", "lof", "mahalanobis"]


def smote(X, y, ratio=0.2, k=5):
    """New anomaly rows between existing anomalies and their neighbours."""
    rng = np.random.default_rng(0)
    pos = X[y == 1]
    need = int(ratio * (y == 0).sum()) - len(pos)
    if need <= 0 or len(pos) < 2:
        return X, y
    k = min(k, len(pos) - 1)
    near = NearestNeighbors(n_neighbors=k + 1).fit(pos).kneighbors(pos, return_distance=False)[:, 1:]
    i = rng.choice(len(pos), need)
    j = near[i, rng.integers(0, k, need)]
    new = pos[i] + rng.random((need, 1)) * (pos[j] - pos[i])
    return np.vstack([X, new]), np.r_[y, np.ones(need, int)]


def fit_scores(name, sampling, features, S, y, fit, targets):
    """Train on rows `fit`, return one score array per index set in `targets`."""
    limit = mdl.limits(S[fit], y[fit])
    X = np.log1p(S) if features == "signals" else mdl.inputs(S, limit)
    scaler = StandardScaler().fit(X[fit])
    X = scaler.transform(X)
    A, b = X[fit], y[fit]
    if name in UNSUPERVISED:
        normal = A[b == 0]
        if name == "one_class_svm":
            m = OneClassSVM(nu=0.02, gamma="scale").fit(normal); f = lambda Z: -m.decision_function(Z)
        elif name == "isolation_forest":
            m = IsolationForest(n_estimators=60, random_state=0).fit(normal); f = lambda Z: -m.score_samples(Z)
        elif name == "lof":
            m = LocalOutlierFactor(n_neighbors=30, novelty=True).fit(normal); f = lambda Z: -m.score_samples(Z)
        else:
            m = LedoitWolf().fit(normal); f = lambda Z: np.log1p(m.mahalanobis(Z))
    else:
        if sampling == "smote20":
            A, b = smote(A, b)
        m = MODELS[name]().fit(A, b)
        f = (lambda Z: m.decision_function(Z)) if name.startswith("svm") else (lambda Z: m.predict_proba(Z)[:, 1])
    return [f(X[t]) for t in targets]


def limit_scores(S, y, fit, targets):
    limit = mdl.limits(S[fit], y[fit])
    return [np.log1p((S[t] / limit).max(1)) for t in targets]


def evaluate(name, sampling, features, S, y, merchant):
    """Leave one merchant out; thresholds and hybrid weights come from the other merchants only."""
    kinds = ["alone", "stack", "average", "OR", "AND"]
    pred = {k: np.zeros(len(y), int) for k in kinds}
    score = np.zeros(len(y)); train_f1 = []
    rows = np.arange(len(y))
    for held in pd.unique(merchant):
        te, rest = rows[merchant == held], rows[merchant != held]
        groups = pd.factorize(merchant[rest])[0] % 5
        a = np.zeros(len(rest)); r = np.zeros(len(rest))         # model and limit scores, out of fold
        for g in range(5):
            tr, va = rest[groups != g], rest[groups == g]
            a[groups == g], = fit_scores(name, sampling, features, S, y, tr, [va])
            r[groups == g], = limit_scores(S, y, tr, [va])
        a_test, a_train = fit_scores(name, sampling, features, S, y, rest, [te, rest])
        r_test, = limit_scores(S, y, rest, [te])
        yr = y[rest]
        t_model = mdl.best_threshold(yr, a)
        pred["alone"][te] = a_test >= t_model
        score[te] = a_test
        train_f1.append(f1_score(yr, a_train >= t_model))
        normal = yr == 0
        z = lambda v, ref: (v - ref[normal].mean()) / (ref[normal].std() + 1e-9)
        A, R, A_t, R_t = z(a, a), z(r, r), z(a_test, a), z(r_test, r)
        lr = LogisticRegression(C=1.0, max_iter=2000).fit(np.c_[R, A], yr)
        for kind, s_in, s_out in [("stack", lr.decision_function(np.c_[R, A]),
                                   lr.decision_function(np.c_[R_t, A_t])),
                                  ("average", R + A, R_t + A_t)]:
            pred[kind][te] = s_out >= mdl.best_threshold(yr, s_in)
        t_limit = mdl.best_threshold(yr, r)
        pred["OR"][te] = (r_test >= t_limit) | (a_test >= t_model)
        pred["AND"][te] = (r_test >= t_limit) & (a_test >= t_model)
    out = []
    for kind in kinds:
        p = pred[kind]
        out.append({"model": name, "features": features, "sampling": sampling, "combination": kind,
                    "train_F1": np.mean(train_f1) if kind == "alone" else np.nan,
                    "unseen_F1": f1_score(y, p),
                    "average_precision": average_precision_score(y, score) if kind == "alone" else np.nan,
                    "found": int((p & y).sum()), "false_alarms": int((p & (1 - y)).sum())})
    return out


def main():
    warnings.filterwarnings("ignore")
    raw = data.load_raw()
    table, _ = predict.training_table(raw["train"], raw["labels"])
    S, y = table[SIGNALS].to_numpy(float), table.is_anomaly.to_numpy()
    merchant = table.merchant_id.to_numpy()
    rows = []
    for features in ("signals", "inputs7"):
        for name in list(MODELS) + UNSUPERVISED:
            for sampling in (["none"] if name in UNSUPERVISED else ["none", "smote20"]):
                rows += evaluate(name, sampling, features, S, y, merchant)
                r = rows[-5]
                print(f"{features:8s} {name:17s} {sampling:8s} unseen F1 {r['unseen_F1']:.3f}", flush=True)
    out = data.ROOT / "docs" / "reports" / "model_comparison_full.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    print("written", out)


if __name__ == "__main__":
    main()
