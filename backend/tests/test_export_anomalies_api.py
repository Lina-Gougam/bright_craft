import pytest
import csv
import io

def test_export_anomalies_csv_empty_db(empty_client):
    res = empty_client.get("/api/export/anomalies.csv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment; filename=anomalies.csv" in res.headers["content-disposition"]
    
    reader = csv.reader(io.StringIO(res.text))
    rows = list(reader)
    assert len(rows) == 1  # Only header row
    expected_header = [
        "id", "merchant_id", "date", "anomaly_score", "is_anomaly", "anomaly_type",
        "severity", "confidence", "indicator", "observed_value", "expected_value",
        "deviation", "impact_dzd", "impact_txn", "contributing_factors",
        "explanation", "recommended_action"
    ]
    assert rows[0] == expected_header

def test_export_anomalies_csv_populated(engine_client):
    res = engine_client.get("/api/export/anomalies.csv")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")

    reader = csv.reader(io.StringIO(res.text))
    rows = list(reader)
    assert len(rows) > 1  # Header + rows
    header = rows[0]
    assert header[0] == "id"
    assert len(header) == 17

    first_data = rows[1]
    assert first_data[0].startswith("a_")  # Anomaly public ID
    assert first_data[1] in ("M_01", "M_02", "M_03")

def test_export_anomalies_csv_filtered(engine_client):
    res = engine_client.get("/api/export/anomalies.csv?level=Critical")
    assert res.status_code == 200
    reader = csv.reader(io.StringIO(res.text))
    rows = list(reader)
    sev_idx = rows[0].index("severity")
    for row in rows[1:]:
        assert row[sev_idx] == "Critical"
