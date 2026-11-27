# Model comparison: machine learning and hybrids

Every row is anomaly detection on 1,890 labelled merchant-days (31 anomalous, 7 merchants).
The stand-alone rule model is left out. Hybrids do use a signal-limit score as one of their two parts.

## How to read
- **Unseen merchant F1**: leave one merchant out; the threshold also comes only from the other merchants.
- **Repeated splits F1 / worst**: random fifths of the merchants held out, 15 times (5 for slow models).
- **Train F1** much higher than unseen F1 means overfitting.
- F1 combines precision and recall (1 = perfect).

## Chosen model: One-Class SVM
It has the best repeated-split average among the single models in table A (0.88), a small train/unseen gap
(0.92 / 0.90) and 2 false alarms. It does not have the highest single score: AdaBoost + SMOTE reaches 0.92 on
unseen merchants but only 0.83 on repeated splits.

## Finalists, averaged over 5 random seeds (most reliable numbers for these models)
Tables A to E use one random seed. Here each model was run with 5 seeds on the unseen-merchant test, and on
15 repeated splits ("second test").

| Model | Role of ML | Train F1 | Unseen merchants F1 | Second test F1 | Average precision |
|---|---|---|---|---|---|
| Hybrid: signal limits + Random Forest (stack) | very small | 0.947 | 0.930 | 0.904 | 0.96 |
| Random Forest | does the deciding | 0.955 | 0.903 | 0.837 | 0.96 |
| Decision tree | does the deciding | 0.935 | 0.915 | 0.814 | 0.86 |
| AdaBoost + SMOTE | does the deciding | 0.969 | 0.876 | 0.816 | 0.92 |
| Hybrid: signal limits OR LDA | adds extra flags | 0.917 | 0.960 | 0.870 | - |

- The stacked hybrid scores highest on the second test (0.904), but it gives the signal-limit score a weight of
  about 2.0 and the forest about 0.07: the machine learning part does very little.
- AdaBoost + SMOTE is 0.876 here against 0.921 in table A: the table A value came from a favourable seed.
- One-Class SVM (table A, no random element): 0.917 train, 0.900 unseen, 0.881 second test, 0.94 average precision.
  Among models where ML does the deciding, it has the highest second-test score.

Saved results: `reports/model_finalists_5seeds.csv`.

