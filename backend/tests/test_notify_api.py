from sqlalchemy import text
from app.main import app
from app.api.deps import get_db


def test_notify_draft_all_recipients_and_languages(engine_client):
    forbidden_en = ["fr" + "aud", "z_score", "isolation_forest", "hdbscan", "kmeans", "p_value", "out_of_fold", "model_prob", "rule_score"]
    forbidden_fr = ["fr" + "aude", "attaque", "piratage", "suspect", "criminel", "arnaque"]
    forbidden_card = ["masked_pan", "card_number"]

    for recipient in ("merchant", "acquiring_bank"):
        for lang in ("en", "fr"):
            res = engine_client.post(
                "/api/notify-draft",
                json={"anomaly_id": "a_0001", "recipient": recipient, "language": lang},
            )
            assert res.status_code == 200
            data = res.json()
            assert data["logged"] is True
            assert data["anomaly_id"] == "a_0001"
            assert data["incident_id"].startswith("i_")
            assert data["language"] == lang
            assert data["recipient"] == recipient
            assert "M_01" in data["subject"]
            assert "M_01" in data["body"]

            if lang == "en":
                assert "SATIM monitoring team" in data["body"]
                assert "2026" in data["body"]
            else:
                assert "Equipe de supervision SATIM" in data["body"]
                assert "2026" in data["body"]

            combined = (data["subject"] + " " + data["body"]).lower()
            for term in forbidden_en + forbidden_fr + forbidden_card:
                assert term not in combined, f"Forbidden term '{term}' found in {lang}/{recipient} draft"

    # Verify 4 status_events rows were logged with deterministic clock and incident status unchanged
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    ev_rows = db.execute(
        text("SELECT event_type, status, actor, ts FROM status_events WHERE event_type = 'notify_draft'")
    ).fetchall()
    assert len(ev_rows) == 4
    assert all(r[1] is None and r[2] == "operator" and r[3] == "2026-03-29 12:30:45" for r in ev_rows)
    db.close()


def test_notify_draft_validation_and_errors(engine_client):
    assert engine_client.post("/api/notify-draft", json={"anomaly_id": "a_9999", "recipient": "merchant", "language": "en"}).status_code == 404
    assert engine_client.post("/api/notify-draft", json={"anomaly_id": "a_0001", "recipient": "bad", "language": "en"}).status_code == 422
    assert engine_client.post("/api/notify-draft", json={"anomaly_id": "a_0001", "recipient": "merchant", "language": "de"}).status_code == 422

    # Anomaly with no incident_id -> 422
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    db.execute(text("UPDATE anomalies SET incident_id = NULL WHERE id = 2"))
    db.commit()
    db.close()

    res_no_inc = engine_client.post("/api/notify-draft", json={"anomaly_id": 2, "recipient": "merchant", "language": "en"})
    assert res_no_inc.status_code == 422
    assert "no incident" in res_no_inc.json()["detail"].lower()
