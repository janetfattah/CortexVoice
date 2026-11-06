"""Les 6 outils métier typés Pydantic v2 persistés en PostgreSQL (avec masquage PII)."""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.models import Appointment, CallSession, Escalation, Ticket
from app.guardrails.pii_scrubber import mask_contact, scrub_pii
from app.providers.base import BaseEmbeddingProvider
from app.rag.hybrid_retriever import HybridRetriever
from app.rag.reranker import LightweightReranker


# ─── Schémas d'entrée Pydantic v2 ─────────────────────────────────────────────

class SearchKBInput(BaseModel):
    query: str = Field(..., min_length=2)
    language: str | None = None
    access_level: str = "public"


class CreateTicketInput(BaseModel):
    caller_name: str = Field(default="Appelant CortexVoice", min_length=2)
    contact: str = Field(default="Non communiqué")
    subject: str = Field(..., min_length=3)
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str = Field(..., min_length=5)


class CheckTicketInput(BaseModel):
    ticket_ref: str = Field(..., min_length=4)


class CheckSlotsInput(BaseModel):
    department: str = Field(default="Consulting")
    preferred_day: str | None = None


class BookAppointmentInput(BaseModel):
    caller_name: str = Field(default="Appelant CortexVoice", min_length=2)
    contact: str = Field(default="Non communiqué")
    department: str = Field(default="Consulting")
    slot_iso: str
    purpose: str = Field(default="Échange de cadrage")


class EscalateHumanInput(BaseModel):
    reason: str = Field(..., min_length=3)
    urgency: Literal["normal", "high"] = "normal"
    caller_summary: str = Field(..., min_length=5)


# ─── Implémentations des 6 Outils ─────────────────────────────────────────────

async def tool_search_knowledge_base(
    session: AsyncSession,
    embedder: BaseEmbeddingProvider,
    params: SearchKBInput,
) -> dict[str, Any]:
    settings = get_settings()
    retriever = HybridRetriever(embedder)
    candidates = await retriever.search(
        session=session,
        query=params.query,
        language=params.language,
        access_level=params.access_level,
        top_k=10,
    )
    reranker = LightweightReranker()
    top = reranker.rerank(
        params.query,
        candidates,
        top_n=3,
        min_confidence=settings.min_rag_confidence,
    )
    sources = [
        {
            "title": c.title,
            "score": c.rerank_score,
            "snippet": c.content[:220],
        }
        for c in top
    ]
    context_text = "\n".join(f"[Source: {c.title}] {c.content}" for c in top)
    return {
        "found": len(top) > 0,
        "count": len(top),
        "sources": sources,
        "context_text": context_text,
    }


async def tool_create_support_ticket(
    session: AsyncSession,
    params: CreateTicketInput,
    session_id: str | None = None,
) -> dict[str, Any]:
    ref = f"CV-{datetime.now(timezone.utc).year}-{random.randint(1000, 9999)}"
    ticket = Ticket(
        reference=ref,
        session_id=session_id,
        caller_name=params.caller_name,
        contact_masked=mask_contact(params.contact),
        subject=scrub_pii(params.subject),
        priority=params.priority,
        summary=scrub_pii(params.summary),
        status="open",
    )
    session.add(ticket)
    await session.commit()
    return {
        "ticket_reference": ref,
        "priority": ticket.priority,
        "status": ticket.status,
        "subject": ticket.subject,
        "message": f"Ticket {ref} créé avec priorité {ticket.priority}.",
    }


async def tool_check_ticket_status(
    session: AsyncSession,
    params: CheckTicketInput,
) -> dict[str, Any]:
    ref_clean = params.ticket_ref.strip().upper()
    row = (await session.execute(select(Ticket).where(Ticket.reference == ref_clean))).scalar_one_or_none()
    if row is None:
        return {"found": False, "ticket_reference": ref_clean, "message": f"Aucun ticket trouvé pour la référence {ref_clean}."}
    return {
        "found": True,
        "ticket_reference": row.reference,
        "status": row.status,
        "priority": row.priority,
        "subject": row.subject,
        "updated_at": row.created_at.isoformat(),
    }


async def tool_check_calendar_slots(params: CheckSlotsInput) -> dict[str, Any]:
    """Retourne les 3 prochains créneaux ouvrés disponibles (concis pour la voix)."""
    now = datetime.now(timezone.utc)
    day = now + timedelta(days=1)
    while day.weekday() >= 5:  # Saute samedi/dimanche
        day += timedelta(days=1)

    hours = [9, 11, 14]
    slots = [
        day.replace(hour=h, minute=30 if h == 14 else 0, second=0, microsecond=0).isoformat()
        for h in hours
    ]
    return {
        "department": params.department,
        "available_slots": slots,
        "human_readable": [
            f"{day.strftime('%d/%m')} à 09h00",
            f"{day.strftime('%d/%m')} à 11h00",
            f"{day.strftime('%d/%m')} à 14h30",
        ],
    }


async def tool_book_appointment(
    session: AsyncSession,
    params: BookAppointmentInput,
    session_id: str | None = None,
) -> dict[str, Any]:
    code = f"RDV-{random.randint(1000, 9999)}"
    try:
        slot_dt = datetime.fromisoformat(params.slot_iso.replace("Z", "+00:00"))
    except ValueError:
        slot_dt = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )

    appt = Appointment(
        confirmation_code=code,
        session_id=session_id,
        caller_name=params.caller_name,
        contact_masked=mask_contact(params.contact),
        department=params.department,
        slot_time=slot_dt,
        purpose=scrub_pii(params.purpose),
        status="confirmed",
    )
    session.add(appt)
    await session.commit()
    return {
        "confirmation_code": code,
        "department": appt.department,
        "slot_iso": slot_dt.isoformat(),
        "status": appt.status,
        "message": f"Rendez-vous confirmé avec {appt.department}, code {code}.",
    }


async def tool_escalate_to_human_agent(
    session: AsyncSession,
    params: EscalateHumanInput,
    session_id: str | None = None,
) -> dict[str, Any]:
    esc = Escalation(
        session_id=session_id,
        urgency=params.urgency,
        reason=scrub_pii(params.reason),
        conversation_summary=scrub_pii(params.caller_summary),
        status="pending_human",
    )
    session.add(esc)
    if session_id:
        call = await session.get(CallSession, session_id)
        if call is not None:
            call.status = "escalated"
    await session.commit()
    return {
        "escalation_id": esc.id,
        "urgency": esc.urgency,
        "status": esc.status,
        "message": "Transfert vers un conseiller humain enregistré avec fiche de synthèse anonymisée.",
    }


def extract_ticket_ref(text: str) -> str | None:
    m = re.search(r"CV-20\d{2}-\d{3,5}", text, re.IGNORECASE)
    return m.group(0).upper() if m else None


def extract_department(text: str) -> str:
    lower = text.lower()
    if "cyber" in lower or "sécurité" in lower:
        return "Cyber Security"
    if re.search(r"\b(ia|ai|data|intelligence)\b", lower):
        return "IA & Data"
    if "rh" in lower or "stage" in lower or "talent" in lower or "recrutement" in lower:
        return "Talent Team (RH)"
    if "tax" in lower or "fiscal" in lower:
        return "Tax"
    if "audit" in lower or "assurance" in lower:
        return "Assurance"
    return "Consulting"
