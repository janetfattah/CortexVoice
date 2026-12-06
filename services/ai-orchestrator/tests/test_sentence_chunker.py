"""Tests unitaires du SentenceChunker multilingue (FR/EN/AR) et de l'hygiène orale."""
from __future__ import annotations

from app.audio.sentence_chunker import SentenceChunker, sanitize_for_speech


def test_sanitize_removes_markdown_and_normalizes():
    raw = "**Bonjour**, voici vos options :\n- **CortexVoice** propose un `RDV` à 100% gratuit. Voir https://example.com"
    clean = sanitize_for_speech(raw, language="fr")
    assert "**" not in clean
    assert "`" not in clean
    assert "https://" not in clean
    assert "CortexVoice" in clean
    assert "rendez-vous" in clean
    assert "pour cent" in clean


def test_sentence_chunker_streams_french_and_preserves_abbreviations():
    chunker = SentenceChunker(language="fr")
    tokens = [
        "Bonjour ", "M. ", "Dupont, ", "bienvenue chez CortexVoice Demo. ",
        "Comment puis-je ", "vous aider ", "aujourd'hui ?"
    ]
    out: list[str] = []
    for tok in tokens:
        out.extend(chunker.push(tok))
    out.extend(chunker.flush())

    assert len(out) == 2
    assert "M. Dupont" in out[0]
    assert out[1].endswith("?")


def test_sentence_chunker_supports_arabic_and_english():
    chunker_ar = SentenceChunker(language="ar")
    segs_ar = chunker_ar.push("مرحباً بك في CortexVoice Demo. كيف يمكنني مساعدتك اليوم؟") + chunker_ar.flush()
    assert len(segs_ar) >= 2

    chunker_en = SentenceChunker(language="en")
    segs_en = chunker_en.push("Hello from **CortexVoice Demo**! Our team is open at 8:30 AM.") + chunker_en.flush()
    assert len(segs_en) == 2
    assert "**" not in segs_en[0]
