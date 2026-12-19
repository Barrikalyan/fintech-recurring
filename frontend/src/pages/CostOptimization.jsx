import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  CheckCircle2,
  Layers,
  PiggyBank,
  Pin,
  RefreshCw,
  Sparkles,
  Target,
  UploadCloud,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import {
  fetchOptimizationPreferences,
  fetchOptimizationReport,
  runOptimizationAnalysis,
  saveOptimizationPreferences,
} from '../api/optimization'
import { fetchSubscriptions } from '../api/subscriptions'
import { fetchUploads, formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'
import StatCard from '../components/StatCard'

const USAGE_OPTIONS = [
  { value: 'unknown', label: 'Not Set' },
  { value: 'frequent', label: 'Frequent' },
  { value: 'occasional', label: 'Occasional' },
  { value: 'rarely', label: 'Rarely' },
  { value: 'unused', label: 'Unused' },
]

const PRIORITY_OPTIONS = [
  { value: '', label: 'Default' },
  { value: 'essential', label: 'Essential' },
  { value: 'nice_to_have', label: 'Nice to Have' },
  { value: 'low_priority', label: 'Low Priority' },
]

export default function CostOptimization() {
  const [report, setReport] = useState(null)
  const [recurringSubs, setRecurringSubs] = useState([])
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [targetBudget, setTargetBudget] = useState('')
  const [goal, setGoal] = useState('balanced')
  const [prefMap, setPrefMap] = useState({})

  const [isLoading, setIsLoading] = useState(true)
  const [isAnalyzing, setIsAnalyzing] = useState(false)
  const [isSavingPrefs, setIsSavingPrefs] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const loadAll = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    const activeUpload = selectedUploadId || null
    try {
      const [optRes, subsRes, prefsRes, uploadsRes] = await Promise.all([
        fetchOptimizationReport(false, activeUpload),
        fetchSubscriptions({ include_non_recurring: false, upload_id: activeUpload || undefined }),
        fetchOptimizationPreferences(),
        fetchUploads().catch(() => []),
      ])
      setReport(optRes)
      setRecurringSubs(Array.isArray(subsRes?.subscriptions) ? subsRes.subscriptions : [])
      setUploads(Array.isArray(uploadsRes) ? uploadsRes : [])
      setTargetBudget(prefsRes?.target_monthly_budget ?? '')
      setGoal(prefsRes?.goal || 'balanced')

      const nextMap = {}
      for (const item of prefsRes?.subscriptions || []) {
        nextMap[item.merchant.toUpperCase()] = {
          merchant: item.merchant.toUpperCase(),
          usage_level: item.usage_level || 'unknown',
          priority: item.priority || '',
          keep: Boolean(item.keep),
        }
      }
      setPrefMap(nextMap)
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to load cost optimization analysis.')
      setErrorMsg(parsed.message)
    } finally {
      setIsLoading(false)
    }
  }, [selectedUploadId])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const getSubPref = (merchant) => {
    const key = merchant.toUpperCase()
    return (
      prefMap[key] || {
        merchant: key,
        usage_level: 'unknown',
        priority: '',
        keep: false,
      }
    )
  }

  const buildPrefPayload = (nextMap = prefMap, nextBudget = targetBudget, nextGoal = goal) => ({
    target_monthly_budget: nextBudget !== '' && nextBudget !== null ? String(nextBudget) : null,
    goal: nextGoal,
    subscriptions: Object.values(nextMap).map((p) => ({
      merchant: p.merchant,
      usage_level: p.usage_level || 'unknown',
      priority: p.priority || null,
      keep: Boolean(p.keep),
    })),
  })

  const handlePrefChange = async (merchant, patch) => {
    const key = merchant.toUpperCase()
    const updatedItem = { ...getSubPref(key), ...patch, merchant: key }
    const nextMap = { ...prefMap, [key]: updatedItem }
    setPrefMap(nextMap)

    setIsSavingPrefs(true)
    try {
      await saveOptimizationPreferences(buildPrefPayload(nextMap))
      const refreshed = await runOptimizationAnalysis({
        use_llm: false,
        upload_id: selectedUploadId || null,
      })
      setReport(refreshed)
    } catch (err) {
      const parsed = extractApiError(err, 'Failed to save preference.')
      toast.error(parsed.message)
    } finally {
      setIsSavingPrefs(false)
    }
  }

  const handleSaveBudgetAndRunAgent = async (useLlm = true) => {
    setIsAnalyzing(true)
    try {
      await saveOptimizationPreferences(buildPrefPayload())
      const nextReport = await runOptimizationAnalysis({
        use_llm: useLlm,
        upload_id: selectedUploadId || null,
      })
      setReport(nextReport)
      toast.success(
        nextReport.analysis_source === 'gemini_langgraph'
          ? 'AI Agent 3 (Gemini + LangGraph) analysis updated.'
          : 'Cost optimization analysis updated.'
      )
    } catch (err) {
      const parsed = extractApiError(err, 'Cost optimization scan failed.')
      toast.error(parsed.message)
    } finally {
      setIsAnalyzing(false)
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardGridSkeleton count={4} />
        <TableSkeleton rows={5} />
      </div>
    )
  }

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
            onClick={loadAll}
            className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Optimization Scope
          </p>
          <p className="text-xs text-slate-500">
            {selectedUploadId
              ? 'Optimizing recurring subscriptions from the selected statement slip only.'
              : 'Analyzing all uploaded statements combined (recommended to catch multi-month cycles and cross-account overlaps).'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedUploadId}
            onChange={(e) => setSelectedUploadId(e.target.value)}
            aria-label="Select statement slip scope for cost optimization"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          >
            <option value="">
              All Slips Combined ({uploads.length} {uploads.length === 1 ? 'file' : 'files'}) — Recommended
            </option>
            {uploads.map((u) => (
              <option key={u.id} value={u.id}>
                {u.original_filename || 'Statement'} ({u.imported_rows} imported)
              </option>
            ))}
          </select>
          {selectedUploadId ? (
            <button
              type="button"
              onClick={() => setSelectedUploadId('')}
              className="rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
            >
              Show Combined
            </button>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Current Monthly Spend"
          value={formatMoney(report?.current_monthly_recurring_spend ?? '0.00')}
          subtitle={`${report?.total_recurring_subscriptions ?? 0} recurring subscriptions`}
          icon={Layers}
          tone="navy"
        />
        <StatCard
          title="Est. Monthly Savings"
          value={formatMoney(report?.estimated_monthly_savings ?? '0.00')}
          subtitle={`${formatMoney(report?.estimated_annual_savings ?? '0.00')} / year potential`}
          icon={PiggyBank}
          tone="emerald"
        />
        <StatCard
          title="Overlapping Groups"
          value={String(report?.overlapping_groups?.length ?? 0)}
          subtitle="Same-category or bundle overlaps"
          icon={Sparkles}
          tone="amber"
        />
        <StatCard
          title="Target Monthly Budget"
          value={
            report?.target_monthly_budget != null
              ? formatMoney(report.target_monthly_budget)
              : 'Optional'
          }
          subtitle={
            report?.budget_gap_monthly != null
              ? Number.parseFloat(report.budget_gap_monthly) > 0
                ? `${formatMoney(report.budget_gap_monthly)} over target`
                : 'Within target budget'
              : 'Set an optional cap below'
          }
          icon={Target}
          tone="rose"
        />
      </div>

      {/* Optional Preferences & AI Scan Bar */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <div>
              <label htmlFor="opt-budget" className="block text-xs font-semibold text-slate-600">
                Optional Target Monthly Budget (₹)
              </label>
              <input
                id="opt-budget"
                type="number"
                min="0"
                step="10"
                value={targetBudget}
                onChange={(e) => setTargetBudget(e.target.value)}
                placeholder="e.g. 1500"
                className="mt-1.5 w-44 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              />
            </div>

            <div>
              <label htmlFor="opt-goal" className="block text-xs font-semibold text-slate-600">
                Optimization Preference (Optional)
              </label>
              <select
                id="opt-goal"
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                className="mt-1.5 rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              >
                <option value="balanced">Balanced (Default)</option>
                <option value="aggressive">Aggressive Savings</option>
                <option value="conservative">Conservative (Overlaps Only)</option>
              </select>
            </div>
          </div>

          <button
            type="button"
            onClick={() => handleSaveBudgetAndRunAgent(true)}
            disabled={isAnalyzing || isSavingPrefs}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-emerald-700 disabled:opacity-50"
          >
            <Sparkles className={`h-4 w-4 ${isAnalyzing ? 'animate-pulse' : ''}`} />
            <span>{isAnalyzing ? 'Running AI Agent 3...' : 'Run AI Optimization (Gemini)'}</span>
          </button>
        </div>

        {report?.summary_headline ? (
          <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-sm text-slate-800">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-semibold text-slate-900">{report.summary_headline}</p>
              <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-emerald-200">
                {report.analysis_source === 'gemini_langgraph'
                  ? 'LangGraph + Gemini'
                  : 'Deterministic Engine'}
              </span>
            </div>
            {report.budget_advice ? (
              <p className="mt-1.5 text-xs text-slate-700">{report.budget_advice}</p>
            ) : null}
            {report.tools_used?.length ? (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-500">Tools executed:</span>
                {report.tools_used.map((toolName) => (
                  <span
                    key={toolName}
                    className="rounded-md bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-200"
                  >
                    {toolName}
                  </span>
                ))}
              </div>
            ) : null}
            <p className="mt-2 text-[11px] text-slate-500">{report.disclaimer}</p>
          </div>
        ) : null}
      </section>

      {recurringSubs.length === 0 ? (
        <EmptyState
          icon={PiggyBank}
          title="No recurring subscriptions to optimize yet"
          description="Upload a bank or card statement first so Module 3 detects your recurring subscriptions and AI Agent 3 can uncover overlaps and savings."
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
      ) : (
        <>
          {/* Overlapping Subscriptions */}
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Potentially Overlapping Subscriptions
              </h2>
              <p className="text-xs text-slate-500">
                Services sharing a category or bundled functionality
              </p>
            </div>

            {!report?.overlapping_groups?.length ? (
              <p className="text-sm text-slate-500">
                No overlapping discretionary categories detected.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                {report.overlapping_groups.map((grp, idx) => (
                  <div
                    key={`${grp.category}-${idx}`}
                    className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 space-y-3"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-bold text-slate-900">{grp.category}</span>
                      <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 tabular-nums">
                        Save up to {formatMoney(grp.estimated_monthly_savings)}/mo
                      </span>
                    </div>
                    <p className="text-xs text-slate-700">{grp.explanation}</p>
                    <div className="space-y-1.5">
                      {grp.subscriptions.map((s) => (
                        <div
                          key={s.merchant}
                          className="flex items-center justify-between rounded-lg bg-white px-3 py-2 text-xs border border-slate-200/80"
                        >
                          <span className="font-semibold text-slate-800">
                            {s.merchant}
                            {grp.recommended_keep_merchant === s.merchant ? (
                              <span className="ml-2 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] text-emerald-700">
                                Suggested Keep
                              </span>
                            ) : null}
                          </span>
                          <span className="font-semibold text-slate-900 tabular-nums">
                            {formatMoney(s.monthly_cost)}/mo
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Potentially Unused & Review Candidates */}
          {report?.potentially_unused?.length ? (
            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Unused &amp; Potentially Unused Subscriptions
                </h2>
                <p className="text-xs text-slate-500">
                  Confirmed from your usage notes, or flagged as potentially unused where direct app telemetry is unavailable
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {report.potentially_unused.map((item) => {
                  const statusLabel =
                    item.usage_status === 'unused_confirmed'
                      ? 'Confirmed Unused'
                      : item.usage_status === 'underutilized'
                        ? 'Rarely Used'
                        : 'Potentially Unused (Unverified)'
                  const statusStyle =
                    item.usage_status === 'unused_confirmed'
                      ? 'bg-rose-100 text-rose-800'
                      : item.usage_status === 'underutilized'
                        ? 'bg-sky-100 text-sky-800'
                        : 'bg-amber-100 text-amber-800'
                  return (
                    <div
                      key={item.merchant}
                      className="flex flex-col justify-between gap-2 rounded-xl border border-slate-200 bg-slate-50/70 p-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-bold text-slate-900">{item.merchant}</span>
                          <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${statusStyle}`}>
                            {statusLabel}
                          </span>
                        </div>
                        <span className="text-sm font-bold text-slate-900 tabular-nums">
                          {formatMoney(item.monthly_cost)}/mo
                        </span>
                      </div>
                      <p className="text-xs text-slate-600">{item.reason}</p>
                    </div>
                  )
                })}
              </div>
            </section>
          ) : null}

          {/* AI Recommendations */}
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                AI Agent 3 Recommendations
              </h2>
              <p className="text-xs text-slate-500">
                Ranked cost-reduction suggestions respecting your pinned essentials and usage notes
              </p>
            </div>

            {!report?.recommendations?.length ? (
              <div className="flex items-center gap-2 text-sm text-emerald-700">
                <CheckCircle2 className="h-5 w-5" />
                <span>No unnecessary or overlapping subscriptions flagged right now.</span>
              </div>
            ) : (
              <div className="space-y-3">
                {report.recommendations.map((rec, idx) => {
                  const actionBadge =
                    rec.action_type === 'cancel_unused'
                      ? { label: 'Unused (Confirmed)', cls: 'bg-rose-100 text-rose-800' }
                      : rec.action_type === 'downgrade_or_pause'
                        ? { label: 'Rarely Used', cls: 'bg-sky-100 text-sky-800' }
                        : rec.confidence_note === 'potentially_unused_no_usage_data'
                          ? { label: 'Potentially Unused (No Usage Data)', cls: 'bg-amber-100 text-amber-800' }
                          : { label: 'Overlap Signal', cls: 'bg-emerald-100 text-emerald-800' }

                  return (
                    <div
                      key={`${rec.merchant}-${idx}`}
                      className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:flex-row sm:items-center"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded-lg bg-[#0B1528] px-2.5 py-0.5 text-xs font-bold tracking-wide text-white">
                            {rec.merchant}
                          </span>
                          <span className="font-semibold text-slate-900">{rec.title}</span>
                          <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${actionBadge.cls}`}>
                            {actionBadge.label}
                          </span>
                        </div>
                        <p className="text-xs text-slate-600">{rec.reason}</p>
                      </div>
                      <div className="shrink-0 text-left sm:text-right">
                        <p className="text-sm font-bold text-emerald-700 tabular-nums">
                          +{formatMoney(rec.estimated_monthly_savings)}/mo
                        </p>
                        <p className="text-[11px] text-slate-500 tabular-nums">
                          {formatMoney(rec.estimated_annual_savings)}/yr
                        </p>
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </section>

          {/* Optional Inline Usage & Priority Controls */}
          <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  Optional Usage &amp; Priority Settings
                </h2>
                <p className="text-xs text-slate-500">
                  Optional: tell Agent 3 how often you use a service or pin essentials so they are never suggested for cuts
                </p>
              </div>
              {isSavingPrefs ? (
                <span className="inline-flex items-center gap-1.5 text-xs text-emerald-700">
                  <RefreshCw className="h-3.5 w-3.5 animate-spin" />
                  <span>Saving...</span>
                </span>
              ) : null}
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-5 py-3">Subscription</th>
                    <th className="px-5 py-3">Monthly Cost</th>
                    <th className="px-5 py-3">Usage (Optional)</th>
                    <th className="px-5 py-3">Priority (Optional)</th>
                    <th className="px-5 py-3 text-right">Keep</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {recurringSubs.map((sub) => {
                    const p = getSubPref(sub.merchant)
                    return (
                      <tr key={sub.merchant} className="hover:bg-slate-50/70">
                        <td className="px-5 py-3">
                          <p className="font-semibold text-slate-900">{sub.merchant}</p>
                          <p className="text-xs text-slate-500">{sub.category}</p>
                        </td>
                        <td className="px-5 py-3 font-medium text-slate-800 tabular-nums">
                          {formatMoney(sub.estimated_monthly_equivalent)}
                        </td>
                        <td className="px-5 py-3">
                          <select
                            value={p.usage_level}
                            onChange={(e) =>
                              handlePrefChange(sub.merchant, { usage_level: e.target.value })
                            }
                            aria-label={`Usage level for ${sub.merchant}`}
                            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                          >
                            {USAGE_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-5 py-3">
                          <select
                            value={p.priority}
                            onChange={(e) =>
                              handlePrefChange(sub.merchant, { priority: e.target.value })
                            }
                            aria-label={`Priority for ${sub.merchant}`}
                            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-800"
                          >
                            {PRIORITY_OPTIONS.map((opt) => (
                              <option key={opt.value} value={opt.value}>
                                {opt.label}
                              </option>
                            ))}
                          </select>
                        </td>
                        <td className="px-5 py-3 text-right">
                          <button
                            type="button"
                            onClick={() => handlePrefChange(sub.merchant, { keep: !p.keep })}
                            className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-semibold transition ${
                              p.keep
                                ? 'bg-emerald-600 text-white'
                                : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                            }`}
                          >
                            <Pin className="h-3.5 w-3.5" />
                            <span>{p.keep ? 'Pinned' : 'Pin'}</span>
                          </button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  )
}
