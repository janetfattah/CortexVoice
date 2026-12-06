"""Fixtures pytest isolées (SQLite async en mémoire + Redis mémoire + providers locaux)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest_asyncio

# Assure que `app` est importable quelle que soit la commande pytest
ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["REDIS_URL"] = "memory://"
os.environ["PROVIDER_PROFILE"] = "local"
os.environ["GROQ_API_KEY"] = ""

from app.config import get_settings
from app.db.redis_client import redis_manager
from app.db.session import close_db, get_session_factory, init_db
from app.providers.factory import get_providers, reset_providers
from app.rag.ingestion import seed_knowledge_base_if_empty


@pytest_asyncio.fixture(scope="function")
async def initialized_env():
    get_settings.cache_clear()
    reset_providers()
    await init_db("sqlite+aiosqlite:///:memory:")
    await redis_manager.connect("memory://")
    providers = get_providers()
    async with get_session_factory()() as db:
        await seed_knowledge_base_if_empty(db, providers.embeddings)
    yield providers
    await redis_manager.close()
    await close_db()
    reset_providers()
