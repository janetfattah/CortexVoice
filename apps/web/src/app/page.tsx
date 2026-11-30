import Link from "next/link";
import { ArrowRight, Headphones, LayoutDashboard, ShieldCheck, Zap } from "lucide-react";

export default function HomePage() {
  return (
    <div className="space-y-10">
      <section className="rounded-2xl border border-cv-border bg-cv-surface p-8 md:p-12">
        <div className="inline-flex items-center gap-2 rounded-full border border-cv-accent/30 bg-cv-accent/10 px-3 py-1 text-xs font-semibold text-cv-accent">
          Assistant vocal temps réel · Full-Streaming · RAG hybride
        </div>
        <h1 className="mt-4 text-3xl font-bold tracking-tight text-white md:text-5xl">
          CortexVoice : Assistant Vocal Intelligent en{" "}
          <span className="text-cv-accent">Temps Réel</span>
        </h1>
        <p className="mt-4 max-w-2xl text-sm leading-relaxed text-cv-muted md:text-base">
          Pipeline audio full-duplex (Silero VAD + Barge-in &lt; 80 ms), moteur Voice-Ready Hybrid RAG
          (pgvector + BM25 RRF + cache sémantique Redis), orchestration LangGraph à 6 outils métier,
          passerelle téléphonie G.711 et architecture Dual-Provider Local / Microsoft Azure.
        </p>

        <div className="mt-8 flex flex-wrap gap-4">
          <Link
            href="/call"
            className="inline-flex items-center gap-2 rounded-xl bg-cv-accent px-5 py-3 text-sm font-bold text-cv-dark transition hover:opacity-90"
          >
            <Headphones className="h-4 w-4" />
            Ouvrir le Studio Vocal
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-2 rounded-xl border border-cv-border bg-cv-dark px-5 py-3 text-sm font-semibold text-white transition hover:border-cv-accent/50"
          >
            <LayoutDashboard className="h-4 w-4 text-cv-accent" />
            Dashboard Observabilité & RAG
          </Link>
        </div>
      </section>

      <section className="grid gap-5 md:grid-cols-3">
        <div className="rounded-xl border border-cv-border bg-cv-surface p-6">
          <Zap className="h-6 w-6 text-cv-accent" />
          <h2 className="mt-3 text-base font-semibold text-white">Full-Streaming & Barge-in</h2>
          <p className="mt-2 text-xs leading-relaxed text-cv-muted">
            Capture AudioWorklet PCM 16 kHz en frames WebSocket binaires, découpage phrase par phrase et
            interruption instantanée avec purge du buffer client.
          </p>
        </div>
        <div className="rounded-xl border border-cv-border bg-cv-surface p-6">
          <LayoutDashboard className="h-6 w-6 text-cv-accent" />
          <h2 className="mt-3 text-base font-semibold text-white">Voice-Ready Hybrid RAG</h2>
          <p className="mt-2 text-xs leading-relaxed text-cv-muted">
            Recherche parallèle Dense + BM25 fusionnée par RRF, réécriture phonétique STT et cache
            sémantique Redis répondant en moins de 15 ms sur les FAQ.
          </p>
        </div>
        <div className="rounded-xl border border-cv-border bg-cv-surface p-6">
          <ShieldCheck className="h-6 w-6 text-cv-accent" />
          <h2 className="mt-3 text-base font-semibold text-white">Responsible AI & HITL</h2>
          <p className="mt-2 text-xs leading-relaxed text-cv-muted">
            Anonymisation PII automatique (pièces d'identité, téléphones, emails, cartes), protection anti-injection et
            escalade fluide vers un conseiller humain avec synthèse.
          </p>
        </div>
      </section>
    </div>
  );
}
