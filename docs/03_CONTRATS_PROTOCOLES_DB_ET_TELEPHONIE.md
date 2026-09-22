# 03 — Contrats de Protocoles, Schémas de Données & Passerelle Téléphonie

## 1. Protocole WebSocket Temps Réel (`WS /ws/voice`)

La connexion `/ws/voice?language=fr&channel=web&tenant_id=default` transporte **deux types de frames WebSocket natives** :

1. **Frames Binaires (`opcode = 0x2`) — Audio Pur :**
   - **Sens Client → Serveur :** PCM linéaire signé 16-bit Little-Endian (`s16le`), Mono, `16 000 Hz`, envoyé par blocs recommandés de **512 échantillons = 1 024 octets = 32 ms**.
   - **Sens Serveur → Client :** PCM linéaire signé 16-bit Little-Endian (`s16le`), Mono, `16 000 Hz`, envoyé par blocs de **1 024 à 4 096 octets** au fil de la synthèse TTS.
2. **Frames Texte (`opcode = 0x1`) — Événements JSON de Contrôle & Télémétrie :**

### Catalogue Exact des Événements JSON

#### Client → Serveur
```json
{ "type": "session.config", "language": "fr", "voice_id": "fr-FR-VivienneMultilingualNeural", "barge_in": true }
{ "type": "text.input", "text": "Quels sont vos horaires d'accueil ?" }
{ "type": "control.interrupt" }
{ "type": "ping", "ts": 1739980000123 }
```

#### Serveur → Client
```json
{ "type": "session.ready", "session_id": "uuid-v4", "sample_rate": 16000, "provider_profile": "local" }
{ "type": "vad.state", "speaking": true, "prob": 0.91 }
{ "type": "stt.partial", "text": "Bonjour je voudrais prendre" }
{ "type": "stt.final", "turn_id": "t_01", "text": "Bonjour, je voudrais prendre un rendez-vous.", "language": "fr", "stt_ms": 165 }
{ "type": "agent.state", "turn_id": "t_01", "stage": "retrieving_rag" }
{ "type": "agent.rag_sources", "turn_id": "t_01", "sources": [{"title": "Prise de RDV", "score": 0.89}] }
{ "type": "agent.tool_call", "turn_id": "t_01", "tool": "check_calendar_slots", "args": {"department": "Consulting"}, "result_preview": "3 créneaux trouvés" }
{ "type": "agent.text_delta", "turn_id": "t_01", "delta": "Bien sûr, " }
{ "type": "tts.start", "turn_id": "t_01", "segment_index": 0, "text": "Bien sûr, j'ai trois créneaux disponibles demain." }
{ "type": "tts.end", "turn_id": "t_01" }
{ "type": "control.clear_audio", "turn_id": "t_01", "reason": "barge_in" }
{
  "type": "metrics.turn",
  "turn_id": "t_01",
  "vad_endpoint_ms": 410,
  "stt_ms": 165,
  "rag_ms": 82,
  "llm_ttft_ms": 190,
  "tts_first_chunk_ms": 115,
  "ttfa_ms": 552,
  "cache_hit": false,
  "tokens_in": 412,
  "tokens_out": 38,
  "estimated_cost_usd": 0.00042
}
{ "type": "error", "code": "STT_FAILURE", "message": "Audio chunk could not be decoded" }
{ "type": "pong", "ts": 1739980000123 }
```

---

## 2. API REST d’Administration & Supervision (`FastAPI`)

| Méthode & Route | Rôle |
|---|---|
| `GET /health` | État de santé (`postgres`, `pgvector`, `redis`, `provider_profile`). |
| `GET /api/v1/admin/overview` | KPIs agrégés (appels totaux, `ttfa_p50_ms`, `ttfa_p95_ms`, taux de cache hit, taux d’escalade, coût moyen/appel). |
| `GET /api/v1/admin/calls` | Liste paginée des sessions d’appels avec durée, canal (`web` / `twilio` / `acs`), langue et statut. |
| `GET /api/v1/admin/calls/{session_id}` | Détail complet tour par tour (transcripts masqués PII, outils appelés, latences par étape). |
| `GET /api/v1/kb/documents` | Liste des documents indexés dans la base RAG (nombre de chunks, langue, date). |
| `POST /api/v1/kb/documents` | Upload multipart (`.pdf`, `.docx`, `.md`, `.txt`) → chunking → embeddings → indexation `pgvector`/BM25 + purge cache Redis. |
| `DELETE /api/v1/kb/documents/{doc_id}` | Suppression d’un document et de ses vecteurs. |
| `POST /api/v1/kb/query-test` | Testeur interactif du RAG Hybride depuis le Dashboard (affiche scores Dense, BM25, RRF et Rerank). |
| `GET /api/v1/actions/tickets` | Liste des tickets créés vocalement par l’assistant. |
| `GET /api/v1/actions/appointments` | Liste des rendez-vous réservés vocalement. |
| `GET /api/v1/actions/escalations` | File d’attente temps réel des escalades vers conseillers humains (*HITL*) avec résumé structuré. |
| `GET/PUT /api/v1/settings/persona` | Lecture/mise à jour à chaud du nom de l’assistant, du message d’accueil, de la langue et des voix TTS. |

---

## 3. Modèle Relationnel & Vectoriel (`PostgreSQL 16 + pgvector`)

