from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from app.schemas import RiskLevel


class DictionaryTerm(BaseModel):
    term: str
    category: str
    risk_level: RiskLevel
    match_type: str = "keyword"
    enabled: bool = True


class Dictionary(BaseModel):
    dictionary_id: str
    name: str
    dictionary_type: str = "blocked"
    terms: list[DictionaryTerm] = Field(default_factory=list)


class StrategyDecision(BaseModel):
    block_on: list[RiskLevel] = Field(default_factory=lambda: [RiskLevel.BLOCK])
    review_on: list[RiskLevel] = Field(default_factory=lambda: [RiskLevel.REVIEW])


class StrategyPreprocess(BaseModel):
    normalize_width: bool = True
    lowercase: bool = True
    remove_invisible_chars: bool = True
    deduplicate_spaces: bool = True


class DetectionStrategy(BaseModel):
    strategy_id: str
    business_id: str = "default"
    scene: str = "default"
    version: str = "v1"
    enabled: bool = True
    fail_open: bool = True
    max_text_length: int = 10_000
    language: str = "zh"
    blocked_dictionary_ids: list[str] = Field(default_factory=list)
    whitelist_dictionary_ids: list[str] = Field(default_factory=list)
    preprocess: StrategyPreprocess = Field(default_factory=StrategyPreprocess)
    decision: StrategyDecision = Field(default_factory=StrategyDecision)


class BusinessApp(BaseModel):
    app_id: str
    app_secret: str
    business_id: str
    enabled: bool = True
    allowed_scenes: list[str] = Field(default_factory=list)


class PlatformConfig(BaseModel):
    apps: list[BusinessApp] = Field(default_factory=list)
    dictionaries: list[Dictionary] = Field(default_factory=list)
    strategies: list[DetectionStrategy] = Field(default_factory=list)
    default_strategy_id: str = "strategy_default"

    def get_strategy(self, business_id: str, scene: str) -> DetectionStrategy:
        for strategy in self.strategies:
            if (
                strategy.enabled
                and strategy.business_id == business_id
                and strategy.scene == scene
            ):
                return strategy

        for strategy in self.strategies:
            if strategy.enabled and strategy.strategy_id == self.default_strategy_id:
                return strategy

        if self.strategies:
            return self.strategies[0]

        return DetectionStrategy(
            strategy_id=self.default_strategy_id,
            blocked_dictionary_ids=[],
            whitelist_dictionary_ids=[],
        )

    def get_dictionary(self, dictionary_id: str) -> Dictionary | None:
        for dictionary in self.dictionaries:
            if dictionary.dictionary_id == dictionary_id:
                return dictionary
        return None

    def get_app(self, app_id: str) -> BusinessApp | None:
        for app in self.apps:
            if app.app_id == app_id:
                return app
        return None


class Rule(BaseModel):
    category: str
    risk_level: RiskLevel
    keywords: list[str] = Field(default_factory=list)


class ModerationRules(BaseModel):
    rules: list[Rule] = Field(default_factory=list)


DEFAULT_CONFIG_PATH = Path("config/rules.example.yml")


def load_platform_config(path: Path = DEFAULT_CONFIG_PATH) -> PlatformConfig:
    if not path.exists():
        return PlatformConfig()

    with path.open("r", encoding="utf-8") as file:
        raw: dict[str, Any] = yaml.safe_load(file) or {}

    if "dictionaries" in raw or "strategies" in raw:
        return PlatformConfig.model_validate(raw)

    legacy_rules = ModerationRules.model_validate(raw)
    terms = [
        DictionaryTerm(
            term=keyword,
            category=rule.category,
            risk_level=rule.risk_level,
        )
        for rule in legacy_rules.rules
        for keyword in rule.keywords
    ]
    return PlatformConfig(
        dictionaries=[
            Dictionary(
                dictionary_id="dict_legacy_blocked",
                name="Legacy blocked terms",
                dictionary_type="blocked",
                terms=terms,
            )
        ],
        strategies=[
            DetectionStrategy(
                strategy_id="strategy_default",
                blocked_dictionary_ids=["dict_legacy_blocked"],
            )
        ],
    )


def load_rules(path: Path = DEFAULT_CONFIG_PATH) -> ModerationRules:
    if not path.exists():
        return ModerationRules()

    with path.open("r", encoding="utf-8") as file:
        raw: dict[str, Any] = yaml.safe_load(file) or {}

    if "rules" in raw:
        return ModerationRules.model_validate(raw)

    platform = PlatformConfig.model_validate(raw)
    rules = [
        Rule(
            category=term.category,
            risk_level=term.risk_level,
            keywords=[term.term],
        )
        for dictionary in platform.dictionaries
        if dictionary.dictionary_type != "whitelist"
        for term in dictionary.terms
        if term.enabled
    ]
    return ModerationRules(rules=rules)


@lru_cache(maxsize=1)
def get_platform_config() -> PlatformConfig:
    return load_platform_config()


@lru_cache(maxsize=1)
def get_rules() -> ModerationRules:
    return load_rules()
