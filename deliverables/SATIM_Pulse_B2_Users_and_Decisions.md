# B2. Users and decisions map
*SATIM Pulse | Added value*

> **The added value is not simply detecting more anomalies. It is helping operators make better decisions.**

The monitoring team is the direct user. Banks, merchants and payment users are beneficiaries. The value is not detecting more anomalies; it is helping operators make better decisions.

| User | Decision | Must see in the first 10 seconds |
|---|---|---|
| Monitoring operator | Which alert do I open first? | Priority queue (top alerts) with level, merchant and a one-line reason |
| Shift supervisor | Is the network healthy? Do I escalate? | Network summary, active incident banner, count of Critical and High alerts |
| Incident / operations manager | Is this a systemic incident? | Grouped related alerts, affected merchants, start time |
| Bank or merchant relations | Which merchant do I contact? | Affected merchants, what changed, since when |
| Management | Is the platform delivering value? | KPI strip: merchants monitored, anomalies detected, alerts reviewed |


## Landing view

- **Top strip:** merchants monitored, transactions analyzed, anomalies detected, high-priority alerts.
- **Center:** network view of merchants (size = activity, color = status, links = related anomalies).
- **Side panel:** priority queue with level and one-line explanation.
- **Banner:** active network incident, when related alerts are grouped.


## Navigation path

Landing view, then open an alert, then the investigation panel (what happened, when, what changed against the baseline, supporting evidence), then related merchants, then a decision (acknowledge, escalate, request investigation, dismiss with a reason), with feedback recorded for evaluation. Show only the decision actions that are implemented.


## Value by group

| Who | Value created |
|---|---|
| SATIM monitoring teams | Less time searching through data; clear investigation priorities |
| Banks and merchants | Better visibility into unusual payment activity and potential disruptions |
| Payment users | Potentially fewer or shorter payment interruptions |
