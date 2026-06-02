from dataclasses import dataclass

from app.config import StrategyPreprocess


INVISIBLE_CHARS = {
    "\u200b",
    "\u200c",
    "\u200d",
    "\ufeff",
}


@dataclass(frozen=True)
class NormalizedText:
    text: str
    original_positions: list[int]


class TextPreprocessor:
    def normalize(self, text: str, config: StrategyPreprocess) -> NormalizedText:
        chars: list[str] = []
        positions: list[int] = []
        previous_space = False

        for index, char in enumerate(text):
            if config.remove_invisible_chars and char in INVISIBLE_CHARS:
                continue

            normalized = self._normalize_width(char) if config.normalize_width else char
            normalized = normalized.casefold() if config.lowercase else normalized

            if config.deduplicate_spaces and normalized.isspace():
                if previous_space:
                    continue
                normalized = " "
                previous_space = True
            else:
                previous_space = False

            chars.append(normalized)
            positions.append(index)

        return NormalizedText(text="".join(chars), original_positions=positions)

    @staticmethod
    def _normalize_width(char: str) -> str:
        codepoint = ord(char)
        if codepoint == 0x3000:
            return " "
        if 0xFF01 <= codepoint <= 0xFF5E:
            return chr(codepoint - 0xFEE0)
        return char
