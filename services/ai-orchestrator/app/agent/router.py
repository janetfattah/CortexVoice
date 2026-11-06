"""Routeur d'intention ultra-rapide (<1 ms) pour éviter les appels RAG inutiles."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

IntentType = Literal["CHITCHAT_OR_ACK", "KNOWLEDGE_QUERY", "ACTION_TOOL", "HUMAN_ESCALATION"]

_ESCALATION_RE = re.compile(
    r"\b(conseiller|humain|opérateur|parler\s+à\s+quelqu|transf[eé]r|agent\s+humain|human\s+agent|live\s+advisor|speak\s+to\s+a\s+person|مستشار|موظف|التحويل)\b",
    re.IGNORECASE,
)
_TICKET_STATUS_RE = re.compile(
    r"(CV-20\d{2}-\d{3,5}|statut\s+de\s+mon\s+ticket|suivi\s+ticket|ticket\s+status|حالة\s+التذكرة)",
    re.IGNORECASE,
)
_TICKET_CREATE_RE = re.compile(
    r"\b(cr[eé]er\s+un\s+ticket|ouvrir\s+un\s+ticket|signaler\s+un\s+(incident|probl[eè]me)|open\s+a\s+ticket|create\s+a?\s*ticket|فتح\s+تذكرة)\b",
    re.IGNORECASE,
)
_APPOINTMENT_BOOK_RE = re.compile(
    r"\b(r[eé]server|confirmer\s+le\s+cr[eé]neau|prendre\s+(un\s+)?(rendez-vous|rdv)|book\s+(an?\s+)?appointment|schedule\s+a\s+meeting|حجز\s+موعد)\b",
    re.IGNORECASE,
)
_CALENDAR_CHECK_RE = re.compile(
    r"\b(cr[eé]neaux|disponibilit[eé]s|quand\s+êtes-vous\s+disponible|available\s+slots|calendar|مواعيد\s+متاحة)\b",
    re.IGNORECASE,
)
_CHITCHAT_RE = re.compile(
    r"^\s*(bonjour|salut|bonsoir|merci(\s+beaucoup)?|d'accord|ok|oui|non|parfait|au\s+revoir|r[eé]p[eè]te|hello|hi|thanks|thank\s+you|bye|okay|yes|no|مرحبا|شكراً|نعم|لا|مع\s+السلامة)[\s!.,?؟]*$",
    re.IGNORECASE,
)


@dataclass
class RouteDecision:
    intent: IntentType
    suggested_tool: str | None = None


def route_user_intent(text: str) -> RouteDecision:
    cleaned = text.strip()
    if not cleaned:
        return RouteDecision(intent="CHITCHAT_OR_ACK")

    if _ESCALATION_RE.search(cleaned):
        return RouteDecision(intent="HUMAN_ESCALATION", suggested_tool="escalate_to_human_agent")
    if _TICKET_STATUS_RE.search(cleaned):
        return RouteDecision(intent="ACTION_TOOL", suggested_tool="check_ticket_status")
    if _TICKET_CREATE_RE.search(cleaned):
        return RouteDecision(intent="ACTION_TOOL", suggested_tool="create_support_ticket")
    if _APPOINTMENT_BOOK_RE.search(cleaned):
        return RouteDecision(intent="ACTION_TOOL", suggested_tool="book_appointment")
    if _CALENDAR_CHECK_RE.search(cleaned):
        return RouteDecision(intent="ACTION_TOOL", suggested_tool="check_calendar_slots")
    if _CHITCHAT_RE.match(cleaned):
        return RouteDecision(intent="CHITCHAT_OR_ACK")

    return RouteDecision(intent="KNOWLEDGE_QUERY", suggested_tool="search_knowledge_base")
