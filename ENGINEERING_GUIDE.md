# Guide d’Ingénierie — Spécification Exécutable du Projet

> **DESTINATAIRE :** Agent IA d’ingénierie logicielle chargé de générer **100 % du code source, des tests, des configurations Docker/CI et des données de démonstration** du projet **CortexVoice**.  
> **INSTRUCTION CRITIQUE :** Avant d’écrire la moindre ligne de code, lis ce fichier en entier puis consulte systématiquement les 5 spécifications de `docs/` au fur et à mesure des phases. Ne simplifie pas l’architecture en un jouet : construis un système modulaire, typé, asynchrone, testé et démontrable de bout en bout.

---

## 1. Mission & Résultat Attendu

Tu dois construire **CortexVoice**, une plateforme complète d’assistant vocal intelligent en temps réel comprenant :
1. **`services/ai-orchestrator` (Python 3.11 / FastAPI)** : pipeline vocal **full-streaming** (Silero VAD → STT streaming → Routeur d’intention + Cache sémantique Redis + RAG Hybride Voice-Ready + Agent LangGraph 6 outils métier + Guardrails PII → TTS streaming phrase par phrase), avec **annulation instantanée sur Barge-in** (`asyncio.Task.cancel()`).
2. **`apps/telephony-gateway` (Node.js 22 / TypeScript)** : passerelle temps réel gérant les flux média téléphoniques (**Twilio Media Streams** & **Azure Communication Services Audio Streaming**), transcodant en continu **G.711 µ-law 8 kHz ↔ PCM 16-bit 16 kHz**, et incluant un **simulateur d’appel CLI/Web** pour tester le flux téléphonique sans abonnement payant.
3. **`apps/web` (Next.js 15 / React 19 / TypeScript / Tailwind)** :
   - **Studio Vocal Temps Réel (`/call`)** : capture micro navigateur via `AudioWorklet` (PCM 16 kHz en frames WebSocket binaires), lecture audio streaming sans coupure avec interruption immédiate (*barge-in*), transcription live, visualisation de l’état (`LISTENING`, `THINKING`, `RETRIEVING_RAG`, `CALLING_TOOL`, `SPEAKING`, `INTERRUPTED`) et jauge de latence `TTFA` en direct.
   - **Dashboard Admin & Observabilité (`/dashboard`)** : KPIs temps réel (TTFA p50/p95, coût par appel, taux de résolution, appels actifs), gestionnaire de base de connaissances RAG (upload PDF/MD/DOCX, chunking, indexation), inspecteur des tickets/RDV/escalades créés par l’agent, configuration du persona/prompt/langue (`fr`, `en`, `ar`), et page de lancement des benchmarks.
4. **Architecture Dual-Provider (`LOCAL` par défaut + `AZURE` prêt)** :
   - Avec `PROVIDER_PROFILE=local` (défaut), **tout le projet démarre et fonctionne à 100 % gratuitement** via `docker compose up --build` (plus une clé gratuite `GROQ_API_KEY` ou `Ollama` local).
   - Avec `PROVIDER_PROFILE=azure`, le système bascule sans modifier une seule ligne de logique métier sur `Azure AI Speech`, `Azure OpenAI`, `Azure AI Search` et `Azure Communication Services`.

---

## 2. Règles d’Ingénierie Non Négociables (Invariants)

1. **Zéro blocage de l’Event Loop :** En Python (`asyncio`), toute opération CPU-bound ou synchrone (inférence ONNX Silero VAD, Faster-Whisper, parsing PDF, reranking) DOIT passer par un `ThreadPoolExecutor` dédié (`asyncio.to_thread` / `run_in_executor`).
2. **Audio en Binaire (PAS de Base64 sur le chemin Web ↔ Orchestrateur) :**
   - Sur le WebSocket `/ws/voice`, les événements de contrôle et métadonnées transitent en **frames texte JSON**, tandis que les chunks audio PCM 16-bit 16 kHz Mono transitent en **frames binaires WebSocket brutes** (supprime les 33 % d’overhead Base64).
   - Seule la passerelle `telephony-gateway` accepte le Base64 imposé par le protocole externe Twilio/ACS, le décode immédiatement en binaire, transcode `µ-law 8kHz → PCM 16kHz` et communique en binaire avec `ai-orchestrator`.
