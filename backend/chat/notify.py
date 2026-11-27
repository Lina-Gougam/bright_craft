"""Draft message for the operator. Built from incident values only.

The draft is NEVER sent by this code. The local model (Qwen via Ollama) may
polish the wording only when CHAT_REPHRASE=1, and its text is thrown away if
any number or ID changes or a forbidden word appears (see chat.rephrase).
"""

from __future__ import annotations

from typing import Any

from chat.guard import _contains_forbidden_language
from chat.rephrase import rephrase

TYPE_LABEL = {
    "en": {
        "sudden_drop": "a sudden drop in activity",
        "surge": "a surge in activity",
        "rejection_rise": "a rise in rejected transactions",
        "interruption": "an interruption of activity",
        "atypical": "an unusual pattern",
        "gradual_decline": "a gradual decline in activity",
    },
    "fr": {
        "sudden_drop": "une baisse brutale de l'activité",
        "surge": "un pic d'activité",
        "rejection_rise": "une hausse des transactions refusées",
        "interruption": "une interruption de l'activité",
        "atypical": "un comportement inhabituel",
        "gradual_decline": "une baisse progressive de l'activité",
    },
}
REQUIRED = ("merchant_id", "date", "type", "observed", "expected", "impact_dzd")


def _num(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:.1f}".rstrip("0").rstrip(".")


def draft_notification(
    inc: dict[str, Any], recipient: str = "merchant", language: str = "en"
) -> dict[str, Any]:
    missing = [k for k in REQUIRED if inc.get(k) is None]
    if missing:
        raise ValueError(f"missing incident values: {missing}")
    lang = "fr" if language == "fr" else "en"
    label = TYPE_LABEL[lang].get(str(inc["type"]), TYPE_LABEL[lang]["atypical"])
    actions = inc.get("first_actions") or []
    action_txt = "; ".join(str(a) for a in actions)
    who = "bank" if recipient == "bank" else "merchant"
    if lang == "en":
        subject = f"Activity notice for {inc['merchant_id']} on {inc['date']}"
        body = (
            f"Hello,\n\nOur monitoring detected {label} for {inc['merchant_id']} on {inc['date']}: "
            f"{_num(inc['observed'])} observed against about {_num(inc['expected'])} usually. "
            f"The estimated impact is {_num(inc['impact_dzd'])} DZD.\n"
        )
        if action_txt:
            body += f"Suggested checks: {action_txt}.\n"
        body += (
            "Could you confirm whether there was a known change on your side "
            f"({'terminal, opening hours' if who == 'merchant' else 'acquirer link, decline codes'})?\n\n"
            "Regards,\nSATIM monitoring team"
        )
    else:
        subject = f"Avis d'activité pour {inc['merchant_id']} le {inc['date']}"
        body = (
            f"Bonjour,\n\nNotre suivi a détecté {label} pour {inc['merchant_id']} le {inc['date']} : "
            f"{_num(inc['observed'])} observé contre environ {_num(inc['expected'])} habituellement. "
            f"L'impact estimé est de {_num(inc['impact_dzd'])} DZD.\n"
        )
        if action_txt:
            body += f"Vérifications suggérées : {action_txt}.\n"
        body += (
            "Pouvez-vous confirmer s'il y a eu un changement connu de votre côté "
            f"({'terminal, horaires' if who == 'merchant' else 'liaison acquéreur, codes de refus'}) ?\n\n"
            "Cordialement,\nL'équipe de suivi SATIM"
        )
    polished = rephrase(body, lang)  # no-op unless CHAT_REPHRASE=1
    if _contains_forbidden_language(polished):
        polished = body
    return {"subject": subject, "body": polished, "language": lang, "recipient": who, "sent": False}