## A. All models on the 7 signal inputs
| Model | Type | SMOTE | Train F1 | Unseen merchant F1 | Repeated splits F1 | Worst split | Avg precision | Found (31) | False alarms |
|---|---|---|---|---|---|---|---|---|---|
| AdaBoost | supervised | yes | 0.957 | 0.921 | 0.834 | 0.702 | 0.933 | 29 | 3 |
| Bagged trees | supervised | no | 0.954 | 0.915 | 0.839 | 0.609 | 0.967 | 27 | 1 |
| Decision tree | supervised | no | 0.935 | 0.915 | 0.805 | 0.609 | 0.858 | 27 | 1 |
| Random Forest | supervised | no | 0.957 | 0.903 | 0.837 | 0.772 | 0.959 | 28 | 3 |
| One-Class SVM | unsupervised | no | 0.917 | 0.900 | 0.881 | 0.767 | 0.937 | 27 | 2 |
| Stacking: forest + SVM + KNN | supervised | no | 0.950 | 0.889 | 0.806 | 0.667 | 0.895 | 28 | 4 |
| SVM RBF | supervised | no | 0.940 | 0.889 | 0.841 | 0.746 | 0.887 | 28 | 4 |
| Mahalanobis distance | unsupervised | no | 0.892 | 0.885 | 0.848 | 0.741 | 0.929 | 27 | 3 |
| Hist Gradient Boosting | supervised | no | 0.929 | 0.857 | 0.826 | 0.753 | 0.921 | 27 | 5 |
| AdaBoost | supervised | no | 0.980 | 0.857 | 0.800 | 0.552 | 0.909 | 27 | 5 |
| Voting: forest + SVM + logistic | supervised | no | 0.910 | 0.848 | 0.803 | 0.714 | 0.936 | 28 | 7 |
| Gaussian process | supervised | no | 0.902 | 0.848 | 0.874 | 0.866 | 0.654 | 28 | 7 |
| Stacking: forest + SVM + KNN | supervised | yes | 0.881 | 0.829 | 0.701 | 0.600 | 0.784 | 29 | 10 |
| Gradient Boosting | supervised | no | 0.957 | 0.825 | 0.784 | 0.612 | 0.920 | 26 | 6 |
| Voting: forest + SVM + logistic | supervised | yes | 0.885 | 0.822 | 0.737 | 0.647 | 0.863 | 30 | 12 |
| Hist Gradient Boosting | supervised | yes | 0.925 | 0.807 | 0.788 | 0.600 | 0.905 | 23 | 3 |
| SVM RBF | supervised | yes | 0.871 | 0.806 | 0.756 | 0.609 | 0.773 | 29 | 12 |
| Gaussian process | supervised | yes | 0.811 | 0.789 | 0.799 | 0.732 | 0.635 | 30 | 15 |
| Logistic regression | supervised | yes | 0.878 | 0.765 | 0.706 | 0.627 | 0.849 | 26 | 11 |
| Extra Trees | supervised | yes | 0.838 | 0.754 | 0.709 | 0.590 | 0.880 | 26 | 12 |
| Random Forest | supervised | yes | 0.944 | 0.750 | 0.801 | 0.690 | 0.868 | 24 | 9 |
| Extra Trees | supervised | no | 0.876 | 0.746 | 0.780 | 0.643 | 0.935 | 25 | 11 |
| Kernel logistic | supervised | yes | 0.754 | 0.741 | 0.682 | 0.500 | 0.773 | 30 | 20 |
| Naive Bayes | supervised | no | 0.837 | 0.737 | 0.674 | 0.432 | 0.729 | 21 | 5 |
| LDA | supervised | yes | 0.909 | 0.735 | 0.654 | 0.593 | 0.769 | 18 | 0 |
| SVM linear | supervised | no | 0.900 | 0.712 | 0.764 | 0.690 | 0.800 | 21 | 7 |
| Ridge classifier | supervised | yes | 0.902 | 0.706 | 0.674 | 0.604 | 0.801 | 18 | 2 |
| Logistic regression | supervised | no | 0.871 | 0.698 | 0.707 | 0.633 | 0.854 | 22 | 10 |
| Nearest centroid | supervised | yes | 0.839 | 0.677 | 0.714 | 0.640 | 0.883 | 22 | 12 |
| Nearest centroid | supervised | no | 0.776 | 0.677 | 0.639 | 0.548 | 0.792 | 22 | 12 |
| Bagged trees | supervised | yes | 0.968 | 0.667 | 0.785 | 0.600 | 0.849 | 18 | 5 |
| SVM linear | supervised | yes | 0.894 | 0.667 | 0.716 | 0.567 | 0.837 | 19 | 7 |
| Isolation Forest | unsupervised | no | 0.674 | 0.657 | 0.655 | 0.525 | 0.728 | 23 | 16 |
| Gradient Boosting | supervised | yes | 0.891 | 0.656 | 0.751 | 0.593 | 0.858 | 20 | 10 |
| Neural network (MLP) | supervised | yes | 0.880 | 0.633 | 0.537 | 0.145 | 0.709 | 19 | 10 |
| Decision tree | supervised | yes | 0.925 | 0.632 | 0.780 | 0.583 | 0.796 | 18 | 8 |
| SGD linear | supervised | no | 0.831 | 0.627 | 0.703 | 0.610 | 0.805 | 21 | 15 |
| Local Outlier Factor | unsupervised | no | 0.637 | 0.625 | 0.571 | 0.549 | 0.340 | 25 | 24 |
| LDA | supervised | no | 0.774 | 0.600 | 0.594 | 0.452 | 0.761 | 18 | 11 |
| Kernel logistic | supervised | no | 0.638 | 0.596 | 0.575 | 0.496 | 0.492 | 31 | 42 |
| SGD linear | supervised | yes | 0.835 | 0.590 | 0.644 | 0.567 | 0.799 | 18 | 12 |
| Ridge classifier | supervised | no | 0.737 | 0.571 | 0.601 | 0.459 | 0.780 | 20 | 19 |
| KNN (k=3) | supervised | no | 0.895 | 0.404 | 0.492 | 0.077 | 0.597 | 22 | 56 |
| KNN (k=7) | supervised | no | 0.972 | 0.400 | 0.496 | 0.081 | 0.652 | 22 | 57 |
| KNN (k=15) | supervised | no | 0.972 | 0.386 | 0.496 | 0.080 | 0.660 | 22 | 61 |
| Naive Bayes | supervised | yes | 0.813 | 0.353 | 0.549 | 0.086 | 0.673 | 18 | 53 |
| Neural network (MLP) | supervised | no | 0.790 | 0.345 | 0.288 | 0.076 | 0.610 | 20 | 65 |
| KNN (k=15) | supervised | yes | 0.972 | 0.337 | 0.495 | 0.076 | 0.649 | 17 | 53 |
| QDA | supervised | yes | 0.874 | 0.337 | 0.540 | 0.081 | 0.551 | 17 | 53 |
| KNN (k=3) | supervised | yes | 0.961 | 0.333 | 0.531 | 0.098 | 0.576 | 17 | 54 |
| KNN (k=7) | supervised | yes | 0.972 | 0.327 | 0.513 | 0.081 | 0.630 | 17 | 56 |

