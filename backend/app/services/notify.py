import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.common import round_money
from app.services.ids import format_anomaly_id, format_incident_id, parse_anomaly_id

ALLOWED_RECIPIENTS = ("merchant", "acquiring_bank")
ALLOWED_LANGUAGES = ("fr", "en")

EN_WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
EN_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

FR_WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
FR_MONTHS = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

FR_DAY_TYPE = {
    "working": "jour ouvré",
    "friday": "vendredi",
    "saturday": "samedi",
    "holiday": "jour férié",
}


def _format_thousands(val: float, decimals: int = 0) -> str:
    """Locale-independent thousands formatter using spaces (e.g. 125 000 or 125 000.50)."""
    if decimals > 0:
        s = f"{val:,.{decimals}f}"
    else:
        s = f"{round(val):,d}"
    return s.replace(",", " ")


def _format_long_date(d_str: str, lang: str) -> str:
    dt = date.fromisoformat(d_str)
    if lang == "fr":
        return f"{FR_WEEKDAYS[dt.weekday()]} {dt.day} {FR_MONTHS[dt.month - 1]} {dt.year}"
    return f"{EN_WEEKDAYS[dt.weekday()]}, {EN_MONTHS[dt.month - 1]} {dt.day}, {dt.year}"


def _format_metric_phrase(
    a_type: str,
    indicator: Optional[str],
    observed: Optional[float],
    expected: Optional[float],
    change_pct: Optional[float],
    day_type: Optional[str],
    lang: str,
) -> str:
    ind_low = (indicator or "").lower()
    pct_str = f" ({change_pct:+.1f}%)" if change_pct is not None else ""

    if "declined" in ind_low or "rejection" in ind_low or a_type == "rejection_rise":
        if observed is not None and expected is not None:
            obs_pct = observed * 100.0 if observed <= 1.0 else observed
            exp_pct = expected * 100.0 if expected <= 1.0 else expected
            if lang == "fr":
                return (
                    f"une hausse des rejets : le taux observé est de {obs_pct:.1f}% "
                    f"contre environ {exp_pct:.1f}% habituellement{pct_str}"
                )
            return (
                f"elevated rejections: the observed rate reached {obs_pct:.1f}% "
                f"compared to about {exp_pct:.1f}% usual{pct_str}"
            )
        if lang == "fr":
            return f"une hausse des rejets par rapport à l'activité habituelle{pct_str}"
        return f"elevated rejections compared to usual activity{pct_str}"

    if "dzd" in ind_low or "amount" in ind_low:
        if observed is not None and expected is not None:
            obs_s = _format_thousands(observed, 0)
            exp_s = _format_thousands(expected, 0)
            if lang == "fr":
                desc = "au-dessus de la normale" if a_type == "surge" else "en dessous de la normale"
                return f"un montant de transactions {desc} : {obs_s} DZD contre environ {exp_s} DZD habituellement{pct_str}"
            desc = "above normal" if a_type == "surge" else "below normal"
            return f"transaction amount {desc}: {obs_s} DZD against about {exp_s} DZD usual{pct_str}"

    if "transaction" in ind_low or a_type in ("sudden_drop", "interruption", "gradual_decline", "surge"):
        if observed is not None and expected is not None:
            obs_s = _format_thousands(observed, 0)
            exp_s = _format_thousands(expected, 0)
            if lang == "fr":
                if a_type == "interruption":
                    return f"une interruption d'activité : {obs_s} transactions contre environ {exp_s} habituellement{pct_str}"
                if a_type == "surge":
                    return f"une activité au-dessus de la normale : {obs_s} transactions contre environ {exp_s} habituellement{pct_str}"
                return f"une activité en dessous de la normale : {obs_s} transactions contre environ {exp_s} habituellement{pct_str}"
            if a_type == "interruption":
                return f"an interruption of activity: {obs_s} transactions against about {exp_s} usual{pct_str}"
            if a_type == "surge":
                return f"activity above normal: {obs_s} transactions against about {exp_s} usual{pct_str}"
            return f"activity below normal: {obs_s} transactions against about {exp_s} usual{pct_str}"

    # Generic fallback for unknown indicator/type combinations
    obs_gen = f"{observed:g}" if observed is not None else ("N/A" if lang == "en" else "n/d")
    exp_gen = f"{expected:g}" if expected is not None else ("N/A" if lang == "en" else "n/d")
    if lang == "fr":
        dt_label = FR_DAY_TYPE.get(day_type or "working", day_type or "habituel")
        return f"une activité inhabituelle : {obs_gen} contre environ {exp_gen} un {dt_label} habituel{pct_str}"
    dt_label = day_type or "working day"
    return f"unusual activity: {obs_gen} against about {exp_gen} on a usual {dt_label}{pct_str}"


