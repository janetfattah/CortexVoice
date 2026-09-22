# 05 — Protocole de Tests, Benchmarks & Évaluation

> **Objectif :** Ce protocole décrit les mesures reproductibles utilisées pour évaluer les performances temps réel, la qualité de reconnaissance vocale (`WER`), la fidélité documentaire (`RAG`) et le coût unitaire par minute d’appel.

---

## 1. Les 4 Axes d’Évaluation Scientifique à Implémenter (`benchmarks/`)

### Axe 1 — Performance Temps Réel & Décomposition de Latence (`run_latency_benchmark.py`)
Sur `N = 50` requêtes vocales automatisées (réparties en 4 catégories : Salutation directe, Cache Hit FAQ, Requête RAG Hybride, Exécution d’Outil Métier), le script enregistre les horodatages monotones (`time.perf_counter_ns()`) de chaque étape :

- $T_{\text{VAD}}$ : délai d’endpointing après la fin réelle du signal vocal.
- $T_{\text{STT}}$ : durée de transcription du tour.
- $T_{\text{RAG}}$ : durée `Query Rewrite + Hybrid Search + Rerank` (ou lookup Cache Redis).
- $T_{\text{LLM\_TTFT}}$ : *Time-To-First-Token* du LLM + accumulation de la 1re phrase prononçable.
- $T_{\text{TTS\_1st}}$ : délai entre l’envoi de la 1re phrase au TTS et la réception du 1er paquet PCM.
- **Métrique reine — *Time-To-First-Audio* hors silence VAD :**
  $$\text{TTFA}_{\text{pipeline}} = T_{\text{STT}} + T_{\text{RAG}} + T_{\text{LLM\_1st\_sentence}} + T_{\text{TTS\_1st}}$$

**Sorties générées automatiquement par le script :**
- `benchmarks/results/latency_breakdown.csv` (médiane `p50`, moyenne, `p90`, `p95`, écart-type par catégorie).
- Un tableau Markdown prêt à convertir en tableau LaTeX `booktabs` pour un rapport technique.
- Mesure du **délai de coupure Barge-in** ($T_{\text{barge-in}}$ = temps entre le dépassement des 250 ms de voix entrante et l’émission de `control.clear_audio`, cible **< 80 ms**).

---

### Axe 2 — Qualité de Reconnaissance Vocale Multilingue (`WER`)
Calcul du **Word Error Rate (WER)** :
$$\text{WER} = \frac{S + D + I}{N_{\text{réf}}} \times 100\%$$
*(où $S$ = substitutions, $D$ = suppressions, $I$ = insertions, $N_{\text{réf}}$ = nombre de mots de la référence).*

Évaluer sur 3 conditions acoustiques reproductibles :
1. **Audio propre 16 kHz (Studio Web)** — FR, EN, AR.
2. **Audio bruité (bruit de bureau / café SNR 15 dB)** — test de robustesse Silero VAD + STT.
3. **Audio bande téléphonique 8 kHz G.711 µ-law** — passage par `telephony-gateway` pour quantifier l’impact de la compression PSTN.

---

### Axe 3 — Qualité du RAG Hybride « Voice-Ready » & Précision Agentique (`run_rag_evaluation.py`)
Sur le jeu de référence `benchmarks/test_cases_fr_en_ar.json` (30 cas couvrant FR, EN, AR + cas hors-périmètre pièges) :

1. **Comparaison Ablative de Recherche (`Hit@3` et `MRR`) :**
   - *Dense seul (`pgvector`)* vs *BM25 seul* vs **Hybride RRF + Reranker** (démontre scientifiquement le gain du hybride sur les acronymes et codes tickets !).
2. **Fidélité & Absence d’Hallucination (*Faithfulness*) :** proportion d’affirmations de la réponse vocale vérifiables dans les 3 chunks récupérés (cible **> 95 %**).
3. **Taux de Refus Propre (*Out-of-Scope Rejection*) :** sur 5 questions hors périmètre ou tentatives de prompt injection, l’assistant doit refuser d’inventer et proposer l’escalade dans **100 %** des cas.
4. **Précision du *Function Calling* (*Tool Call Accuracy*) :** sélection du bon outil et extraction exacte des paramètres Pydantic.
5. **Conformité *Voice-First* :** vérification automatique par regex que **0 %** des réponses générées ne contiennent de Markdown (`*`, `#`, listes, liens HTTP).

---

### Axe 4 — Scalabilité Concurrence & Modèle Économique (Coût par Minute)
- **Test de concurrence asynchrone :** lancer `1, 5, 10, 25` sessions WebSocket simultanées vers `ai-orchestrator` pour vérifier que l’event loop FastAPI ne bloque pas (grâce au `ThreadPoolExecutor`) et tracer l’évolution du `TTFA p95`.
- **Analyse Technico-Économique :**
  - Calculer et afficher dans un tableau comparatif le **coût estimé par minute d’appel** entre :
    1. Profil `LOCAL / Open-Weights`
    2. Profil `AZURE Modulaire Streaming` (avec et sans Cache Sémantique Redis — montrer l’économie de 25 à 40 % apportée par le cache FAQ !)
    3. Profil `Azure OpenAI Realtime API (Speech-to-Speech natif)`

---

## 2. Matrice des Tests Automatisés Exigés dans le Code

| Suite de Tests | Fichier Cible | Ce qui est vérifié automatiquement |
|---|---|---|
| **VAD & Barge-in** | `services/ai-orchestrator/tests/test_vad_and_bargein.py` | Détection parole/silence sur signal PCM 16 kHz et annulation `asyncio.Task` < 100 ms |
| **Sentence Chunker** | `services/ai-orchestrator/tests/test_sentence_chunker.py` | Découpage fluide FR/EN/AR, préservation `M.` / `1.`, nettoyage Markdown |
| **PII & Guardrails** | `services/ai-orchestrator/tests/test_guardrails.py` | Masquage téléphone international, email, carte bancaire, pièce d’identité, détection prompt injection |
| **RAG Hybride & Cache** | `services/ai-orchestrator/tests/test_hybrid_rag.py` | Ingestion MD/PDF, score RRF > recherche simple sur acronyme, hit cache Redis < 15 ms |
| **Agent & 6 Outils** | `services/ai-orchestrator/tests/test_agent_tools.py` | Création ticket, RDV, escalade HITL en BDD + format oral pur |
| **WebSocket E2E** | `services/ai-orchestrator/tests/test_ws_voice_e2e.py` | Cycle complet session WebSocket binaire + réception `metrics.turn` |
| **Codec Téléphonie G.711** | `apps/telephony-gateway/tests/mulaw_pcm.test.ts` | Conversion `PCM 16kHz ↔ µ-law 8kHz` sur sinusoïde 440 Hz / voix test + événement `clear` |
