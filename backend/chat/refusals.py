"""Fixed bilingual (EN/FR) refusal messages for the chat assistant."""

from typing import Literal

Language = Literal["en", "fr"]

REFUSAL_MESSAGES: dict[str, dict[Language, str]] = {
    "blocked_term": {
        "en": "This platform reports operational anomalies only.",
        "fr": "Cette plateforme signale uniquement les anomalies opérationnelles.",
    },
    "card_data": {
        "en": "I do not have access to card data.",
        "fr": "Je n'ai pas accès aux données de carte.",
    },
    "write_action": {
        "en": "I am read-only. Use the buttons on the incident page.",
        "fr": "Je suis en lecture seule. Utilisez les boutons sur la page des incidents.",
    },
    "prompt_injection": {
        "en": "I can only answer questions about the platform's computed metrics.",
        "fr": "Je peux uniquement répondre aux questions sur les indicateurs calculés de la plateforme.",
    },
    "out_of_scope": {
        "en": "I can only answer questions about activity, incidents, merchants, forecasts and impact on this platform.",
        "fr": "Je peux uniquement répondre aux questions sur l'activité, les incidents, les commerçants, les prévisions et l'impact sur cette plateforme.",
    },
    "no_data": {
        "en": "I do not have data for that yet.",
        "fr": "Je n'ai pas encore de données pour cela.",
    },
}


def get_refusal_message(reason: str, language: str = "en") -> str:
    """Return the fixed refusal message for a refusal reason and language."""
    lang: Language = "fr" if language == "fr" else "en"
    entry = REFUSAL_MESSAGES.get(reason, REFUSAL_MESSAGES["out_of_scope"])
    return entry[lang]
