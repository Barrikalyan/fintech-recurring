import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  CopyCheck,
  Download,
  ExternalLink,
  FileText,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  TrendingUp,
  UploadCloud,
  Wrench,
  X,
} from 'lucide-react'
import {
  exportAnomalyReport,
  fetchAnomalies,
  investigateAnomaly,
} from '../api/anomalies'
import { extractApiError } from '../api/client'
import { fetchUploads, formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'
import StatCard from '../components/StatCard'

const SEVERITY_BADGE = {
  High: 'bg-rose-100 text-rose-800 ring-1 ring-rose-200',
  Medium: 'bg-amber-100 text-amber-800 ring-1 ring-amber-200',
  Low: 'bg-slate-100 text-slate-700 ring-1 ring-slate-200',
}

const CATEGORY_BADGE = {
  'Price Increase': 'bg-rose-50 text-rose-700 ring-1 ring-rose-200',
  'Potential Anomaly': 'bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200',
  'Possible Duplicate': 'bg-amber-50 text-amber-800 ring-1 ring-amber-200',
}

function sourceLabel(analysisSource) {
  if (!analysisSource) return 'AI Investigation'
  const lower = String(analysisSource).toLowerCase()
  if (lower.includes('gemini_langgraph')) return 'LangGraph + Tavily + Gemini'
  if (lower.includes('gemini')) return 'LangGraph + Gemini'
  if (lower.includes('fallback') || lower.includes('deterministic')) return 'Deterministic Fallback'
  return analysisSource
}

export default function AnomalyDetection() {
  const [data, setData] = useState(null)
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [typeFilter, setTypeFilter] = useState('ALL')
  const [severityFilter, setSeverityFilter] = useState('ALL')
  const [search, setSearch] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')
  const [exportingFormat, setExportingFormat] = useState(null)
  const [exportError, setExportError] = useState('')

  const [activeAlert, setActiveAlert] = useState(null)
  const [investigation, setInvestigation] = useState(null)
  const [isInvestigating, setIsInvestigating] = useState(false)
  const [investigateError, setInvestigateError] = useState('')

  const loadAnomalies = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const [anomRes, uploadsRes] = await Promise.all([
        fetchAnomalies({ upload_id: selectedUploadId || undefined }),
        fetchUploads().catch(() => []),
      ])
      setData(anomRes)
      setUploads(Array.isArray(uploadsRes) ? uploadsRes : [])
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to load anomaly detection findings.')
      setErrorMsg(parsed.message)
      setData(null)
    } finally {
      setIsLoading(false)
    }
  }, [selectedUploadId])

  useEffect(() => {
    loadAnomalies()
  }, [loadAnomalies])

  useEffect(() => {
    if (!activeAlert) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setActiveAlert(null)
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [activeAlert])

  const handleExport = useCallback(
    async (format) => {
      setExportingFormat(format)
      setExportError('')
      try {
        await exportAnomalyReport(format, selectedUploadId || null)
      } catch (err) {
        const parsed = extractApiError(err, `Failed to export ${format.toUpperCase()} report.`)
        setExportError(parsed.message)
      } finally {
        setExportingFormat(null)
      }
    },
    [selectedUploadId]
  )

  const handleInvestigate = useCallback(async (alertItem) => {
    setActiveAlert(alertItem)
    setInvestigation(null)
    setInvestigateError('')
    setIsInvestigating(true)
    try {
      const payload = {
        merchant: alertItem.merchant || 'Unknown',
        category: alertItem.category || 'Potential Anomaly',
        severity: alertItem.severity || 'Low',
        transaction_date: alertItem.transaction_date || null,
        previous_amount:
          alertItem.previous_amount !== null && alertItem.previous_amount !== undefined
            ? Number(alertItem.previous_amount)
            : null,
        current_amount:
          alertItem.current_amount !== null && alertItem.current_amount !== undefined
            ? Number(alertItem.current_amount)
            : null,
        percentage_change:
          alertItem.percentage_change !== null && alertItem.percentage_change !== undefined
            ? Number(alertItem.percentage_change)
            : null,
        reason: alertItem.reason || null,
        suggested_action: alertItem.suggested_action || null,
      }
      const res = await investigateAnomaly(payload)
      setInvestigation(res)
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to run AI investigation for this alert.')
      setInvestigateError(parsed.message)
    } finally {
      setIsInvestigating(false)
    }
  }, [])

  const combinedAlerts = useMemo(() => {
    if (!data) return []
    const list = [
      ...(data.price_increases || []),
      ...(data.anomalies || []),
      ...(data.duplicate_payments || []),
    ]
    const q = search.trim().toLowerCase()
    return list
      .filter((item) => {
        if (typeFilter !== 'ALL' && item.category !== typeFilter) return false
        if (severityFilter !== 'ALL' && item.severity !== severityFilter) return false
        if (
          q &&
          !String(item.merchant || '').toLowerCase().includes(q) &&
          !String(item.reason || '').toLowerCase().includes(q)
        ) {
          return false
        }
        return true
      })
      .sort((a, b) => {
        const rank = { High: 3, Medium: 2, Low: 1 }
        const diff = (rank[b.severity] || 0) - (rank[a.severity] || 0)
        if (diff !== 0) return diff
        return String(b.transaction_date || '').localeCompare(String(a.transaction_date || ''))
      })
  }, [data, typeFilter, severityFilter, search])

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardGridSkeleton count={4} />
        <TableSkeleton rows={5} />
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
            onClick={loadAnomalies}
            className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Module 3 · Price Increase &amp; Anomaly Detection
          </p>
          <p className="text-xs text-slate-500">
            Isolation Forest ML anomaly scoring, subscription price hikes, and possible duplicate payments across{' '}
            {data?.total_transactions_analyzed ?? 0} debit transactions.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedUploadId}
            onChange={(e) => setSelectedUploadId(e.target.value)}
            aria-label="Filter anomalies by statement slip"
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
          <button
            type="button"
            onClick={() => handleExport('csv')}
            disabled={exportingFormat !== null || (data?.total_transactions_analyzed ?? 0) === 0}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === 'csv' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>Export CSV</span>
          </button>
          <button
            type="button"
            onClick={() => handleExport('pdf')}
            disabled={exportingFormat !== null || (data?.total_transactions_analyzed ?? 0) === 0}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {exportingFormat === 'pdf' ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <FileText className="h-3.5 w-3.5" />
            )}
            <span>Export PDF</span>
          </button>
          <button
            type="button"
            onClick={loadAnomalies}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Re-scan</span>
          </button>
        </div>
      </div>

      {exportError ? (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-medium text-rose-800"
        >
          <span>{exportError}</span>
          <button
            type="button"
            onClick={() => setExportError('')}
            className="rounded-lg p-1 hover:bg-rose-100"
            aria-label="Dismiss export error"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Alerts"
          value={(summary.total_alerts ?? 0).toLocaleString('en-IN')}
          subtitle={`${summary.high_severity ?? 0} High · ${summary.medium_severity ?? 0} Medium`}
          icon={ShieldAlert}
          tone="navy"
        />
        <StatCard
          title="Price Increases"
          value={(summary.price_increases ?? 0).toLocaleString('en-IN')}
          subtitle="Recurring step-ups detected"
          icon={TrendingUp}
          tone="rose"
        />
        <StatCard
          title="ML Anomalies"
          value={(summary.anomalies ?? 0).toLocaleString('en-IN')}
          subtitle="Isolation Forest outliers"
          icon={AlertTriangle}
          tone="amber"
        />
        <StatCard
          title="Possible Duplicates"
          value={(summary.duplicate_payments ?? 0).toLocaleString('en-IN')}
          subtitle="Same merchant, amount & window"
          icon={CopyCheck}
          tone="emerald"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center gap-2">
          {['ALL', 'Price Increase', 'Potential Anomaly', 'Possible Duplicate'].map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setTypeFilter(tab)}
              className={`rounded-xl px-3 py-1.5 text-xs font-semibold transition ${
                typeFilter === tab
                  ? 'bg-[#0B1528] text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {tab === 'ALL' ? 'All Findings' : tab}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search merchant..."
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-emerald-500 focus:outline-none"
          />
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            aria-label="Filter by severity"
            className="rounded-xl border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700"
          >
            <option value="ALL">All Severities</option>
            <option value="High">High</option>
            <option value="Medium">Medium</option>
            <option value="Low">Low</option>
          </select>
        </div>
      </div>

      {data?.disclaimer ? (
        <p className="text-xs text-slate-500">{data.disclaimer}</p>
      ) : null}

      {(data?.total_transactions_analyzed ?? 0) === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No transactions available for anomaly scanning"
          description="Upload a CSV or XLSX bank statement first so the Isolation Forest detector and price-hike engine can analyze your debits."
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
      ) : combinedAlerts.length === 0 ? (
        <EmptyState
          icon={ShieldAlert}
          title="No matching anomaly alerts"
          description="Try clearing your category or severity filter to view all findings."
        />
      ) : (
        <div className="space-y-3">
          {combinedAlerts.slice(0, 60).map((item, idx) => (
            <div
              key={`${item.category}-${item.merchant}-${item.transaction_date}-${idx}`}
              className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-2"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold text-slate-900">{item.merchant}</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        CATEGORY_BADGE[item.category] || 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {item.category}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                        SEVERITY_BADGE[item.severity] || SEVERITY_BADGE.Low
                      }`}
                    >
                      {item.severity} Severity
                    </span>
                    {item.anomaly_score !== null && item.anomaly_score !== undefined ? (
                      <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[10px] font-semibold text-slate-600">
                        Score: {Number(item.anomaly_score).toFixed(2)}
                      </span>
                    ) : null}
                  </div>
                  <p className="text-xs text-slate-500 tabular-nums">
                    Date: {item.transaction_date}
                    {item.metadata?.detection_method
                      ? ` · Method: ${item.metadata.detection_method.replace('_', ' ')}`
                      : ''}
                  </p>
                </div>

                <div className="text-right tabular-nums">
                  <p className="text-sm font-bold text-slate-900">
                    {formatMoney(item.current_amount)}
                  </p>
                  {item.percentage_change !== null && item.percentage_change !== undefined ? (
                    <p className="text-xs font-semibold text-rose-600">
                      {item.previous_amount ? `${formatMoney(item.previous_amount)} → ` : ''}
                      +{Number(item.percentage_change).toFixed(1)}%
                    </p>
                  ) : null}
                </div>
              </div>

              <p className="text-xs leading-relaxed text-slate-700">{item.reason}</p>
              {item.suggested_action ? (
                <p className="rounded-xl bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
                  <span className="font-semibold text-slate-800">Suggested action:</span>{' '}
                  {item.suggested_action}
                </p>
              ) : null}

              <div className="flex items-center justify-end pt-1">
                <button
                  type="button"
                  onClick={() => handleInvestigate(item)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-200 transition hover:bg-indigo-100"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>Investigate with AI (Tavily)</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeAlert ? (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
          onClick={() => setActiveAlert(null)}
          role="dialog"
          aria-modal="true"
          aria-label={`AI investigation for ${activeAlert.merchant}`}
        >
          <div
            className="flex h-full w-full max-w-lg flex-col overflow-hidden bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-bold text-slate-900">{activeAlert.merchant}</h2>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      CATEGORY_BADGE[activeAlert.category] || 'bg-slate-100 text-slate-700'
                    }`}
                  >
                    {activeAlert.category}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      SEVERITY_BADGE[activeAlert.severity] || SEVERITY_BADGE.Low
                    }`}
                  >
                    {activeAlert.severity}
                  </span>
                </div>
                <p className="text-xs text-slate-500 tabular-nums">
                  {activeAlert.transaction_date || 'N/A'} ·{' '}
                  {formatMoney(activeAlert.current_amount)}
                  {activeAlert.previous_amount
                    ? ` (prev ${formatMoney(activeAlert.previous_amount)})`
                    : ''}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setActiveAlert(null)}
                aria-label="Close investigation drawer"
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto px-5 py-4 space-y-5">
              {isInvestigating ? (
                <div className="flex flex-col items-center justify-center gap-3 py-16 text-center">
                  <Loader2 className="h-7 w-7 animate-spin text-indigo-600" />
                  <p className="text-sm font-semibold text-slate-800">
                    Running LangGraph investigation...
                  </p>
                  <p className="max-w-xs text-xs text-slate-500">
                    Checking your historical Neon charges and querying public pricing notices via Tavily + Gemini.
                  </p>
                </div>
              ) : investigateError ? (
                <div className="space-y-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
                  <div className="flex items-start gap-2">
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{investigateError}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleInvestigate(activeAlert)}
                    className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
                  >
                    Retry Investigation
                  </button>
                </div>
              ) : investigation ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                        String(investigation.analysis_source || '').includes('gemini')
                          ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                          : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                      }`}
                    >
                      <Sparkles className="h-3 w-3" />
                      {sourceLabel(investigation.analysis_source)}
                    </span>
                    {(investigation.tools_used || []).map((toolName) => (
                      <span
                        key={toolName}
                        className="inline-flex items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-700"
                      >
                        <Wrench className="h-2.5 w-2.5" />
                        {toolName}
                      </span>
                    ))}
                  </div>

                  {investigation.history ? (
                    <div className="rounded-2xl border border-slate-200 bg-slate-50/70 p-4 space-y-2.5">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                        Historical Charge Evidence
                      </p>
                      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                        <div className="rounded-xl bg-white p-2.5 ring-1 ring-slate-200">
                          <p className="text-[10px] text-slate-500">Charges</p>
                          <p className="text-sm font-bold text-slate-900 tabular-nums">
                            {investigation.history.charge_count ?? 0}
                          </p>
                        </div>
                        <div className="rounded-xl bg-white p-2.5 ring-1 ring-slate-200">
                          <p className="text-[10px] text-slate-500">Min</p>
                          <p className="text-sm font-bold text-slate-900 tabular-nums">
                            {investigation.history.min_amount_inr != null
                              ? formatMoney(investigation.history.min_amount_inr)
                              : '—'}
                          </p>
                        </div>
                        <div className="rounded-xl bg-white p-2.5 ring-1 ring-slate-200">
                          <p className="text-[10px] text-slate-500">Median</p>
                          <p className="text-sm font-bold text-slate-900 tabular-nums">
                            {investigation.history.median_amount_inr != null
                              ? formatMoney(investigation.history.median_amount_inr)
                              : '—'}
                          </p>
                        </div>
                        <div className="rounded-xl bg-white p-2.5 ring-1 ring-slate-200">
                          <p className="text-[10px] text-slate-500">Max</p>
                          <p className="text-sm font-bold text-slate-900 tabular-nums">
                            {investigation.history.max_amount_inr != null
                              ? formatMoney(investigation.history.max_amount_inr)
                              : '—'}
                          </p>
                        </div>
                      </div>
                    </div>
                  ) : null}

                  <div className="space-y-1.5">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                      Summary
                    </h3>
                    <p className="text-sm leading-relaxed text-slate-800">{investigation.summary}</p>
                  </div>

                  {investigation.pricing_context ? (
                    <div className="space-y-1.5">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                        Public Pricing Context
                      </h3>
                      <p className="text-xs leading-relaxed text-slate-700">
                        {investigation.pricing_context}
                      </p>
                    </div>
                  ) : null}

                  {Array.isArray(investigation.evidence_points) &&
                  investigation.evidence_points.length > 0 ? (
                    <div className="space-y-1.5">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                        Evidence Points
                      </h3>
                      <ul className="space-y-1.5">
                        {investigation.evidence_points.map((pt, i) => (
                          <li key={i} className="flex items-start gap-2 text-xs text-slate-700">
                            <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                            <span>{pt}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {investigation.recommended_action ? (
                    <div className="rounded-2xl border border-indigo-200 bg-indigo-50/70 p-4 space-y-1">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-indigo-800">
                        Recommended Action
                      </h3>
                      <p className="text-xs leading-relaxed text-indigo-950">
                        {investigation.recommended_action}
                      </p>
                    </div>
                  ) : null}

                  {Array.isArray(investigation.sources) && investigation.sources.length > 0 ? (
                    <div className="space-y-2">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                        Tavily Public Sources ({investigation.sources.length})
                      </h3>
                      <div className="space-y-2">
                        {investigation.sources.map((src, i) => (
                          <a
                            key={`${src.url}-${i}`}
                            href={src.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="block rounded-xl border border-slate-200 bg-white p-3 transition hover:border-indigo-300 hover:bg-indigo-50/40"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <p className="text-xs font-semibold text-indigo-700">
                                {src.title || src.url}
                              </p>
                              <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                            </div>
                            {src.snippet ? (
                              <p className="mt-1 text-[11px] leading-relaxed text-slate-600 line-clamp-3">
                                {src.snippet}
                              </p>
                            ) : null}
                          </a>
                        ))}
                      </div>
                    </div>
                  ) : (
                    <p className="rounded-xl bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
                      No external public pricing URLs were returned for this merchant (Tavily web search is restricted to recognized public subscription providers).
                    </p>
                  )}
                </>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
