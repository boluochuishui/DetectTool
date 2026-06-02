from app.config import ModerationRules, PlatformConfig
from app.schemas import (
    Decision,
    ModerationRequest,
    ModerationResponse,
    RiskLevel,
    TextCheckRequest,
    TextCheckResponse,
    ViolationHit,
)
from app.services.decision import DecisionEngine
from app.services.dictionary import DictionaryMatcher
from app.services.policy import PolicyService
from app.services.preprocess import TextPreprocessor


class TextModerator:
    def __init__(self, rules: ModerationRules | PlatformConfig):
        self.rules = rules
        self.preprocessor = TextPreprocessor()
        self.matcher = DictionaryMatcher()
        self.decision_engine = DecisionEngine()

    def check(self, request: TextCheckRequest) -> TextCheckResponse:
        if isinstance(self.rules, PlatformConfig):
            config = self.rules
        else:
            config = PlatformConfig.model_validate(
                {
                    "dictionaries": [
                        {
                            "dictionary_id": "dict_legacy_blocked",
                            "name": "Legacy blocked terms",
                            "dictionary_type": "blocked",
                            "terms": [
                                {
                                    "term": keyword,
                                    "category": rule.category,
                                    "risk_level": rule.risk_level,
                                }
                                for rule in self.rules.rules
                                for keyword in rule.keywords
                            ],
                        }
                    ],
                    "strategies": [
                        {
                            "strategy_id": "strategy_default",
                            "business_id": "default",
                            "scene": "default",
                            "blocked_dictionary_ids": ["dict_legacy_blocked"],
                        }
                    ],
                }
            )

        policy = PolicyService(config)
        strategy = policy.get_strategy(request.business_id, request.scene)

        if len(request.text) > (request.options.max_text_length or strategy.max_text_length):
            return TextCheckResponse(
                trace_id=request.trace_id,
                decision=Decision.REVIEW,
                risk_level=RiskLevel.REVIEW,
                degraded=False,
                language=strategy.language,
                strategy_version=strategy.version,
                categories=["text_length"],
                hits=[],
            )

        normalized = self.preprocessor.normalize(request.text, strategy.preprocess)
        whitelist_dictionaries = policy.get_whitelist_dictionaries(strategy)
        whitelist_matched = self.matcher.has_whitelist_hit(
            normalized,
            whitelist_dictionaries,
        )

        hits: list[ViolationHit] = []
        if request.options.use_dictionary:
            dictionaries = policy.get_blocked_dictionaries(
                strategy,
                request.options.dictionary_ids,
            )
            hits = self.matcher.match(normalized, dictionaries)

        decision, risk_level, effective_hits = self.decision_engine.decide(
            hits,
            strategy,
            whitelist_matched,
        )
        categories = sorted({hit.category for hit in effective_hits})

        return TextCheckResponse(
            trace_id=request.trace_id,
            decision=decision,
            risk_level=risk_level,
            degraded=False,
            language=strategy.language,
            strategy_version=strategy.version,
            categories=categories,
            hits=effective_hits,
        )

    def moderate(self, request: ModerationRequest) -> ModerationResponse:
        response = self.check(
            TextCheckRequest(
                business_id="default",
                scene="default",
                text=request.text,
                trace_id=request.trace_id,
            )
        )

        return ModerationResponse(
            trace_id=request.trace_id,
            allowed=response.decision != Decision.BLOCK,
            risk_level=response.risk_level,
            categories=response.categories,
            hits=response.hits,
        )
