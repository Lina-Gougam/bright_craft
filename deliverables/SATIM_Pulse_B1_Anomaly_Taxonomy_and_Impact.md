# B1. Anomaly taxonomy and impact matrix
*SATIM Pulse | Added value*

> **SATIM Pulse connects scattered signals into one operational picture, so teams act on what matters instead of treating every anomaly as an isolated event.**

B1 defines the anomaly types SATIM wants operators to act on, what each type means operationally, and how to balance the cost of missing a real issue against the cost of investigating a false alarm.


## Taxonomy: six anomaly types

| Type | Operational meaning | Cost of a miss | Cost of a false alarm | Suggested action |
|---|---|---|---|---|
| Interruption | Activity suddenly stops or nearly stops | A service interruption goes unnoticed; response to affected merchants is delayed | Unnecessary outage checks or escalation | Check merchant, terminal and channel status |
| Sudden drop | Sharp decline from expected activity | Lost transaction volume continues; merchant support is delayed | Follow-up on normal variation (closure, schedule change) | Verify merchant context; contact merchant or bank |
| Gradual decline | Activity declines over time | A developing merchant-activity problem is noticed late | Unnecessary account-management outreach | Account follow-up; monitor trend |
| Rejection rise | Rejected transactions increase | More payment attempts fail before support investigates | Investigation with merchant, acquirer or network team for nothing | Review rejection codes and channel health |
| Surge | Activity or amount rises unexpectedly | Capacity pressure or unusual load is not reviewed promptly | Unnecessary capacity checks or promotion inquiries | Confirm context; check capacity |
| Atypical | Unusual behavior not covered by another type | An unclassified operational issue is missed | Analyst time on a pattern with no confirmed impact | Manual review and classification |

These are operational interpretations, not confirmed causes. Explanations describe deviations from a merchant's normal behavior; they do not establish causality.


## Criticality levels and alert filtering

- **Critical:** high anomaly score and impact in the top 10%, plus a dedicated rule for high-volume interruptions.
- **High:** anomaly score of at least 0.70.
- **Medium:** other flagged anomalies.
- **Low / Watch:** defined in the data model but not assigned to flagged anomalies today. Recommended policy: use it for near-threshold, unflagged items, visible on demand and hidden from the default alert list.
- The anomalies list excludes watch items by default and can be filtered by type, level and score. Related alerts are grouped to reduce duplicate triage.


## Miss versus false alarm

- A false alarm costs one analyst review. A missed anomaly lets a disruption reach more transactions and merchants before anyone acts.
- Policy: favor detection (recall) within a daily alert budget the team can actually review. Prioritization orders the queue so the most critical alerts are seen first.


## Evaluation evidence and its limits

- The One-Class SVM found 27 of 31 labelled anomalies with 2 false alarms.
- The rule-based model reports an F1-score of 0.93 with no false alarms.
- Limits: the labelled sample is small (31 positives across 7 merchants in one week) and the test days are unlabelled, so test-set accuracy is not established. Present these as development results, not as proven production performance.


## To confirm with SATIM

- Monetary cost of a missed event: analyst time, merchant disruption, delayed detection.
- Which anomaly types SATIM wants acted on first, and the owner and action for each.
- How Low / Watch should behave in operations.
- Until confirmed, label all monetary costs as **to be confirmed**, not as established figures.
