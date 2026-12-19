import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  AlertTriangle,
  Bell,
  CalendarClock,
  CalendarDays,
  Clock,
  RefreshCw,
  Search,
  Sparkles,
  UploadCloud,
  X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import { fetchUpcomingPredictions, generatePredictions } from '../api/predictions'
import { fetchUploads, formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'
import StatCard from '../components/StatCard'

const STATUS_META = {
  due_within_7_days: {
    label: 'Due in 7 Days',
    cls: 'bg-amber-50 text-amber-800 ring-1 ring-amber-200',
  },
  due_within_30_days: {
    label: 'Due in 30 Days',
    cls: 'bg-sky-50 text-sky-700 ring-1 ring-sky-200',
  },
  due_later: {
    label: 'Due Later',
    cls: 'bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200',
  },
  potentially_delayed: {
    label: 'Potentially Delayed',
    cls: 'bg-rose-50 text-rose-700 ring-1 ring-rose-200',
  },
  insufficient_evidence: {
    label: 'Insufficient History',
    cls: 'bg-slate-100 text-slate-600 ring-1 ring-slate-200',
  },
}

const AMOUNT_TYPE_META = {
  fixed: { label: 'Fixed', cls: 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200' },
  estimated: { label: 'Estimated', cls: 'bg-sky-50 text-sky-700 ring-1 ring-sky-200' },
  variable: { label: 'Variable', cls: 'bg-amber-50 text-amber-800 ring-1 ring-amber-200' },
  unavailable: { label: 'N/A', cls: 'bg-slate-100 text-slate-600 ring-1 ring-slate-200' },
}

function formatDueOffset(daysUntil) {
  if (daysUntil === null || daysUntil === undefined) return '—'
  if (daysUntil === 0) return 'Due today'
  if (daysUntil === 1) return 'In 1 day'
  if (daysUntil > 1) return `In ${daysUntil} days`
  const past = Math.abs(daysUntil)
  return `${past}d overdue`
}

export default function UpcomingPayments() {
  const [data, setData] = useState(null)
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [daysAhead, setDaysAhead] = useState(30)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [frequencyFilter, setFrequencyFilter] = useState('')
  const [includeInsufficient, setIncludeInsufficient] = useState(false)
  const [selectedItem, setSelectedItem] = useState(null)

  const [isLoading, setIsLoading] = useState(true)
  const [isGenerating, setIsGenerating] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const loadPredictions = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const [predRes, uploadsRes] = await Promise.all([
        fetchUpcomingPredictions({
          days_ahead: daysAhead,
          include_insufficient: includeInsufficient,
          upload_id: selectedUploadId || undefined,
          use_llm: false,
        }),
        fetchUploads().catch(() => []),
      ])
      setData(predRes)
      setUploads(Array.isArray(uploadsRes) ? uploadsRes : [])
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to load upcoming subscription predictions.')
      setErrorMsg(parsed.message)
      setData(null)
    } finally {
      setIsLoading(false)
    }
  }, [daysAhead, includeInsufficient, selectedUploadId])

  const handleGeneratePredictions = async () => {
    setIsGenerating(true)
    setErrorMsg('')
    try {
      const res = await generatePredictions({
        days_ahead: daysAhead,
        include_insufficient: includeInsufficient,
        upload_id: selectedUploadId || null,
        use_llm: true,
      })
      setData(res)
      toast.success(
        res.analysis_source === 'gemini_langgraph'
          ? 'LangGraph + Gemini payment forecast generated.'
          : 'Forecast generated (deterministic fallback).'
      )
    } catch (err) {
      const parsed = extractApiError(err, 'Prediction generation failed.')
      toast.error(parsed.message)
    } finally {
      setIsGenerating(false)
    }
  }

  useEffect(() => {
    loadPredictions()
  }, [loadPredictions])

  const filteredPredictions = useMemo(() => {
    const rows = Array.isArray(data?.predictions) ? data.predictions : []
    const q = search.trim().toLowerCase()
    return rows.filter((item) => {
      if (statusFilter && item.status !== statusFilter) return false
      if (frequencyFilter && item.frequency !== frequencyFilter) return false
      if (q && !item.merchant.toLowerCase().includes(q) && !item.category.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [data, search, statusFilter, frequencyFilter])

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardGridSkeleton count={4} />
        <TableSkeleton rows={6} />
      </div>
    )
  }

  const summary = data?.summary || {}

  return (
    <div className="space-y-6">
      {errorMsg ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          <div className="flex items-center gap-2.5">
            <AlertCircle className="h-5 w-5 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={loadPredictions}
            className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm font-bold text-slate-900">
                LangGraph Upcoming Payment Predictor
              </p>
              <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                {data?.model_name ? `${data.model_name} Ready` : 'LangGraph + Gemini'}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              Reference date: {data?.reference_date || 'Today'} ({data?.timezone || 'Asia/Kolkata'})
              {' · '}Click <strong>Generate Predictions</strong> for AI monthly &amp; yearly forecasts.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedUploadId}
              onChange={(e) => setSelectedUploadId(e.target.value)}
              aria-label="Filter predictions by statement slip"
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            >
              <option value="">
                All Slips Combined ({uploads.length} {uploads.length === 1 ? 'file' : 'files'})
              </option>
              {uploads.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.original_filename || 'Statement'} ({u.imported_rows} imported)
                </option>
              ))}
            </select>

            <select
              value={daysAhead}
              onChange={(e) => setDaysAhead(Number(e.target.value))}
              aria-label="Forecast horizon"
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            >
              <option value={7}>Next 7 Days</option>
              <option value={30}>Next 30 Days</option>
              <option value={90}>Next 90 Days</option>
              <option value={365}>Next 365 Days</option>
            </select>

            <button
              type="button"
              onClick={handleGeneratePredictions}
              disabled={isGenerating}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700 disabled:opacity-50"
            >
              <Sparkles className={`h-3.5 w-3.5 ${isGenerating ? 'animate-pulse' : ''}`} />
              <span>{isGenerating ? 'Generating...' : 'Generate Predictions'}</span>
            </button>

            <Link
              to="/notifications"
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B1528] px-3 py-2 text-xs font-semibold text-white hover:bg-[#13223d]"
            >
              <Bell className="h-3.5 w-3.5" />
              <span>Reminders</span>
            </Link>
          </div>
        </div>

        {data?.commitments_summary ? (
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs text-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold uppercase tracking-wider text-emerald-800">
                Upcoming Commitments Summary
              </p>
              <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                {data.analysis_source === 'gemini_langgraph'
                  ? 'LangGraph + Gemini'
                  : 'Deterministic Engine'}
              </span>
            </div>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-800">
              {data.commitments_summary}
            </p>
            {data.tools_used?.length ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">Tools executed:</span>
                {data.tools_used.map((toolName) => (
                  <span
                    key={toolName}
                    className="rounded-md bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200"
                  >
                    {toolName}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Due in 7 Days"
          value={formatMoney(summary.due_7_days_total ?? '0.00')}
          subtitle={`${summary.due_7_days_count ?? 0} upcoming payment(s)`}
          icon={Clock}
          tone="amber"
        />
        <StatCard
          title={`Due in ${daysAhead} Days`}
          value={formatMoney(summary.due_30_days_total ?? '0.00')}
          subtitle={`${summary.due_30_days_count ?? 0} total including 7-day`}
          icon={CalendarDays}
          tone="emerald"
        />
        <StatCard
          title="Monthly Estimate"
          value={formatMoney(summary.total_projected_monthly_outflow ?? '0.00')}
          subtitle={`Yearly: ${formatMoney(summary.total_projected_annual_outflow ?? '0.00')}/yr`}
          icon={CalendarClock}
          tone="navy"
        />
        <StatCard
          title="Potentially Delayed"
          value={formatMoney(summary.potentially_delayed_total ?? '0.00')}
          subtitle={`${summary.potentially_delayed_count ?? 0} pending confirmation`}
          icon={AlertTriangle}
          tone="rose"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search merchant or category..."
              aria-label="Search upcoming subscriptions"
              className="rounded-xl border border-slate-300 bg-white py-2 pr-3 pl-9 text-xs text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by due window"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700"
          >
            <option value="">All Due Windows</option>
            <option value="due_within_7_days">Due in 7 Days</option>
            <option value="due_within_30_days">Due in 30 Days</option>
            <option value="due_later">Due Later</option>
            <option value="potentially_delayed">Potentially Delayed</option>
          </select>

          <select
            value={frequencyFilter}
            onChange={(e) => setFrequencyFilter(e.target.value)}
            aria-label="Filter by cadence"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700"
          >
            <option value="">All Cadences</option>
            <option value="weekly">Weekly</option>
            <option value="biweekly">Biweekly</option>
            <option value="monthly">Monthly</option>
            <option value="quarterly">Quarterly</option>
            <option value="half_yearly">Half-Yearly</option>
            <option value="yearly">Yearly</option>
          </select>

          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700">
            <input
              type="checkbox"
              checked={includeInsufficient}
              onChange={(e) => setIncludeInsufficient(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
            <span>Include irregular merchants</span>
          </label>
        </div>

        <button
          type="button"
          onClick={loadPredictions}
          className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {!data?.predictions?.length ? (
        <EmptyState
          icon={CalendarClock}
          title="No upcoming subscriptions predicted yet"
          description="Upload a CSV or XLSX bank statement first so recurring billing cycles and upcoming renewal dates can be projected."
          action={
            <Link
              to="/upload"
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-700"
            >
              <UploadCloud className="h-4 w-4" />
              <span>Upload Statement</span>
            </Link>
          }
        />
      ) : filteredPredictions.length === 0 ? (
        <EmptyState
          icon={CalendarClock}
          title="No predictions matched your filters"
          description="Try clearing your search or status filter."
        />
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3.5">Merchant</th>
                  <th className="px-5 py-3.5">Cadence</th>
                  <th className="px-5 py-3.5">Expected Due Date</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5 text-right">Expected Amount</th>
                  <th className="px-5 py-3.5 text-right">Confidence</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredPredictions.map((item) => {
                  const statusMeta = STATUS_META[item.status] || STATUS_META.insufficient_evidence
                  const amtMeta = AMOUNT_TYPE_META[item.amount_type] || AMOUNT_TYPE_META.unavailable
                  return (
                    <tr
                      key={item.merchant}
                      onClick={() => setSelectedItem(item)}
                      className="cursor-pointer transition hover:bg-emerald-50/40"
                    >
                      <td className="px-5 py-3.5">
                        <p className="font-semibold text-slate-900">{item.merchant}</p>
                        <p className="text-xs text-slate-500">{item.category}</p>
                      </td>
                      <td className="px-5 py-3.5 capitalize text-slate-700">
                        {item.frequency.replace('_', ' ')}
                      </td>
                      <td className="px-5 py-3.5">
                        <p className="font-medium text-slate-900 tabular-nums">
                          {item.predicted_due_date || '—'}
                        </p>
                        <p className="text-xs text-slate-500">{formatDueOffset(item.days_until)}</p>
                      </td>
                      <td className="px-5 py-3.5">
                        <span className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${statusMeta.cls}`}>
                          {statusMeta.label}
                        </span>
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <p className="font-semibold text-slate-900 tabular-nums">
                          {formatMoney(item.expected_amount)}
                        </p>
                        <span className={`mt-0.5 inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold ${amtMeta.cls}`}>
                          {amtMeta.label}
                        </span>
                      </td>
                      <td className="px-5 py-3.5 text-right font-semibold text-slate-700 tabular-nums">
                        {item.confidence_score.toFixed(0)}/100
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedItem ? (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-slate-950/50 backdrop-blur-xs"
          onClick={() => setSelectedItem(null)}
        >
          <aside
            className="flex h-full w-full max-w-lg flex-col overflow-y-auto bg-white p-6 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b border-slate-200 pb-4">
              <div>
                <h3 className="text-lg font-bold text-slate-900">{selectedItem.merchant}</h3>
                <p className="text-xs text-slate-500">
                  {selectedItem.category} · {selectedItem.frequency.replace('_', ' ')}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedItem(null)}
                aria-label="Close prediction details"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="mt-5 space-y-5 text-sm">
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <p className="text-xs text-slate-500">Next Predicted Renewal</p>
                  <p className="mt-1 font-bold text-slate-900 tabular-nums">
                    {selectedItem.predicted_due_date || 'N/A'}
                  </p>
                  <p className="text-xs text-slate-500">{formatDueOffset(selectedItem.days_until)}</p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <p className="text-xs text-slate-500">Last Charge Date</p>
                  <p className="mt-1 font-bold text-slate-900 tabular-nums">
                    {selectedItem.last_payment_date || 'N/A'}
                  </p>
                  <p className="text-xs text-slate-500">
                    Confidence {selectedItem.confidence_score.toFixed(0)}/100
                  </p>
                </div>
                <div className="rounded-xl bg-emerald-50 p-3.5">
                  <p className="text-xs text-emerald-700">Expected Amount</p>
                  <p className="mt-1 font-bold text-emerald-800 tabular-nums">
                    {formatMoney(selectedItem.expected_amount)}
                  </p>
                </div>
                <div className="rounded-xl bg-slate-50 p-3.5">
                  <p className="text-xs text-slate-500">Observed Range</p>
                  <p className="mt-1 font-semibold text-slate-800 tabular-nums">
                    {formatMoney(selectedItem.expected_amount_min)} –{' '}
                    {formatMoney(selectedItem.expected_amount_max)}
                  </p>
                </div>
              </div>

              <div className="rounded-xl border border-slate-200 p-4">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    {selectedItem.explanation_source === 'gemini_langgraph'
                      ? 'AI Forecast Explanation'
                      : 'Cadence Reasoning'}
                  </p>
                  <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                    {selectedItem.explanation_source === 'gemini_langgraph'
                      ? 'LangGraph + Gemini'
                      : 'Deterministic'}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-700">
                  {selectedItem.explanation}
                </p>
                <p className="mt-2 text-xs text-slate-500">
                  Consistency: {(selectedItem.interval_consistency_ratio * 100).toFixed(0)}%
                  {selectedItem.average_interval_days
                    ? ` · Avg interval ${selectedItem.average_interval_days} days`
                    : ''}
                </p>
              </div>
            </div>
          </aside>
        </div>
      ) : null}
    </div>
  )
}
