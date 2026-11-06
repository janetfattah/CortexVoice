"""Orchestrateur Agentique LangGraph (StateGraph) avec streaming et intégration RAG/Outils."""
from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from dataclasses import dataclass, field
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.prompts import OUT_OF_SCOPE_PHRASES, build_voice_system_prompt
from app.agent.router import route_user_intent
from app.agent.tools import (
    BookAppointmentInput,
    CheckSlotsInput,
    CheckTicketInput,
    CreateTicketInput,
    EscalateHumanInput,
    SearchKBInput,
    extract_department,
    extract_ticket_ref,
    tool_book_appointment,
    tool_check_calendar_slots,
    tool_check_ticket_status,
    tool_create_support_ticket,
    tool_escalate_to_human_agent,
    tool_search_knowledge_base,
)
from app.db.models import PersonaConfig
from app.guardrails.input_safety import check_input_safety
from app.providers.factory import ProviderBundle
from app.rag.query_rewriter import rewrite_voice_query
from app.rag.semantic_cache import semantic_cache


class VoiceAgentState(TypedDict, total=False):
    session_id: str | None
    user_text: str
    language: str
    access_level: str
    history: list[dict[str, str]]
    intent: str
    suggested_tool: str | None
    safety_blocked: bool
    safety_response: str
    cache_hit: bool
    cached_response: str
    rag_ms: float
    rag_context: str
    rag_sources: list[dict[str, Any]]
    tool_called: str | None
    tool_args: dict[str, Any]
    tool_result: dict[str, Any]


@dataclass
class AgentTurnEvent:
    kind: str  # "stage" | "rag_sources" | "tool_call" | "text_delta" | "done"
    stage: str = ""
    text: str = ""
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)
    tool_preview: str = ""
    cache_hit: bool = False
    rag_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0


