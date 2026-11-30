"use client";

import { useEffect, useState } from "react";
import { Calendar, CheckCircle2, ShieldAlert, Ticket } from "lucide-react";
import { apiClient, AppointmentItem, EscalationItem, TicketItem } from "@/lib/api-client";

export default function ActionsAndHitlPage() {
  const [tickets, setTickets] = useState<TicketItem[]>([]);
  const [appointments, setAppointments] = useState<AppointmentItem[]>([]);
  const [escalations, setEscalations] = useState<EscalationItem[]>([]);

  const loadAll = async () => {
    try {
      const [t, a, e] = await Promise.all([
        apiClient.getTickets(),
        apiClient.getAppointments(),
        apiClient.getEscalations(),
      ]);
      setTickets(t);
      setAppointments(a);
      setEscalations(e);
    } catch {
      // Backend offline
    }
  };

  useEffect(() => {
    void loadAll();
  }, []);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Actions Métier & Escalades Humaines (HITL)</h1>
        <p className="text-xs text-cv-muted">
          Toutes les actions créées vocalement par l&apos;agent LangGraph (contacts anonymisés PII)
        </p>
      </div>

      {/* Escalades HITL */}
      <section className="rounded-2xl border border-cv-border bg-cv-surface p-6">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <ShieldAlert className="h-4 w-4 text-amber-400" />
          File d&apos;Escalade Conseillers Humains ({escalations.length})
        </div>
        <div className="mt-4 space-y-3">
          {escalations.length === 0 && (
            <p className="text-xs text-cv-muted">Aucune escalade humaine enregistrée.</p>
          )}
          {escalations.map((esc) => (
            <div
              key={esc.id}
              className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-cv-border bg-cv-dark p-4 text-xs"
            >
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold uppercase text-amber-300">
                    {esc.urgency}
                  </span>
                  <span className="font-semibold text-white">{esc.reason}</span>
                </div>
                <p className="text-cv-muted">{esc.conversation_summary}</p>
              </div>
              {esc.status === "pending_human" ? (
                <button
                  onClick={async () => {
                    await apiClient.resolveEscalation(esc.id);
                    await loadAll();
                  }}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-cv-accent px-3 py-1.5 text-xs font-bold text-cv-dark"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Prendre en charge
                </button>
              ) : (
                <span className="rounded-full bg-emerald-500/20 px-3 py-1 text-[11px] text-emerald-300">
                  Pris en charge
                </span>
              )}
            </div>
          ))}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Tickets */}
        <section className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Ticket className="h-4 w-4 text-cv-accent" />
            Tickets Support ({tickets.length})
          </div>
          <div className="mt-4 space-y-3">
            {tickets.length === 0 && <p className="text-xs text-cv-muted">Aucun ticket créé.</p>}
            {tickets.map((t) => (
              <div key={t.id} className="rounded-xl border border-cv-border bg-cv-dark p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-cv-accent">{t.reference}</span>
                  <span className="uppercase text-cv-muted">{t.priority}</span>
                </div>
                <div className="mt-1 font-semibold text-white">{t.subject}</div>
                <div className="mt-1 text-cv-muted">
                  {t.caller_name} · Contact : {t.contact_masked}
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Rendez-vous */}
        <section className="rounded-2xl border border-cv-border bg-cv-surface p-6">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Calendar className="h-4 w-4 text-cyan-400" />
            Rendez-vous Réservés ({appointments.length})
          </div>
          <div className="mt-4 space-y-3">
            {appointments.length === 0 && <p className="text-xs text-cv-muted">Aucun rendez-vous réservé.</p>}
            {appointments.map((a) => (
              <div key={a.id} className="rounded-xl border border-cv-border bg-cv-dark p-4 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-cyan-300">{a.confirmation_code}</span>
                  <span className="text-cv-muted">{a.department}</span>
                </div>
                <div className="mt-1 font-semibold text-white">{a.purpose}</div>
                <div className="mt-1 text-cv-muted">Créneau : {new Date(a.slot_time).toLocaleString("fr-FR")}</div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
