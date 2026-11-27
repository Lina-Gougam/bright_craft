"""Suggested questions shown in the chat drawer.
Static on purpose: they only name intents the assistant supports, so they carry no data and need no database.
Questions that depend on a specific merchant use a real merchant ID of the dataset."""
from __future__ import annotations

SUGGESTED_QUESTIONS: dict[str, list[str]] = {
    "en": [
        "What is the top incident today?",
        "How is the network doing today?",
        "How much money is at risk this week?",
        "Which channel has the most declined transactions?",
        "How is MER-1000 doing?",
        "What changed since last week?",
    ],
    "fr": [
        "Quel est l'incident principal aujourd'hui ?",
        "Comment va le réseau aujourd'hui ?",
        "Combien d'argent est à risque cette semaine ?",
        "Quel canal a le plus de transactions refusées ?",
        "Comment va MER-1000 ?",
        "Qu'est-ce qui a changé depuis la semaine dernière ?",
    ],
}


def get_suggestions(language: str) -> list[str]:
    """Return the suggested questions for 'fr' or 'en' (English for anything else)."""
    return list(SUGGESTED_QUESTIONS.get(language, SUGGESTED_QUESTIONS["en"]))
