"""Routes REST d'administration, supervision KPIs, actions métier et configuration persona."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Appointment, CallSession, CallTurn, Escalation, PersonaConfig, Ticket
from app.db.session import get_db_session

router = APIRouter(prefix="/api/v1", tags=["admin-and-actions"])


class PersonaUpdateRequest(BaseModel):
    assistant_name: str | None = None
    organization_name: str | None = None
    default_language: str | None = None
    greeting_fr: str | None = None
    greeting_en: str | None = None
    greeting_ar: str | None = None
    voice_fr: str | None = None
    voice_en: str | None = None
    voice_ar: str | None = None
    system_instructions_extra: str | None = None


@router.get("/admin/overview")
async def admin_overview(session: AsyncSession = Depends(get_db_session)) -> dict:
    calls = (await session.execute(select(CallSession).order_by(desc(CallSession.started_at)))).scalars().all()
    turns = (await session.execute(select(CallTurn).order_by(desc(CallTurn.created_at)).limit(200))).scalars().all()
    tickets = (await session.execute(select(Ticket))).scalars().all()
    appointments = (await session.execute(select(Appointment))).scalars().all()
    escalations = (await session.execute(select(Escalation))).scalars().all()

    ttfas = [t.ttfa_ms for t in turns if t.ttfa_ms is not None and t.ttfa_ms > 0]
    p50 = float(np.percentile(ttfas, 50)) if ttfas else 0.0
    p95 = float(np.percentile(ttfas, 95)) if ttfas else 0.0
    cache_hits = sum(1 for t in turns if t.cache_hit)
    interruptions = sum(1 for t in turns if t.was_interrupted)
    total_cost = sum(t.estimated_cost_usd for t in turns)

    return {
        "total_calls": len(calls),
        "active_calls": sum(1 for c in calls if c.status == "active"),
        "escalated_calls": sum(1 for c in calls if c.status == "escalated"),
        "total_turns": len(turns),
        "ttfa_p50_ms": round(p50, 2),
        "ttfa_p95_ms": round(p95, 2),
        "cache_hit_rate_pct": round((cache_hits / len(turns)) * 100.0, 1) if turns else 0.0,
        "barge_in_count": interruptions,
        "total_cost_usd": round(total_cost, 6),
        "tickets_count": len(tickets),
        "appointments_count": len(appointments),
        "pending_escalations": sum(1 for e in escalations if e.status == "pending_human"),
        "recent_latency_series": [
            {
                "turn": f"#{t.turn_number}",
                "ttfa_ms": round(t.ttfa_ms or 0.0, 1),
                "stt_ms": round(t.stt_ms or 0.0, 1),
                "rag_ms": round(t.rag_ms or 0.0, 1),
                "cache_hit": t.cache_hit,
            }
            for t in reversed(turns[:20])
        ],
    }


@router.get("/admin/calls")
async def list_calls(limit: int = 50, session: AsyncSession = Depends(get_db_session)) -> list[dict]:
    rows = (
        await session.execute(select(CallSession).order_by(desc(CallSession.started_at)).limit(limit))
    ).scalars().all()
    return [
        {
            "id": c.id,
            "channel": c.channel,
            "language": c.language,
            "status": c.status,
            "avg_ttfa_ms": c.avg_ttfa_ms,
            "total_cost_usd": c.total_cost_usd,
            "started_at": c.started_at.isoformat(),
            "ended_at": c.ended_at.isoformat() if c.ended_at else None,
        }
        for c in rows
    ]


@router.get("/admin/calls/{session_id}")
async def call_detail(session_id: str, session: AsyncSession = Depends(get_db_session)) -> dict:
    call = await session.get(CallSession, session_id)
    if call is None:
        raise HTTPException(status_code=404, detail="Session introuvable.")
    turns = (
        await session.execute(
            select(CallTurn).where(CallTurn.session_id == session_id).order_by(CallTurn.turn_number)
        )
    ).scalars().all()
    return {
        "id": call.id,
        "channel": call.channel,
        "language": call.language,
        "status": call.status,
        "avg_ttfa_ms": call.avg_ttfa_ms,
        "turns": [
            {
                "turn_number": t.turn_number,
                "user_transcript_scrubbed": t.user_transcript_scrubbed,
                "assistant_response": t.assistant_response,
                "was_interrupted": t.was_interrupted,
                "cache_hit": t.cache_hit,
                "tool_called": t.tool_called,
                "stt_ms": t.stt_ms,
                "rag_ms": t.rag_ms,
                "llm_ttft_ms": t.llm_ttft_ms,
                "tts_first_chunk_ms": t.tts_first_chunk_ms,
                "ttfa_ms": t.ttfa_ms,
            }
            for t in turns
        ],
    }


@router.get("/actions/tickets")
async def list_tickets(session: AsyncSession = Depends(get_db_session)) -> list[dict]:
    rows = (await session.execute(select(Ticket).order_by(desc(Ticket.created_at)))).scalars().all()
    return [
        {
            "id": t.id,
            "reference": t.reference,
            "caller_name": t.caller_name,
            "contact_masked": t.contact_masked,
            "subject": t.subject,
            "priority": t.priority,
            "summary": t.summary,
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        }
        for t in rows
    ]


@router.get("/actions/appointments")
async def list_appointments(session: AsyncSession = Depends(get_db_session)) -> list[dict]:
    rows = (await session.execute(select(Appointment).order_by(desc(Appointment.created_at)))).scalars().all()
    return [
        {
            "id": a.id,
            "confirmation_code": a.confirmation_code,
            "caller_name": a.caller_name,
            "contact_masked": a.contact_masked,
            "department": a.department,
            "slot_time": a.slot_time.isoformat(),
            "purpose": a.purpose,
            "status": a.status,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/actions/escalations")
async def list_escalations(session: AsyncSession = Depends(get_db_session)) -> list[dict]:
    rows = (await session.execute(select(Escalation).order_by(desc(Escalation.created_at)))).scalars().all()
    return [
        {
            "id": e.id,
            "session_id": e.session_id,
            "urgency": e.urgency,
            "reason": e.reason,
            "conversation_summary": e.conversation_summary,
            "status": e.status,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    ]


@router.patch("/actions/escalations/{escalation_id}")
async def resolve_escalation(escalation_id: str, session: AsyncSession = Depends(get_db_session)) -> dict:
    esc = await session.get(Escalation, escalation_id)
    if esc is None:
        raise HTTPException(status_code=404, detail="Escalade introuvable.")
    esc.status = "handled_by_human"
    await session.commit()
    return {"id": esc.id, "status": esc.status}


@router.get("/settings/persona")
async def get_persona(session: AsyncSession = Depends(get_db_session)) -> dict:
    persona = await session.get(PersonaConfig, "default")
    if persona is None:
        persona = PersonaConfig(id="default")
        session.add(persona)
        await session.commit()
    return {
        "assistant_name": persona.assistant_name,
        "organization_name": persona.organization_name,
        "default_language": persona.default_language,
        "greeting_fr": persona.greeting_fr,
        "greeting_en": persona.greeting_en,
        "greeting_ar": persona.greeting_ar,
        "voice_fr": persona.voice_fr,
        "voice_en": persona.voice_en,
        "voice_ar": persona.voice_ar,
        "system_instructions_extra": persona.system_instructions_extra,
    }


@router.put("/settings/persona")
async def update_persona(
    req: PersonaUpdateRequest,
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    persona = await session.get(PersonaConfig, "default")
    if persona is None:
        persona = PersonaConfig(id="default")
        session.add(persona)

    for field_name, val in req.model_dump(exclude_none=True).items():
        setattr(persona, field_name, val)

    await session.commit()
    await session.refresh(persona)
    return await get_persona(session)
