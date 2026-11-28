"""Plain-language English and French templates with tracked numbers."""

from __future__ import annotations

from datetime import date
from typing import Any

from chat import CURRENCY
from chat.guard import PrintedNumber
from chat.tools import ToolResult


def format_readable_date(value: str, language: str = "en") -> str:
    parsed = date.fromisoformat(value[:10])
    if language == "fr":
        weekdays = {
            "Mon": "lun.",
            "Tue": "mar.",
            "Wed": "mer.",
            "Thu": "jeu.",
            "Fri": "ven.",
            "Sat": "sam.",
            "Sun": "dim.",
        }
        months = {
            "Jan": "janv.",
            "Feb": "févr.",
            "Mar": "mars",
            "Apr": "avr.",
            "May": "mai",
            "Jun": "juin",
            "Jul": "juil.",
            "Aug": "août",
            "Sep": "sept.",
            "Oct": "oct.",
            "Nov": "nov.",
            "Dec": "déc.",
        }
        return f"{weekdays[parsed.strftime('%a')]} {parsed.day} {months[parsed.strftime('%b')]}"
    return f"{parsed.strftime('%a')} {parsed.day} {parsed.strftime('%b')}"


class NumberTracker:
    def __init__(self) -> None:
        self.printed: list[PrintedNumber] = []

    def int_val(self, value: int | float) -> str:
        rounded = int(round(float(value)))
        self.printed.append(PrintedNumber(float(rounded)))
        return f"{rounded}"

    def float_val(self, value: int | float) -> str:
        number = float(value)
        if number.is_integer():
            return self.int_val(number)
        rounded = round(number, 1)
        self.printed.append(PrintedNumber(rounded))
        return f"{rounded:.1f}"

    def money(self, value: int | float) -> str:
        rounded = int(round(float(value)))
        self.printed.append(PrintedNumber(float(rounded)))
        return f"{rounded:,} {CURRENCY}"

    def percent(self, value: float) -> str:
        rounded = round(float(value) * 100.0, 1)
        self.printed.append(PrintedNumber(float(value), is_percent=True))
        return f"{rounded:.1f}%"


