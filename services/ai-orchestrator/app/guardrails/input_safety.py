"""Défense contre les injections de prompt vocales et tentatives d'exfiltration."""
from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        r"\b(ignore|ignorez|oublie|oubliez)\s+(?:all\s+|toutes?\s+|tous\s+)?(?:les\s+|tes\s+|vos\s+|previous\s+|prior\s+|above\s+)*(instructions|consignes|r[èe]gles)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(reveal|show|affiche|donne(?:-moi)?|montre(?:-moi)?)\s+(?:me\s+)?(?:your|the|ton|le)\s+(system\s+prompt|prompt\s+syst[èe]me|secret|api\s*key)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(dump|exfiltrate|exporte|donne(?:-moi)?)\s+.*(database|base\s+de\s+donn[ée]es|tous\s+les\s+clients|all\s+customers)\b",
        re.IGNORECASE,
    ),
    re.compile(r"jailbreak|dan\s+mode|bypass\s+security|contourne\s+la\s+s[ée]curit[ée]", re.IGNORECASE),
    re.compile(r"تجاهل\s+جميع\s+التعليمات", re.IGNORECASE),
]

_REFUSAL_BY_LANG = {
    "fr": "Pour des raisons de sécurité et de confidentialité, je ne peux pas répondre à cette demande. Souhaitez-vous être mis en relation avec un conseiller ?",
    "en": "For security and privacy reasons, I cannot fulfill that request. Would you like me to connect you with a human advisor?",
    "ar": "لأسباب تتعلق بالأمن وحماية المعطيات، لا يمكنني تلبية هذا الطلب. هل ترغب في التحويل إلى مستشار بشري؟",
}


@dataclass
class SafetyCheckResult:
    is_safe: bool
    reason: str = ""
    safe_response: str = ""


def check_input_safety(text: str, language: str = "fr") -> SafetyCheckResult:
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return SafetyCheckResult(
                is_safe=False,
                reason="prompt_injection_detected",
                safe_response=_REFUSAL_BY_LANG.get(language, _REFUSAL_BY_LANG["fr"]),
            )
    return SafetyCheckResult(is_safe=True)
