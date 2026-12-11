"""Benchmark scientifique de latence (p50/p95 TTFA par scénario + Barge-in)."""
from __future__ import annotations

import asyncio
import csv
import os
import sys
import time
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCH_DIR = REPO_ROOT / "services" / "ai-orchestrator"
sys.path.insert(0, str(ORCH_DIR))

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "memory://"
os.environ["PROVIDER_PROFILE"] = "local"
os.environ["GROQ_API_KEY"] = ""

from app.agent.graph import VoiceAgentOrchestrator
from app.audio.sentence_chunker import SentenceChunker
from app.db.redis_client import redis_manager
from app.db.session import close_db, get_session_factory, init_db
from app.pipeline.session_manager import VoiceSessionManager
from app.providers.factory import get_providers, reset_providers
from app.rag.ingestion import seed_knowledge_base_if_empty


async def measure_scenario(
    orchestrator: VoiceAgentOrchestrator,
    providers,
    prompt: str,
    language: str,
    runs: int = 8,
) -> dict:
    ttfas: list[float] = []
    rag_times: list[float] = []
    cache_hits = 0

    for _ in range(runs):
        t0 = time.perf_counter()
        first_audio_ms = None
        rag_ms = 0.0
        chunker = SentenceChunker(language=language)

        async with get_session_factory()() as db:
            async for ev in orchestrator.stream_turn(db, prompt, language=language):
                if ev.kind == "text_delta":
                    for seg in chunker.push(ev.text):
                        if first_audio_ms is None:
                            async for _pcm in providers.tts.synthesize_stream(seg, language=language):
                                first_audio_ms = (time.perf_counter() - t0) * 1000.0
                                break
                elif ev.kind == "done":
                    rag_ms = ev.rag_ms
                    if ev.cache_hit:
                        cache_hits += 1
            if first_audio_ms is None:
                for seg in chunker.flush():
                    async for _pcm in providers.tts.synthesize_stream(seg, language=language):
                        first_audio_ms = (time.perf_counter() - t0) * 1000.0
                        break
        ttfas.append(first_audio_ms or ((time.perf_counter() - t0) * 1000.0))
        rag_times.append(rag_ms)

    return {
        "runs": runs,
        "rag_p50_ms": round(float(np.percentile(rag_times, 50)), 2),
        "ttfa_p50_ms": round(float(np.percentile(ttfas, 50)), 2),
        "ttfa_p95_ms": round(float(np.percentile(ttfas, 95)), 2),
        "cache_hits": cache_hits,
    }


async def measure_barge_in(providers) -> float:
    async def noop_json(_): pass
    async def noop_bytes(_): pass

    mgr = VoiceSessionManager(noop_json, noop_bytes, channel="simulator", language="fr", providers=providers)
    await mgr.start()
    samples: list[float] = []
    for _ in range(10):
        async def speaking():
            mgr.state = "ASSISTANT_SPEAKING"
            await asyncio.sleep(2.0)

        mgr._active_turn_id = "bench"
        mgr._active_turn_task = asyncio.create_task(speaking())
        await asyncio.sleep(0.01)
        samples.append(await mgr.interrupt(reason="barge_in", emit_clear=True))
    await mgr.close()
    return round(float(np.percentile(samples, 50)), 2)


async def main() -> None:
    reset_providers()
    await init_db("sqlite+aiosqlite:///:memory:")
    await redis_manager.connect("memory://")
    providers = get_providers()
    async with get_session_factory()() as db:
        await seed_knowledge_base_if_empty(db, providers.embeddings, seed_dir=str(REPO_ROOT / "data" / "seed_kb"))

    orchestrator = VoiceAgentOrchestrator(providers)

    # 1. Salutation directe (bypass RAG)
    res_chitchat = await measure_scenario(orchestrator, providers, "Bonjour", "fr", runs=8)
    # 2. 1er appel RAG (cold miss) puis 8 appels répétés (cache hit Redis)
    res_rag_cold = await measure_scenario(
        orchestrator, providers, "Quel est le délai SLA pour une priorité critique P1 ?", "fr", runs=1
    )
    res_rag_cached = await measure_scenario(
        orchestrator, providers, "Quel est le délai SLA pour une priorité critique P1 ?", "fr", runs=8
    )
    # 3. Outil métier (ticket)
    res_tool = await measure_scenario(
        orchestrator, providers, "Je souhaite créer un ticket urgent pour le VPN", "fr", runs=5
    )
    barge_in_p50 = await measure_barge_in(providers)

    results_dir = REPO_ROOT / "benchmarks" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    csv_path = results_dir / "latency_breakdown.csv"

    rows = [
        ("Salutation directe (Bypass RAG)", res_chitchat),
        ("RAG Hybride RRF (1er appel Cold)", res_rag_cold),
        ("FAQ Récurrente (Cache Sémantique Redis)", res_rag_cached),
        ("Outil Métier (Création Ticket PostgreSQL)", res_tool),
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["scenario", "runs", "rag_p50_ms", "ttfa_p50_ms", "ttfa_p95_ms", "cache_hits"])
        for label, r in rows:
            writer.writerow([label, r["runs"], r["rag_p50_ms"], r["ttfa_p50_ms"], r["ttfa_p95_ms"], r["cache_hits"]])

    summary_lines = [
        "# Résultats Scientifiques des Benchmarks — CortexVoice",
        "",
        "## 1. Benchmark Latence Pipeline Locale (`run_latency_benchmark.py`)",
        "",
        "| Scénario | Runs | RAG/Cache p50 (ms) | TTFA p50 (ms) | TTFA p95 (ms) | Cache Hits |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for label, r in rows:
        summary_lines.append(
            f"| {label} | {r['runs']} | {r['rag_p50_ms']} | **{r['ttfa_p50_ms']}** | {r['ttfa_p95_ms']} | {r['cache_hits']} |"
        )
    summary_lines.extend(
        [
            "",
            f"- **Délai d'annulation Barge-in médian (p50) :** `{barge_in_p50} ms` (objectif < 80 ms).",
            f"- **Export CSV :** `{csv_path.name}`",
        ]
    )

    summary_path = REPO_ROOT / "benchmarks" / "results_summary.md"
    summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
    print("\n".join(summary_lines))

    await redis_manager.close()
    await close_db()


if __name__ == "__main__":
    asyncio.run(main())