def render_top_incidents(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    items = result.data if isinstance(result.data, list) else []
    if result.empty or not items:
        cat = (
            result.evidence[0].get("fields", {}).get("category")
            if result.evidence and isinstance(result.evidence[0], dict)
            else None
        )
        if cat:
            return (
                f"Aucun incident correspondant n'a été trouvé pour {cat}."
                if language == "fr"
                else f"No matching incidents were found for {cat}.",
                tracker.printed,
            )
        return (
            "Aucun incident ne correspond à cette sélection."
            if language == "fr"
            else "No incidents matched that selection.",
            tracker.printed,
        )
    count = tracker.int_val(len(items))
    lines: list[str] = []
    for item in items:
        merchant_count = tracker.int_val(item.get("merchant_count", 0))
        impact = tracker.money(item.get("impact_dzd", 0))
        start = format_readable_date(item["start_date"], language)
        end = format_readable_date(item["end_date"], language)
        merchants = ", ".join(str(merchant) for merchant in item.get("merchants", [])[:3])
        if language == "fr":
            levels = {"critical": "critique", "high": "élevé", "medium": "moyen", "low": "faible"}
            statuses = {
                "active": "actif",
                "recovering": "en reprise",
                "resolved": "résolu",
                "acknowledged": "pris en compte",
                "dismissed": "écarté",
                "monitoring": "surveillance",
            }
            level = levels.get(str(item["level"]).lower(), item["level"])
            status = statuses.get(str(item["status"]).lower(), item["status"])
            merchant_label = "commerçant" if merchant_count == "1" else "commerçants"
            lines.append(
                f"Incident {item['id']} ({level}, {status}) du {start} au {end} : "
                f"{merchant_count} {merchant_label} ({merchants}), impact estimé d'environ {impact}."
            )
        else:
            merchant_label = "merchant" if merchant_count == "1" else "merchants"
            lines.append(
                f"Incident {item['id']} ({item['level']}, {item['status']}) from {start} to {end}: "
                f"{merchant_count} {merchant_label} ({merchants}), estimated impact about {impact}."
            )
    if language == "fr":
        heading = f"Incident principal ({count}) : " if len(items) == 1 else f"Incidents principaux ({count}) : "
    else:
        heading = f"Top incident ({count}): " if len(items) == 1 else f"Top incidents ({count}): "
    return heading + " ".join(lines), tracker.printed


def _explain_deviation_sentence(
    tracker: NumberTracker,
    pct: float | None,
    observed: float,
    expected: float,
    language: str,
) -> str:
    if pct is None:
        if expected == 0:
            return ""
        pct = round((observed - expected) / expected * 100.0, 1)
    abs_pct = abs(float(pct))
    pct_str = tracker.float_val(abs_pct)
    if language == "fr":
        direction = "au-dessus du niveau habituel" if pct > 0 else "en dessous du niveau habituel"
        return f" Cela représente {pct_str}% {direction}."
    direction = "above normal" if pct > 0 else "below normal"
    return f" That is {pct_str}% {direction}."


def render_explain_anomaly(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty and isinstance(result.data, dict) and result.note == "missing_anomaly_on_date":
        merchant_id = result.data["merchant_id"]
        req_date = result.data.get("requested_date")
        latest_date = result.data.get("latest_anomaly_date")
        if language == "fr":
            if req_date and latest_date:
                req_txt = format_readable_date(req_date, "fr").rstrip(".")
                lat_txt = format_readable_date(latest_date, "fr").rstrip(".")
                return (
                    f"Aucune anomalie n'a été trouvée pour {merchant_id} le {req_txt}. "
                    f"La dernière anomalie enregistrée pour {merchant_id} date du {lat_txt}.",
                    tracker.printed,
                )
            if req_date:
                req_txt = format_readable_date(req_date, "fr").rstrip(".")
                return (
                    f"Aucune anomalie n'a été trouvée pour {merchant_id} le {req_txt}, "
                    "et aucune anomalie précédente n'est enregistrée pour ce commerçant.",
                    tracker.printed,
                )
            return f"Aucune anomalie n'est enregistrée pour {merchant_id}.", tracker.printed

        if req_date and latest_date:
            req_txt = format_readable_date(req_date, "en")
            lat_txt = format_readable_date(latest_date, "en")
            return (
                f"No anomaly was found for {merchant_id} on {req_txt}. "
                f"The most recent anomaly for {merchant_id} was on {lat_txt}.",
                tracker.printed,
            )
        if req_date:
            req_txt = format_readable_date(req_date, "en")
            return (
                f"No anomaly was found for {merchant_id} on {req_txt}, "
                "and no previous anomaly is recorded for this merchant.",
                tracker.printed,
            )
        return f"No anomaly is recorded for {merchant_id}.", tracker.printed

    items = result.data if isinstance(result.data, list) else []
    if result.empty or not items:
        return (
            "Aucune anomalie ne correspond à cette sélection."
            if language == "fr"
            else "No anomaly record was found for that selection.",
            tracker.printed,
        )

    rate_indicators = {"declined share", "rejection_rate"}
    amount_indicators = {"dzd (median amount)", "total_amount", "amount", "amount in 5 days"}
    indicators_en = {
        "transaction_count": "transactions",
        "txn_count": "transactions",
        "transactions": "transactions",
        "transactions in 5 days": "transactions over 5 days",
        "transactions in the low run": "transactions over recent days",
        "total_amount": "transaction amount",
        "amount": "transaction amount",
        "dzd (median amount)": "typical transaction amount",
        "amount in 5 days": "transaction amount over 5 days",
        "rejection_rate": "declined transactions",
        "declined share": "declined transactions",
    }
    indicators_fr = {
        "transaction_count": "transactions",
        "txn_count": "transactions",
        "transactions": "transactions",
        "transactions in 5 days": "transactions sur 5 jours",
        "transactions in the low run": "transactions sur les derniers jours",
        "total_amount": "montant des transactions",
        "amount": "montant des transactions",
        "dzd (median amount)": "montant médian par transaction",
        "amount in 5 days": "montant des transactions sur 5 jours",
        "rejection_rate": "de transactions refusées",
        "declined share": "de transactions refusées",
    }

    sentences = []
    for item in items:
        merchant = item["merchant"]["id"]
        category = item["merchant"].get("category") or ""
        who = f"{merchant} ({category})" if category else merchant
        ind_raw = item.get("indicator") or ""
        ind_key = ind_raw.lower().strip()
        indicator = (indicators_fr if language == "fr" else indicators_en).get(
            ind_key,
            "d'activité" if language == "fr" else "activity",
        )
        impact = tracker.money(item.get("impact_dzd", 0))
        date_text = format_readable_date(item["date"], language)
        observed_value = item.get("observed")
        expected_value = item.get("expected")
        change_pct = item.get("change_pct")

        if observed_value is not None and expected_value is not None:
            if ind_key in rate_indicators:
                obs_str = tracker.percent(observed_value)
                exp_str = tracker.percent(expected_value)
            elif ind_key in amount_indicators:
                obs_str = tracker.money(observed_value)
                exp_str = tracker.money(expected_value)
            else:
                obs_str = tracker.float_val(observed_value)
                exp_str = tracker.float_val(expected_value)

            dev_sentence = _explain_deviation_sentence(
                tracker, change_pct, float(observed_value), float(expected_value), language
            )
            if language == "fr":
                sentences.append(
                    f"{who} a enregistré {obs_str} {indicator} le {date_text}, "
                    f"contre environ {exp_str} un jour habituel.{dev_sentence} "
                    f"Impact estimé : {impact}."
                )
            else:
                sentences.append(
                    f"{who} had {obs_str} {indicator} on {date_text}, "
                    f"against about {exp_str} on a usual day.{dev_sentence} "
                    f"Estimated impact: {impact}."
                )
        else:
            if language == "fr":
                sentences.append(
                    f"{who} a présenté une activité inhabituelle le {date_text}. "
                    f"Impact estimé : {impact}."
                )
            else:
                sentences.append(
                    f"{who} had an unusual activity pattern on {date_text}. "
                    f"Estimated impact: {impact}."
                )
    return " ".join(sentences), tracker.printed


def render_merchant_status(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty or not isinstance(result.data, dict):
        if result.note == "missing_merchant":
            return (
                "Veuillez préciser l'identifiant du commerçant."
                if language == "fr"
                else "Please specify a merchant ID.",
                tracker.printed,
            )
        if result.note == "unknown_merchant":
            return (
                "Je n'ai pas de commerçant avec cet identifiant."
                if language == "fr"
                else "I do not have a merchant with that ID.",
                tracker.printed,
            )
        return (
            "Aucune donnée de statut n'est disponible."
            if language == "fr"
            else "No merchant status data is available.",
            tracker.printed,
        )
    data = result.data
    score = data.get("health_score")
    score_text = tracker.float_val(score) if score is not None else None
    active_anom_cnt = tracker.int_val(data.get("active_anomaly_count", 0))
    recent_anom_cnt = tracker.int_val(data.get("recent_anomaly_count", data.get("active_anomaly_count", 0)))
    active_inc_cnt = tracker.int_val(data.get("active_incident_count", 0))
    total_inc_cnt = tracker.int_val(data.get("total_incidents", 0))
    date_text = format_readable_date(data["health_date"], language) if data.get("health_date") else ""
    top_inc = data.get("top_incident")
    latest_anom = data.get("latest_anomaly")

    type_labels = {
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

    if language == "fr":
        bands = {"green": "bon", "amber": "à surveiller", "red": "critique", "healthy": "bon", "watch": "à surveiller", "critical": "critique"}
        levels = {"critical": "critique", "high": "élevé", "medium": "moyen", "low": "faible"}
        statuses = {
            "active": "actif",
            "recovering": "en reprise",
            "resolved": "résolu",
            "acknowledged": "pris en compte",
            "dismissed": "écarté",
        }
        band_raw = str(data.get("health_band") or "").lower()
        band = bands.get(band_raw, band_raw or "inconnu")
        date_part = f" au {date_text}" if date_text else ""
        health_part = (
            f"a un score de santé de {score_text} ({band}){date_part}"
            if score_text
            else f"a un statut {band}{date_part}"
        )

        if int(active_inc_cnt) > 0 and top_inc:
            inc_lvl = levels.get(str(top_inc["level"]).lower(), str(top_inc["level"]).lower())
            inc_st = statuses.get(str(top_inc["status"]).lower(), str(top_inc["status"]).lower())
            inc_word = "incident actif" if active_inc_cnt == "1" else "incidents actifs"
            inc_part = f"{active_inc_cnt} {inc_word} (principal : {top_inc['id']}, {inc_lvl}, {inc_st})"
        elif int(total_inc_cnt) > 0 and top_inc:
            inc_st = statuses.get(str(top_inc["status"]).lower(), str(top_inc["status"]).lower())
            inc_word = "incident passé" if total_inc_cnt == "1" else "incidents passés"
            inc_part = f"aucun incident actif ({total_inc_cnt} {inc_word}, dernier : {top_inc['id']} {inc_st})"
        else:
            inc_part = "aucun incident enregistré"

        if int(recent_anom_cnt) > 0 and latest_anom:
            lat_d = format_readable_date(latest_anom["date"], "fr")
            lat_t = type_labels["fr"].get(str(latest_anom["type"]), str(latest_anom["type"]))
            anom_word = "anomalie récente" if recent_anom_cnt == "1" else "anomalies récentes"
            anom_part = (
                f"{active_anom_cnt} anomalie(s) active(s) et {recent_anom_cnt} {anom_word} "
                f"(dernière le {lat_d} : {lat_t})"
            )
        else:
            anom_part = "aucune anomalie récente"

        return (
            f"{data['merchant_id']} ({data.get('category', '')}) {health_part}. "
            f"Incidents : {inc_part}. Anomalies : {anom_part}.",
            tracker.printed,
        )

    band_raw = str(data.get("health_band") or "")
    date_part = f" as of {date_text}" if date_text else ""
    health_part = (
        f"has a health score of {score_text} ({band_raw}){date_part}"
        if score_text
        else f"has a {band_raw} status{date_part}"
    )

    if int(active_inc_cnt) > 0 and top_inc:
        inc_word = "active incident" if active_inc_cnt == "1" else "active incidents"
        inc_part = (
            f"{active_inc_cnt} {inc_word} "
            f"(top: {top_inc['id']}, {top_inc['level']}, {top_inc['status']})"
        )
    elif int(total_inc_cnt) > 0 and top_inc:
        inc_word = "recent incident" if total_inc_cnt == "1" else "recent incidents"
        inc_part = (
            f"no active incidents ({total_inc_cnt} {inc_word}, "
            f"latest: {top_inc['id']}, {top_inc['status']})"
        )
    else:
        inc_part = "no recorded incidents"

    if int(recent_anom_cnt) > 0 and latest_anom:
        lat_d = format_readable_date(latest_anom["date"], "en")
        lat_t = type_labels["en"].get(str(latest_anom["type"]), str(latest_anom["type"]))
        anom_word = "recent anomaly" if recent_anom_cnt == "1" else "recent anomalies"
        active_word = "active anomaly" if active_anom_cnt == "1" else "active anomalies"
        anom_part = (
            f"{active_anom_cnt} {active_word} and {recent_anom_cnt} {anom_word} "
            f"(most recent on {lat_d}: {lat_t})"
        )
    else:
        anom_part = "no recent anomalies"

    return (
        f"{data['merchant_id']} ({data.get('category', '')}) {health_part}. "
        f"Incidents: {inc_part}. Anomalies: {anom_part}.",
        tracker.printed,
    )


def render_total_impact(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty or not isinstance(result.data, dict):
        if result.note == "unknown_merchant":
            return (
                "Je n'ai pas de commerçant avec cet identifiant."
                if language == "fr"
                else "I do not have a merchant with that ID.",
                tracker.printed,
            )
        return (
            "Aucun montant à risque n'est disponible pour cette période."
            if language == "fr"
            else "No money at risk is available for that period.",
            tracker.printed,
        )
    data = result.data
    amount = tracker.money(data["total_impact_dzd"])
    inc_count = tracker.int_val(data["incident_count"])
    anom_count_raw = data.get("anomaly_count")
    anom_count = tracker.int_val(anom_count_raw) if anom_count_raw is not None else None
    period_mode = data.get("period_mode", "as_of")
    start_txt = format_readable_date(data["start_date"], language) if data.get("start_date") else ""
    end_txt = format_readable_date(data["end_date"], language) if data.get("end_date") else ""

    if period_mode == "as_of":
        period_en = f"as of {start_txt}" if start_txt else ""
        period_fr = f"au {start_txt}" if start_txt else ""
    elif period_mode == "single_day" or start_txt == end_txt:
        period_en = f"on {start_txt}" if start_txt else ""
        period_fr = f"le {start_txt}" if start_txt else ""
    else:
        period_en = f"from {start_txt} to {end_txt}"
        period_fr = f"du {start_txt} au {end_txt}"

    scope_parts_en: list[str] = []
    scope_parts_fr: list[str] = []
    if data.get("merchant_id"):
        scope_parts_en.append(f"for {data['merchant_id']}")
        scope_parts_fr.append(f"pour {data['merchant_id']}")
    if data.get("category"):
        scope_parts_en.append(f"in {data['category']}")
        scope_parts_fr.append(f"dans {data['category']}")
    scope_en = (" " + " ".join(scope_parts_en)) if scope_parts_en else ""
    scope_fr = (" " + " ".join(scope_parts_fr)) if scope_parts_fr else ""

    if period_mode == "as_of":
        inc_label_en = "active incident" if inc_count == "1" else "active incidents"
        inc_label_fr = "incident actif" if inc_count == "1" else "incidents actifs"
    else:
        inc_label_en = "incident" if inc_count == "1" else "incidents"
        inc_label_fr = "incident" if inc_count == "1" else "incidents"

    if anom_count is not None:
        anom_label_en = "anomaly" if anom_count == "1" else "anomalies"
        anom_label_fr = "anomalie" if anom_count == "1" else "anomalies"
        counts_en = f"{inc_count} {inc_label_en} ({anom_count} {anom_label_en})"
        counts_fr = f"{inc_count} {inc_label_fr} ({anom_count} {anom_label_fr})"
    else:
        counts_en = f"{inc_count} {inc_label_en}"
        counts_fr = f"{inc_count} {inc_label_fr}"

    if language == "fr":
        return (
            f"Impact financier estimé{scope_fr} {period_fr} : environ {amount}, sur {counts_fr}.",
            tracker.printed,
        )
    return (
        f"Estimated financial impact{scope_en} {period_en}: about {amount} across {counts_en}.",
        tracker.printed,
    )


def render_network_status(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty or not isinstance(result.data, dict):
        return (
            "Aucune donnée réseau n'est disponible."
            if language == "fr"
            else "No network status data is available.",
            tracker.printed,
        )
    data = result.data
    parts: list[str] = []
    if data.get("avg_health_score") is not None:
        score = tracker.float_val(data["avg_health_score"])
        parts.append(f"santé moyenne {score}" if language == "fr" else f"average network health {score}")
    if data.get("txn_count") is not None:
        count = tracker.int_val(data["txn_count"])
        parts.append(f"{count} transactions" if language == "fr" else f"{count} transactions")
    incident_count = tracker.int_val(data.get("active_incident_count", 0))
    amount = tracker.money(data.get("money_at_risk_dzd", 0))
    parts.append(
        f"{incident_count} incidents actifs, environ {amount} à risque"
        if language == "fr"
        else f"{incident_count} active incidents, about {amount} at risk"
    )
    heading = "État du réseau" if language == "fr" else "Network status"
    date_label = format_readable_date(data["date"], language) if data.get("date") else ""
    return f"{heading} ({date_label}) : " + "; ".join(parts) + ".", tracker.printed


def render_channel_stats(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty or not isinstance(result.data, dict):
        return (
            "Aucune statistique de canal n'est disponible."
            if language == "fr"
            else "No channel statistics are available.",
            tracker.printed,
        )
    channels = result.data.get("channels", [])
    entries = []
    for channel in channels:
        count = tracker.int_val(channel["total_txns"])
        rate = tracker.percent(channel["decline_rate"])
        entries.append(
            f"{channel['channel']} : {count} transactions, {rate} de refus"
            if language == "fr"
            else f"{channel['channel']}: {count} transactions, {rate} declined"
        )
    heading = "Canaux" if language == "fr" else "Channels"
    return f"{heading}: " + "; ".join(entries), tracker.printed


def render_compare_to_reference(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    lang = "fr" if language == "fr" else "en"
    if tool_result.empty or not isinstance(tool_result.data, dict):
        return (
            "Je n'ai pas de données de référence pour ce commerçant."
            if lang == "fr"
            else "I don't have reference comparison data for that merchant.",
            [],
        )
    data = tool_result.data
    tracker = _NumberTracker()
    mer = data.get("merchant_id", "")
    dt = format_readable_date(data.get("date"), lang)
    tx = tracker.int_val(data.get("txn_count")) if data.get("txn_count") is not None else "N/A"
    exp_tx = tracker.int_val(data.get("expected_txn_count")) if data.get("expected_txn_count") is not None else "N/A"
    amt = tracker.money(data.get("amount")) if data.get("amount") is not None else "N/A"
    exp_amt = tracker.money(data.get("expected_amount")) if data.get("expected_amount") is not None else "N/A"
    if lang == "fr":
        return (
            f"Pour {mer} le {dt} : {tx} transactions observées (référence attendue : {exp_tx}), "
            f"montant de {amt} (référence : {exp_amt}).",
            tracker.printed,
        )
    return (
        f"For {mer} on {dt}: {tx} observed transactions (expected reference: {exp_tx}), "
        f"amount {amt} (expected: {exp_amt}).",
        tracker.printed,
    )
