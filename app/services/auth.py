import hashlib
import hmac
import time
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status

from app.config import BusinessApp, PlatformConfig, get_platform_config


SIGNATURE_WINDOW_SECONDS = 300
_USED_NONCES: dict[tuple[str, str], int] = {}


@dataclass(frozen=True)
class AuthContext:
    app_id: str
    business_id: str
    allowed_scenes: list[str]


async def verify_app_signature(
    request: Request,
    x_app_id: str | None = Header(default=None, alias="X-App-Id"),
    x_timestamp: str | None = Header(default=None, alias="X-Timestamp"),
    x_nonce: str | None = Header(default=None, alias="X-Nonce"),
    x_signature: str | None = Header(default=None, alias="X-Signature"),
    config: PlatformConfig = Depends(get_platform_config),
) -> AuthContext:
    if not x_app_id or not x_timestamp or not x_nonce or not x_signature:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing authentication headers",
        )

    app = config.get_app(x_app_id)
    if app is None or not app.enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="app is disabled or not registered",
        )

    timestamp = _parse_timestamp(x_timestamp)
    now = int(time.time())
    if abs(now - timestamp) > SIGNATURE_WINDOW_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="timestamp is outside the allowed window",
        )

    _reject_replayed_nonce(app.app_id, x_nonce, now)

    body = await request.body()
    expected_signature = build_signature(
        app_secret=app.app_secret,
        method=request.method,
        path=request.url.path,
        timestamp=x_timestamp,
        nonce=x_nonce,
        body=body,
    )
    if not hmac.compare_digest(expected_signature, x_signature):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid signature",
        )
    _remember_nonce(app.app_id, x_nonce, now)

    return AuthContext(
        app_id=app.app_id,
        business_id=app.business_id,
        allowed_scenes=app.allowed_scenes,
    )


def build_signature(
    app_secret: str,
    method: str,
    path: str,
    timestamp: str,
    nonce: str,
    body: bytes,
) -> str:
    body_hash = hashlib.sha256(body).hexdigest()
    signing_string = "\n".join(
        [
            method.upper(),
            path,
            timestamp,
            nonce,
            body_hash,
        ]
    )
    return hmac.new(
        app_secret.encode("utf-8"),
        signing_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _parse_timestamp(value: str) -> int:
    try:
        return int(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid timestamp",
        ) from exc


def _reject_replayed_nonce(app_id: str, nonce: str, now: int) -> None:
    expired_before = now - SIGNATURE_WINDOW_SECONDS
    for key, timestamp in list(_USED_NONCES.items()):
        if timestamp < expired_before:
            del _USED_NONCES[key]

    key = (app_id, nonce)
    if key in _USED_NONCES:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="nonce has already been used",
        )


def _remember_nonce(app_id: str, nonce: str, now: int) -> None:
    _USED_NONCES[(app_id, nonce)] = now
