"""Task I: one-click merchant brief for the bank. Built only from metrics the pipeline has already
computed (flagged days, estimated impact, contactless drafts, slow degradation warnings, shared
incidents, forecast) -- no new model, no extra computation, nothing recomputed here. The merchant
health score/band is deliberately left out of this report.

Markdown is the format: the project's one existing export (export/anomalies.csv) is tabular data
for a spreadsheet, not a document a banker reads, so there was no existing report format to reuse."""
from __future__ import annotations

DISCLAIMER = ("This brief is generated entirely from the platform's own computed metrics. It reports "
              "operational anomalies only; it is not a determination of wrongdoing, a credit decision, "
              "or a confirmed loss.")


def render(data: dict) -> str:
    m = data["merchant"]
    lines = [f"# Merchant Brief: {m['merchant_id']}", "",
             f"*Generated {data['generated_at']} (UTC). Operational anomaly monitoring only.*", "",
             "## Profile",
             f"- Category: {m.get('category') or 'Unknown'}",
             f"- Active since: {m.get('first_seen')}",
             f"- Last seen: {m.get('last_seen')}",
             f"- Active days: {m.get('active_days')}",
             f"- New merchant (limited own history): {'yes' if m.get('is_new') else 'no'}", ""]

    baseline = data.get("new_merchant_baseline")
    if baseline:
        lines += ["## New-merchant baseline (peer estimate)",
                  f"- Method: {baseline['method']} (own-history weight {float(baseline['own_weight']):.2f})",
                  f"- Most recent usual daily count / amount: {float(baseline['usual_count']):.1f} / "
                  f"{float(baseline['usual_amount']):,.0f} DZD",
                  f"- {baseline['explanation']}", ""]

    lines.append(f"## Flagged days (total: {data['anomaly_count']})")
    if data["anomalies"]:
        lines += ["", "| Date | Type | Level | Estimated impact (DZD) |", "|---|---|---|---|"]
        for a in data["anomalies"]:
            lines.append(f"| {a['date']} | {a['type']} | {a['level']} | {float(a['impact_dzd']):,.0f} |")
        lines.append("")
    else:
        lines += ["", "No flagged day for this merchant in the data.", ""]

    lines += ["## Estimated impact",
              f"- Total estimated impact (flagged days): {float(data['total_impact_dzd']):,.0f} DZD "
              "(an estimate, not a confirmed loss)",
              f"- Active incidents involving this merchant: {data['active_incident_count']}", ""]

    contactless = data.get("contactless")
    if contactless:
        lines += ["## Contactless limit (unconfirmed draft)",
                  f"- {contactless['payments']} accepted payment(s) above "
                  f"{float(contactless['limit_dzd']):,.0f} DZD between {contactless['first_date']} and "
                  f"{contactless['last_date']}",
                  "- The limit is pending confirmation with SATIM; no message has been sent.", ""]

    slow = data.get("slow_degradation") or []
    if slow:
        lines.append("## Slow degradation warnings")
        for w in slow:
            lines.append(f"- {w['worst_signal']}: persistent since {w['start_date']}, now "
                         f"{float(w['ratio_now']):.2f}x usual, projected {float(w['projected_ratio_in_7_days']):.2f}x "
                         "usual in 7 days if nothing changes. Separate from the daily flag.")
        lines.append("")

    shared = data.get("shared_incidents") or []
    if shared:
        lines.append("## Linked shared incidents")
        for s in shared:
            lines.append(f"- {s['date']}: {s['scope']} {s['value']}, {float(s['observed_rate']) * 100:.1f}% "
                         f"declined vs {float(s['usual_rate']) * 100:.1f}% usual across affected merchants. "
                         "This merchant's own flag is unchanged by this shared detection.")
        lines.append("")

    forecast = data.get("forecast") or []
    if forecast:
        lines.append("## 7-day forecast (transactions, an estimate)")
        for f in forecast:
            flag = " -- expected drop" if f.get("alert") == "expected_drop" else ""
            lines.append(f"- {f['date']}: {float(f['value']):.0f} ({float(f['low']):.0f} to "
                         f"{float(f['high']):.0f}){flag}")
        lines.append("")

    lines += ["---", f"*{DISCLAIMER}*"]
    return "\n".join(lines)
