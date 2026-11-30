export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export const WS_VOICE_URL =
  process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/voice";

export interface AdminOverview {
  total_calls: number;
  active_calls: number;
  escalated_calls: number;
  total_turns: number;
  ttfa_p50_ms: number;
  ttfa_p95_ms: number;
  cache_hit_rate_pct: number;
  barge_in_count: number;
  total_cost_usd: number;
  tickets_count: number;
  appointments_count: number;
  pending_escalations: number;
  recent_latency_series: Array<{
    turn: string;
    ttfa_ms: number;
    stt_ms: number;
    rag_ms: number;
    cache_hit: boolean;
  }>;
}

export interface KBDocument {
  id: string;
  title: string;
  filename: string;
  language: string;
  category: string;
  access_level: string;
  chunk_count: number;
  created_at: string;
}

export interface TicketItem {
  id: string;
  reference: string;
  caller_name: string;
  contact_masked: string;
  subject: string;
  priority: string;
  summary: string;
  status: string;
  created_at: string;
}

export interface AppointmentItem {
  id: string;
  confirmation_code: string;
  caller_name: string;
  contact_masked: string;
  department: string;
  slot_time: string;
  purpose: string;
  status: string;
  created_at: string;
}

export interface EscalationItem {
  id: string;
  session_id: string | null;
  urgency: string;
  reason: string;
  conversation_summary: string;
  status: string;
  created_at: string;
}

export interface PersonaSettings {
  assistant_name: string;
  organization_name: string;
  default_language: string;
  greeting_fr: string;
  greeting_en: string;
  greeting_ar: string;
  voice_fr: string;
  voice_en: string;
  voice_ar: string;
  system_instructions_extra: string;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`API ${path} failed (${res.status})`);
  }
  return (await res.json()) as T;
}

export const apiClient = {
  getHealth: () => fetchJson<Record<string, unknown>>("/health"),
  getOverview: () => fetchJson<AdminOverview>("/api/v1/admin/overview"),
  getDocuments: () => fetchJson<KBDocument[]>("/api/v1/kb/documents"),
  deleteDocument: (id: string) =>
    fetchJson<{ deleted: string }>(`/api/v1/kb/documents/${id}`, {
      method: "DELETE",
    }),
  uploadDocument: async (formData: FormData) => {
    const res = await fetch(`${API_BASE_URL}/api/v1/kb/documents`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) throw new Error("Upload échoué");
    return res.json();
  },
  queryKbTest: (query: string, mode: string, language?: string) =>
    fetchJson<{
      rewritten_query: string;
      elapsed_ms: number;
      results: Array<{
        chunk_id: string;
        title: string;
        dense_score: number;
        bm25_score: number;
        rrf_score: number;
        rerank_score: number;
        content: string;
      }>;
    }>("/api/v1/kb/query-test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, mode, language: language || null }),
    }),
  getTickets: () => fetchJson<TicketItem[]>("/api/v1/actions/tickets"),
  getAppointments: () => fetchJson<AppointmentItem[]>("/api/v1/actions/appointments"),
  getEscalations: () => fetchJson<EscalationItem[]>("/api/v1/actions/escalations"),
  resolveEscalation: (id: string) =>
    fetchJson<{ id: string; status: string }>(`/api/v1/actions/escalations/${id}`, {
      method: "PATCH",
    }),
  getPersona: () => fetchJson<PersonaSettings>("/api/v1/settings/persona"),
  updatePersona: (payload: Partial<PersonaSettings>) =>
    fetchJson<PersonaSettings>("/api/v1/settings/persona", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
