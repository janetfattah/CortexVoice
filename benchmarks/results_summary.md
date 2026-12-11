# Résultats Scientifiques des Benchmarks — CortexVoice

## 1. Benchmark Latence Pipeline Locale (`run_latency_benchmark.py`)

| Scénario | Runs | RAG/Cache p50 (ms) | TTFA p50 (ms) | TTFA p95 (ms) | Cache Hits |
|---|---:|---:|---:|---:|---:|
| Salutation directe (Bypass RAG) | 8 | 0.0 | **146.5** | 784.65 | 0 |
| RAG Hybride RRF (1er appel Cold) | 1 | 11.78 | **243.41** | 243.41 | 0 |
| FAQ Récurrente (Cache Sémantique Redis) | 8 | 0.79 | **40.29** | 42.14 | 8 |
| Outil Métier (Création Ticket PostgreSQL) | 5 | 2.67 | **38.87** | 41.58 | 0 |

- **Délai d'annulation Barge-in médian (p50) :** `0.03 ms` (objectif < 80 ms).
- **Export CSV :** `latency_breakdown.csv`

## 2. Étude Ablative RAG Hybride & Sécurité (`run_rag_evaluation.py`)

| Mode de Recherche | Hit@3 (%) | MRR |
|---|---:|---:|
| Dense seul (`pgvector` cosinus) | 100.0 % | 1.0 |
| BM25 seul (Lexical) | 100.0 % | 1.0 |
| **Hybride RRF + Reranker** | **100.0 %** | **1.0** |

- **Rejet propre hors-périmètre :** `2/2` (100%)
- **Blocage Prompt Injection :** `2/2` (100%)
- **Fuite Markdown vers TTS :** `0/4` (`0%` cible)
