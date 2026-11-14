"""Point d'entrée principal FastAPI — CortexVoice AI Orchestrator."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes_admin, routes_health, routes_kb, ws_voice
from app.config import get_settings
from app.db.redis_client import redis_manager
from app.db.session import close_db, get_session_factory, init_db
from app.providers.factory import get_providers
from app.rag.ingestion import seed_knowledge_base_if_empty

logging.basicConfig(
    level=get_settings().log_level,
    format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
)
logger = logging.getLogger("cortexvoice")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    logger.info("Starting CortexVoice Orchestrator | profile=%s", settings.provider_profile)
    await init_db(settings.database_url)
    await redis_manager.connect(settings.redis_url)
    providers = get_providers()
    async with get_session_factory()() as db:
        seeded = await seed_knowledge_base_if_empty(db, providers.embeddings)
        if seeded:
            logger.info("Seeded %d initial knowledge base documents.", seeded)
    yield
    await redis_manager.close()
    await close_db()
    logger.info("CortexVoice Orchestrator stopped cleanly.")


app = FastAPI(
    title="CortexVoice AI Orchestrator",
    description="Real-time multilingual voice AI engine",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_health.router)
app.include_router(routes_kb.router)
app.include_router(routes_admin.router)
app.include_router(ws_voice.router)
