from enum import StrEnum

from pydantic import BaseModel, Field


class RiskLevel(StrEnum):
    PASS = "pass"
    REVIEW = "review"
    BLOCK = "block"


class ModerationRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10_000)
    trace_id: str | None = Field(default=None, max_length=128)


class ViolationHit(BaseModel):
    category: str
    keyword: str
    risk_level: RiskLevel
    start: int
    end: int


class ModerationResponse(BaseModel):
    trace_id: str | None
    allowed: bool
    risk_level: RiskLevel
    categories: list[str]
    hits: list[ViolationHit]

