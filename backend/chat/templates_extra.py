"""FR/EN templates for the extra tools.

Each renderer returns (answer, printed_numbers). Every number printed here is
also in the tool evidence, so chat.guard.verify_output accepts it.
Numbers use commas for thousands in both languages (the guard parses commas).
"""

from __future__ import annotations

from typing import Any, Callable

from chat.guard import PrintedNumber
from chat.refusals import get_refusal_message
from chat.templates import format_readable_date
from chat.tools import ToolResult

Rendered = tuple[str, list[PrintedNumber]]

TYPE_LABELS = {
    "en": {
        "sudden_drop": "sudden drop",
        "surge": "surge",
        "rejection_rise": "rejection rise",
        "interruption": "interruption",
        "atypical": "atypical",
        "gradual_decline": "gradual decline",
    },
    "fr": {
        "sudden_drop": "chute brutale",
        "surge": "pic inhabituel",
        "rejection_rise": "hausse des refus",
        "interruption": "interruption",
        "atypical": "atypique",
        "gradual_decline": "baisse progressive",
    },
}
DIRECTION = {
    "en": {"up": "up", "down": "down", "flat": "unchanged"},
    "fr": {"up": "en hausse", "down": "en baisse", "flat": "stable"},
}


def _n(x: float) -> str:
    return f"{x:,.0f}"


def _p(x: float) -> str:
    return f"{x:.1f}"


def _nodata(lang: str) -> Rendered:
    return get_refusal_message("no_data", lang), []


def _label(lang: str, t: Any) -> str:
    return TYPE_LABELS[lang].get(str(t), str(t).replace("_", " "))


