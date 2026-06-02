from fastapi import Depends, FastAPI, HTTPException, status

from app.config import PlatformConfig, get_platform_config
from app.schemas import (
    ModerationRequest,
    ModerationResponse,
    TextCheckRequest,
    TextCheckResponse,
)
from app.services.auth import AuthContext, verify_app_signature
from app.services.moderation import TextModerator


app = FastAPI(
    title="Text Moderation Service",
    version="0.1.0",
    description="Configurable text violation detection microservice.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready")
def ready() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/text/check", response_model=TextCheckResponse)
def check_text(
    request: TextCheckRequest,
    auth: AuthContext = Depends(verify_app_signature),
    config: PlatformConfig = Depends(get_platform_config),
) -> TextCheckResponse:
    if request.business_id != auth.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="business_id is not allowed for this app",
        )
    if auth.allowed_scenes and request.scene not in auth.allowed_scenes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="scene is not allowed for this app",
        )

    moderator = TextModerator(config)
    return moderator.check(request)


@app.post("/v1/moderation/check", response_model=ModerationResponse)
def legacy_check_text(
    request: ModerationRequest,
    config: PlatformConfig = Depends(get_platform_config),
) -> ModerationResponse:
    moderator = TextModerator(config)
    return moderator.moderate(request)