QDA without SMOTE failed on repeated splits (it could not be fitted) and is not listed.

## B. Pure machine learning: only the 5 raw signals (best setting per model)
| Model | SMOTE | Train F1 | Unseen merchant F1 | Avg precision | Found (31) | False alarms |
|---|---|---|---|---|---|---|
| One-Class SVM | no | 0.907 | 0.867 | 0.932 | 26 | 3 |
| SVM RBF | no | 0.930 | 0.848 | 0.876 | 28 | 7 |
| Mahalanobis distance | no | 0.779 | 0.714 | 0.880 | 20 | 5 |
| Random Forest | yes | 0.843 | 0.593 | 0.626 | 16 | 7 |
| Local Outlier Factor | no | 0.463 | 0.450 | 0.193 | 25 | 55 |
| SVM linear | no | 0.662 | 0.435 | 0.479 | 15 | 23 |
| KNN (k=3) | no | 0.911 | 0.407 | 0.602 | 22 | 55 |
| KNN (k=7) | no | 0.972 | 0.400 | 0.650 | 22 | 57 |
| AdaBoost | no | 0.875 | 0.400 | 0.584 | 22 | 57 |
| KNN (k=15) | no | 0.972 | 0.389 | 0.661 | 22 | 60 |
| LDA | no | 0.477 | 0.374 | 0.486 | 17 | 43 |
| Naive Bayes | no | 0.724 | 0.373 | 0.681 | 19 | 52 |
| Isolation Forest | no | 0.338 | 0.361 | 0.264 | 11 | 19 |
| Bagged trees | no | 0.919 | 0.330 | 0.624 | 17 | 55 |
| Neural network (MLP) | yes | 0.823 | 0.324 | 0.513 | 17 | 57 |
| Decision tree | yes | 0.804 | 0.321 | 0.447 | 17 | 58 |
| Extra Trees | no | 0.879 | 0.321 | 0.614 | 17 | 58 |
| Logistic regression | no | 0.697 | 0.308 | 0.483 | 16 | 57 |
| Hist Gradient Boosting | yes | 0.758 | 0.306 | 0.453 | 17 | 63 |
| Gradient Boosting | no | 0.874 | 0.294 | 0.642 | 15 | 56 |

## C. 7 signal inputs plus 32 earlier daily features (best setting per model, earlier search)
| Model | Resampling | Train F1 | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|---|
| AdaBoost | none | 0.995 | 0.915 | 27 | 1 |
| Decision tree | none | 0.936 | 0.915 | 27 | 1 |
| Random Forest | none | 0.967 | 0.889 | 28 | 4 |
| Gradient Boosting | none | 0.964 | 0.857 | 24 | 1 |
| Hist Gradient Boosting | weight | 0.904 | 0.844 | 27 | 6 |
| Extra Trees | none | 0.918 | 0.767 | 23 | 6 |
| SVM RBF | none | 0.986 | 0.757 | 28 | 15 |
| SVM linear | borderline | 0.999 | 0.755 | 20 | 2 |
| LDA | smote | 0.964 | 0.755 | 20 | 2 |
| Logistic regression | none | 0.923 | 0.717 | 19 | 3 |
| KNN (k=15) | none | 0.972 | 0.393 | 23 | 63 |
| Naive Bayes | none | 0.738 | 0.390 | 23 | 64 |
| KNN (k=7) | none | 0.972 | 0.389 | 22 | 60 |
| KNN (k=3) | none | 0.900 | 0.382 | 21 | 58 |
| Neural network (MLP) | none | 0.828 | 0.237 | 19 | 110 |

## D. Hybrids (6 best of each kind, 7 signal inputs)
### stack: A small logistic model weighs both scores