3. **Streaming Phrase par Phrase (*Sentence-Boundary Chunking*) :**
   - Ne JAMAIS attendre la fin de la réponse complète du LLM pour lancer le TTS.
   - Accumule les tokens streamés du LLM dans un buffer ; dès qu’une frontière naturelle de clause/phrase est atteinte (`.`, `?`, `!`, `:`, `;`, `؟`, ou > 90 caractères sur une virgule), nettoie le texte et envoie immédiatement ce segment au provider TTS en streaming.
4. **Barge-in Réel de Bout en Bout :**
   - Pendant l’état `SPEAKING`, le serveur continue d’analyser le flux micro entrant avec **Silero VAD**.
   - Si une parole humaine continue > `250 ms` (seuil configurable `BARGE_IN_MIN_SPEECH_MS=250`) est détectée :
     1. Annule immédiatement la tâche `asyncio` de génération LLM + TTS en cours,
     2. Envoie immédiatement l’événement JSON `{"type": "control.clear_audio", "reason": "barge_in"}` au client Web ou à la passerelle téléphonie pour vider son buffer de lecture en < 50 ms,
     3. Tronque le message assistant dans l’historique de conversation aux seules phrases déjà envoyées en audio (marqué `[interrompu par l'utilisateur]`).
5. **Prompting « Voice-First » & Zéro Hallucination d’Outils :**
   - Le system prompt interdit strictement le Markdown (`*`, `#`, tableaux, listes numérotées, URLs brutes) : tout texte généré doit être directement prononçable au téléphone en 1 à 3 phrases courtes.
   - Les actions métier (création de ticket, prise de RDV, escalade conseiller) passent exclusivement par des appels d’outils typés Pydantic validés côté serveur (jamais simulées en texte libre).
6. **Sécurité & *Responsible AI* par Défaut :**
   - Tout transcript et log passe par le module `pii_scrubber.py` (masquage pièce d’identité, IBAN/carte bancaire, emails, téléphones dans les logs d’observabilité).
   - Ne jamais commiter de clés secrètes : fournir un `.env.example` exhaustif et charger la config via `pydantic-settings`.
7. **Ne touche PAS à `docs/` sauf pour enrichir les résultats de benchmarks réels une fois mesurés.**

---

## 3. Arborescence Cible Exacte à Générer

Crée le code exactement selon cette structure monorepo à la racine `CortexVoice/` :

