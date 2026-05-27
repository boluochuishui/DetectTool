from fastapi import Depends, FastAPI

from app.config import ModerationRules, get_rules
from app.schemas import ModerationRequest, ModerationResponse
from app.services.moderation import TextModerator


app = FastAPI(
    title="Text Moderation Service",
    version="0.1.0",
    description="Configurable text violation detection microservice.",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/v1/moderation/check", response_model=ModerationResponse)
def check_text(
    request: ModerationRequest,
    rules: ModerationRules = Depends(get_rules),
) -> ModerationResponse:
    moderator = TextModerator(rules)
    return moderator.moderate(request)

