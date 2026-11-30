"use client";

import { useEffect, useRef, useState } from "react";
import {
  Mic,
  PhoneOff,
  Send,
  ShieldAlert,
  Sparkles,
  StopCircle,
  Wrench,
} from "lucide-react";
import { VoiceServerEvent, VoiceWsClient } from "@/lib/voice-ws-client";

interface TranscriptEntry {
  id: string;
  role: "user" | "assistant" | "tool";
  text: string;
  meta?: string;
}

interface TurnMetricsView {
  ttfa_ms: number;
  stt_ms: number;
  rag_ms: number;
  llm_ttft_ms: number;
  tts_first_chunk_ms: number;
  cache_hit: boolean;
}

export default function VoiceStudioPage() {
  const [connected, setConnected] = useState(false);
  const [language, setLanguage] = useState<"fr" | "en" | "ar">("fr");
  const [stage, setStage] = useState<string>("idle");
  const [vadSpeaking, setVadSpeaking] = useState(false);
  const [volume, setVolume] = useState(0);
  const [sessionId, setSessionId] = useState("");
  const [providerProfile, setProviderProfile] = useState("local");
  const [entries, setEntries] = useState<TranscriptEntry[]>([]);
  const [ragSources, setRagSources] = useState<Array<{ title: string; score: number }>>([]);
  const [lastMetrics, setLastMetrics] = useState<TurnMetricsView | null>(null);
  const [textInput, setTextInput] = useState("");

  const clientRef = useRef<VoiceWsClient | null>(null);
  const assistantDraftRef = useRef<string>("");

  useEffect(() => {
    return () => {
      clientRef.current?.disconnect();
    };
  }, []);

  const handleEvent = (ev: VoiceServerEvent) => {
    switch (ev.type) {
      case "session.ready":
        setSessionId(String(ev.session_id || ""));
        setProviderProfile(String(ev.provider_profile || "local"));
        setStage("listening");
        break;
      case "vad.state":
        setVadSpeaking(Boolean(ev.speaking));
        break;
      case "stt.final":
        setEntries((prev) => [
          ...prev,
          {
            id: `u-${Date.now()}-${Math.random()}`,
            role: "user",
            text: String(ev.text || ""),
            meta: `STT ${Number(ev.stt_ms || 0).toFixed(0)} ms`,
          },
        ]);
        assistantDraftRef.current = "";
        break;
      case "agent.state":
        setStage(String(ev.stage || "idle"));
        break;
      case "agent.rag_sources":
        setRagSources((ev.sources as Array<{ title: string; score: number }>) || []);
        break;
      case "agent.tool_call":
        setEntries((prev) => [
          ...prev,
          {
            id: `tool-${Date.now()}-${Math.random()}`,
            role: "tool",
            text: `${String(ev.tool)} → ${String(ev.result_preview || "")}`,
          },
        ]);
        break;
      case "agent.text_delta":
        assistantDraftRef.current += String(ev.delta || "");
        setEntries((prev) => {
          const copy = [...prev];
          const last = copy[copy.length - 1];
          if (last && last.role === "assistant" && last.id === "live-assistant") {
            copy[copy.length - 1] = { ...last, text: assistantDraftRef.current };
          } else {
            copy.push({ id: "live-assistant", role: "assistant", text: assistantDraftRef.current });
          }
          return copy;
        });
        break;
      case "tts.end":
        setEntries((prev) =>
          prev.map((item) =>
            item.id === "live-assistant" ? { ...item, id: `a-${Date.now()}` } : item,
          ),
        );
        assistantDraftRef.current = "";
        break;
      case "control.clear_audio":
        setStage("interrupted");
        assistantDraftRef.current = "";
        break;
      case "metrics.turn":
        setLastMetrics({
          ttfa_ms: Number(ev.ttfa_ms || 0),
          stt_ms: Number(ev.stt_ms || 0),
          rag_ms: Number(ev.rag_ms || 0),
          llm_ttft_ms: Number(ev.llm_ttft_ms || 0),
          tts_first_chunk_ms: Number(ev.tts_first_chunk_ms || 0),
          cache_hit: Boolean(ev.cache_hit),
        });
        break;
      default:
        break;
    }
  };

  const startCall = async () => {
    const client = new VoiceWsClient({
      onOpen: () => setConnected(true),
      onClose: () => {
        setConnected(false);
        setStage("idle");
        setVadSpeaking(false);
      },
      onEvent: handleEvent,
      onVolumeLevel: (rms) => setVolume(Math.min(1, rms * 8)),
    });
    clientRef.current = client;
    await client.connect(language, true);
  };

  const stopCall = () => {
    clientRef.current?.disconnect();
    clientRef.current = null;
  };

  const submitText = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = textInput.trim();
    if (!cleaned || !connected) return;
    setEntries((prev) => [
      ...prev,
      { id: `u-${Date.now()}`, role: "user", text: cleaned, meta: "Entrée texte" },
    ]);
    assistantDraftRef.current = "";
    clientRef.current?.sendText(cleaned);
    setTextInput("");
  };

  const switchLang = (lang: "fr" | "en" | "ar") => {
    setLanguage(lang);
    clientRef.current?.updateLanguage(lang);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      {/* Colonne principale Studio Vocal */}
      <div className="space-y-5 lg:col-span-2">
        <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-xl font-bold text-white">Studio Vocal Temps Réel</h1>
              <p className="text-xs text-cv-muted">
                WebSocket binaire PCM 16 kHz · Silero VAD · Barge-in instantané ({providerProfile.toUpperCase()})
              </p>
            </div>
            <div className="flex items-center gap-2">
              {(["fr", "en", "ar"] as const).map((l) => (
                <button
                  key={l}
                  onClick={() => switchLang(l)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-semibold uppercase transition ${
                    language === l
                      ? "bg-cv-accent text-cv-dark"
                      : "border border-cv-border bg-cv-dark text-cv-muted hover:text-white"
                  }`}
                >
                  {l}
                </button>
              ))}
            </div>
          </div>

          {/* Orbe vocal + contrôles */}
          <div className="mt-8 flex flex-col items-center justify-center rounded-xl border border-cv-border bg-cv-dark py-8">
            <div
              className={`flex h-28 w-28 items-center justify-center rounded-full border-2 transition-all duration-150 ${
                connected
                  ? vadSpeaking
                    ? "border-emerald-400 bg-emerald-400/20 shadow-[0_0_40px_rgba(52,211,153,0.35)]"
                    : "border-cv-accent bg-cv-accent/15 shadow-[0_0_30px_rgba(56,189,248,0.2)]"
                  : "border-cv-border bg-cv-surface"
              }`}
              style={{ transform: `scale(${1 + volume * 0.18})` }}
            >
              <Mic className={`h-10 w-10 ${connected ? "text-cv-accent" : "text-cv-muted"}`} />
            </div>

            <div className="mt-4 flex items-center gap-2 text-xs">
              <span className="rounded-full bg-cv-surface px-3 py-1 font-mono text-cv-accent">
                STATE: {stage.toUpperCase()}
              </span>
              {sessionId && (
                <span className="font-mono text-[11px] text-cv-muted">
                  SID: {sessionId.slice(0, 8)}
                </span>
              )}
            </div>

            <div className="mt-6 flex flex-wrap gap-3">
              {!connected ? (
                <button
                  onClick={startCall}
                  className="inline-flex items-center gap-2 rounded-xl bg-cv-accent px-5 py-2.5 text-sm font-bold text-cv-dark hover:opacity-90"
                >
                  <Mic className="h-4 w-4" />
                  Démarrer l&apos;appel vocal
                </button>
              ) : (
                <>
                  <button
                    onClick={() => clientRef.current?.sendInterrupt()}
                    className="inline-flex items-center gap-2 rounded-xl border border-amber-500/50 bg-amber-500/10 px-4 py-2.5 text-xs font-semibold text-amber-300 hover:bg-amber-500/20"
                  >
                    <StopCircle className="h-4 w-4" />
                    Tester Barge-in (Couper)
                  </button>
                  <button
                    onClick={stopCall}
                    className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2.5 text-xs font-semibold text-white hover:bg-rose-500"
                  >
                    <PhoneOff className="h-4 w-4" />
                    Raccrocher
                  </button>
                </>
              )}
            </div>
          </div>

          {/* Entrée texte rapide pour démo/test */}
          <form onSubmit={submitText} className="mt-4 flex gap-2">
            <input
              type="text"
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              disabled={!connected}
              placeholder="Ou saisissez une question (ex: Quels sont vos horaires d'accueil ? / Créer un ticket urgent...)"
              className="flex-1 rounded-xl border border-cv-border bg-cv-dark px-4 py-2.5 text-xs text-white placeholder-cv-muted focus:border-cv-accent focus:outline-none disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!connected}
              className="inline-flex items-center gap-1.5 rounded-xl bg-cv-accent px-4 py-2.5 text-xs font-bold text-cv-dark disabled:opacity-40"
            >
              <Send className="h-3.5 w-3.5" />
              Envoyer
            </button>
          </form>
        </div>

        {/* Fil de transcription en direct */}
        <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <h2 className="text-sm font-semibold text-white">Transcription & Actions en Direct</h2>
          <div className="mt-4 max-h-80 space-y-3 overflow-y-auto pr-1">
            {entries.length === 0 && (
              <p className="text-xs text-cv-muted">
                Démarrez un appel vocal ou envoyez une requête pour observer le flux temps réel.
              </p>
            )}
            {entries.map((entry) => (
              <div
                key={entry.id}
                className={`rounded-xl px-4 py-3 text-xs ${
                  entry.role === "user"
                    ? "ml-10 border border-cv-border bg-cv-dark text-white"
                    : entry.role === "tool"
                      ? "border border-cyan-500/30 bg-cyan-500/10 font-mono text-cyan-200"
                      : "mr-10 border border-cv-accent/30 bg-cv-accent/10 text-white"
                }`}
              >
                <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-wider text-cv-muted">
                  <span className="flex items-center gap-1">
                    {entry.role === "tool" && <Wrench className="h-3 w-3 text-cyan-300" />}
                    {entry.role === "user"
                      ? "Appelant"
                      : entry.role === "tool"
                        ? "Outil Métier Exécuté"
                        : "CortexVoice"}
                  </span>
                  {entry.meta && <span>{entry.meta}</span>}
                </div>
                <p className="leading-relaxed">{entry.text}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Colonne télémétrie latence & sources RAG */}
      <div className="space-y-5">
        <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Télémétrie Latence (TTFA)</h2>
            <Sparkles className="h-4 w-4 text-cv-accent" />
          </div>
          {lastMetrics ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="rounded-xl border border-cv-accent/40 bg-cv-dark p-4 text-center">
                <div className="text-[11px] text-cv-muted">Time-To-First-Audio</div>
                <div className="mt-1 text-3xl font-black text-cv-accent">
                  {lastMetrics.ttfa_ms.toFixed(0)} <span className="text-sm font-normal">ms</span>
                </div>
                {lastMetrics.cache_hit && (
                  <span className="mt-2 inline-block rounded-full bg-emerald-500/20 px-2.5 py-0.5 text-[10px] font-semibold text-emerald-300">
                    CACHE SÉMANTIQUE HIT
                  </span>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div className="rounded-lg bg-cv-dark p-3">
                  <div className="text-[10px] text-cv-muted">STT</div>
                  <div className="font-mono text-sm font-bold">{lastMetrics.stt_ms.toFixed(0)} ms</div>
                </div>
                <div className="rounded-lg bg-cv-dark p-3">
                  <div className="text-[10px] text-cv-muted">RAG / Cache</div>
                  <div className="font-mono text-sm font-bold">{lastMetrics.rag_ms.toFixed(0)} ms</div>
                </div>
                <div className="rounded-lg bg-cv-dark p-3">
                  <div className="text-[10px] text-cv-muted">LLM TTFT</div>
                  <div className="font-mono text-sm font-bold">{lastMetrics.llm_ttft_ms.toFixed(0)} ms</div>
                </div>
                <div className="rounded-lg bg-cv-dark p-3">
                  <div className="text-[10px] text-cv-muted">TTS 1er chunk</div>
                  <div className="font-mono text-sm font-bold">
                    {lastMetrics.tts_first_chunk_ms.toFixed(0)} ms
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-xs text-cv-muted">En attente du premier tour vocal…</p>
          )}
        </div>

        <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <h2 className="text-sm font-semibold text-white">Sources RAG Hybride Citées</h2>
          <div className="mt-3 space-y-2">
            {ragSources.length === 0 ? (
              <p className="text-xs text-cv-muted">Aucune source documentaire sollicitée sur ce tour.</p>
            ) : (
              ragSources.map((src, i) => (
                <div key={i} className="rounded-lg border border-cv-border bg-cv-dark p-3 text-xs">
                  <div className="flex items-center justify-between font-semibold text-white">
                    <span>{src.title}</span>
                    <span className="font-mono text-cv-accent">{(src.score * 100).toFixed(0)}%</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-cv-border bg-cv-surface p-5 text-xs text-cv-muted">
          <div className="flex items-center gap-2 font-semibold text-white">
            <ShieldAlert className="h-4 w-4 text-cv-accent" />
            Guardrails Responsible AI Actifs
          </div>
          <p className="mt-2 leading-relaxed">
            Masquage PII automatique (pièces d'identité, téléphones, emails, cartes bancaires) avant journalisation et
            cloisonnement RBAC des documents publics.
          </p>
        </div>
      </div>
    </div>
  );
}