```text
CortexVoice/
├── .env.example
├── .gitignore
├── docker-compose.yml
├── Makefile                                # Raccourcis : make up, make test, make seed, make bench
│
├── packages/
│   └── shared-protocol/                    # Schémas JSON/TypeScript partagés des événements WS & REST
│       ├── ws-events.schema.json
│       └── index.ts
│
├── services/
│   └── ai-orchestrator/                    # Backend principal IA & Voix (Python 3.11 + FastAPI)
│       ├── Dockerfile
│       ├── pyproject.toml                  # Dépendances gérées proprement (uv ou pip)
│       ├── alembic.ini
│       ├── app/
│       │   ├── main.py                     # Entrée FastAPI, lifespan, CORS, routes REST + WS /ws/voice
│       │   ├── config.py                   # Pydantic Settings (profils LOCAL et AZURE)
│       │   ├── db/
│       │   │   ├── session.py              # Async SQLAlchemy + PostgreSQL/pgvector
│       │   │   ├── models.py               # Tables: tenants, documents, document_chunks, call_sessions, call_turns, tickets, appointments, escalations
│       │   │   └── redis_client.py         # Sessions actives, cache sémantique FAQ, pub/sub live dashboard
│       │   ├── audio/
│       │   │   ├── vad.py                  # Silero VAD ONNX wrapper + endpointing + détection barge-in
│       │   │   ├── sentence_chunker.py     # Découpage du stream LLM en segments prononçables (FR/EN/AR)
│       │   │   └── pcm_utils.py            # Utilitaires PCM 16-bit 16kHz, normalisation, calcul durée/RMS
│       │   ├── providers/
│       │   │   ├── base.py                 # Interfaces abstraites ABC: STTProvider, LLMProvider, TTSProvider, EmbeddingProvider
│       │   │   ├── factory.py              # Instanciation dynamique selon PROVIDER_PROFILE (local | azure)
│       │   │   ├── stt_faster_whisper.py   # Provider LOCAL: Faster-Whisper / Groq Whisper fallback
│       │   │   ├── stt_azure_speech.py     # Provider AZURE: Azure AI Speech Streaming SDK
│       │   │   ├── llm_groq_ollama.py      # Provider LOCAL: ChatGroq / ChatOllama en streaming
│       │   │   ├── llm_azure_openai.py     # Provider AZURE: AzureChatOpenAI + connecteur optionnel Realtime
│       │   │   ├── tts_edge_piper.py       # Provider LOCAL: Edge-TTS streaming PCM (voix FR/EN/AR) + fallback Piper
│       │   │   └── tts_azure_speech.py     # Provider AZURE: Azure Neural TTS streaming PCM + générateur SSML
│       │   ├── rag/
│       │   │   ├── ingestion.py            # Parsing PDF/MD/DOCX, nettoyage, chunking sémantique (350 tokens, overlap 50)
│       │   │   ├── hybrid_retriever.py     # Recherche hybride pgvector (cosinus) + BM25 (RRF fusion) ou Azure AI Search
│       │   │   ├── reranker.py             # Reranking léger top-10 → top-3 + seuil de pertinence
│       │   │   ├── query_rewriter.py       # Réécriture contextuelle + correction phonétique STT rapide
│       │   │   └── semantic_cache.py       # Cache sémantique Redis (hit > 0.94 → réponse en <15 ms)
│       │   ├── agent/
│       │   │   ├── prompts.py              # Prompts Voice-First multilingues (FR, EN, AR) + persona configurable
│       │   │   ├── router.py               # Routeur d'intention ultra-rapide (salutation/chit-chat vs FAQ/RAG vs action/tool vs escalade)
│       │   │   ├── graph.py                # LangGraph StateGraph asynchrone avec streaming d'événements
│       │   │   └── tools.py                # 6 outils métier typés : search_knowledge_base, create_support_ticket, check_ticket_status, check_calendar_slots, book_appointment, escalate_to_human_agent
│       │   ├── guardrails/
│       │   │   ├── pii_scrubber.py         # Détection & masquage PII (pièce d’identité, tel, email, carte/IBAN)
│       │   │   └── input_safety.py         # Détection prompt injection & filtrage hors-périmètre
│       │   ├── pipeline/
│       │   │   ├── session_manager.py      # Machine à états temps réel d'un appel, gestion tâches asyncio & barge-in
│       │   │   └── latency_tracker.py      # Chronométrage exact VAD→STT→RAG→LLM_TTFT→TTS_FirstByte→TTFA
│       │   └── api/
│       │       ├── ws_voice.py             # Endpoint WebSocket principal /ws/voice (Web & Telephony Gateway)
│       │       ├── routes_kb.py            # CRUD & upload documents RAG
│       │       ├── routes_admin.py         # KPIs, historique appels, tickets, RDV, escalades, config persona
│       │       └── routes_health.py        # /health et /metrics (Prometheus)
│       └── tests/                          # Suite pytest complète (unitaires + intégration WS + barge-in)
│
├── apps/
│   ├── telephony-gateway/                  # Passerelle Téléphonie Temps Réel (Node.js 22 + TypeScript)
│   │   ├── Dockerfile
│   │   ├── package.json
│   │   ├── tsconfig.json
│   │   ├── src/
│   │   │   ├── server.ts                   # Fastify + WebSocket server (:8081)
│   │   │   ├── codecs/mulaw_pcm.ts         # Transcodage bidirectionnel G.711 µ-law 8kHz ↔ PCM 16-bit 16kHz (upsampling/downsampling linéaire + table µ-law)
│   │   │   ├── adapters/twilio_stream.ts   # Webhook TwiML + handler WebSocket Twilio Media Streams (events: start, media, mark, clear)
│   │   │   ├── adapters/acs_stream.ts      # Handler WebSocket Azure Communication Services Audio Streaming
│   │   │   ├── bridge/orchestrator_ws.ts   # Client WS binaire vers ai-orchestrator (/ws/voice)
│   │   │   └── simulator/call_sim.ts       # Simulateur d'appel téléphonique local (envoie un WAV 8kHz µ-law et enregistre la réponse + teste un barge-in)
│   │   └── tests/                          # Tests Vitest du transcodeur µ-law/PCM et du bridge WS
│   │
│   └── web/                                # Interface Web Studio Vocal + Dashboard Admin (Next.js 15 + TypeScript)
│       ├── Dockerfile
│       ├── package.json
│       ├── public/worklets/
│       │   └── pcm-recorder-processor.js   # AudioWorkletProcessor capturant le micro en PCM 16kHz par trames de 32ms (512 samples)
│       └── src/
│           ├── app/
│           │   ├── page.tsx                # Landing / sélecteur Studio Vocal vs Dashboard Admin
│           │   ├── call/page.tsx           # Interface d'appel temps réel (orbe animé, waveform, transcript live, étapes RAG/Tools, jauge TTFA, sélecteur langue FR/EN/AR)
│           │   └── dashboard/
│           │       ├── page.tsx            # Vue globale KPIs temps réel (courbes TTFA p50/p95, coûts, distribution intentions)
│           │       ├── knowledge/page.tsx  # Upload & test de recherche sur la base RAG
│           │       ├── actions/page.tsx    # Tickets, rendez-vous et escalades humaines générés en direct
│           │       └── settings/page.tsx   # Switch profil/voix/langue/prompt système
│           └── lib/
│               ├── voice-ws-client.ts      # Client WebSocket gérant flux binaire PCM entrant/sortant + Web Audio API playback queue + purge instantanée sur `control.clear_audio`
│               └── api-client.ts           # Client REST typé vers ai-orchestrator
│
├── data/
│   └── seed_kb/                            # Corpus initial de démonstration 'CortexVoice Demo Desk' (FR + EN + AR) à indexer automatiquement au démarrage
│       ├── 01_services_et_accueil_fr.md
│       ├── 02_politique_support_it_et_sla_fr.md
│       ├── 03_prise_rdv_et_horaires_fr.md
│       ├── 04_services_and_faq_en.md
│       └── 05_accueil_et_services_ar.md
│
├── benchmarks/                             # Scripts d'évaluation scientifique et de benchmarking
│   ├── run_latency_benchmark.py            # Mesure p50/p95 par brique (STT, RAG, LLM TTFT, TTS, TTFA total) et exporte CSV + graphiques PNG
│   ├── run_rag_evaluation.py               # Évalue le RAG sur 30 questions/réponses de référence (Faithfulness, Relevancy, Hit@3)
│   └── test_cases_fr_en_ar.json            # Jeu de test multilingue reproductible
│
└── infra/
    ├── docker/                             # Configs Prometheus / init Postgres pgvector (`CREATE EXTENSION IF NOT EXISTS vector;`)
    └── azure/                              # Templates Bicep / scripts Azure CLI de déploiement Container Apps
```

