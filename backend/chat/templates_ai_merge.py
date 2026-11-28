"""Task H: FR/EN templates for the additive AI-merge tools (chat/tools_ai_merge.py).

Same contract as chat/templates_extra.py: each renderer returns (answer, printed_numbers),
and every number printed is also present in the tool's evidence so chat.guard.verify_output
accepts it.
"""
from __future__ import annotations

from typing import Callable

from chat.guard import PrintedNumber
from chat.refusals import get_refusal_message
from chat.templates import format_readable_date
from chat.tools import ToolResult

Rendered = tuple[str, list[PrintedNumber]]


def _nodata(lang: str) -> Rendered:
    return get_refusal_message("no_data", lang), []


def render_contactless_list(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    head = (
        f"{d['count']} merchant(s) on the contactless-limit watch list."
        if language == "en"
        else f"{d['count']} commerçant(s) sur la liste de surveillance du plafond sans contact."
    )
    lines = [head]
    for it in d["items"][:5]:
        nums.append(PrintedNumber(float(it["recent_payments"])))
        if language == "en":
            lines.append(
                f"- {it['merchant_id']}: {it['recent_payments']} recent contactless payment(s), "
                f"status {it['status']}"
            )
        else:
            lines.append(
                f"- {it['merchant_id']} : {it['recent_payments']} paiement(s) sans contact récent(s), "
                f"statut {it['status']}"
            )
    return "\n".join(lines), nums


def _incident_line(it: dict, language: str) -> tuple[str, list[PrintedNumber]]:
    d_txt = format_readable_date(it["date"], language)
    nums = [
        PrintedNumber(float(it["observed_rate"]) * 100, is_percent=True),
        PrintedNumber(float(it["n_affected"])),
        PrintedNumber(float(it["n_active_merchants"])),
    ]
    if language == "en":
        line = (
            f"- {d_txt}: shared {it['scope']} incident on {it['value']} -- "
            f"{it['observed_rate'] * 100:.1f}% affected across {it['n_affected']} of "
            f"{it['n_active_merchants']} merchants"
        )
    else:
        line = (
            f"- {d_txt} : incident partagé ({it['scope']}) sur {it['value']} -- "
            f"{it['observed_rate'] * 100:.1f}% touchés sur {it['n_affected']} des "
            f"{it['n_active_merchants']} commerçants"
        )
    return line, nums


def render_shared_incident_status(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    head = (
        f"Shared incidents found: {d['count']}." if language == "en"
        else f"Incidents partagés trouvés : {d['count']}."
    )
    lines = [head]
    for it in d["items"][:5]:
        line, line_nums = _incident_line(it, language)
        lines.append(line)
        nums.extend(line_nums)
    return "\n".join(lines), nums


def render_similar_past_incidents(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    head = (
        f"Found {d['count']} similar past incident(s)." if language == "en"
        else f"{d['count']} incident(s) similaire(s) trouvé(s) dans l'historique."
    )
    lines = [head]
    for it in d["items"]:
        line, line_nums = _incident_line(it, language)
        lines.append(line)
        nums.extend(line_nums)
    return "\n".join(lines), nums


def render_slow_degradation_status(result: ToolResult, language: str = "en") -> Rendered:
    if result.empty:
        return _nodata(language)
    d = result.data
    nums = [PrintedNumber(float(d["count"]))]
    head = (
        f"Slow-degradation warnings: {d['count']}." if language == "en"
        else f"Avertissements de dégradation lente : {d['count']}."
    )
    lines = [head]
    for it in d["items"][:5]:
        start = format_readable_date(it["start_date"], language)
        nums.append(PrintedNumber(float(it["ratio_now"]) * 100, is_percent=True))
        if language == "en":
            lines.append(
                f"- {it['merchant_id']} since {start}: {it['worst_signal']} now at "
                f"{it['ratio_now'] * 100:.1f}% of its usual level"
            )
        else:
            lines.append(
                f"- {it['merchant_id']} depuis le {start} : {it['worst_signal']} à "
                f"{it['ratio_now'] * 100:.1f}% de son niveau habituel"
            )
    return "\n".join(lines), nums


RENDERERS: dict[str, Callable[..., Rendered]] = {
    "contactless_list": render_contactless_list,
    "shared_incident_status": render_shared_incident_status,
    "similar_past_incidents": render_similar_past_incidents,
    "slow_degradation_status": render_slow_degradation_status,
}
