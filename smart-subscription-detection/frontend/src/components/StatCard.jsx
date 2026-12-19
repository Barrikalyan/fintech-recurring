import React from "react";

const ACCENT_MAP = {
  sky: {
    iconBg: "bg-sky-500/10 border-sky-500/20 text-sky-400",
    glow: "from-sky-500/10",
  },
  indigo: {
    iconBg: "bg-indigo-500/10 border-indigo-500/20 text-indigo-400",
    glow: "from-indigo-500/10",
  },
  emerald: {
    iconBg: "bg-emerald-500/10 border-emerald-500/20 text-emerald-400",
    glow: "from-emerald-500/10",
  },
  amber: {
    iconBg: "bg-amber-500/10 border-amber-500/20 text-amber-400",
    glow: "from-amber-500/10",
  },
  rose: {
    iconBg: "bg-rose-500/10 border-rose-500/20 text-rose-400",
    glow: "from-rose-500/10",
  },
};

export default function StatCard({ title, value, subtitle, icon: Icon, accent = "sky" }) {
  const styles = ACCENT_MAP[accent] || ACCENT_MAP.sky;

  return (
    <div className="fintech-card fintech-card-hover relative overflow-hidden rounded-2xl p-5">
      <div
        className={`pointer-events-none absolute -right-6 -top-6 h-24 w-24 rounded-full bg-gradient-to-br ${styles.glow} to-transparent blur-2xl`}
      />
      <div className="relative flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{title}</p>
          <p className="mt-2 truncate text-2xl font-bold tracking-tight text-white tabular-nums">
            {value}
          </p>
          {subtitle && (
            <p className="mt-1.5 text-xs text-slate-400 truncate" title={subtitle}>
              {subtitle}
            </p>
          )}
        </div>
        {Icon && (
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${styles.iconBg}`}
          >
            <Icon className="h-5 w-5" />
          </div>
        )}
      </div>
    </div>
  );
}
