from app.config import Dictionary
from app.schemas import RiskLevel, ViolationHit
from app.services.preprocess import NormalizedText


class DictionaryMatcher:
    def match(
        self,
        normalized_text: NormalizedText,
        dictionaries: list[Dictionary],
    ) -> list[ViolationHit]:
        hits: list[ViolationHit] = []

        for dictionary in dictionaries:
            for term in dictionary.terms:
                if not term.enabled:
                    continue

                normalized_term = term.term.casefold()
                start = normalized_text.text.find(normalized_term)
                while start != -1:
                    end = start + len(normalized_term)
                    original_start = normalized_text.original_positions[start]
                    original_end = self._original_end(normalized_text, end)
                    hits.append(
                        ViolationHit(
                            source="dictionary",
                            dictionary_id=dictionary.dictionary_id,
                            category=term.category,
                            term=term.term,
                            risk_level=term.risk_level,
                            start=original_start,
                            end=original_end,
                        )
                    )
                    start = normalized_text.text.find(normalized_term, start + 1)

        return hits

    @staticmethod
    def has_whitelist_hit(
        normalized_text: NormalizedText,
        dictionaries: list[Dictionary],
    ) -> bool:
        for dictionary in dictionaries:
            for term in dictionary.terms:
                if term.enabled and normalized_text.text.find(term.term.casefold()) != -1:
                    return True
        return False

    @staticmethod
    def _original_end(normalized_text: NormalizedText, normalized_end: int) -> int:
        if normalized_end <= 0:
            return 0
        last_position = normalized_text.original_positions[normalized_end - 1]
        return last_position + 1


RISK_ORDER = {
    RiskLevel.PASS: 0,
    RiskLevel.REVIEW: 1,
    RiskLevel.BLOCK: 2,
}