def _build_draft_text(
    *,
    recipient: str,
    language: str,
    merchant_id: str,
    category: str,
    a_date: str,
    a_type: str,
    indicator: Optional[str],
    observed: Optional[float],
    expected: Optional[float],
    change_pct: Optional[float],
    impact_dzd: float,
    day_type: Optional[str],
    scope: str,
    shared_factor: Optional[str],
    merchant_count: int,
    first_actions: List[str],
) -> Dict[str, str]:
    long_date = _format_long_date(a_date, language)
    metric_phrase = _format_metric_phrase(
        a_type=a_type,
        indicator=indicator,
        observed=observed,
        expected=expected,
        change_pct=change_pct,
        day_type=day_type,
        lang=language,
    )

    if language == "fr":
        if scope == "channel_wide":
            scope_line = f"Périmètre : incident sur le canal {shared_factor or 'partagé'} touchant {merchant_count} marchands."
        elif scope == "category_wide":
            scope_line = f"Périmètre : incident sur la catégorie {shared_factor or category} touchant {merchant_count} marchands."
        else:
            scope_line = f"Périmètre : marchand individuel {merchant_id} ({category})."

        impact_line = (
            f"Impact estimé (non confirmé) : environ {_format_thousands(impact_dzd, 0)} DZD."
            if impact_dzd > 0
            else ""
        )

        if recipient == "merchant":
            subject = f"Point d'attention SATIM — {merchant_id} ({category}) — {long_date}"
            greeting = f"Bonjour,\n\nLe système a détecté un incident pour le marchand {merchant_id} (catégorie : {category}) le {long_date}."
            check_hint = first_actions[0] if first_actions else "vérifier le terminal, la connectivité et vos horaires d'ouverture"
            action_line = f"Nous vous remercions de bien vouloir vérifier en priorité : {check_hint} (terminal, connectivité, horaires d'ouverture) et de nous confirmer si tout est normal de votre côté."
        else:
            subject = f"Notification acquéreur SATIM — {merchant_id} ({category}) — {long_date}"
            greeting = f"Bonjour,\n\nLe système a détecté un incident concernant le marchand {merchant_id} (catégorie : {category}) le {long_date}."
            check_hint = first_actions[0] if first_actions else "vérifier la liaison acquéreur et les codes de refus sur le canal"
            action_line = f"Nous vous prions de bien vouloir vérifier la liaison acquéreur et les codes de refus pour ce canal ({check_hint})."

        lines = [greeting, f"Constat : {metric_phrase}.", scope_line]
        if impact_line:
            lines.append(impact_line)
        lines.extend([action_line, "Cordialement,\nEquipe de supervision SATIM"])
        return {"subject": subject, "body": "\n\n".join(lines)}

    # English
    if scope == "channel_wide":
        scope_line = f"Scope: incident on channel {shared_factor or 'shared'} affecting {merchant_count} merchants."
    elif scope == "category_wide":
        scope_line = f"Scope: incident across category {shared_factor or category} affecting {merchant_count} merchants."
    else:
        scope_line = f"Scope: single merchant {merchant_id} ({category})."

    impact_line = (
        f"Estimated impact (estimate only): about {_format_thousands(impact_dzd, 0)} DZD."
        if impact_dzd > 0
        else ""
    )

    if recipient == "merchant":
        subject = f"SATIM Monitoring Notice — {merchant_id} ({category}) — {long_date}"
        greeting = f"Hello,\n\nThe system detected an incident for merchant {merchant_id} (category: {category}) on {long_date}."
        check_hint = first_actions[0] if first_actions else "check terminal power, connectivity, and opening hours"
        action_line = f"Could you please check the following first: {check_hint} (terminal, connectivity, opening hours) and let us know if operations are normal on your side?"
    else:
        subject = f"SATIM Acquirer Notice — {merchant_id} ({category}) — {long_date}"
        greeting = f"Hello,\n\nThe system detected an incident involving merchant {merchant_id} (category: {category}) on {long_date}."
        check_hint = first_actions[0] if first_actions else "check the acquirer link and decline codes for the channel"
        action_line = f"Could you please inspect the acquirer link and decline codes for the affected channel ({check_hint})?"

    lines = [greeting, f"Observation: {metric_phrase}.", scope_line]
    if impact_line:
        lines.append(impact_line)
    lines.extend([action_line, "Best regards,\nSATIM monitoring team"])
    return {"subject": subject, "body": "\n\n".join(lines)}


