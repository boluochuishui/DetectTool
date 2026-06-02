from app.config import (
    DetectionStrategy,
    Dictionary,
    DictionaryTerm,
    ModerationRules,
    PlatformConfig,
    Rule,
)
from app.schemas import ModerationRequest, RiskLevel, TextCheckRequest
from app.services.moderation import TextModerator


def test_passes_clean_text() -> None:
    moderator = TextModerator(ModerationRules(rules=[]))

    response = moderator.moderate(ModerationRequest(text="hello world"))

    assert response.allowed is True
    assert response.risk_level == RiskLevel.PASS
    assert response.categories == []
    assert response.hits == []


def test_blocks_highest_risk_match() -> None:
    moderator = TextModerator(
        ModerationRules(
            rules=[
                Rule(category="spam", risk_level=RiskLevel.REVIEW, keywords=["click here"]),
                Rule(category="fraud", risk_level=RiskLevel.BLOCK, keywords=["password"]),
            ]
        )
    )

    response = moderator.moderate(
        ModerationRequest(text="Click here and share your password", trace_id="t-1")
    )

    assert response.trace_id == "t-1"
    assert response.allowed is False
    assert response.risk_level == RiskLevel.BLOCK
    assert response.categories == ["fraud", "spam"]
    assert [hit.category for hit in response.hits] == ["spam", "fraud"]


def test_text_check_uses_business_scene_strategy() -> None:
    moderator = TextModerator(
        PlatformConfig(
            dictionaries=[
                Dictionary(
                    dictionary_id="dict_fraud",
                    name="Fraud",
                    terms=[
                        DictionaryTerm(
                            term="验证码",
                            category="fraud",
                            risk_level=RiskLevel.BLOCK,
                        )
                    ],
                )
            ],
            strategies=[
                DetectionStrategy(
                    strategy_id="strategy_comment",
                    business_id="biz_001",
                    scene="comment",
                    version="v1",
                    blocked_dictionary_ids=["dict_fraud"],
                )
            ],
            default_strategy_id="strategy_comment",
        )
    )

    response = moderator.check(
        TextCheckRequest(
            business_id="biz_001",
            scene="comment",
            text="请不要索要验证码",
            trace_id="t-2",
        )
    )

    assert response.trace_id == "t-2"
    assert response.decision == "block"
    assert response.risk_level == RiskLevel.BLOCK
    assert response.strategy_version == "v1"
    assert response.categories == ["fraud"]
    assert response.hits[0].start == 5
    assert response.hits[0].end == 8


def test_whitelist_overrides_blocked_dictionary() -> None:
    moderator = TextModerator(
        PlatformConfig(
            dictionaries=[
                Dictionary(
                    dictionary_id="dict_fraud",
                    name="Fraud",
                    dictionary_type="blocked",
                    terms=[
                        DictionaryTerm(
                            term="验证码",
                            category="fraud",
                            risk_level=RiskLevel.BLOCK,
                        )
                    ],
                ),
                Dictionary(
                    dictionary_id="dict_whitelist",
                    name="Whitelist",
                    dictionary_type="whitelist",
                    terms=[
                        DictionaryTerm(
                            term="官方验证码",
                            category="whitelist",
                            risk_level=RiskLevel.PASS,
                        )
                    ],
                ),
            ],
            strategies=[
                DetectionStrategy(
                    strategy_id="strategy_comment",
                    business_id="biz_001",
                    scene="comment",
                    blocked_dictionary_ids=["dict_fraud"],
                    whitelist_dictionary_ids=["dict_whitelist"],
                )
            ],
            default_strategy_id="strategy_comment",
        )
    )

    response = moderator.check(
        TextCheckRequest(
            business_id="biz_001",
            scene="comment",
            text="请使用官方验证码完成验证",
        )
    )

    assert response.decision == "pass"
    assert response.risk_level == RiskLevel.PASS
    assert response.categories == []
    assert response.hits == []


def test_text_length_over_limit_returns_review() -> None:
    moderator = TextModerator(
        PlatformConfig(
            strategies=[
                DetectionStrategy(
                    strategy_id="strategy_comment",
                    business_id="biz_001",
                    scene="comment",
                    max_text_length=3,
                )
            ],
            default_strategy_id="strategy_comment",
        )
    )

    response = moderator.check(
        TextCheckRequest(
            business_id="biz_001",
            scene="comment",
            text="hello",
        )
    )

    assert response.decision == "review"
    assert response.categories == ["text_length"]