| Model | SMOTE | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|
| Random Forest | no | 0.933 | 28 | 1 |
| Gradient Boosting | no | 0.933 | 28 | 1 |
| Decision tree | yes | 0.931 | 27 | 0 |
| Bagged trees | no | 0.931 | 27 | 0 |
| Extra Trees | no | 0.931 | 27 | 0 |
| Hist Gradient Boosting | yes | 0.931 | 27 | 0 |

### average: The two standardised scores are added

| Model | SMOTE | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|
| Bagged trees | no | 0.931 | 27 | 0 |
| Mahalanobis distance | no | 0.931 | 27 | 0 |
| Random Forest | no | 0.918 | 28 | 2 |
| AdaBoost | yes | 0.918 | 28 | 2 |
| Decision tree | no | 0.915 | 27 | 1 |
| SVM RBF | no | 0.903 | 28 | 3 |

### OR: Flag if either one flags

| Model | SMOTE | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|
| LDA | yes | 0.967 | 29 | 0 |
| AdaBoost | yes | 0.921 | 29 | 3 |
| Decision tree | no | 0.915 | 27 | 1 |
| Bagged trees | no | 0.915 | 27 | 1 |
| Random Forest | no | 0.903 | 28 | 3 |
| Hist Gradient Boosting | yes | 0.903 | 28 | 3 |

### AND: Flag only if both flag

| Model | SMOTE | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|
| SVM RBF | no | 0.931 | 27 | 0 |
| Decision tree | no | 0.931 | 27 | 0 |
| Bagged trees | no | 0.931 | 27 | 0 |
| Random Forest | no | 0.931 | 27 | 0 |
| AdaBoost | no | 0.931 | 27 | 0 |
| One-Class SVM | no | 0.931 | 27 | 0 |

**Read these carefully.** A hybrid at 0.931 with 27 found and 0 false alarms equals the signal-limit part alone:
the model adds nothing. "OR + LDA" (0.967) is the best of hundreds of tries; on 15 repeated splits it fell to 0.87.

## E. Hybrids built on the raw signals (6 best, stack)
| Model | SMOTE | Unseen merchant F1 | Found (31) | False alarms |
|---|---|---|---|---|
| Isolation Forest | no | 0.931 | 27 | 0 |
| Local Outlier Factor | no | 0.931 | 27 | 0 |
| Mahalanobis distance | no | 0.931 | 27 | 0 |
| SVM RBF | no | 0.915 | 27 | 1 |
| Logistic regression | yes | 0.912 | 26 | 0 |
| Decision tree | no | 0.912 | 26 | 0 |

## F. Does SMOTE or another imbalance method help? (average over 7 model types)
| Imbalance method | Mean train F1 | Mean unseen F1 |
|---|---|---|
| borderline SMOTE | 0.851 | 0.621 |
| nothing | 0.879 | 0.674 |
| SMOTE to 50/50 | 0.817 | 0.589 |
| SMOTE to 20% | 0.853 | 0.626 |
| undersampling | 0.778 | 0.585 |
| class weights | 0.839 | 0.618 |

It did not help on average.

## G. How optimistic are the top scores?
| How the setup was chosen | F1 it showed while being picked | F1 on the merchant not used to pick | Found (31) | False alarms |
|---|---|---|---|---|
| Best picked among pure ML (signals only) | 0.815 | 0.800 | 28 | 11 |
| Best picked among ML incl. signal-limit inputs | 0.936 | 0.780 | 23 | 5 |
| Best picked among all setups | 0.954 | 0.714 | 20 | 5 |
| Best picked among all hybrids | 0.954 | 0.714 | 20 | 5 |

When the setup is chosen without looking at a merchant, the score on that merchant is much lower than the
score used to choose it. With 31 positives, small differences between rows mean nothing.

## Files and reproduction
- `python -m pipeline.compare_models` rebuilds `reports/model_comparison_full.csv` (tables B, D, E, and the
  unseen-merchant results of 20 models of table A). Its unseen-merchant F1 equals the earlier saved results
  wherever both exist.
- Table A's repeated splits, and its 8 other models (voting, stacking, Gaussian process, kernel logistic,
  ridge, SGD, nearest centroid, QDA), are saved results in `reports/model_repeated_splits.csv`.
- `reports/model_search_all.csv` holds tables C, F and G (column `features`: signals, rule_hybrid = the
  7 inputs, rule_hybrid_plus32). Saved results of the earlier search; its scripts are not in this repository.
- XGBoost, LightGBM and imbalanced-learn were not installed; SMOTE is written in `compare_models.py`.
