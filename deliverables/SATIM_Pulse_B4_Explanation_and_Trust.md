# B4. Explanation standard and trust
*SATIM Pulse | Added value*

> **We do not want SATIM to blindly trust an AI-generated alert. We provide transparent evidence that helps its experts make informed decisions.**

An AI system that raises many unexplained alerts creates work instead of reducing it. Every flagged anomaly therefore carries an explanation a non-technical operator can verify.


## Explanation template

- **What happened:** metric, merchant, size of deviation, date and time.
- **Compared with:** the merchant's own usual level, with the period used.
- **Supporting signals:** other indicators that also changed (rejections, active hours, channel mix).
- **Also affected:** number of related merchants, only if true.
- **Suggested next step:** the action the operator can take.
- **Confidence:** High, Medium or Low, based on the size and duration of the deviation.


## Wording rules

| Use | Never use |
|---|---|
| "Unusual compared with this merchant's normal", "possible", "consistent with", "needs review" | "Fraud", "attack", "hack", "suspicious", "guilty" |
| Numbers, baseline and period for every claim | "Certainly", "proves", "the root cause is" |
| "The data shows a change"; leave causes to the investigation | "The AI decided" or any black-box phrasing |
| Plain operational terms; technical detail on request | Raw model jargon in operator text (scores, CUSUM, z-score, residual) |


## Building trust

| Dimension | What SATIM needs |
|---|---|
| Explainability | Understand why an alert was generated: actual value, baseline, deviation, period |
| Reliability | Evaluate false positives and missed anomalies with precision, recall, F1 and false-positive rate |
| Security | Protect sensitive payment and merchant information; deploy within SATIM's controlled infrastructure |
| Human control | Operators validate alerts and make the final escalation decisions |

An anomaly is a signal that requires investigation, not a confirmed outage.


## Adoption path

- **Phase 1, historical data pilot:** test detection and explanations on authorized historical data.
- **Phase 2, controlled evaluation:** compare alerts with incidents validated by operational experts.
- **Phase 3, limited deployment:** connect an approved data source and evaluate the workflow with a small group of operators.
- **Phase 4, expansion:** broaden deployment after validating performance, security and operational value.


## Key messages

- An operational incident does not always begin with a complete system failure. Sometimes it begins with small changes in transaction activity, rejection rates or payment channels.
- SATIM Pulse connects these signals instead of treating every anomaly as an isolated event.
- Instead of asking operators to search manually, SATIM Pulse gives them a structured starting point: what changed, where, what evidence supports the alert, and what deserves attention first.
- We do not want SATIM to blindly trust an AI-generated alert. We provide transparent evidence that helps its experts make informed decisions.
- SATIM Pulse transforms payment anomalies into explainable, prioritized operational decisions.

*Present cross-merchant grouping, prioritization and the investigation workflow as working features only if the prototype demonstrates them.*
