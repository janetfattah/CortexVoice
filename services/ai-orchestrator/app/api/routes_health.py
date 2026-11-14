"""Routes de santé (/health) et métriques Prometheus (/metrics)."""
from __future__ import annotations

from fastapi import APIRouter, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

from app.config import get_settings
from app.db.redis_client import redis_manager
from app.db.session import check_db_health

router = APIRouter(tags=["health"])

VOICE_TURNS_TOTAL = Counter(
    "cortexvoice_turns_total",
    "Nombre total de tours vocaux traites",
    ["language", "cache_hit", "interrupted"],
)
VOICE_TTFA_MS = Histogram(
    "cortexvoice_ttfa_ms",
    "Distribution Time-To-First-Audio (ms)",
    buckets=[150, 300, 450, 600, 750, 1000, 1500, 2500],
)
BARGE_IN_TOTAL = Counter(
    "cortexvoice_barge_in_total",
    "Nombre total d'interruptions barge-in declenchees",
)


@router.get("/health")
async def health_check() -> dict:
    settings = get_settings()
    db_ok = await check_db_health()
    redis_ok = await redis_manager.health()
    status = "ok" if (db_ok and redis_ok) else "degraded"
    return {
        "status": status,
        "service": "cortexvoice-ai-orchestrator",
        "version": "1.0.0",
        "provider_profile": settings.provider_profile,
        "default_language": settings.default_language,
        "dependencies": {
            "database": "ok" if db_ok else "error",
            "redis": redis_manager.mode if redis_ok else "error",
        },
    }


@router.get("/metrics")
async def prometheus_metrics() -> Response:
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
