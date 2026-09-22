# 02 — RAG Hybride « Voice-Ready », Agent LangGraph & Outils Métier

## 1. Pourquoi un RAG Spécifique à la Voix ?

Un pipeline RAG conçu pour un chatbot écrit échoue en interaction téléphonique pour trois raisons :
1. **Erreurs phonétiques du STT :** l’utilisateur prononce un acronyme ou un terme métier approximativement transcrit.
2. **Latence cumulative :** 500 ms d’embedding + recherche + reranking lourd retardent l’émission du premier mot.
3. **Chunks trop verbeux :** injecter 8 pavés de 1 000 tokens pousse le LLM à réciter des monologues indigestes à l’oral.

`CortexVoice` résout ces trois problèmes avec une architecture **Adaptive Voice-RAG** en 5 étages.

---

## 2. Pipeline RAG Hybride en 5 Étages (`services/ai-orchestrator/app/rag/`)

### Étage 0 — Routage d’Intention Ultra-Rapide (`agent/router.py`)
Avant tout appel vectoriel, un classifieur léger (règles lexicales rapides + appel LLM court / intent router) classe le tour en 4 voies :
- `CHITCHAT_OR_ACK` (*« Bonjour »*, *« Merci »*, *« Tu m’entends ? »*, *« Répète s’il te plaît »*) → **Bypass RAG (0 ms)**.
- `KNOWLEDGE_QUERY` (question sur services, procédures, horaires, SLA, offres et documentation interne) → **Cache Sémantique → RAG Hybride**.
- `ACTION_TOOL` (créer un ticket, vérifier un ticket, réserver un créneau RDV) → **Graphe d’outils métier**.
- `HUMAN_ESCALATION` (demande explicite d’un conseiller, urgence, insatisfaction répétée) → **Outil `escalate_to_human_agent`**.

### Étage 1 — Cache Sémantique Redis (`rag/semantic_cache.py`)
- Calcule l’embedding multilingue de la question normalisée (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensions, ~8 ms sur CPU).
- Compare aux entrées actives du tenant/langue dans Redis (TTL = 1 heure, invalidé automatiquement lors d’un upload/modification de document KB).
- Si `cosine_similarity >= 0.94` : retourne la réponse validée en **< 15 ms** (0 coût LLM, latence minimale).

### Étage 2 — Réécriture Contextuelle & Tolérance Phonétique (`rag/query_rewriter.py`)
- Si l’historique contient des tours précédents (ex. Tour 1 : *« Quels sont vos horaires d’accueil ? »*, Tour 2 : *« Et comment prendre rendez-vous ? »*), reformule le Tour 2 en requête autonome : *« Procédure prise de rendez-vous et horaires d’accueil »*.
- Applique un dictionnaire de normalisation phonétique métier configurable (ex. *« cortex a i »* → `CortexVoice`, *« s l a »* → `SLA`).

### Étage 3 — Recherche Hybride Dense + Lexicale avec Fusion RRF (`rag/hybrid_retriever.py`)
- **Ingestion préalable (`rag/ingestion.py`) :**
  - Formats supportés : `.md`, `.txt`, `.pdf` (`pypdf`), `.docx` (`python-docx`).
  - Découpage sémantique par titres/paragraphes en **chunks courts de 300 à 350 tokens** avec **overlap de 50 tokens** (idéal pour la synthèse orale rapide).
  - Métadonnées stockées par chunk : `tenant_id`, `doc_id`, `title`, `language` (`fr`/`en`/`ar`), `category`, `access_level` (`public` | `internal`).
- **Double recherche parallèle :**
  1. **Dense (Sémantique) :** recherche cosinus HNSW dans PostgreSQL `pgvector` (Top-10).
  2. **Sparse (Lexicale) :** score **BM25** sur le texte racinisé/tokenisé (Top-10) — indispensable pour les codes tickets, articles réglementaires, numéros et noms exacts.
- **Fusion RRF (*Reciprocal Rank Fusion*, $k=60$) :**
  $$\text{RRF}(d) = \frac{1}{60 + \text{rang}_{\text{dense}}(d)} + \frac{1}{60 + \text{rang}_{\text{bm25}}(d)}$$
- *(En mode `PROVIDER_PROFILE=azure`, cette étape délègue nativement à **Azure AI Search** en mode Hybrid Vector + BM25 + Semantic Configuration.)*

