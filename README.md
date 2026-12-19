# CortexVoice - Plateforme d'Assistant Vocal Intelligent en Temps Réel

**CortexVoice** est une plateforme d'assistant vocal intelligent en **temps réel** (< 700 ms *Time-To-First-Audio*), multilingue (**français, anglais, arabe**), capable de conduire des conversations naturelles avec **gestion des interruptions (*barge-in*)**, **recherche documentaire augmentée adaptée à la voix (*Voice-Ready Hybrid RAG*)**, **exécution d'actions métier (*Function Calling*)**, **escalade fluide vers un conseiller humain (*HITL*)** et **supervision analytique en direct**.

La plateforme est conçue selon une architecture **Hybride Local-First & Azure-Ready** :
- **Mode `LOCAL` (développement et démonstration hors-cloud) :** Silero VAD + Faster-Whisper + Groq / Ollama + Edge-TTS + PostgreSQL/pgvector + Redis + Docker Compose.
- **Mode `AZURE` (production) :** Azure AI Speech (STT Streaming + Neural TTS SSML) + Azure OpenAI (GPT-4o / option Realtime API) + Azure AI Search (Hybrid BM25 + Vector + Semantic Ranker) + Azure Communication Services (PSTN/SIP) + Azure Cache for Redis + Azure Container Apps + Azure Key Vault.

Le scénario métier pré-configuré par défaut est **`CortexVoice Demo Desk`** (accueil intelligent, réponses documentaires sourcées par RAG, création de tickets, prise de rendez-vous, transfert conseiller avec résumé structuré), tout en restant **multi-cas configurable** depuis le Dashboard Admin.

---

## 1. Organisation du dépôt

```text
CortexVoice/
├── README.md                                      # Vue d'ensemble et guide de navigation
├── ENGINEERING_GUIDE.md                           # Spécification exécutable et guide d'ingénierie
├── PROJECT_TRACKER.md                             # Feuille de route, backlog et journal de bord
│
├── docs/                                          # Spécifications techniques complètes
│   ├── 01_ARCHITECTURE_ET_PIPELINE_TEMPS_REEL.md  # Architecture 5 couches, pipeline full-streaming, VAD, Barge-in et budget latence
│   ├── 02_RAG_VOCAL_AGENT_ET_OUTILS.md            # RAG Hybride Voice-Ready, graphe LangGraph, prompts Voice-First et contrats des outils
│   ├── 03_CONTRATS_PROTOCOLES_DB_ET_TELEPHONIE.md # Protocole WS binaire/JSON, API REST, schémas BDD et passerelle Node.js Twilio/ACS
│   ├── 04_DEVOPS_DOCKER_AZURE_ET_SECURITE.md      # Docker Compose, déploiement Azure, CI/CD et Responsible AI (PII, RGPD, sécurité LLM)
│   └── 05_BENCHMARKS_TESTS_ET_EVALUATION.md       # Protocole de test et benchmarks (TTFA, WER, RAGAS, MOS, charge)
│
├── services/ai-orchestrator/                      # Backend Python 3.11 / FastAPI / LangGraph
├── apps/telephony-gateway/                        # Passerelle téléphonie Node.js 22 / TypeScript
├── apps/web/                                      # Studio vocal et dashboard Next.js 15 / React 19
├── packages/shared-protocol/                      # Schémas partagés des événements WebSocket
├── data/seed_kb/                                  # Base de connaissances de démonstration (FR / EN / AR)
├── benchmarks/                                    # Scripts de benchmark et jeu de test multilingue
├── infra/                                         # Docker, Prometheus, pgvector et Azure (Bicep / CLI)
└── .github/workflows/ci.yml                       # Intégration continue (Python, Node.js, Docker)
```

---

## 2. Démarrage rapide

Prérequis : Docker et Docker Compose.

```bash
cp .env.example .env
# Renseigner au minimum GROQ_API_KEY pour le profil LOCAL (ou utiliser Ollama en local)
docker compose up --build
```

Services exposés par défaut :
- Studio vocal et dashboard : `http://localhost:3000`
- Orchestrateur IA et API : `http://localhost:8000` (documentation OpenAPI sur `/docs`, santé sur `/health`)
- Passerelle téléphonie : `http://localhost:8081/health`

---

## 3. Stack Technologique Complète

| Couche | Mode `LOCAL` (Gratuit / Dev / Démo) | Mode `AZURE` (Production) |
|---|---|---|
| **Client Web & Admin UI** | Next.js 15 (React 19, TypeScript, Tailwind, AudioWorklet 16 kHz) | Identique (déployé sur Azure Container Apps / Static Web Apps) |
| **Passerelle Téléphonie** | Node.js 22 (TypeScript, Fastify/`ws`, transcodeur G.711 µ-law 8 kHz ↔ PCM 16 kHz + simulateur d'appel) | Connecté à **Azure Communication Services (ACS)** ou **Twilio Media Streams** |
| **VAD & Barge-in** | **Silero VAD** (ONNX Runtime CPU, trames 32 ms) + machine à états full-duplex | Silero VAD + événements VAD Azure AI Speech |
| **STT (Speech-to-Text)** | **Faster-Whisper** (streaming local chunké) ou Groq Whisper | **Azure AI Speech SDK** (Continuous Streaming Recognition, Custom Speech) |
| **Orchestration & Agent** | **Python 3.11 + FastAPI + LangGraph** (`StateGraph` asynchrone streaming) | Identique |
| **LLM** | **Groq API** (`llama-3.3-70b-versatile`) ou **Ollama** local (`qwen2.5:7b` / `mistral`) | **Azure OpenAI Service** (`gpt-4o` / `gpt-4o-mini` + connecteur optionnel `Realtime API`) |
| **RAG & Base Vectorielle** | **PostgreSQL 16 + `pgvector`** + BM25 (`rank_bm25`) + Reranker lexical léger | **Azure AI Search** (Hybrid Vector + BM25 + Semantic Ranker) |
| **TTS (Text-to-Speech)** | **Edge-TTS** (streaming neuronal FR/EN/AR) ou **Piper TTS** (100% offline) | **Azure AI Speech Neural TTS** (streaming PCM + SSML) |
| **Mémoire, Cache & Pub/Sub** | **Redis 7** (sessions, cache sémantique FAQ, pub/sub télémétrie live) | **Azure Cache for Redis** |
| **Sécurité & Gouvernance** | **PII Scrubber** (regex) + RBAC + Guardrails anti-injection | + **Azure AI Content Safety** + **Azure Key Vault** |
| **Observabilité & DevOps** | **OpenTelemetry** + Prometheus + Logs JSON structurés + **Docker Compose** + GitHub Actions | **Azure Monitor / Application Insights** + **Azure Container Registry & Container Apps** |

---

## 4. Tests et benchmarks

```bash
make test    # pytest + tests téléphonie + build web
make bench   # benchmarks de latence et évaluation RAG
```

Résultats de référence : `benchmarks/results_summary.md`.

---

## 5. Documentation

- `ENGINEERING_GUIDE.md` : architecture cible, arborescence et plan d'implémentation.
- `PROJECT_TRACKER.md` : décisions de cadrage, feuille de route et journal de bord.
- `docs/` : spécifications détaillées du pipeline temps réel, du RAG, des protocoles, du déploiement et de l'évaluation.

---

## Contact

[Janet Fattah](https://github.com/janetfattah) · janet.fattah@esprit.tn