class VoiceAgentOrchestrator:
    """Exécute le graphe LangGraph (Safety → Route → Cache/RAG/Tools) puis streame la réponse orale."""

    def __init__(self, providers: ProviderBundle) -> None:
        self.providers = providers

    def _build_prep_graph(self, db: AsyncSession):
        providers = self.providers

        async def node_safety_and_route(state: VoiceAgentState) -> VoiceAgentState:
            safety = check_input_safety(state["user_text"], state["language"])
            if not safety.is_safe:
                return {
                    **state,
                    "safety_blocked": True,
                    "safety_response": safety.safe_response,
                    "intent": "BLOCKED",
                }
            decision = route_user_intent(state["user_text"])
            return {
                **state,
                "safety_blocked": False,
                "intent": decision.intent,
                "suggested_tool": decision.suggested_tool,
            }

        async def node_execute_rag_or_tool(state: VoiceAgentState) -> VoiceAgentState:
            intent = state.get("intent", "CHITCHAT_OR_ACK")
            user_text = state["user_text"]
            lang = state["language"]
            history = state.get("history", [])
            session_id = state.get("session_id")

            if intent == "CHITCHAT_OR_ACK":
                return {**state, "rag_ms": 0.0, "cache_hit": False}

            if intent == "KNOWLEDGE_QUERY":
                t0 = time.perf_counter()
                rewritten = rewrite_voice_query(user_text, history)
                cached = await semantic_cache.lookup(providers.embeddings, rewritten, language=lang)
                if cached is not None:
                    return {
                        **state,
                        "cache_hit": True,
                        "cached_response": cached["response"],
                        "rag_sources": cached.get("sources", []),
                        "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    }

                rag_res = await tool_search_knowledge_base(
                    session=db,
                    embedder=providers.embeddings,
                    params=SearchKBInput(
                        query=rewritten,
                        language=lang,
                        access_level=state.get("access_level", "public"),
                    ),
                )
                return {
                    **state,
                    "cache_hit": False,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "rag_context": rag_res["context_text"],
                    "rag_sources": rag_res["sources"],
                    "tool_called": "search_knowledge_base" if rag_res["found"] else None,
                    "tool_args": {"query": rewritten},
                    "tool_result": {"found": rag_res["found"], "count": rag_res["count"]},
                }

            # Actions métier déterministes persistées en BDD
            suggested = state.get("suggested_tool")
            t0 = time.perf_counter()

            if suggested == "escalate_to_human_agent":
                summary = " | ".join(
                    f"{m['role']}: {m['content'][:120]}" for m in history[-4:]
                ) or user_text
                args = EscalateHumanInput(
                    reason=user_text[:200],
                    urgency="high" if any(k in user_text.lower() for k in ("urgent", "critique", "p1", "bloqué")) else "normal",
                    caller_summary=f"Demande appelant : {summary}",
                )
                res = await tool_escalate_to_human_agent(db, args, session_id=session_id)
                return {
                    **state,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tool_called": "escalate_to_human_agent",
                    "tool_args": args.model_dump(),
                    "tool_result": res,
                }

            if suggested == "create_support_ticket":
                priority = "high" if any(k in user_text.lower() for k in ("urgent", "prioritaire", "critique", "p1")) else "medium"
                args = CreateTicketInput(
                    subject=user_text[:120],
                    priority=priority,
                    summary=user_text,
                )
                res = await tool_create_support_ticket(db, args, session_id=session_id)
                return {
                    **state,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tool_called": "create_support_ticket",
                    "tool_args": args.model_dump(),
                    "tool_result": res,
                }

            if suggested == "check_ticket_status":
                ref = extract_ticket_ref(user_text) or f"CV-{datetime.now(timezone.utc).year}-0000"
                args = CheckTicketInput(ticket_ref=ref)
                res = await tool_check_ticket_status(db, args)
                return {
                    **state,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tool_called": "check_ticket_status",
                    "tool_args": args.model_dump(),
                    "tool_result": res,
                }

            if suggested == "check_calendar_slots":
                dept = extract_department(user_text)
                args = CheckSlotsInput(department=dept)
                res = await tool_check_calendar_slots(args)
                return {
                    **state,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tool_called": "check_calendar_slots",
                    "tool_args": args.model_dump(),
                    "tool_result": res,
                }

            if suggested == "book_appointment":
                dept = extract_department(user_text)
                slots_info = await tool_check_calendar_slots(CheckSlotsInput(department=dept))
                args = BookAppointmentInput(
                    department=dept,
                    slot_iso=slots_info["available_slots"][0],
                    purpose=user_text[:200],
                )
                res = await tool_book_appointment(db, args, session_id=session_id)
                return {
                    **state,
                    "rag_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                    "tool_called": "book_appointment",
                    "tool_args": args.model_dump(),
                    "tool_result": res,
                }

            return state

        def after_safety(state: VoiceAgentState) -> str:
            return END if state.get("safety_blocked") else "execute"

        builder = StateGraph(VoiceAgentState)
        builder.add_node("safety_route", node_safety_and_route)
        builder.add_node("execute", node_execute_rag_or_tool)
        builder.set_entry_point("safety_route")
        builder.add_conditional_edges("safety_route", after_safety, {"execute": "execute", END: END})
        builder.add_edge("execute", END)
        return builder.compile()

    async def stream_turn(
        self,
        db: AsyncSession,
        user_text: str,
        language: str = "fr",
        history: list[dict[str, str]] | None = None,
        session_id: str | None = None,
        access_level: str = "public",
    ) -> AsyncIterator[AgentTurnEvent]:
        yield AgentTurnEvent(kind="stage", stage="routing")

        graph = self._build_prep_graph(db)
        state: VoiceAgentState = await graph.ainvoke(
            {
                "session_id": session_id,
                "user_text": user_text,
                "language": language,
                "access_level": access_level,
                "history": (history or [])[-12:],
            }
        )

        # 1. Blocage Guardrail Sécurité
        if state.get("safety_blocked"):
            safe_msg = state["safety_response"]
            yield AgentTurnEvent(kind="text_delta", text=safe_msg)
            yield AgentTurnEvent(kind="done", tokens_in=0, tokens_out=len(safe_msg.split()))
            return

        # 2. Cache Sémantique HIT (< 15 ms, 0 coût LLM)
        if state.get("cache_hit"):
            yield AgentTurnEvent(kind="stage", stage="cache_hit")
            if state.get("rag_sources"):
                yield AgentTurnEvent(kind="rag_sources", sources=state["rag_sources"])
            cached_resp = state["cached_response"]
            yield AgentTurnEvent(kind="text_delta", text=cached_resp)
            yield AgentTurnEvent(
                kind="done",
                cache_hit=True,
                rag_ms=state.get("rag_ms", 0.0),
                tokens_in=0,
                tokens_out=0,
            )
            return

        # 3. Notification Sources RAG & Outils appelés
        if state.get("rag_sources"):
            yield AgentTurnEvent(kind="stage", stage="retrieving_rag")
            yield AgentTurnEvent(kind="rag_sources", sources=state["rag_sources"])

        tool_name = state.get("tool_called")
        tool_result = state.get("tool_result", {})
        if tool_name and tool_name != "search_knowledge_base":
            yield AgentTurnEvent(kind="stage", stage="calling_tool")
            yield AgentTurnEvent(
                kind="tool_call",
                tool_name=tool_name,
                tool_args=state.get("tool_args", {}),
                tool_preview=str(tool_result.get("message") or json.dumps(tool_result, ensure_ascii=False))[:140],
            )

        # 4. Cas RAG vide (aucune source interne pertinente) → refus propre sans hallucination
        if state.get("intent") == "KNOWLEDGE_QUERY" and not state.get("rag_sources"):
            refusal = OUT_OF_SCOPE_PHRASES.get(language, OUT_OF_SCOPE_PHRASES["fr"])
            yield AgentTurnEvent(kind="text_delta", text=refusal)
            yield AgentTurnEvent(
                kind="done",
                cache_hit=False,
                rag_ms=state.get("rag_ms", 0.0),
                tokens_in=len(user_text) // 4,
                tokens_out=len(refusal.split()),
            )
            return

        # 5. Si un outil d'action vient de s'exécuter et qu'aucune clé LLM externe n'est configurée,
        #    on garantit une formulation orale directe, naturelle et exacte de la référence générée.
        if tool_name and tool_name != "search_knowledge_base":
            persona = await db.get(PersonaConfig, "default")
            sys_prompt = build_voice_system_prompt(
                language=language,
                assistant_name=persona.assistant_name if persona else "CortexVoice",
                organization_name=persona.organization_name if persona else "CortexVoice Demo",
                extra_instructions=persona.system_instructions_extra if persona else "",
                tool_observation=json.dumps(tool_result, ensure_ascii=False),
            )
            yield AgentTurnEvent(kind="stage", stage="generating")

            # Si provider offline sans clé, retourne la phrase métier exacte de l'outil
            has_live_llm = bool(
                (self.providers.profile == "azure" and self.providers.llm.name.startswith("azure"))
                or (getattr(self.providers.llm, "settings", None) and self.providers.llm.settings.groq_api_key and not self.providers.llm.settings.groq_api_key.startswith("your_"))
            )
            if not has_live_llm:
                direct_reply = self._format_tool_speech(tool_name, tool_result, language)
                yield AgentTurnEvent(kind="text_delta", text=direct_reply)
                yield AgentTurnEvent(
                    kind="done",
                    cache_hit=False,
                    rag_ms=state.get("rag_ms", 0.0),
                    tokens_in=60,
                    tokens_out=len(direct_reply.split()),
                )
                return

            messages = [{"role": "system", "content": sys_prompt}]
            messages.extend((history or [])[-8:])
            messages.append({"role": "user", "content": user_text})

            tokens_in, tokens_out = 0, 0
            async for ev in self.providers.llm.stream_chat(messages, temperature=0.2, max_tokens=180):
                if ev.kind == "text_delta":
                    yield AgentTurnEvent(kind="text_delta", text=ev.text)
                elif ev.kind == "done":
                    tokens_in, tokens_out = ev.tokens_in, ev.tokens_out
            yield AgentTurnEvent(
                kind="done",
                cache_hit=False,
                rag_ms=state.get("rag_ms", 0.0),
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
            return

        # 6. Génération Streaming LLM (Chit-Chat ou RAG ancré)
        persona = await db.get(PersonaConfig, "default")
        sys_prompt = build_voice_system_prompt(
            language=language,
            assistant_name=persona.assistant_name if persona else "CortexVoice",
            organization_name=persona.organization_name if persona else "CortexVoice Demo",
            extra_instructions=persona.system_instructions_extra if persona else "",
            rag_context=state.get("rag_context", ""),
        )
        messages = [{"role": "system", "content": sys_prompt}]
        messages.extend((history or [])[-8:])
        messages.append({"role": "user", "content": user_text})

        yield AgentTurnEvent(kind="stage", stage="generating")
        full_response_parts: list[str] = []
        tokens_in, tokens_out = 0, 0
        async for ev in self.providers.llm.stream_chat(messages, temperature=0.2, max_tokens=200):
            if ev.kind == "text_delta":
                full_response_parts.append(ev.text)
                yield AgentTurnEvent(kind="text_delta", text=ev.text)
            elif ev.kind == "done":
                tokens_in, tokens_out = ev.tokens_in, ev.tokens_out

        # Alimente le cache sémantique Redis pour les requêtes documentaires réussies
        full_response = "".join(full_response_parts).strip()
        if state.get("intent") == "KNOWLEDGE_QUERY" and full_response and state.get("rag_sources"):
            rewritten = rewrite_voice_query(user_text, history)
            await semantic_cache.store(
                embedder=self.providers.embeddings,
                query=rewritten,
                response=full_response,
                sources=state["rag_sources"],
                language=language,
            )

        yield AgentTurnEvent(
            kind="done",
            cache_hit=False,
            rag_ms=state.get("rag_ms", 0.0),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )

    @staticmethod
    def _format_tool_speech(tool_name: str, res: dict[str, Any], language: str) -> str:
        if tool_name == "create_support_ticket":
            ref = res.get("ticket_reference", "")
            return (
                f"Votre ticket de support a bien été créé sous la référence {ref}. "
                f"Notre équipe le prend en charge selon nos engagements SLA."
                if language == "fr"
                else f"Your support ticket has been created under reference {ref}. Our team will follow up shortly."
            )
        if tool_name == "check_ticket_status":
            if not res.get("found"):
                return f"Je n'ai trouvé aucun ticket correspondant à la référence {res.get('ticket_reference')}."
            return f"Le ticket {res['ticket_reference']} est actuellement au statut {res['status']} avec une priorité {res['priority']}."
        if tool_name == "check_calendar_slots":
            slots = ", ".join(res.get("human_readable", []))
            return f"Pour le département {res.get('department')}, les trois prochains créneaux disponibles sont le {slots}. Lequel préférez-vous ?"
        if tool_name == "book_appointment":
            return f"Votre rendez-vous avec le département {res.get('department')} est confirmé sous le code {res.get('confirmation_code')}."
        if tool_name == "escalate_to_human_agent":
            return "Je vous transfère immédiatement vers un conseiller humain avec le résumé anonymisé de notre échange."
        return str(res.get("message", "Action effectuée."))
