from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.schemas import RiskLevel


class Rule(BaseModel):
    category: str
    risk_level: RiskLevel
    keywords: list[str] = Field(default_factory=list)


class ModerationRules(BaseModel):
    rules: list[Rule] = Field(default_factory=list)


DEFAULT_RULES_PATH = Path("config/rules.example.yml")


def load_rules(path: Path = DEFAULT_RULES_PATH) -> ModerationRules:
    if not path.exists():
        return ModerationRules()

    with path.open("r", encoding="utf-8") as file:
        raw: dict[str, Any] = yaml.safe_load(file) or {}
    return ModerationRules.model_validate(raw)


@lru_cache(maxsize=1)
def get_rules() -> ModerationRules:
    return load_rules()

