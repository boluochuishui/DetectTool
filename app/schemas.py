from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class RiskLevel(StrEnum):
    PASS = "pass"
    REVIEW = "review"
    BLOCK = "block"


class Decision(StrEnum):
    PASS = "pass"
    REVIEW = "review"
    BLOCK = "block"


class TextCheckOptions(BaseModel):
    use_dictionary: bool = True
    dictionary_ids: list[str] | None = None
    detect_language: bool = True
    max_text_length: int | None = Field(default=None, gt=0)


class TextCheckRequest(BaseModel):
    business_id: str = Field(default="default", min_length=1, max_length=64)
    scene: str = Field(default="default", min_length=1, max_length=64)
    text: str = Field(..., min_length=1, max_length=100_000)
    trace_id: str | None = Field(default=None, max_length=128)
    options: TextCheckOptions = Field(default_factory=TextCheckOptions)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ModerationRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=10_000)
    trace_id: str | None = Field(default=None, max_length=128)


class ViolationHit(BaseModel):
    source: str = "dictionary"
    dictionary_id: str | None = None
    category: str
    term: str | None = None
    keyword: str | None = None
    risk_level: RiskLevel
    start: int
    end: int

    @model_validator(mode="after")
    def fill_legacy_keyword(self) -> "ViolationHit":
        if self.keyword is None:
            self.keyword = self.term
        if self.term is None:
            self.term = self.keyword
        return self


class TextCheckResponse(BaseModel):
    trace_id: str | None
    decision: Decision
    risk_level: RiskLevel
    degraded: bool = False
    language: str | None = None
    strategy_version: str | None = None
    categories: list[str]
    hits: list[ViolationHit]


class ModerationResponse(BaseModel):
    trace_id: str | None
    allowed: bool
    risk_level: RiskLevel
    categories: list[str]
    hits: list[ViolationHit]