---

## 4. Plan d’Implémentation Séquentiel en 8 Phases (À Suivre dans l’Ordre)

Tu dois exécuter chaque phase dans l’ordre et **vérifier ses critères d’acceptation** avant de passer à la suivante.

### Phase 1 — Socle Monorepo, Infrastructure Docker & Base de Données
- **Références à lire :** `docs/03_CONTRATS_PROTOCOLES_DB_ET_TELEPHONIE.md`, `docs/04_DEVOPS_DOCKER_AZURE_ET_SECURITE.md`.
- **Travail :**
  - Créer `.gitignore`, `.env.example`, `docker-compose.yml` (PostgreSQL 16 avec image `pgvector/pgvector:pg16`, Redis 7, `ai-orchestrator`, `telephony-gateway`, `web`).
  - Implémenter `services/ai-orchestrator/app/config.py`, `db/models.py`, `db/session.py`, `db/redis_client.py` et `api/routes_health.py`.
- **Critère d’acceptation :** PostgreSQL (`pgvector`) + Redis démarrent, les tables sont créées proprement et `GET /health` retourne `200 OK` avec l’état DB + Redis + profil provider actif.

### Phase 2 — Couche Providers Multi-Cloud (`LOCAL` + `AZURE`) & Utilitaires Audio
- **Références à lire :** `docs/01_ARCHITECTURE_ET_PIPELINE_TEMPS_REEL.md`.
- **Travail :**
  - Implémenter `providers/base.py` et `providers/factory.py`.
  - Coder les providers `LOCAL` fonctionnels immédiatement : `stt_faster_whisper.py` (avec support Groq Whisper API optionnel si configuré pour ultra-faible latence sans GPU), `llm_groq_ollama.py` (streaming de tokens), `tts_edge_piper.py` (générant des chunks PCM 16 kHz prêts à diffuser).
  - Coder les providers `AZURE` propres et complets (`stt_azure_speech.py`, `llm_azure_openai.py`, `tts_azure_speech.py` avec support SSML).
  - Implémenter `audio/vad.py` (Silero VAD ONNX sur trames de 512 échantillons = 32 ms à 16 kHz) et `audio/sentence_chunker.py`.