def create_notify_draft(
    session: Session,
    raw_anomaly_id: Any,
    recipient: str,
    language: str,
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Build a merchant/acquirer notification draft from computed values and log it to status_events."""
    if recipient not in ALLOWED_RECIPIENTS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid recipient '{recipient}'. Allowed values: {', '.join(ALLOWED_RECIPIENTS)}.",
        )
    if language not in ALLOWED_LANGUAGES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid language '{language}'. Allowed values: {', '.join(ALLOWED_LANGUAGES)}.",
        )

    if isinstance(raw_anomaly_id, int):
        if raw_anomaly_id <= 0:
            raise HTTPException(status_code=422, detail="Invalid anomaly id format")
        a_num_id = raw_anomaly_id
    else:
        a_num_id = parse_anomaly_id(str(raw_anomaly_id))

    row = session.execute(
        text(
            """
            SELECT
                a.id, a.merchant_id, m.category, a.date, a.type, a.indicator,
                a.observed, a.expected, a.change_pct, a.impact_dzd, a.day_type,
                a.incident_id, i.scope, i.shared_factor, i.merchant_count, i.first_actions_json
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE a.id = :aid
            """
        ),
        {"aid": a_num_id},
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    if row[11] is None:
        raise HTTPException(status_code=422, detail="Anomaly has no incident to attach the draft to")

    inc_num_id = int(row[11])
    first_actions = json.loads(row[15]) if row[15] else []
    draft = _build_draft_text(
        recipient=recipient,
        language=language,
        merchant_id=str(row[1]),
        category=str(row[2]),
        a_date=str(row[3]),
        a_type=str(row[4]),
        indicator=str(row[5]) if row[5] is not None else None,
        observed=float(row[6]) if row[6] is not None else None,
        expected=float(row[7]) if row[7] is not None else None,
        change_pct=float(row[8]) if row[8] is not None else None,
        impact_dzd=round_money(row[9]),
        day_type=str(row[10]) if row[10] is not None else None,
        scope=str(row[12] or "single"),
        shared_factor=str(row[13]) if row[13] is not None else None,
        merchant_count=int(row[14] or 1),
        first_actions=first_actions,
    )

    pub_aid = format_anomaly_id(a_num_id)
    pub_iid = format_incident_id(inc_num_id)
    ts_str = (now_dt or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S")
    payload = {
        "anomaly_id": pub_aid,
        "recipient": recipient,
        "language": language,
        "subject": draft["subject"],
        "body": draft["body"],
    }

    try:
        session.execute(
            text(
                """
                INSERT INTO status_events (incident_id, event_type, status, actor, note, payload_json, ts)
                VALUES (:iid, 'notify_draft', NULL, 'operator', :note, :payload, :ts)
                """
            ),
            {
                "iid": inc_num_id,
                "note": draft["subject"],
                "payload": json.dumps(payload),
                "ts": ts_str,
            },
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    return {
        "subject": draft["subject"],
        "body": draft["body"],
        "language": language,
        "recipient": recipient,
        "anomaly_id": pub_aid,
        "incident_id": pub_iid,
        "logged": True,
    }
