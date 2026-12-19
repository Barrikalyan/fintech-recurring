export default function StatCard({ title, value, subtitle, icon: Icon, tone = 'emerald' }) {
  const toneStyles = {
    emerald: 'bg-emerald-50 text-emerald-600 ring-emerald-100',
    navy: 'bg-slate-100 text-slate-800 ring-slate-200',
    rose: 'bg-rose-50 text-rose-600 ring-rose-100',
    amber: 'bg-amber-50 text-amber-600 ring-amber-100',
  }

  return (
    <div className="rounded-2xl border border-slate-200/80 bg-white p-5 shadow-xs transition-all duration-200 hover:border-slate-300 hover:shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">{title}</p>
          <p className="mt-2 truncate text-2xl font-bold tracking-tight text-slate-900 tabular-nums">
            {value}
          </p>
          {subtitle ? <p className="mt-1.5 text-xs text-slate-500">{subtitle}</p> : null}
        </div>
        {Icon ? (
          <div className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ring-1 ${toneStyles[tone] || toneStyles.emerald}`}>
            <Icon className="h-5 w-5" />
          </div>
        ) : null}
      </div>
    </div>
  )
}
