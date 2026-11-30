"use client";

import { useEffect, useState } from "react";
import { Save } from "lucide-react";
import { apiClient, PersonaSettings } from "@/lib/api-client";

export default function PersonaSettingsPage() {
  const [form, setForm] = useState<PersonaSettings | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    void apiClient.getPersona().then(setForm).catch(() => {});
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form) return;
    const updated = await apiClient.updatePersona(form);
    setForm(updated);
    setSaved(true);
    setTimeout(() => setSaved(false), 3000);
  };

  if (!form) {
    return <p className="text-xs text-cv-muted">Chargement de la configuration persona…</p>;
  }

  return (
    <form onSubmit={handleSave} className="max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Configuration Persona & Voix Multi-Cas</h1>
        <p className="text-xs text-cv-muted">
          Adapte CortexVoice à chaud à tout service ou cas d&apos;usage client sans redéploiement
        </p>
      </div>

      <div className="space-y-4 rounded-2xl border border-cv-border bg-cv-surface p-6 text-xs">
        <div className="grid gap-4 md:grid-cols-2">
          <label className="block space-y-1.5">
            <span className="text-cv-muted">Nom de l&apos;assistant</span>
            <input
              value={form.assistant_name}
              onChange={(e) => setForm({ ...form, assistant_name: e.target.value })}
              className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 text-white"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-cv-muted">Organisation</span>
            <input
              value={form.organization_name}
              onChange={(e) => setForm({ ...form, organization_name: e.target.value })}
              className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 text-white"
            />
          </label>
        </div>

        <label className="block space-y-1.5">
          <span className="text-cv-muted">Message d&apos;accueil (FR)</span>
          <textarea
            rows={2}
            value={form.greeting_fr}
            onChange={(e) => setForm({ ...form, greeting_fr: e.target.value })}
            className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 text-white"
          />
        </label>

        <div className="grid gap-4 md:grid-cols-3">
          <label className="block space-y-1.5">
            <span className="text-cv-muted">Voix TTS FR</span>
            <input
              value={form.voice_fr}
              onChange={(e) => setForm({ ...form, voice_fr: e.target.value })}
              className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 font-mono text-[11px] text-white"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-cv-muted">Voix TTS EN</span>
            <input
              value={form.voice_en}
              onChange={(e) => setForm({ ...form, voice_en: e.target.value })}
              className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 font-mono text-[11px] text-white"
            />
          </label>
          <label className="block space-y-1.5">
            <span className="text-cv-muted">Voix TTS AR</span>
            <input
              value={form.voice_ar}
              onChange={(e) => setForm({ ...form, voice_ar: e.target.value })}
              className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 font-mono text-[11px] text-white"
            />
          </label>
        </div>

        <label className="block space-y-1.5">
          <span className="text-cv-muted">Consignes métier complémentaires (injectées au prompt Voice-First)</span>
          <textarea
            rows={3}
            value={form.system_instructions_extra}
            onChange={(e) => setForm({ ...form, system_instructions_extra: e.target.value })}
            placeholder="Ex: Toujours rappeler l'adresse du siège pour les rendez-vous en présentiel."
            className="w-full rounded-xl border border-cv-border bg-cv-dark px-3 py-2 text-white"
          />
        </label>

        <div className="flex items-center gap-4 pt-2">
          <button
            type="submit"
            className="inline-flex items-center gap-2 rounded-xl bg-cv-accent px-5 py-2.5 text-xs font-bold text-cv-dark"
          >
            <Save className="h-4 w-4" />
            Enregistrer la configuration
          </button>
          {saved && <span className="text-emerald-400">Configuration sauvegardée !</span>}
        </div>
      </div>
    </form>
  );
}