### Étage 4 — Reranking & Filtrage de Confiance (`rag/reranker.py`)
- Reclasse le Top-10 fusionné pour ne retenir que le **Top-3** le plus pertinent.
- Si le meilleur chunk a un score inférieur au seuil `MIN_RAG_CONFIDENCE` : l’agent reçoit explicitement l’instruction *« Aucune source interne fiable trouvée : ne pas inventer de fait, proposer l’escalade à un conseiller ou la création d’un ticket »*.

---

## 3. Orchestration Agentique LangGraph (`agent/graph.py`)

Le graphe d’état `StateGraph(VoiceAgentState)` gère :
- `messages` : fenêtre glissante des **12 derniers messages (6 tours)** + `conversation_summary` mis à jour au-delà de 6 tours.
- `language` : `"fr"` | `"en"` | `"ar"`.
- `retrieved_chunks` : sources RAG utilisées au tour courant (envoyées aussi au frontend pour affichage transparent des citations !).
- `filler_triggered` : booléen indiquant si un message d’attente naturel a été joué.

### Mécanisme de *Conversational Filler* (Masquage de Latence)
Lorsqu’un appel d’outil externe ou une recherche complexe est déclenché, si l’exécution dépasse `650 ms`, `session_manager.py` envoie un court filler vocal pré-synthétisé dans la langue active :
- **FR :** *« Un instant, je vérifie cela pour vous. »*
- **EN :** *« One moment please, let me check that for you. »*
- **AR :** *« لحظة من فضلك، أتحقق من ذلك حالاً. »*

---

## 4. Contrats Exacts des 6 Outils Métier (`agent/tools.py`)

Chaque outil est validé par un schéma **Pydantic v2** strict et persiste ses effets dans PostgreSQL (visibles en direct dans `/dashboard/actions`).

| # | Nom de l’outil | Entrées Pydantic | Effet & Retour Structuré |
|---|---|---|---|
| 1 | `search_knowledge_base` | `query: str`, `category: Optional[str]` | Interroge le RAG hybride et retourne les 3 extraits sourcés (`[Source: titre]`). |
| 2 | `create_support_ticket` | `caller_name: str`, `contact: str`, `subject: str`, `priority: Literal["low","medium","high","critical"]`, `summary: str` | Crée un ticket en BDD avec référence lisible (ex. `CV-2026-0142`) et la retourne pour lecture vocale. |
| 3 | `check_ticket_status` | `ticket_ref: str` | Cherche la référence en BDD et retourne son statut actuel, sa priorité et la dernière mise à jour. |
| 4 | `check_calendar_slots` | `department: str`, `preferred_day: Optional[str]` | Retourne les 3 prochains créneaux disponibles (pour éviter d’énumérer 15 horaires à l’oral !). |
| 5 | `book_appointment` | `caller_name: str`, `contact: str`, `department: str`, `slot_iso: str`, `purpose: str` | Verrouille le créneau en BDD et retourne un code de confirmation court. |
| 6 | `escalate_to_human_agent` | `reason: str`, `urgency: Literal["normal","high"]`, `caller_summary: str` | Marque la session en escalade HITL, génère une fiche de transfert complète (contexte, intention, sentiment, historique résumé) dans le Dashboard Admin et annonce le transfert à l’appelant. |

---

## 5. Règles du System Prompt « Voice-First » (`agent/prompts.py`)

Le prompt système injecté au LLM applique 6 règles impératives :
1. **Format 100 % Oral :** *« Tu parles au téléphone en temps réel. N’utilise JAMAIS de Markdown, d’astérisques, de listes à puces, d’émojis ni d’URLs. Écris uniquement des phrases fluides prononçables telles quelles. »*
2. **Concision Téléphonique :** *« Limite chaque prise de parole à 1 à 3 phrases courtes (maximum 45 mots), sauf si l’utilisateur demande explicitement plus de détails. »*
3. **Adaptation Linguistique :** répondre dans la langue parlée par l’utilisateur (`Français`, `Anglais` ou `Arabe standard clair`).
4. **Ancrage Documentaire Strict (*Grounding*) :** n’affirmer aucun chiffre, tarif, horaire ou politique interne qui ne figure pas dans le contexte RAG ou le retour d’un outil.
5. **Confirmation Avant Action Critique :** avant `book_appointment` ou `create_support_ticket`, vérifier que le nom/objet est clair ; après exécution, donner clairement la référence générée.
6. **Bienveillance & Escalade Humaine :** en cas d’incertitude ou de demande sensible, utiliser `escalate_to_human_agent` sans jamais inventer.
