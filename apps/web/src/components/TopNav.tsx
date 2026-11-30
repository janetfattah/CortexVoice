"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Activity, BookOpen, Headphones, LayoutDashboard, Settings, Ticket } from "lucide-react";

const NAV_ITEMS = [
  { href: "/call", label: "Studio Vocal", icon: Headphones },
  { href: "/dashboard", label: "KPIs Live", icon: LayoutDashboard },
  { href: "/dashboard/knowledge", label: "Base RAG", icon: BookOpen },
  { href: "/dashboard/actions", label: "Tickets & HITL", icon: Ticket },
  { href: "/dashboard/settings", label: "Persona", icon: Settings },
];

export function TopNav() {
  const pathname = usePathname();
  return (
    <header className="sticky top-0 z-30 border-b border-cv-border bg-cv-dark/95 backdrop-blur">
      <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-3.5">
        <Link href="/" className="flex items-center gap-3">
          <span className="inline-flex h-8 w-8 items-center justify-center rounded bg-cv-accent font-black text-cv-dark">
            CV
          </span>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">
              CortexVoice <span className="text-cv-accent">AI</span>
            </div>
            <div className="text-[11px] text-cv-muted">Real-Time Voice Platform</div>
          </div>
        </Link>

        <nav className="flex items-center gap-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  active
                    ? "bg-cv-accent text-cv-dark font-semibold"
                    : "text-cv-muted hover:bg-cv-surface hover:text-white"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="hidden items-center gap-2 rounded-full border border-cv-border bg-cv-surface px-3 py-1 text-[11px] text-cv-muted md:flex">
          <Activity className="h-3.5 w-3.5 text-emerald-400" />
          <span>Full-Duplex 16 kHz</span>
        </div>
      </div>
    </header>
  );
}
