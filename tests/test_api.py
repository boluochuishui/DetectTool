import json
import time
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.auth import build_signature


client = TestClient(app)
APP_ID = "app_001"
APP_SECRET = "demo-secret"


def signed_headers(
    body: dict,
    *,
    app_id: str = APP_ID,
    app_secret: str = APP_SECRET,
    path: str = "/v1/text/check",
    nonce: str | None = None,
) -> dict[str, str]:
    raw_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    timestamp = str(int(time.time()))
    nonce = nonce or uuid4().hex
    signature = build_signature(
        app_secret=app_secret,
        method="POST",
        path=path,
        timestamp=timestamp,
        nonce=nonce,
        body=raw_body,
    )
    return {
        "X-App-Id": app_id,
        "X-Timestamp": timestamp,
        "X-Nonce": nonce,
        "X-Signature": signature,
    }


def test_health() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_check_text_api() -> None:
    body = {
        "business_id": "biz_001",
        "scene": "comment",
        "text": "请不要索要验证码",
        "trace_id": "api-1",
    }
    response = client.post(
        "/v1/text/check",
        content=json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers=signed_headers(body) | {"Content-Type": "application/json"},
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


def test_check_text_requires_signature() -> None:
    response = client.post(
        "/v1/text/check",
        json={
            "business_id": "biz_001",
            "scene": "comment",
            "text": "请不要索要验证码",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "missing authentication headers"


def test_check_text_rejects_invalid_signature() -> None:
    body = {
        "business_id": "biz_001",
        "scene": "comment",
        "text": "请不要索要验证码",
    }
    headers = signed_headers(body)
    headers["X-Signature"] = "invalid"

    response = client.post(
        "/v1/text/check",
        content=json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers=headers | {"Content-Type": "application/json"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "invalid signature"


def test_check_text_rejects_business_mismatch() -> None:
    body = {
        "business_id": "other_biz",
        "scene": "comment",
        "text": "请不要索要验证码",
    }

    response = client.post(
        "/v1/text/check",
        content=json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers=signed_headers(body) | {"Content-Type": "application/json"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "business_id is not allowed for this app"


def test_check_text_rejects_replayed_nonce() -> None:
    body = {
        "business_id": "biz_001",
        "scene": "comment",
        "text": "请不要索要验证码",
    }
    nonce = uuid4().hex
    headers = signed_headers(body, nonce=nonce) | {"Content-Type": "application/json"}
    raw_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    first_response = client.post("/v1/text/check", content=raw_body, headers=headers)
    second_response = client.post("/v1/text/check", content=raw_body, headers=headers)

    assert first_response.status_code == 200
    assert second_response.status_code == 401
    assert second_response.json()["detail"] == "nonce has already been used"


def test_check_text_rejects_disabled_app() -> None:
    body = {
        "business_id": "biz_001",
        "scene": "comment",
        "text": "请不要索要验证码",
    }

    response = client.post(
        "/v1/text/check",
        content=json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        headers=signed_headers(
            body,
            app_id="app_disabled",
            app_secret="disabled-secret",
        )
        | {"Content-Type": "application/json"},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "app is disabled or not registered"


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
