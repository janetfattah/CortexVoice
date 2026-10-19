"""Découpage incrémental du flux LLM en segments prononçables (FR / EN / AR) + hygiène orale."""
from __future__ import annotations

import re

_ABBREVIATIONS = {"m.", "mme.", "mlle.", "dr.", "mr.", "mrs.", "ms.", "st.", "etc."}
_STRONG_PUNCT = re.compile(r"([.?!؟؛\n]+)(\s+|$)")
_WEAK_PUNCT = re.compile(r"([,:;—،]+)\s+")
_MARKDOWN_PATTERNS = [
    (re.compile(r"```[\s\S]*?```"), " "),
    (re.compile(r"`([^`]*)`"), r"\1"),
    (re.compile(r"\*\*([^*]+)\*\*"), r"\1"),
    (re.compile(r"__([^_]+)__"), r"\1"),
    (re.compile(r"\*([^*]+)\*"), r"\1"),
    (re.compile(r"^\s*#{1,6}\s+", re.MULTILINE), ""),
    (re.compile(r"^\s*[-•*]\s+", re.MULTILINE), ""),
    (re.compile(r"^\s*\d+\.\s+", re.MULTILINE), ""),
    (re.compile(r"https?://\S+"), ""),
]


def sanitize_for_speech(text: str, language: str = "fr") -> str:
    """Supprime tout formatage Markdown et normalise les abréviations pour le moteur TTS."""
    cleaned = text
    for pattern, repl in _MARKDOWN_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)

    if language == "fr":
        cleaned = re.sub(r"\bRDV\b", "rendez-vous", cleaned, flags=re.IGNORECASE)
        cleaned = cleaned.replace("%", " pour cent")
    elif language == "en":
        cleaned = cleaned.replace("%", " percent")

    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class SentenceChunker:
    """Accumule des deltas de tokens LLM et émet des segments prêts pour le TTS streaming."""

    def __init__(
        self,
        language: str = "fr",
        min_sentence_chars: int = 18,
        max_clause_chars: int = 90,
    ) -> None:
        self.language = language
        self.min_sentence_chars = min_sentence_chars
        self.max_clause_chars = max_clause_chars
        self._buffer = ""

    def _ends_with_abbreviation(self, text: str) -> bool:
        stripped = text.strip().lower()
        if not stripped:
            return False
        last_token = stripped.split()[-1]
        if last_token in _ABBREVIATIONS:
            return True
        # Évite de couper sur "1." ou "2."
        if re.fullmatch(r"\d+\.", last_token):
            return True
        return False

    def push(self, token_delta: str) -> list[str]:
        if not token_delta:
            return []
        self._buffer += token_delta
        emitted: list[str] = []

        while True:
            # 1. Ponctuation forte
            match = None
            for m in _STRONG_PUNCT.finditer(self._buffer):
                candidate = self._buffer[: m.end()].strip()
                if len(candidate) >= self.min_sentence_chars and not self._ends_with_abbreviation(candidate):
                    match = m
                    break

            if match is not None:
                raw_segment = self._buffer[: match.end()]
                self._buffer = self._buffer[match.end() :].lstrip()
                clean = sanitize_for_speech(raw_segment, self.language)
                if clean:
                    emitted.append(clean)
                continue

            # 2. Clause longue (> 90 chars) → couper sur la dernière ponctuation faible
            if len(self._buffer) >= self.max_clause_chars:
                weak_matches = list(_WEAK_PUNCT.finditer(self._buffer))
                if weak_matches:
                    last_weak = weak_matches[-1]
                    if last_weak.end() >= self.min_sentence_chars:
                        raw_segment = self._buffer[: last_weak.end()]
                        self._buffer = self._buffer[last_weak.end() :].lstrip()
                        clean = sanitize_for_speech(raw_segment, self.language)
                        if clean:
                            emitted.append(clean)
                        continue
            break

        return emitted

    def flush(self) -> list[str]:
        if not self._buffer.strip():
            self._buffer = ""
            return []
        clean = sanitize_for_speech(self._buffer, self.language)
        self._buffer = ""
        return [clean] if clean else []
