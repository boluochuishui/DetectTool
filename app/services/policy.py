from app.config import DetectionStrategy, Dictionary, PlatformConfig


class PolicyService:
    def __init__(self, config: PlatformConfig):
        self.config = config

    def get_strategy(self, business_id: str, scene: str) -> DetectionStrategy:
        return self.config.get_strategy(business_id=business_id, scene=scene)

    def get_blocked_dictionaries(
        self,
        strategy: DetectionStrategy,
        requested_dictionary_ids: list[str] | None = None,
    ) -> list[Dictionary]:
        dictionary_ids = requested_dictionary_ids or strategy.blocked_dictionary_ids
        return self._get_dictionaries(dictionary_ids)

    def get_whitelist_dictionaries(self, strategy: DetectionStrategy) -> list[Dictionary]:
        return self._get_dictionaries(strategy.whitelist_dictionary_ids)

    def _get_dictionaries(self, dictionary_ids: list[str]) -> list[Dictionary]:
        dictionaries: list[Dictionary] = []
        for dictionary_id in dictionary_ids:
            dictionary = self.config.get_dictionary(dictionary_id)
            if dictionary is not None:
                dictionaries.append(dictionary)
        return dictionaries
