"""Contactless limit alert: a fixed business rule, separate from anomaly detection.

A listed payment is an Accepted contactless payment above the limit (exactly the limit is not listed).
SATIM has NOT confirmed that the limit is a hard maximum (it may only be the limit without a card code), so
every alert and message is an "unconfirmed draft".  Nothing is sent by this platform.
Declined, cancelled and refunded payments above the limit are counted as other attempts.  Rows with
a negative or missing amount, or without a channel, could not be checked and are counted apart; payments
without a channel are never treated as contactless.
Nothing here changes is_anomaly, anomaly_score or the submission file."""
import pandas as pd

from . import clean

CATEGORY = "contactless_limit"
STATUS = "unconfirmed_draft"
OUTPUT = ["rank", "merchant_id", "payments", "first_date", "last_date", "highest_amount", "total_amount",
          "recent_payments", "recent_amount", "other_attempts", "status", "limit_dzd", "message_en", "message_fr"]
MESSAGE = {
    "en": ("UNCONFIRMED DRAFT - not sent. SATIM has not confirmed the limit.\n\nHello {merchant} team,\n\nOur "
           "records show {payments} accepted contactless payment(s) above {limit} DZD between {first} and {last}. "
           "The highest was {highest} DZD.\nWe are checking which contactless limit applies. Could you tell us how "
           "your payment terminal is set for contactless payments?\n\nKind regards,\nSATIM operations"),
    "fr": ("BROUILLON NON CONFIRMÉ - non envoyé. La SATIM n'a pas confirmé la limite.\n\nBonjour {merchant},\n\n"
           "Nos données indiquent {payments} paiement(s) sans contact accepté(s) au-dessus de {limit} DZD entre le "
           "{first} et le {last}. Le plus élevé était de {highest} DZD.\nNous vérifions quelle limite sans contact "
           "s'applique. Pouvez-vous nous indiquer le réglage de votre terminal pour les paiements sans contact ?\n\n"
           "Cordialement,\nLes opérations SATIM")}


def prepare(tx: pd.DataFrame) -> pd.DataFrame:
    """Original signed amounts, exact duplicates removed, card column left out of the result."""
    rows = tx[clean.TX_COLUMNS].drop_duplicates()
    rows = rows[["merchant_id", "transaction_date", "amount", "payment_channel", "transaction_status"]].copy()
    rows["date"] = pd.to_datetime(rows.transaction_date).dt.normalize()
    return rows


def check(tx: pd.DataFrame, rules: dict, as_of=None) -> tuple[pd.DataFrame, dict]:
    """Returns (one contact item per merchant, ranked; counts of what was and was not checked)."""
    rows = prepare(tx)
    limit = float(rules["limit_dzd"])
    as_of = pd.Timestamp(as_of) if as_of is not None else rows.date.max()
    rows = rows[rows.date <= as_of]
    nfc = rows.payment_channel == rules["channel"]
    usable = nfc & rows.amount.notna() & (rows.amount >= 0)
    over = rows[usable & (rows.amount > limit)]
    accepted = over[over.transaction_status == "Accepted"]
    since = as_of - pd.Timedelta(days=int(rules["recent_days"]) - 1)
    counts = {"limit_dzd": limit, "recent_days": int(rules["recent_days"]), "contactless_payments": int(nfc.sum()),
              "checked": int(usable.sum()), "above_limit": int(len(over)), "accepted_above_limit": int(len(accepted)),
              "other_attempts": int(len(over) - len(accepted)),
              "not_checked_negative_amount": int((nfc & (rows.amount < 0)).sum()),
              "not_checked_missing_amount": int((nfc & rows.amount.isna()).sum()),
              "not_checked_missing_channel": int(rows.payment_channel.isna().sum()),
              "missing_channel_above_limit": int((rows.payment_channel.isna() & (rows.amount > limit)).sum()),
              "status": STATUS, "limit_confirmed": False, "messages_sent": 0,
              "note": "Unconfirmed drafts: ask SATIM whether the limit is a maximum, or only the limit without a "
                      "card code, before contacting merchants. Nothing is sent."}
    unknown = rows[rows.payment_channel.isna()]
    counts["missing_channel_accepted_above_limit"] = int(((unknown.amount > limit)
                                                         & (unknown.transaction_status == "Accepted")).sum())
    counts["missing_channel_without_amount"] = int(unknown.amount.isna().sum())
    counts.update(explain_unchecked(counts))
    items = []
    for merchant, g in accepted.groupby("merchant_id"):
        recent = g[g.date >= since]
        others = over[(over.merchant_id == merchant) & (over.transaction_status != "Accepted")]
        facts = {"merchant": merchant, "payments": len(g), "limit": f"{limit:,.0f}", "first": str(g.date.min().date()),
                 "last": str(g.date.max().date()), "highest": f"{g.amount.max():,.2f}"}
        items.append({"merchant_id": merchant, "payments": int(len(g)), "first_date": facts["first"],
                      "last_date": facts["last"], "highest_amount": round(float(g.amount.max()), 2),
                      "total_amount": round(float(g.amount.sum()), 2), "recent_payments": int(len(recent)),
                      "recent_amount": round(float(recent.amount.sum()), 2),
                      "other_attempts": int(len(others)), "queue_category": CATEGORY,
                      "status": STATUS, "limit_dzd": limit,
                      "message_en": MESSAGE["en"].format(**facts), "message_fr": MESSAGE["fr"].format(**facts)})
    out = pd.DataFrame(items, columns=[c for c in OUTPUT if c != "rank"] + ["queue_category"])
    out = out.sort_values(["recent_payments", "recent_amount", "payments", "merchant_id"],
                          ascending=[False, False, False, True]).reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out, counts


def explain_unchecked(c: dict) -> dict:
    """The "could not be checked" counts in plain words."""
    limit = f"{c['limit_dzd']:,.0f}"
    return {
        "unchecked_en": (
            f"Contactless payments that could not be checked: {c['not_checked_negative_amount']} with a negative "
            f"amount and {c['not_checked_missing_amount']} with no amount. Separately, "
            f"{c['not_checked_missing_channel']} payments have no channel; {c['missing_channel_above_limit']} of them "
            f"are above {limit} DZD ({c['missing_channel_accepted_above_limit']} accepted). We do not know whether "
            f"they were contactless, so they are not counted as contactless and are in no alert."),
        "unchecked_fr": (
            f"Paiements sans contact impossibles à vérifier : {c['not_checked_negative_amount']} avec un montant "
            f"négatif et {c['not_checked_missing_amount']} sans montant. À part, "
            f"{c['not_checked_missing_channel']} paiements n'ont pas de canal ; "
            f"{c['missing_channel_above_limit']} d'entre eux dépassent {limit} DZD "
            f"({c['missing_channel_accepted_above_limit']} acceptés). On ne sait pas s'ils étaient sans contact : ils "
            f"ne sont pas comptés comme tels et ne figurent dans aucune alerte.")}


def save(items: pd.DataFrame, folder=None):
    folder = folder or clean.ROOT / "outputs"
    folder.mkdir(parents=True, exist_ok=True)
    items[OUTPUT].to_csv(folder / "contactless_alerts.csv", index=False)
