"""Tests de l'agent LangGraph et de la persistance réelle des 6 outils métier en BDD."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.agent.graph import VoiceAgentOrchestrator
from app.db.models import Appointment, Escalation, Ticket
from app.db.session import get_session_factory


@pytest.mark.asyncio
async def test_agent_executes_ticket_appointment_and_escalation(initialized_env):
    orchestrator = VoiceAgentOrchestrator(initialized_env)

    async with get_session_factory()() as db:
        # 1. Création ticket
        chunks_ticket: list[str] = []
        tools_called: list[str] = []
        async for ev in orchestrator.stream_turn(
            db, "Je souhaite créer un ticket urgent pour un problème d'accès VPN", language="fr"
        ):
            if ev.kind == "tool_call":
                tools_called.append(ev.tool_name)
            elif ev.kind == "text_delta":
                chunks_ticket.append(ev.text)

        ticket_reply = "".join(chunks_ticket)
        assert "create_support_ticket" in tools_called
        assert "CV-" in ticket_reply
        assert "**" not in ticket_reply  # Format 100 % oral (zéro Markdown)

        tickets = (await db.execute(select(Ticket))).scalars().all()
        assert len(tickets) == 1
        assert tickets[0].priority == "high"

        # 2. Réservation de rendez-vous
        chunks_rdv: list[str] = []
        async for ev in orchestrator.stream_turn(
            db, "Je veux prendre un rendez-vous avec l'équipe IA & Data", language="fr"
        ):
            if ev.kind == "text_delta":
                chunks_rdv.append(ev.text)
        assert "RDV-" in "".join(chunks_rdv)
        appts = (await db.execute(select(Appointment))).scalars().all()
        assert len(appts) == 1
        assert appts[0].department == "IA & Data"

        # 3. Escalade humaine (HITL)
        chunks_esc: list[str] = []
        async for ev in orchestrator.stream_turn(
            db, "Passez-moi un conseiller humain s'il vous plaît", language="fr"
        ):
            if ev.kind == "text_delta":
                chunks_esc.append(ev.text)
        assert "conseiller" in "".join(chunks_esc).lower()
        escs = (await db.execute(select(Escalation))).scalars().all()
        assert len(escs) == 1
        assert escs[0].status == "pending_human"
