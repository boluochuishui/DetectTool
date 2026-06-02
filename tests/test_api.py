from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_check_text_api() -> None:
    response = client.post(
        "/v1/text/check",
        json={
            "business_id": "biz_001",
            "scene": "comment",
            "text": "请不要索要验证码",
            "trace_id": "api-1",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["trace_id"] == "api-1"
    assert body["decision"] == "block"
    assert body["risk_level"] == "block"
    assert body["degraded"] is False
    assert body["strategy_version"] == "v2026.06.02.001"
    assert body["categories"] == ["fraud"]
    assert body["hits"][0]["term"] == "验证码"


def test_legacy_check_text_api() -> None:
    response = client.post(
        "/v1/moderation/check",
        json={"text": "请不要索要验证码", "trace_id": "api-1"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["trace_id"] == "api-1"
    assert body["allowed"] is False
    assert body["risk_level"] == "block"
    assert body["categories"] == ["fraud"]
    assert body["hits"][0]["keyword"] == "验证码"
