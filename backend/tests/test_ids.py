import pytest
from fastapi import HTTPException
from app.services.ids import (
    format_anomaly_id,
    format_incident_id,
    parse_anomaly_id,
    parse_incident_id,
)

def test_format_ids():
    assert format_anomaly_id(1) == "a_0001"
    assert format_anomaly_id(412) == "a_0412"
    assert format_anomaly_id(12345) == "a_12345"

    assert format_incident_id(1) == "i_001"
    assert format_incident_id(31) == "i_031"
    assert format_incident_id(1234) == "i_1234"

def test_parse_ids():
    assert parse_anomaly_id("a_0001") == 1
    assert parse_anomaly_id("a_0412") == 412
    assert parse_anomaly_id("a_12345") == 12345

    assert parse_incident_id("i_001") == 1
    assert parse_incident_id("i_031") == 31
    assert parse_incident_id("i_1234") == 1234

def test_parse_invalid_ids():
    invalid_anomalies = ["1", "a_", "a_abc", "i_001", "a-001", "a_0", "A_0001"]
    for inv in invalid_anomalies:
        with pytest.raises(HTTPException) as exc_info:
            parse_anomaly_id(inv)
        assert exc_info.value.status_code == 422
        assert "Invalid anomaly id format" in exc_info.value.detail

    invalid_incidents = ["1", "i_", "i_xyz", "a_0001", "i-001", "i_0", "I_001"]
    for inv in invalid_incidents:
        with pytest.raises(HTTPException) as exc_info:
            parse_incident_id(inv)
        assert exc_info.value.status_code == 422
        assert "Invalid incident id format" in exc_info.value.detail
