# Project Tracker - CortexVoice

> **Projet :** CortexVoice - plateforme d'assistant vocal intelligent en temps réel
> **Organisation :** 4 releases majeures, découpées en lots de 2 semaines

---

## 1. Décisions de Cadrage

| Dimension | Choix Retenu | Justification Ingénierie |
|---|---|---|
| **Architecture IA** | **Pipeline Full-Streaming Modulaire** + connecteur optionnel Realtime API | Contrôle total (RAG, Guardrails PII, observabilité par brique, maîtrise des coûts) tout en visant **TTFA < 700 ms** |
| **Stratégie Cloud / Dev** | **Hybride `LOCAL` + `AZURE`** via pattern *Factory/Provider* | Permet de développer, tester et benchmarker localement sans dépendance bloquante, puis de déployer sur Azure |
| **Canaux Vocaux** | **Studio Web Temps Réel (AudioWorklet/WS binaire)** + **Passerelle Téléphonie Node.js (Twilio / Azure ACS)** | Démonstrable instantanément sur navigateur et raccordable à un numéro PSTN/SIP |
| **Langues supportées** | **Français (défaut), Anglais, Arabe** | Couverture multilingue avec voix neuronales FR/EN/AR |
| **Cas d'usage par défaut** | **CortexVoice Demo Desk** (FAQ RAG + Ticketing + Prise de RDV + Escalade HITL avec résumé) | Démontre la compréhension documentaire (RAG) et l'action concrète (*Agentic Tool Use*) |
| **Scénario de démonstration** | Base documentaire générique `CortexVoice Demo` | Facilement remplaçable par la base de connaissances d'une entreprise ou d'un client |

---

## 2. Feuille de Route (6 mois / 24 semaines)

| Phase | Lot | Objectifs Techniques | Livrables Attendus | Statut |
|---|---|---|---|---|
| **Phase 1** | **Lot 0** (S1-S2) | Cadrage fonctionnel, benchmark STT/LLM/TTS, setup monorepo et Docker | Backlog produit, socle monorepo opérationnel | [ ] À faire |
| **Phase 1** | **Lot 1** (S3-S4) | Spécifications techniques, socle FastAPI + PostgreSQL/pgvector + Redis | Spécifications validées, socle Docker fonctionnel | [ ] À faire |
| **Phase 2** | **Lot 2** (S5-S6) | **Release 1 (Core Voice) :** Silero VAD, STT streaming, TTS streaming phrase par phrase, Barge-in | Prototype vocal full-duplex < 800 ms | [ ] À faire |
| **Phase 2** | **Lot 3** (S7-S8) | **Release 2 (RAG & Agent) :** Ingestion documentaire, RAG Hybride (BM25 + Vector + Rerank), Cache Redis | RAG Voice-Ready évalué sur jeu de test | [ ] À faire |
| **Phase 3** | **Lot 4** (S9-S10) | Agent LangGraph + 6 outils métier (Tickets, RDV, Escalade HITL) + Guardrails PII / Responsible AI | Agent multi-outils sécurisé | [ ] À faire |
| **Phase 3** | **Lot 5** (S11-S12) | **Release 3 (Omnicanal) :** Passerelle Téléphonie Node.js (G.711 µ-law 8 kHz ↔ PCM 16 kHz, Twilio/ACS) | Appels téléphoniques simulés et réels fonctionnels | [ ] À faire |
| **Phase 4** | **Lot 6** (S13-S14) | Studio Web Next.js (`AudioWorklet`) + Dashboard Admin Live KPIs (TTFA, coûts, gestion KB) | Application Web et Admin complète | [ ] À faire |
| **Phase 4** | **Lot 7** (S15-S16) | **Release 4 (Cloud & Bench) :** Connecteurs Azure (Speech, OpenAI, AI Search, Container Apps) + CI/CD | Déploiement conteneurisé et pipelines CI/CD | [ ] À faire |
| **Phase 5** | **Lot 8** (S17-S20) | Campagne de benchmarks (TTFA p50/p95, WER FR/EN/AR, RAGAS, charge) | Graphiques et tableaux finaux | [ ] À faire |
| **Phase 6** | **Clôture** (S21-S24) | Documentation finale, revue de code, tests de non-régression, préparation de la démo | Documentation complète et démo live | [ ] À faire |

---

## 3. Suivi des Livrables Techniques

- [x] Infrastructure Docker Compose (`postgres/pgvector`, `redis`, `ai-orchestrator`, `telephony-gateway`, `web`) + Bicep Azure et CI GitHub Actions
- [x] Providers IA multi-cloud (`LOCAL` Faster-Whisper/Groq/Edge-TTS + `AZURE` Speech/OpenAI/Search)
- [x] Pipeline audio temps réel full-duplex avec **Silero VAD** + **Sentence Chunker** + **Barge-in (< 100 ms)**
- [x] Pipeline **RAG Hybride Voice-Ready** (pgvector + BM25 RRF + Reranker + Query Rewriter + Cache Redis)
- [x] Agent **LangGraph** avec 6 outils métier + Escalade Humaine (HITL) + Guardrails **PII Scrubber**
- [x] Passerelle Téléphonie **Node.js TypeScript** (codec G.711 µ-law 8 kHz ↔ PCM 16 kHz, Twilio/ACS + simulateur)
- [x] Application **Next.js 15** (Studio Vocal `AudioWorklet` + Dashboard Admin Live KPIs)
- [x] Suite de tests automatisés (`pytest`, `vitest`, `next build` et `tsc`) et scripts de benchmarks (`benchmarks/`)

---

## 4. Modèle de Journal de Bord Hebdomadaire

> *Copier une entrée par semaine pour suivre l'avancement du projet :*

```markdown
### Semaine [N] - Du [JJ/MM/AAAA] au [JJ/MM/AAAA]
- **Lot en cours :** Lot [X] - [Objectif]
- **Travaux réalisés :**
  - ...
- **Difficultés techniques rencontrées et solutions apportées :**
  - *Problème :* ...
  - *Solution :* ...
- **Métriques / Validation de la semaine :**
  - ...
- **Points validés :**
  - ...
- **Objectifs Semaine [N+1] :**
  - ...
```
