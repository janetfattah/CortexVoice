"use client";

import { useEffect, useState } from "react";
import { FileUp, Search, Trash2 } from "lucide-react";
import { apiClient, KBDocument } from "@/lib/api-client";

export default function KnowledgeBasePage() {
  const [docs, setDocs] = useState<KBDocument[]>([]);
  const [query, setQuery] = useState("Quels sont les délais SLA pour un incident critique P1 ?");
  const [mode, setMode] = useState("hybrid");
  const [results, setResults] = useState<
    Array<{
      chunk_id: string;
      title: string;
      dense_score: number;
      bm25_score: number;
      rrf_score: number;
      rerank_score: number;
      content: string;
    }>
  >([]);
  const [elapsedMs, setElapsedMs] = useState<number | null>(null);
  const [statusMsg, setStatusMsg] = useState("");

  const refreshDocs = async () => {
    try {
      setDocs(await apiClient.getDocuments());
    } catch {
      setStatusMsg("Backend indisponible.");
    }
  };

  useEffect(() => {
    void refreshDocs();
  }, []);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("access_level", "public");
    try {
      await apiClient.uploadDocument(fd);
      setStatusMsg(`Document "${file.name}" indexé avec succès et cache Redis invalidé.`);
      await refreshDocs();
    } catch {
      setStatusMsg("Erreur lors de l'indexation du fichier.");
    }
  };

  const runSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const res = await apiClient.queryKbTest(query, mode);
    setResults(res.results);
    setElapsedMs(res.elapsed_ms);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Base de Connaissances — Voice-Ready Hybrid RAG</h1>
          <p className="text-xs text-cv-muted">
            Ingestion PDF / DOCX / Markdown → Index vectoriel pgvector + BM25 RRF
          </p>
        </div>
        <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-cv-accent px-4 py-2.5 text-xs font-bold text-cv-dark hover:opacity-90">
          <FileUp className="h-4 w-4" />
          Indexer un document
          <input type="file" accept=".md,.txt,.pdf,.docx" onChange={handleUpload} className="hidden" />
        </label>
      </div>

      {statusMsg && (
        <div className="rounded-xl border border-cv-accent/40 bg-cv-accent/10 px-4 py-3 text-xs text-cv-accent">
          {statusMsg}
        </div>
      )}

      {/* Testeur Ablatif RAG */}
      <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
        <h2 className="text-sm font-semibold text-white">
          Testeur Interactif RAG (Comparaison Hybride RRF vs Dense vs BM25)
        </h2>
        <form onSubmit={runSearch} className="mt-4 flex flex-wrap gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="min-w-[260px] flex-1 rounded-xl border border-cv-border bg-cv-dark px-4 py-2 text-xs text-white focus:border-cv-accent focus:outline-none"
          />
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value)}
            className="rounded-xl border border-cv-border bg-cv-dark px-3 py-2 text-xs text-white"
          >
            <option value="hybrid">Hybride RRF (Recommandé)</option>
            <option value="dense">Dense seul (pgvector)</option>
            <option value="bm25">BM25 seul (Lexical)</option>
          </select>
          <button
            type="submit"
            className="inline-flex items-center gap-1.5 rounded-xl bg-cv-accent px-4 py-2 text-xs font-bold text-cv-dark"
          >
            <Search className="h-3.5 w-3.5" />
            Tester
          </button>
        </form>

        {elapsedMs !== null && (
          <div className="mt-4 space-y-3">
            <div className="text-[11px] font-mono text-cv-muted">
              Latence recherche + reranking : <strong className="text-cv-accent">{elapsedMs} ms</strong>
            </div>
            {results.map((r) => (
              <div key={r.chunk_id} className="rounded-xl border border-cv-border bg-cv-dark p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-white">{r.title}</span>
                  <span className="font-mono text-[11px] text-cv-accent">
                    Rerank: {r.rerank_score} · Dense: {r.dense_score} · BM25: {r.bm25_score}
                  </span>
                </div>
                <p className="mt-2 leading-relaxed text-cv-muted">{r.content}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Liste des documents */}
      <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
        <h2 className="text-sm font-semibold text-white">Documents Indexés ({docs.length})</h2>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-cv-border text-cv-muted">
              <tr>
                <th className="py-2">Titre</th>
                <th className="py-2">Langue</th>
                <th className="py-2">Accès RBAC</th>
                <th className="py-2">Chunks</th>
                <th className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cv-border/60">
              {docs.map((doc) => (
                <tr key={doc.id}>
                  <td className="py-2.5 font-medium text-white">{doc.title}</td>
                  <td className="py-2.5 uppercase text-cv-accent">{doc.language}</td>
                  <td className="py-2.5">{doc.access_level}</td>
                  <td className="py-2.5 font-mono">{doc.chunk_count}</td>
                  <td className="py-2.5 text-right">
                    <button
                      onClick={async () => {
                        await apiClient.deleteDocument(doc.id);
                        await refreshDocs();
                      }}
                      className="rounded p-1 text-cv-muted hover:text-rose-400"
                      title="Supprimer"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