- **Critère d’acceptation :** Tests unitaires `pytest` passant sur `sentence_chunker.py` (FR, EN, AR), `vad.py` (détection parole vs silence synthétique) et `factory.py`.

### Phase 3 — RAG Hybride « Voice-Ready », Cache Sémantique & Seed Data
- **Références à lire :** `docs/02_RAG_VOCAL_AGENT_ET_OUTILS.md`.
- **Travail :**
  - Rédiger les 5 documents réalistes dans `data/seed_kb/` (FR, EN, AR).
  - Implémenter `rag/ingestion.py`, `rag/hybrid_retriever.py` (fusion RRF entre recherche vectorielle `pgvector` et recherche lexicale `BM25` — avec adaptateur Azure AI Search quand `PROVIDER_PROFILE=azure`), `rag/reranker.py`, `rag/query_rewriter.py` et `rag/semantic_cache.py`.
  - Implémenter `api/routes_kb.py` + script d’indexation automatique au premier démarrage si la base est vide.
- **Critère d’acceptation :** `pytest` vérifie que l’ingestion indexe bien `data/seed_kb/`, qu’une requête hybride retourne le bon chunk avec score et source en < 150 ms, et qu’une 2e requête identique touche le cache Redis en < 15 ms.

### Phase 4 — Agent LangGraph, 6 Outils Métier, Guardrails PII & Routeur Rapide
- **Références à lire :** `docs/02_RAG_VOCAL_AGENT_ET_OUTILS.md`, `docs/04_DEVOPS_DOCKER_AZURE_ET_SECURITE.md`.
- **Travail :**
  - Implémenter `guardrails/pii_scrubber.py` et `guardrails/input_safety.py`.
  - Implémenter les 6 outils métier persistés en PostgreSQL (`tools.py`) : `search_knowledge_base`, `create_support_ticket`, `check_ticket_status`, `check_calendar_slots`, `book_appointment`, `escalate_to_human_agent` (qui génère un résumé structuré de la conversation et crée une entrée d’escalade visible dans le dashboard).
  - Implémenter `agent/prompts.py` (strictement *Voice-First*, zéro Markdown), `agent/router.py` et `agent/graph.py` (LangGraph `StateGraph` streamant les tokens de réponse finale + événements d’outils).
