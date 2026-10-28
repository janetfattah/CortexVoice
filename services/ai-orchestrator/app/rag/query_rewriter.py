"""Réécriture contextuelle et normalisation phonétique STT avant recherche RAG."""
from __future__ import annotations

import re

_PHONETIC_REPLACEMENTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(cortex\s*boys|cortex\s*voix)\b", re.IGNORECASE), "CortexVoice"),
    (re.compile(r"\b(s\s*l\s*a|ess\s*el\s*ay)\b", re.IGNORECASE), "SLA"),
    (re.compile(r"\b(r\s*g\s*p\s*d)\b", re.IGNORECASE), "RGPD"),
    (re.compile(r"\b(h\s*i\s*t\s*l)\b", re.IGNORECASE), "HITL"),
    (re.compile(r"\b(r\s*d\s*v)\b", re.IGNORECASE), "rendez-vous"),
]

_ANAPHORA_MARKERS = (
    "là-bas",
    "la-bas",
    "celui-là",
    "celle-ci",
    "ce service",
    "ce département",
    "son prix",
    "leurs horaires",
    "there",
    "that department",
    "about it",
    "هناك",
    "هذا القسم",
)


def normalize_phonetic_stt(query: str) -> str:
    cleaned = query.strip()
    for pattern, repl in _PHONETIC_REPLACEMENTS:
        cleaned = pattern.sub(repl, cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def rewrite_voice_query(
    current_query: str,
    history: list[dict[str, str]] | None = None,
) -> str:
    """
    Corrige les erreurs phonétiques STT typiques et enrichit les requêtes elliptiques
    avec le contexte du tour utilisateur précédent (<1 ms, sans appel LLM additionnel).
    """
    normalized = normalize_phonetic_stt(current_query)
    if not history:
        return normalized

    lower = normalized.lower()
    needs_context = len(normalized.split()) <= 5 or any(m in lower for m in _ANAPHORA_MARKERS)
    if not needs_context:
        return normalized

    prev_user_turns = [
        m["content"] for m in history if m.get("role") == "user" and m.get("content")
    ]
    if not prev_user_turns:
        return normalized

    last_topic = normalize_phonetic_stt(prev_user_turns[-1])
    if last_topic.lower() == lower:
        return normalized
    return f"{normalized} (contexte: {last_topic})"