def render_list_anomalies(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    head = (
        f"Anomalies found: {d['count']}." if language == "en" else f"Anomalies trouvées : {d['count']}."
    )
    lines = [head]
    for it in d["items"]:
        nums.append(PrintedNumber(float(it["impact_dzd"])))
        d_txt = format_readable_date(it["date"], language)
        if language == "en":
            lines.append(
                f"- {it['merchant_id']} on {d_txt}: {_label('en', it['type'])} "
                f"({it['level']}), impact {_n(it['impact_dzd'])} DZD"
            )
        else:
            lines.append(
                f"- {it['merchant_id']} le {d_txt} : {_label('fr', it['type'])} "
                f"({it['level']}), impact {_n(it['impact_dzd'])} DZD"
            )
    return "\n".join(lines), nums


def render_what_changed(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [
        PrintedNumber(float(d[k]))
        for k in (
            "window_days", "txn_this", "txn_prev", "txn_change_pct", "amount_change_pct",
            "rej_this_pct", "rej_prev_pct",
        )
    ]
    dr = DIRECTION[language]
    this_start = format_readable_date(d["this_start"], language)
    this_end = format_readable_date(d["this_end"], language)
    prev_start = format_readable_date(d["prev_start"], language)
    prev_end = format_readable_date(d["prev_end"], language)
    if language == "en":
        text = (
            f"From {this_start} to {this_end} compared with {prev_start} to "
            f"{prev_end} ({d['window_days']} days each): transactions are "
            f"{dr[d['txn_direction']]} {_p(d['txn_change_pct'])}% ({_n(d['txn_this'])} vs "
            f"{_n(d['txn_prev'])}), amount is {dr[d['amount_direction']]} "
            f"{_p(d['amount_change_pct'])}%, and the rejection rate is {_p(d['rej_this_pct'])}% "
            f"vs {_p(d['rej_prev_pct'])}% ({dr[d['rej_direction']]})."
        )
    else:
        text = (
            f"Du {this_start} au {this_end} par rapport au {prev_start} au "
            f"{prev_end} ({d['window_days']} jours chacun) : les transactions sont "
            f"{dr[d['txn_direction']]} de {_p(d['txn_change_pct'])}% ({_n(d['txn_this'])} contre "
            f"{_n(d['txn_prev'])}), le montant est {dr[d['amount_direction']]} de "
            f"{_p(d['amount_change_pct'])}%, et le taux de refus est de {_p(d['rej_this_pct'])}% "
            f"contre {_p(d['rej_prev_pct'])}% ({dr[d['rej_direction']]})."
        )
    return text, nums


def render_forecast_summary(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    if d["count"] == 0:
        s_txt = format_readable_date(d["start_date"], language) if d.get("start_date") else ""
        e_txt = format_readable_date(d["end_date"], language) if d.get("end_date") else ""
        text = (
            f"No expected drops between {s_txt} and {e_txt}."
            if language == "en"
            else f"Aucune baisse attendue entre le {s_txt} et le {e_txt}."
        )
        return text, nums
    head = (
        f"Early-warning estimates from the watch list ({d['count']}):"
        if language == "en"
        else f"Estimations d'alerte précoce issues de la liste de suivi ({d['count']}) :"
    )
    lines = [head]
    for it in d["items"]:
        level = it.get("alert_level") or "watch"
        if language == "fr":
            level = {"likely": "probable", "watch": "à surveiller"}.get(level, level)
        d_txt = format_readable_date(it["date"], language)
        lines.append(
            f"- {it['merchant_id']} ({d_txt}), {level}"
        )
    return "\n".join(lines), nums


def render_compare_merchants(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    a, b = d["a"], d["b"]
    nums = [
        PrintedNumber(float(a["txn_per_day"])), PrintedNumber(float(b["txn_per_day"])),
        PrintedNumber(float(a["rej_pct"])), PrintedNumber(float(b["rej_pct"])),
        PrintedNumber(float(a["avg_amount"])), PrintedNumber(float(b["avg_amount"])),
    ]
    en = language == "en"
    if d["vs_peers"]:
        nums.append(PrintedNumber(float(d["peer_count"])))
        who_b = (
            f"its peers ({d['peer_count']} other merchants in {d['category']})"
            if en
            else f"ses pairs ({d['peer_count']} autres commerçants de {d['category']})"
        )
    else:
        who_b = d["b_id"]
    w_start = format_readable_date(d["window_start"], language)
    w_end = format_readable_date(d["window_end"], language)
    period = (
        f"from {w_start} to {w_end}"
        if en
        else f"du {w_start} au {w_end}"
    )
    if en:
        text = (
            f"{d['a_id']} vs {who_b}, {period}: {_p(a['txn_per_day'])} vs {_p(b['txn_per_day'])} "
            f"transactions per active day; rejection rate {_p(a['rej_pct'])}% vs "
            f"{_p(b['rej_pct'])}%; average amount {_n(a['avg_amount'])} vs {_n(b['avg_amount'])} DZD."
        )
    else:
        text = (
            f"{d['a_id']} contre {who_b}, {period} : {_p(a['txn_per_day'])} contre "
            f"{_p(b['txn_per_day'])} transactions par jour actif ; taux de refus "
            f"{_p(a['rej_pct'])}% contre {_p(b['rej_pct'])}% ; montant moyen "
            f"{_n(a['avg_amount'])} contre {_n(b['avg_amount'])} DZD."
        )
    if "health" in a and "health" in b:
        nums += [PrintedNumber(float(a["health"])), PrintedNumber(float(b["health"]))]
        text += (
            f" Health score: {_p(a['health'])} vs {_p(b['health'])}."
            if en
            else f" Score de santé : {_p(a['health'])} contre {_p(b['health'])}."
        )
    text += (
        " These differences are linked with the period shown, not proof of a reason."
        if en
        else " Ces écarts sont liés à la période affichée et ne prouvent aucune raison."
    )
    return text, nums


def render_get_clusters(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums: list[PrintedNumber] = []
    lines = ["Main anomaly groups:" if language == "en" else "Principaux groupes d'anomalies :"]
    for it in d["items"]:
        part = f"- {it['name']}"
        if "size" in it:
            nums.append(PrintedNumber(float(it["size"])))
            part += f", {it['size']} anomalies"
        lines.append(part)
    return "\n".join(lines), nums


def render_get_holiday_effect(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums: list[PrintedNumber] = []
    parts: list[str] = []
    en = language == "en"
    if d.get("network"):
        n = d["network"]
        nums += [PrintedNumber(float(n[k])) for k in ("holiday_median", "normal_median", "effect")]
        parts.append(
            f"On holiday-window days, activity is {n['holiday_median']} of its usual level, "
            f"against {n['normal_median']} on comparable normal days (effect {n['effect']}). "
            f"This estimate uses {n.get('data_source') or 'available'} data and rests on one holiday."
            if en
            else f"Pendant les jours proches d'un jour férié, l'activité atteint {n['holiday_median']} "
            f"de son niveau habituel, contre {n['normal_median']} les jours normaux comparables "
            f"(effet {n['effect']}). Cette estimation utilise les données {n.get('data_source') or 'disponibles'} "
            "et repose sur un seul jour férié."
        )
    for c in d.get("clusters", []):
        nums.append(PrintedNumber(float(c["holiday_lift"])))
        parts.append(
            f"- {c['name']}: {c['holiday_lift']} times more frequent in holiday weeks."
            if en
            else f"- {c['name']} : {c['holiday_lift']} fois plus fréquent pendant les semaines de fêtes."
        )
    return "\n".join(parts), nums


def render_get_segment(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    text = (
        f"{d['merchant_id']} belongs to the segment: {d['segment_name']}."
        if language == "en"
        else f"{d['merchant_id']} appartient au segment : {d['segment_name']}."
    )
    return text, []


RENDERERS: dict[str, Callable[..., Rendered]] = {
    "list_anomalies": render_list_anomalies,
    "what_changed": render_what_changed,
    "forecast_summary": render_forecast_summary,
    "compare_merchants": render_compare_merchants,
    "get_clusters": render_get_clusters,
    "get_holiday_effect": render_get_holiday_effect,
    "get_segment": render_get_segment,
}