```sql
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Documents RAG
CREATE TABLE documents (
    id UUID PRIMARY KEY,
    tenant_id VARCHAR(64) NOT NULL DEFAULT 'default',
    title VARCHAR(255) NOT NULL,
    filename VARCHAR(255) NOT NULL,
    language VARCHAR(8) NOT NULL DEFAULT 'fr',
    category VARCHAR(64) NOT NULL DEFAULT 'general',
    chunk_count INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Chunks Vectoriels + Recherche Lexicale
CREATE TABLE document_chunks (
    id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id VARCHAR(64) NOT NULL DEFAULT 'default',
    chunk_index INT NOT NULL,
    content TEXT NOT NULL,
    language VARCHAR(8) NOT NULL DEFAULT 'fr',
    embedding vector(384) NOT NULL, -- 384 (MiniLM local) ou 1536 (Azure text-embedding-3-small, ajustable par config)
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX idx_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- 3. Sessions d'Appels
CREATE TABLE call_sessions (
    id UUID PRIMARY KEY,
    channel VARCHAR(32) NOT NULL, -- 'web' | 'twilio' | 'acs' | 'simulator'
    caller_id_masked VARCHAR(64),
    language VARCHAR(8) NOT NULL DEFAULT 'fr',
    status VARCHAR(32) NOT NULL DEFAULT 'active', -- 'active' | 'completed' | 'escalated'
    avg_ttfa_ms FLOAT,
    total_cost_usd FLOAT NOT NULL DEFAULT 0.0,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ
);

-- 4. Tours de Parole & Télémétrie Fine
CREATE TABLE call_turns (
    id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES call_sessions(id) ON DELETE CASCADE,
    turn_number INT NOT NULL,
    user_transcript_scrubbed TEXT NOT NULL,
    assistant_response TEXT NOT NULL,
    was_interrupted BOOLEAN NOT NULL DEFAULT FALSE,
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    tool_called VARCHAR(64),
    stt_ms FLOAT,
    rag_ms FLOAT,
    llm_ttft_ms FLOAT,
    tts_first_chunk_ms FLOAT,
    ttfa_ms FLOAT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Actions Métier : Tickets, Rendez-vous & Escalades HITL
CREATE TABLE tickets (
    id UUID PRIMARY KEY,
    reference VARCHAR(32) UNIQUE NOT NULL, -- ex: CV-2026-0001
    session_id UUID REFERENCES call_sessions(id),
    caller_name VARCHAR(128) NOT NULL,
    contact_masked VARCHAR(128) NOT NULL,
    subject VARCHAR(255) NOT NULL,
    priority VARCHAR(16) NOT NULL,
    summary TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'open',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE appointments (
    id UUID PRIMARY KEY,
    confirmation_code VARCHAR(32) UNIQUE NOT NULL,
    session_id UUID REFERENCES call_sessions(id),
    caller_name VARCHAR(128) NOT NULL,
    contact_masked VARCHAR(128) NOT NULL,
    department VARCHAR(64) NOT NULL,
    slot_time TIMESTAMPTZ NOT NULL,
    purpose TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'confirmed',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE escalations (
    id UUID PRIMARY KEY,
    session_id UUID REFERENCES call_sessions(id),
    urgency VARCHAR(16) NOT NULL,
    reason VARCHAR(255) NOT NULL,
    conversation_summary TEXT NOT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'pending_human',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

---

## 4. Spécification de la Passerelle Téléphonie (`apps/telephony-gateway`)

### Pourquoi une passerelle Node.js dédiée ?
Les opérateurs télécoms cloud (**Twilio Voice Media Streams** et **Azure Communication Services Call Automation**) envoient l’audio téléphonique PSTN au format **ITU-T G.711 µ-law (`PCMU`), 8 000 Hz, 8 bits par échantillon**, encapsulé en Base64 dans des messages JSON WebSocket toutes les `20 ms` (160 octets).  
À l’inverse, Silero VAD et Whisper/STT fonctionnent de manière optimale en **PCM 16-bit linéaire à 16 000 Hz**.

### Responsabilités Exactes de `telephony-gateway` (:8081)
1. **`POST /telephony/twilio/voice-webhook` :** répond avec le TwiML `<Response><Connect><Stream url="wss://.../telephony/twilio/stream" /></Connect></Response>`.
2. **`WS /telephony/twilio/stream` & `WS /telephony/acs/stream` :**
   - **Flux Entrant (Appelant → IA) :** décode Base64 → table de décompression `µ-law 8-bit → PCM 16-bit` → upsampling linéaire `8 kHz → 16 kHz` (160 samples → 320 samples) → agrégation en trames de `512 samples (1 024 octets)` → envoi binaire vers `ai-orchestrator` (`/ws/voice?channel=twilio`).
   - **Flux Sortant (IA → Appelant) :** reçoit le PCM 16-bit `16 kHz` de `ai-orchestrator` → filtre passe-bas simple (moyenne glissante anti-repliement < 3,8 kHz) → décimation `16 kHz → 8 kHz` (1 échantillon sur 2) → compression `PCM 16-bit → µ-law 8-bit` → découpage en paquets de `160 octets (20 ms)` encodés Base64 → envoi `{"event": "media", "streamSid": "...", "media": {"payload": "..."}}`.
   - **Gestion Barge-in Téléphonique :** dès réception de `{"type": "control.clear_audio"}` depuis `ai-orchestrator`, envoie instantanément `{"event": "clear", "streamSid": "..."}` à Twilio (ou `StopAudio` sur ACS) pour couper la voix dans le combiné téléphonique de l’appelant.
3. **`src/simulator/call_sim.ts` :** script autonome permettant de tester toute la chaîne téléphonique `8 kHz µ-law` en local sans numéro payant, en injectant un fichier WAV dans `/telephony/twilio/stream` et en sauvegardant l’audio de réponse reçu + les métriques de latence.
