# 01 — Architecture Système & Pipeline Vocal Temps Réel (`CortexVoice`)

## 1. Architecture Globale en 5 Couches

```text
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ COUCHE 1 : CANAUX D'ACCÈS (OMNICANAL)                                                  │
│  ┌───────────────────────────────────────┐   ┌──────────────────────────────────────┐  │
│  │ Navigateur / Studio Web (Next.js 15)  │   │ Réseau Téléphonique PSTN / SIP / VoIP│  │
│  │ • AudioWorklet capture PCM 16kHz 32ms │   │ • Twilio Voice Media Streams         │  │
│  │ • Web Audio API queue + purge <50ms   │   │ • Azure Communication Services (ACS) │  │
│  └───────────────────┬───────────────────┘   └───────────────────┬──────────────────┘  │
└──────────────────────┼───────────────────────────────────────────┼─────────────────────┘
                       │ WS Binaire PCM 16kHz                      │ WS JSON Base64 G.711 µ-law 8kHz
                       │                                           ▼
                       │                       ┌──────────────────────────────────────┐
                       │                       │ COUCHE 2 : TELEPHONY GATEWAY (Node.js)│
                       │                       │ • Décodage G.711 µ-law ↔ PCM 16-bit  │
                       │                       │ • Resampling 8 kHz ↔ 16 kHz + filtre │
                       │                       │ • Gestion événements `media`/`clear` │
                       │                       └───────────────────┬──────────────────┘
                       │                                           │ WS Binaire PCM 16kHz
                       └───────────────────────┬───────────────────┘
                                               ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ COUCHE 3 : MOTEUR TEMPS RÉEL & PIPELINE AUDIO (`ai-orchestrator` — Python FastAPI)     │
│                                                                                        │
│  [Ring Buffer Audio] ──► [Silero VAD (ONNX 32ms)] ──► Machine à États Full-Duplex      │
│                              │                            │                            │
│        (Si parole >250ms     │                            │ (Fin de tour détectée :    │
│         pendant SPEAKING)    ▼                            ▼  silence > 450ms)          │
│                     [BARGE-IN CONTROLLER]        [STT PROVIDER (Local / Azure)]        │
│                     • Cancel LLM+TTS Tasks                │                            │
│                     • Emit `control.clear_audio`          ▼                            │
│                     • Tronque historique         [PII Scrubber + Safety Guardrail]     │
└───────────────────────────────────────────────────────────┼────────────────────────────┘
                                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ COUCHE 4 : INTELLIGENCE CONVERSATIONNELLE, RAG HYBRIDE & OUTILS (LangGraph)            │
│                                                                                        │
│  [Intent Router] ─┬─► (Chit-chat / Salutation) ──► Réponse directe LLM (0 ms RAG)      │
│                   ├─► (Cache Hit > 0.94)       ──► Cache Sémantique Redis (< 15 ms)    │
│                   ├─► (Question Documentaire)  ──► Query Rewrite → Hybrid RAG (BM25 +  │
│                   │                                pgvector / Azure Search) → Rerank   │
│                   └─► (Action Métier / HITL)   ──► Filler vocal (>700ms) + ToolNode    │
│                                                    (Ticket, RDV, Statut, Escalade)     │
│                                                            │                           │
│                                                            ▼                           │
│  [LLM Streaming (Groq/Ollama | Azure OpenAI)] ──► [Sentence-Boundary Chunker]          │
│                                                            │                           │
│                                                            ▼                           │
│  [TTS Streaming (Edge-TTS/Piper | Azure Neural SSML)] ──► Frames Binaires PCM 16kHz    │
└────────────────────────────────────────────────────────────────────────────────────────┘
                                                            │
                                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ COUCHE 5 : DONNÉES, MÉMOIRE & OBSERVABILITÉ                                            │
│  • PostgreSQL 16 + pgvector (KB, Appels, Tours, Tickets, RDV, Escalades)               │
│  • Redis 7 (État session actif, Cache sémantique FAQ, Pub/Sub Live Dashboard)          │
│  • OpenTelemetry / Prometheus / Logs JSON structurés (TTFA, WER, Tokens, Coûts)        │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Budget de Latence Cible (*Time-To-First-Audio* — `TTFA`)

L’objectif d’ingénierie est d’obtenir un **`TTFA` médian < 700 ms** (et < 950 ms avec appel RAG complet), contre ~2 500 ms sur une architecture séquentielle non streamée.

| Étape de la Pipeline | Architecture Classique (Non-Streamée) | Architecture `CortexVoice` (Full-Streaming) | Technique d’Optimisation Clé |
|---|---|---|---|
| **1. Détection fin de parole (VAD)** | Bouton manuel ou 1 200 ms fixe | **350 – 450 ms** | Silero VAD trames 32 ms + endpointing adaptatif |
| **2. Transcription STT** | 600 – 900 ms (fichier complet) | **120 – 220 ms** | Streaming incrémental / Faster-Whisper CTranslate2 ou Azure Speech |
| **3. Guardrails + Routeur + Cache/RAG** | 400 – 700 ms | **10 ms (cache) à 140 ms (RAG)** | Cache sémantique Redis + Hybrid RRF indexé HNSW + top-3 compact |
| **4. LLM (*Time-To-First-Token*)** | 700 – 1 100 ms (attente texte complet) | **140 – 240 ms (1re phrase)** | Streaming de tokens + `SentenceChunker` dès la 1re ponctuation |
| **5. TTS (*First Audio Chunk*)** | 500 – 800 ms (MP3 complet) | **90 – 160 ms** | Synthèse du 1er segment court en PCM streaming |
| **TOTAL `TTFA` perçu** | **~2 400 – 3 500 ms** | **~550 – 850 ms** | **Gain ~3,5× à 4× sur la réactivité perçue** |

---

## 3. Machine à États Full-Duplex & Algorithme Exact du *Barge-in*

Contrairement à un talkie-walkie (*half-duplex*), une session `CortexVoice` maintient **deux flux asynchrones indépendants** sur la même connexion WebSocket :
1. **`inbound_audio_loop`** (tourne en permanence, **même pendant que l’assistant parle**).
2. **`outbound_response_task`** (`asyncio.Task` annulable gérant Agent + LLM + TTS pour le tour courant).

### États d’une session (`SessionState`)
- `IDLE` : connexion ouverte, en attente de voix.
- `USER_SPEAKING` : Silero VAD détecte `speech_prob >= 0.5`. Les trames PCM sont accumulées dans le buffer du tour courant (et poussées au STT streaming).
- `PROCESSING` : silence post-parole atteint (`>= 450 ms`) → finalisation STT + exécution Agent/RAG.
- `ASSISTANT_SPEAKING` : premiers chunks PCM du TTS envoyés au client.

### Algorithme de *Barge-in* (Transition `ASSISTANT_SPEAKING` → `USER_SPEAKING`)
1. Tant que `state == ASSISTANT_SPEAKING`, chaque trame entrante de `32 ms` (512 échantillons à 16 kHz) passe dans Silero VAD.
2. Si `speech_prob >= 0.60` (seuil légèrement relevé pendant la lecture pour ignorer un léger résidu d’écho) pendant **8 trames consécutives (~256 ms)** :
   - **Action 1 (Serveur < 5 ms) :** `outbound_response_task.cancel()`.
   - **Action 2 (Réseau < 15 ms) :** envoi immédiat du message JSON prioritaire :
     ```json
     {"type": "control.clear_audio", "turn_id": "turn_42", "reason": "barge_in"}
     ```
   - **Action 3 (Client Web / Passerelle Téléphonie < 30 ms) :**
     - Sur Web : arrêt immédiat de tous les `AudioBufferSourceNode` planifiés et remise à zéro du curseur `nextPlayTime`.
     - Sur Twilio : envoi de `{"event": "clear", "streamSid": "..."}` pour purger le tampon audio opérateur.
   - **Action 4 (Cohérence Mémoire) :** l’orchestrateur n’enregistre dans l’historique conversationnel **que les segments de phrases dont l’envoi TTS était déjà terminé**, suivis du marqueur `(interrompu)`, afin que le LLM comprenne au tour suivant ce que l’interlocuteur a réellement entendu.
   - **Action 5 :** les 8 trames de voix qui ont déclenché le barge-in sont conservées comme préfixe (*pre-roll buffer*) du nouveau tour `USER_SPEAKING` pour ne pas couper la première syllabe de l’utilisateur !

---

## 4. Découpage Intelligent Phrase par Phrase (`sentence_chunker.py`)

Pour alimenter le TTS au fil de l’eau sans hacher la prosodie :
- **Règle 1 (Ponctuation forte) :** découper dès détection de `.`, `?`, `!`, `؟`, `؛`, `\n` suivis d’un espace ou fin de flux, **à condition** que le segment fasse au moins `18 caractères` (évite de couper sur `M.`, `Dr.`, `1.`).
- **Règle 2 (Clause longue) :** si le buffer dépasse `90 caractères` sans ponctuation forte, découper sur la dernière ponctuation faible (`,`, `:`, `;`, `—`, `،`).
- **Règle 3 (Nettoyage oral obligatoire avant TTS) :**
  - Supprimer tout résidu accidentel de Markdown (`**`, `*`, `#`, `` ` ``, `- ` en début de ligne).
  - Normaliser les abréviations courantes selon la langue (`RDV` → `rendez-vous`, `%` → `pour cent`).

