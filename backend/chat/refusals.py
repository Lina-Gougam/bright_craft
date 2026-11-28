"""Fixed trilingual (EN/FR/Darija) refusal messages for the chat assistant."""

from typing import Literal

Language = Literal["en", "fr", "dz"]

REFUSAL_MESSAGES: dict[str, dict[Language, str]] = {
    "blocked_term": {
        "en": (
            "I cannot answer that. This platform only covers operational anomalies "
            "(outages, drops, surges, rejections). I can help with merchant health, "
            "incidents, or transaction metrics instead."
        ),
        "fr": (
            "Je ne peux pas répondre à cette question. Cette plateforme couvre uniquement "
            "les anomalies opérationnelles (pannes, baisses, pics, rejets). Je peux vous "
            "aider sur la santé des commerçants, les incidents ou les métriques."
        ),
        "dz": (
            "ما نقدرش نجاوب على هاد السؤال. هاد المنصة تراقب غير الأعطال والاضطرابات "
            "التشغيلية (توقف الخدمة، انخفاض المعاملات، ارتفاع مفاجئ، أو نسبة الرفض). "
            "نقدر نعاونك في صحة التجار، الحوادث، ولا إحصائيات المعاملات."
        ),
    },
    "card_data": {
        "en": "I do not have access to card data or card numbers.",
        "fr": "Je n'ai pas accès aux données ou numéros de carte.",
        "dz": "ما عنديش صلاحية الوصول لبيانات ولا أرقام البطاقات.",
    },
    "write_action": {
        "en": "I am read-only. Use the buttons on the incident page to update status.",
        "fr": "Je suis en lecture seule. Utilisez les boutons sur la page des incidents.",
        "dz": "أنا للقراءة فقط، ما نقدرش نبدل البيانات. استعمل أزرار صفحة الحوادث.",
    },
    "prompt_injection": {
        "en": "I can only answer questions about the platform's computed metrics.",
        "fr": "Je peux uniquement répondre aux questions sur les indicateurs calculés de la plateforme.",
        "dz": "نقدر نجاوب غير على الأسئلة الخاصة بمؤشرات المنصة المحسوبة.",
    },
    "out_of_scope": {
        "en": "I don't have that information. I can only answer questions about operational activity, incidents, merchants, forecasts, and impact on this platform.",
        "fr": "Je n'ai pas cette information. Je peux uniquement répondre aux questions sur l'activité, les incidents, les commerçants, les prévisions et l'impact sur cette plateforme.",
        "dz": "ما عنديش هاد المعلومة. نقدر نجاوب غير على النشاط التشغيلي، الحوادث، التجار، التوقعات والأثر المالي في هاد المنصة.",
    },
    "no_data": {
        "en": "I don't have that information yet.",
        "fr": "Je n'ai pas encore cette information.",
        "dz": "ما عنديش هاد المعلومة حالياً.",
    },
}


def get_refusal_message(reason: str, language: str = "en") -> str:
    """Return the fixed refusal message for a refusal reason and language."""
    lang: Language = language if language in ("en", "fr", "dz") else "en"
    entry = REFUSAL_MESSAGES.get(reason, REFUSAL_MESSAGES["out_of_scope"])
    return entry[lang]