- **Critère d’acceptation :** Tests `pytest` validant (1) absence de Markdown en sortie, (2) création réelle d’un ticket et d’un RDV en BDD via appel d’outil, (3) masquage PII sur un numéro de téléphone/pièce d’identité/email, (4) blocage d’une tentative de prompt injection.

### Phase 5 — Pipeline Temps Réel Full-Duplex, WebSocket `/ws/voice` & Barge-in
- **Références à lire :** `docs/01_ARCHITECTURE_ET_PIPELINE_TEMPS_REEL.md`, `docs/03_CONTRATS_PROTOCOLES_DB_ET_TELEPHONIE.md`.
- **Travail :**
  - Implémenter `pipeline/latency_tracker.py`, `pipeline/session_manager.py` et `api/ws_voice.py`.
  - Gérer le cycle complet full-duplex : réception frames PCM binaires → VAD/endpointing → STT → filler vocal optionnel si outil lent (*« Un instant, je vérifie… »*) → Agent/RAG stream → `sentence_chunker` → TTS stream → envoi frames PCM binaires + événements JSON (`session.ready`, `vad.state`, `stt.partial`, `stt.final`, `agent.state`, `agent.tool_call`, `agent.text_delta`, `tts.start`, `tts.end`, `metrics.turn`, `control.clear_audio`).
  - Implémenter l’annulation immédiate sur **Barge-in** + publication Redis pub/sub des métriques vers le Dashboard Admin.
- **Critère d’acceptation :** Test d’intégration asynchrone WebSocket envoyant un WAV PCM 16 kHz par trames de 32 ms, recevant la transcription, le texte, les frames audio TTS et l’objet `metrics.turn`, ET un test simulant un barge-in qui vérifie l’émission de `control.clear_audio` en < 100 ms.

### Phase 6 — Passerelle Téléphonie Node.js (`apps/telephony-gateway`)
- **Références à lire :** `docs/03_CONTRATS_PROTOCOLES_DB_ET_TELEPHONIE.md`.
- **Travail :**
  - Implémenter `codecs/mulaw_pcm.ts` (table de décodage/encodage ITU-T G.711 µ-law + rééchantillonnage 8 kHz ↔ 16 kHz avec filtre passe-bas simple anti-repliement).
  - Implémenter les adaptateurs WebSocket `twilio_stream.ts` (gérant aussi l’événement `clear` Twilio lors d’un barge-in !) et `acs_stream.ts` (Azure Communication Services), connectés à `ai-orchestrator` via `bridge/orchestrator_ws.ts`.
  - Implémenter `simulator/call_sim.ts` pour simuler un appel téléphonique complet en ligne de commande.
- **Critère d’acceptation :** `npm test` (Vitest) valide la fidélité aller-retour du codec `µ-law 8kHz ↔ PCM 16kHz` (SNR correct) et le routage des messages `media` / `clear`.

