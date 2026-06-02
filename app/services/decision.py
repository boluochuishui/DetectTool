from app.config import DetectionStrategy
from app.schemas import Decision, RiskLevel, ViolationHit


RISK_ORDER = {
    RiskLevel.PASS: 0,
    RiskLevel.REVIEW: 1,
    RiskLevel.BLOCK: 2,
}


class DecisionEngine:
    def decide(
        self,
        hits: list[ViolationHit],
        strategy: DetectionStrategy,
        whitelist_matched: bool,
    ) -> tuple[Decision, RiskLevel, list[ViolationHit]]:
        if whitelist_matched:
            return Decision.PASS, RiskLevel.PASS, []

        risk_level = self.max_risk([hit.risk_level for hit in hits])
        if risk_level in strategy.decision.block_on:
            return Decision.BLOCK, risk_level, hits
        if risk_level in strategy.decision.review_on:
            return Decision.REVIEW, risk_level, hits
        return Decision.PASS, risk_level, hits

    @staticmethod
    def max_risk(risks: list[RiskLevel]) -> RiskLevel:
        if not risks:
            return RiskLevel.PASS
        return max(risks, key=lambda item: RISK_ORDER[item])
