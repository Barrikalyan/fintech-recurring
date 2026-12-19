import React from "react";

export default function ConfidenceMeter({ score = 0, showLabel = true }) {
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  const barColor =
    clamped >= 85
      ? "bg-emerald-400"
      : clamped >= 70
      ? "bg-sky-400"
      : clamped >= 45
      ? "bg-amber-400"
      : "bg-slate-500";

  return (
    <div className="flex items-center gap-2.5">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-slate-800">
        <div
          className={`h-full rounded-full transition-all duration-300 ${barColor}`}
          style={{ width: `${clamped}%` }}
        />
      </div>
      {showLabel && (
        <span className="text-xs font-medium text-slate-200 tabular-nums w-9">
          {clamped.toFixed(0)}%
        </span>
      )}
    </div>
  );
}