---

## 5. Pattern Multi-Provider (`providers/base.py` & `providers/factory.py`)

Toutes les briques IA implémentent des classes abstraites Python `abc.ABC` :

```python
class BaseSTTProvider(ABC):
    @abstractmethod
    async def transcribe_utterance(self, pcm16k_bytes: bytes, language: str | None = None) -> TranscriptResult:
        """Retourne texte + langue détectée + confiance + durée ms."""

class BaseLLMProvider(ABC):
    @abstractmethod
    async def stream_chat(
        self, messages: list[dict], tools: list[dict] | None = None, temperature: float = 0.2
    ) -> AsyncIterator[LLMStreamEvent]:
        """Yield des deltas de texte ou des demandes d'appel d'outil."""

class BaseTTSProvider(ABC):
    @abstractmethod
    async def synthesize_stream(self, text: str, language: str, voice_id: str | None = None) -> AsyncIterator[bytes]:
        """Yield des chunks audio PCM 16-bit 16 kHz Mono au fil de la synthèse."""
```

Ainsi, `session_manager.py` et `graph.py` sont **100 % agnostiques du cloud** : passer de `LOCAL` (Faster-Whisper + Groq/Ollama + Edge-TTS) à `AZURE` (Azure AI Speech + Azure OpenAI + Azure Neural TTS) ne change strictement que `PROVIDER_PROFILE=azure` dans `.env`.
