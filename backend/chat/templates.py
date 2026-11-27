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


def render_explain_anomaly(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    items = result.data if isinstance(result.data, list) else []
    if result.empty or not items:
        return (
            "Aucune anomalie ne correspond à cette sélection."
            if language == "fr"
            else "No anomaly record was found for that selection.",
            tracker.printed,
        )
    sentences = []
    for item in items:
        merchant = item["merchant"]["id"]
        anomaly_id = item["id"]
        category = item["merchant"].get("category") or ""
        indicator_key = item.get("indicator")
        indicators_en = {
            "transaction_count": "transactions",
            "txn_count": "transactions",
            "transactions in 5 days": "transactions over the measured period",
            "total_amount": "transaction amount",
            "amount": "transaction amount",
            "amount in 5 days": "amount over the measured period",
            "rejection_rate": "declined transaction rate",
        }
        indicators_fr = {
            "transaction_count": "transactions",
            "txn_count": "transactions",
            "transactions in 5 days": "transactions sur la période observée",
            "total_amount": "montant des transactions",
            "amount": "montant des transactions",
            "amount in 5 days": "montant sur la période observée",
            "rejection_rate": "taux de refus",
        }
        indicator = (indicators_fr if language == "fr" else indicators_en).get(
            indicator_key, "activité" if language == "fr" else "activity"
        )
        impact = tracker.money(item.get("impact_dzd", 0))
        date_text = format_readable_date(item["date"], language)
        observed_value = item.get("observed")
        expected_value = item.get("expected")
        if observed_value is not None and expected_value is not None:
            observed = tracker.float_val(observed_value)
            expected = tracker.float_val(expected_value)
            direction_fr = "au-dessus du niveau habituel" if observed_value > expected_value else "en dessous du niveau habituel"
            direction_en = "above normal" if observed_value > expected_value else "below normal"
            measure_fr = f"{observed} {indicator} le {date_text}, contre environ {expected} un jour habituel, {direction_fr}"
            measure_en = f"{observed} {indicator} on {date_text}, against about {expected} on a usual day, {direction_en}"
        else:
            measure_fr = f"une activité inhabituelle le {date_text}"
            measure_en = f"an unusual activity pattern on {date_text}"
        if language == "fr":
            sentences.append(
                f"Anomalie {anomaly_id} : {merchant} présente {measure_fr}. "
                f"Impact estimé : environ {impact}."
            )
        else:
            sentences.append(
                f"Anomaly {anomaly_id}: {merchant} ({category}) shows {measure_en}. "
                f"Estimated impact: about {impact}."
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
        return (
            "Aucune donnée de statut n'est disponible."
            if language == "fr"
            else "No merchant status data is available.",
            tracker.printed,
        )
    data = result.data
    score = data.get("health_score")
    score_text = tracker.float_val(score) if score is not None else None
    count = tracker.int_val(data.get("active_anomaly_count", 0))
    date_text = format_readable_date(data["health_date"], language) if data.get("health_date") else ""
    if language == "fr":
        bands = {"healthy": "bon", "watch": "à surveiller", "critical": "critique"}
        band = bands.get(str(data.get("health_band", "")).lower(), data.get("health_band"))
        health = f"un score de santé de {score_text} ({band})" if score_text else f"un niveau de santé {band}"
        return (
            f"{data['merchant_id']} a {health} {date_text} "
            f"et {count} anomalie(s) active(s)."
        ), tracker.printed
    health = f"a health score of {score_text} ({data.get('health_band')})" if score_text else f"a {data.get('health_band')} health band"
    return (
        f"{data['merchant_id']} ({data.get('category', '')}) {health} {date_text} "
        f"and has {count} active anomalies."
    ), tracker.printed


def render_total_impact(result: ToolResult, language: str = "en") -> tuple[str, list[PrintedNumber]]:
    tracker = NumberTracker()
    if result.empty or not isinstance(result.data, dict):
        return (
            "Aucun montant à risque n'est disponible pour cette période."
            if language == "fr"
            else "No money at risk is available for that period.",
            tracker.printed,
        )
    data = result.data
    amount = tracker.money(data["total_impact_dzd"])
    count = tracker.int_val(data["incident_count"])
    return (
        f"Environ {amount} sont à risque, sur {count} incidents actifs."
        if language == "fr"
        else f"About {amount} is at risk across {count} active incidents.",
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
    return f"{heading} ({data.get('date', '')}) : " + "; ".join(parts) + ".", tracker.printed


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
