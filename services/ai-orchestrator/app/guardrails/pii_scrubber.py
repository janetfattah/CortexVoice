"""Anonymisation automatique des données à caractère personnel (PII — RGPD / ISO 42001)."""
from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_CARD_CANDIDATE_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_CIN_RE = re.compile(
    r"\b(cin|carte\s+d['’]identit[ée]|identit[ée]|بطاقة(?:\s+التعريف)?)\s*[:#n°-]?\s*(\d{8})\b",
    re.IGNORECASE,
)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}(?:[\s.-]?\d{1,4}){2,5}|0\d(?:[\s.-]?\d{2}){4})(?!\d)"
)


def _passes_luhn(digits: str) -> bool:
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    reverse = digits[::-1]
    for idx, ch in enumerate(reverse):
        n = int(ch)
        if idx % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _mask_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    if _passes_luhn(digits):
        return "[ID_FINANCIER_MASQUÉ]"
    return raw


def _mask_phone(match: re.Match[str]) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    tail = digits[-2:] if len(digits) >= 2 else "XX"
    return f"[TEL_MASQUÉ-{tail}]"


def scrub_pii(text: str) -> str:
    """Masque emails, IBAN, cartes bancaires (Luhn), pièces d'identité et téléphones."""
    if not text:
        return text
    result = _EMAIL_RE.sub("[EMAIL_MASQUÉ]", text)
    result = _IBAN_RE.sub("[ID_FINANCIER_MASQUÉ]", result)
    result = _CARD_CANDIDATE_RE.sub(_mask_card, result)
    result = _CIN_RE.sub(lambda m: f"{m.group(1)} [ID_MASQUÉ]", result)
    result = _PHONE_RE.sub(_mask_phone, result)
    return result


def mask_contact(contact: str) -> str:
    """Masque partiellement un email ou un téléphone pour stockage sûr en base."""
    scrubbed = scrub_pii(contact)
    if scrubbed != contact:
        return scrubbed
    if len(contact) <= 4:
        return "****"
    return f"{contact[:2]}***{contact[-2:]}"
