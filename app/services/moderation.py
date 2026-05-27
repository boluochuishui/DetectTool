from app.config import ModerationRules
from app.schemas import ModerationResponse, ModerationRequest, RiskLevel, ViolationHit


RISK_ORDER = {
    RiskLevel.PASS: 0,
    RiskLevel.REVIEW: 1,
    RiskLevel.BLOCK: 2,
}


class TextModerator:
    def __init__(self, rules: ModerationRules):
        self.rules = rules

    def moderate(self, request: ModerationRequest) -> ModerationResponse:
        normalized_text = request.text.casefold()
        hits: list[ViolationHit] = []

        for rule in self.rules.rules:
            for keyword in rule.keywords:
                normalized_keyword = keyword.casefold()
                start = normalized_text.find(normalized_keyword)
                while start != -1:
                    end = start + len(keyword)
                    hits.append(
                        ViolationHit(
                            category=rule.category,
                            keyword=keyword,
                            risk_level=rule.risk_level,
                            start=start,
                            end=end,
                        )
                    )
                    start = normalized_text.find(normalized_keyword, end)

        risk_level = self._max_risk([hit.risk_level for hit in hits])
        categories = sorted({hit.category for hit in hits})

        return ModerationResponse(
            trace_id=request.trace_id,
            allowed=risk_level != RiskLevel.BLOCK,
            risk_level=risk_level,
            categories=categories,
            hits=hits,
        )

    @staticmethod
    def _max_risk(risks: list[RiskLevel]) -> RiskLevel:
        if not risks:
            return RiskLevel.PASS
        return max(risks, key=lambda item: RISK_ORDER[item])

