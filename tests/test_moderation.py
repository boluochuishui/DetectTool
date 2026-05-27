from app.config import ModerationRules, Rule
from app.schemas import ModerationRequest, RiskLevel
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

