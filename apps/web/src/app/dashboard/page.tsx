"use client";

import { useEffect, useState } from "react";
import { Activity, AlertTriangle, Clock, Coins, PhoneCall, Zap } from "lucide-react";
import { AdminOverview, apiClient } from "@/lib/api-client";

export default function DashboardOverviewPage() {
  const [data, setData] = useState<AdminOverview | null>(null);
  const [error, setError] = useState<string>("");

  const load = async () => {
    try {
      const overview = await apiClient.getOverview();
      setData(overview);
      setError("");
    } catch {
      setError("Impossible de joindre ai-orchestrator sur :8000.");
    }
  };

  useEffect(() => {
    void load();
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-white">Dashboard Supervision & KPIs Temps Réel</h1>
          <p className="text-xs text-cv-muted">Observabilité live CortexVoice (rafraîchissement toutes les 5 s)</p>
        </div>
        <button
          onClick={() => void load()}
          className="rounded-lg border border-cv-border bg-cv-surface px-3 py-1.5 text-xs font-medium text-white hover:border-cv-accent"
        >
          Actualiser
        </button>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200">
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="TTFA Médian (p50)"
          value={`${data?.ttfa_p50_ms?.toFixed(0) ?? "0"} ms`}
          sub={`p95 : ${data?.ttfa_p95_ms?.toFixed(0) ?? "0"} ms`}
          icon={<Clock className="h-5 w-5 text-cv-accent" />}
        />
        <MetricCard
          label="Appels / Tours Traités"
          value={`${data?.total_calls ?? 0}`}
          sub={`${data?.total_turns ?? 0} tours · ${data?.barge_in_count ?? 0} barge-ins`}
          icon={<PhoneCall className="h-5 w-5 text-emerald-400" />}
        />
        <MetricCard
          label="Taux Cache Sémantique"
          value={`${data?.cache_hit_rate_pct ?? 0}%`}
          sub="Économie tokens FAQ Redis"
          icon={<Zap className="h-5 w-5 text-cyan-400" />}
        />
        <MetricCard
          label="Escalades HITL / Coût"
          value={`${data?.pending_escalations ?? 0} en attente`}
          sub={`Coût cumulé : $${(data?.total_cost_usd ?? 0).toFixed(4)}`}
          icon={<Coins className="h-5 w-5 text-amber-400" />}
        />
      </div>

      <div className="rounded-2xl border border-cv-border bg-cv-surface p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Activity className="h-4 w-4 text-cv-accent" />
          Historique des Derniers Tours Vocaux (TTFA ms)
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-cv-border text-cv-muted">
              <tr>
                <th className="py-2">Tour</th>
                <th className="py-2">STT (ms)</th>
                <th className="py-2">RAG/Cache (ms)</th>
                <th className="py-2">TTFA Total (ms)</th>
                <th className="py-2">Cache Hit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-cv-border/60">
              {(!data || data.recent_latency_series.length === 0) && (
                <tr>
                  <td colSpan={5} className="py-6 text-center text-cv-muted">
                    Aucun tour vocal enregistré pour le moment. Lancez un test dans Studio Vocal.
                  </td>
                </tr>
              )}
              {data?.recent_latency_series.map((row, idx) => (
                <tr key={idx}>
                  <td className="py-2.5 font-mono text-white">{row.turn}</td>
                  <td className="py-2.5 font-mono">{row.stt_ms} ms</td>
                  <td className="py-2.5 font-mono">{row.rag_ms} ms</td>
                  <td className="py-2.5 font-mono font-bold text-cv-accent">{row.ttfa_ms} ms</td>
                  <td className="py-2.5">
                    {row.cache_hit ? (
                      <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-300">
                        HIT
                      </span>
                    ) : (
                      <span className="text-cv-muted">MISS</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {data && data.pending_escalations > 0 && (
        <div className="flex items-center gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-xs text-amber-200">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>
            {data.pending_escalations} escalade(s) humaine(s) en attente dans l&apos;onglet{" "}
            <strong>Tickets & HITL</strong>.
          </span>
        </div>
      )}
    </div>
  );
}

function MetricCard({
  label,
  value,
  sub,
  icon,
}: {
  label: string;
  value: string;
  sub: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-2xl border border-cv-border bg-cv-surface p-5">
      <div className="flex items-center justify-between">
        <span className="text-xs text-cv-muted">{label}</span>
        {icon}
      </div>
      <div className="mt-2 text-2xl font-black text-white">{value}</div>
      <div className="mt-1 text-[11px] text-cv-muted">{sub}</div>
    </div>
  );
}