### Phase 7 — Frontend Next.js : Studio Vocal Temps Réel & Dashboard Admin (`apps/web`)
- **Travail :**
  - Créer un design moderne, sobre et professionnel (fond sombre anthracite `#121217` / `#1A1A24`, accent bleu clair `#38BDF8`, typographie nette, badges d’état fluides).
  - Implémenter `pcm-recorder-processor.js` (`AudioWorklet`) + `voice-ws-client.ts` (file de lecture `AudioBufferSourceNode` planifiée sans clic/gap audio + arrêt instantané de tous les nœuds actifs dès réception de `control.clear_audio`).
  - Construire `/call` (Studio Vocal : bouton appel, visualisation onde audio, sélecteur FR/EN/AR, timeline live des étapes VAD → STT → RAG/Outil → LLM → TTS avec chronomètre ms en direct, citations des sources RAG consultées).
  - Construire `/dashboard` (KPIs live TTFA p50/p95, gestionnaire Knowledge Base avec upload de fichiers, table des tickets/RDV/escalades HITL avec résumé d’appel, paramètres persona).
- **Critère d’acceptation :** `npm run build` et `npm run typecheck` passent avec **0 erreur TypeScript**.

### Phase 8 — Suite de Benchmarks Scientifiques & Vérification Finale Bout-en-Bout
- **Références à lire :** `docs/05_BENCHMARKS_TESTS_ET_EVALUATION.md`.
- **Travail :**
  - Implémenter `benchmarks/run_latency_benchmark.py` et `benchmarks/run_rag_evaluation.py` sur `test_cases_fr_en_ar.json`.
  - Vérifier `docker compose up --build` et l’exécution complète des tests Python (`pytest`) et TypeScript (`vitest` + `next build`).
  - Sauvegarder un rapport de résultats générés dans `benchmarks/results_summary.md` (prêt à être repris dans un rapport de benchmarks).

---

## 5. Variables d’Environnement Attendues (`.env.example`)

Ton fichier `.env.example` doit inclure au minimum :

```dotenv
# ─── PROFIL GLOBAL ("local" = 100% gratuit/dev | "azure" = production) ───
PROVIDER_PROFILE=local
DEFAULT_LANGUAGE=fr
SUPPORTED_LANGUAGES=fr,en,ar

# ─── BASE DE DONNÉES & CACHE ───
DATABASE_URL=postgresql+asyncpg://cortex:cortex_dev_pwd@postgres:5432/cortexvoice
REDIS_URL=redis://redis:6379/0

# ─── PARAMÈTRES AUDIO, VAD & BARGE-IN ───
AUDIO_SAMPLE_RATE=16000
VAD_THRESHOLD=0.5
VAD_SILENCE_DURATION_MS=450
BARGE_IN_ENABLED=true
BARGE_IN_MIN_SPEECH_MS=250
SEMANTIC_CACHE_THRESHOLD=0.94

# ─── MODE LOCAL / ZERO-COST ───
GROQ_API_KEY=your_free_groq_api_key_here
GROQ_LLM_MODEL=llama-3.3-70b-versatile
LOCAL_LLM_FALLBACK_URL=http://host.docker.internal:11434
LOCAL_LLM_MODEL=qwen2.5:7b
WHISPER_MODEL_SIZE=base
EMBEDDING_MODEL_NAME=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
EDGE_TTS_VOICE_FR=fr-FR-VivienneMultilingualNeural
EDGE_TTS_VOICE_EN=en-US-AvaMultilingualNeural
EDGE_TTS_VOICE_AR=ar-SA-ZariyahNeural

# ─── MODE PRODUCTION AZURE (Optionnel en dev, prêt pour la production) ───
AZURE_SPEECH_KEY=
AZURE_SPEECH_REGION=francecentral
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_DEPLOYMENT_GPT4O=gpt-4o
AZURE_OPENAI_REALTIME_DEPLOYMENT=gpt-4o-realtime-preview
AZURE_SEARCH_ENDPOINT=
AZURE_SEARCH_API_KEY=
AZURE_SEARCH_INDEX_NAME=cortexvoice-kb
AZURE_ACS_CONNECTION_STRING=

# ─── TÉLÉPHONIE (Twilio / ACS) ───
TELEPHONY_GATEWAY_PORT=8081
ORCHESTRATOR_WS_URL=ws://ai-orchestrator:8000/ws/voice
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
```
