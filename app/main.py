from fastapi import Depends, FastAPI

from app.config import PlatformConfig, get_platform_config
from app.schemas import (
    ModerationRequest,
    ModerationResponse,
    TextCheckRequest,
    TextCheckResponse,
)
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
    config: PlatformConfig = Depends(get_platform_config),
) -> TextCheckResponse:
    moderator = TextModerator(config)
    return moderator.check(request)


@app.post("/v1/moderation/check", response_model=ModerationResponse)
def legacy_check_text(
    request: ModerationRequest,
    config: PlatformConfig = Depends(get_platform_config),
) -> ModerationResponse:
    moderator = TextModerator(config)
    return moderator.moderate(request)
