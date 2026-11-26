from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_check_returns_200_and_expected_fields():
    response = client.get("/api/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload.get("status") == "ok"
    assert "data_as_of" in payload
    assert isinstance(payload["data_as_of"], str)
