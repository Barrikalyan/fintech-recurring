import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  CalendarClock,
  CheckCircle2,
  RefreshCw,
  Repeat,
  TrendingUp,
  UploadCloud,
  X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import {
  detectSubscriptions,
  fetchSubscriptions,
  fetchSubscriptionSummary,
} from '../api/subscriptions'
import { fetchUploads, formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'
import StatCard from '../components/StatCard'

const CLASSIFICATION_STYLES = {
  strong_recurring_candidate: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  possible_recurring: 'bg-sky-50 text-sky-700 ring-sky-200',
  not_confirmed: 'bg-amber-50 text-amber-700 ring-amber-200',
  insufficient_evidence: 'bg-slate-100 text-slate-600 ring-slate-200',
}

const PRICE_STATUS_STYLES = {
  stable: 'bg-slate-100 text-slate-700 ring-slate-200',
  price_increased: 'bg-rose-50 text-rose-700 ring-rose-200',
  price_decreased: 'bg-emerald-50 text-emerald-700 ring-emerald-200',
  variable: 'bg-amber-50 text-amber-700 ring-amber-200',
  single_payment: 'bg-slate-100 text-slate-500 ring-slate-200',
}

function formatLabel(value) {
  return String(value || '')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
}

export default function Subscriptions() {
  const [subscriptions, setSubscriptions] = useState([])
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [totalCandidates, setTotalCandidates] = useState(0)
  const [summary, setSummary] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isDetecting, setIsDetecting] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')

  const [recurringOnly, setRecurringOnly] = useState(true)
  const [frequency, setFrequency] = useState('')
  const [priceStatus, setPriceStatus] = useState('')
  const [selectedSub, setSelectedSub] = useState(null)

  const loadData = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    const activeUpload = selectedUploadId || undefined
    try {
      const [listRes, summaryRes, uploadsRes] = await Promise.all([
        fetchSubscriptions({
          include_non_recurring: !recurringOnly,
          frequency: frequency || undefined,
          price_status: priceStatus || undefined,
          upload_id: activeUpload,
        }),
        fetchSubscriptionSummary({ upload_id: activeUpload }),
        fetchUploads().catch(() => []),
      ])
      setSubscriptions(Array.isArray(listRes?.subscriptions) ? listRes.subscriptions : [])
      setTotalCandidates(Number(listRes?.total_candidates ?? 0))
      setSummary(summaryRes || null)
      setUploads(Array.isArray(uploadsRes) ? uploadsRes : [])
    } catch (err) {
      const parsed = extractApiError(err, 'Failed to load detected subscriptions.')
      setErrorMsg(parsed.message)
      setSubscriptions([])
    } finally {
      setIsLoading(false)
    }
  }, [recurringOnly, frequency, priceStatus, selectedUploadId])

  useEffect(() => {
    loadData()
  }, [loadData])

  const handleRunDetection = async () => {
    setIsDetecting(true)
    try {
      const res = await detectSubscriptions(null, selectedUploadId || null)
      toast.success(
        `Analyzed ${res.total_merchant_groups} merchant groups (${res.recurring_candidates_count} recurring).`
      )
      await loadData()
    } catch (err) {
      const parsed = extractApiError(err, 'Subscription detection failed.')
      toast.error(parsed.message)
    } finally {
      setIsDetecting(false)
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardGridSkeleton count={4} />
        <TableSkeleton rows={6} />
      </div>
    )
  }

  const counts = summary?.counts || {}
  const estimates = summary?.estimates || {}
  const actuals = summary?.actual_historical_expenditure || {}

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
            onClick={loadData}
            className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Detection Scope
          </p>
          <p className="text-xs text-slate-500">
            {selectedUploadId
              ? 'Detecting recurring charges inside the selected slip only.'
              : 'Analyzing all uploaded statements combined (recommended to catch multi-month cycles and cross-account overlaps).'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedUploadId}
            onChange={(e) => setSelectedUploadId(e.target.value)}
            aria-label="Select statement slip scope for subscription detection"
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
          title="Confirmed Recurring"
          value={(
            counts.confirmed_recurring_count ??
            counts.confirmed_recurring ??
            0
          ).toLocaleString('en-IN')}
          subtitle={`${counts.possible_recurring_count ?? counts.possible_recurring ?? 0} possible (2 charges)`}
          icon={CheckCircle2}
          tone="emerald"
        />
        <StatCard
          title="Est. Monthly Commitments"
          value={formatMoney(estimates.estimated_monthly_recurring_expense ?? 0)}
          subtitle="Cadence-normalized estimate"
          icon={Repeat}
          tone="navy"
        />
        <StatCard
          title="Est. Annual Commitments"
          value={formatMoney(estimates.estimated_annual_recurring_expense ?? 0)}
          subtitle="Forward-looking projection"
          icon={CalendarClock}
          tone="amber"
        />
        <StatCard
          title="Actual Historical Recurring"
          value={formatMoney(actuals.actual_recurring_spend ?? 0)}
          subtitle={`${
            counts.total_merchant_groups ??
            totalCandidates ??
            ((counts.total_detected_recurring ?? 0) + (counts.excluded_non_recurring_count ?? 0))
          } merchant groups analyzed`}
          icon={TrendingUp}
          tone="rose"
        />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex cursor-pointer items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700">
            <input
              type="checkbox"
              checked={recurringOnly}
              onChange={(e) => setRecurringOnly(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
            <span>Recurring candidates only</span>
          </label>

          <select
            value={frequency}
            onChange={(e) => setFrequency(e.target.value)}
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

          <select
            value={priceStatus}
            onChange={(e) => setPriceStatus(e.target.value)}
            aria-label="Filter by price status"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700"
          >
            <option value="">All Price Statuses</option>
            <option value="stable">Stable</option>
            <option value="price_increased">Price Increased</option>
            <option value="price_decreased">Price Decreased</option>
            <option value="variable">Variable</option>
          </select>
        </div>

        <button
          type="button"
          onClick={handleRunDetection}
          disabled={isDetecting}
          className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${isDetecting ? 'animate-spin' : ''}`} />
          <span>{isDetecting ? 'Analyzing...' : 'Re-run Detection'}</span>
        </button>
      </div>

      {totalCandidates === 0 ? (
        <EmptyState
          icon={Repeat}
          title="No transactions available for detection"
          description="Upload a CSV or XLSX bank statement first so the recurring payment engine can detect subscriptions, price changes, and renewal dates."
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
      ) : subscriptions.length === 0 ? (
        <EmptyState
          icon={Repeat}
          title="No subscriptions matched your filters"
          description="Try unchecking 'Recurring candidates only' or resetting your cadence and price status filters."
        />
      ) : (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3.5">Merchant</th>
                  <th className="px-5 py-3.5">Cadence</th>
                  <th className="px-5 py-3.5">Status</th>
                  <th className="px-5 py-3.5">Price Trend</th>
                  <th className="px-5 py-3.5">Confidence</th>
                  <th className="px-5 py-3.5">Next Expected</th>
                  <th className="px-5 py-3.5 text-right">Latest Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {subscriptions.map((sub) => (
                  <tr
                    key={sub.merchant}
                    onClick={() => setSelectedSub(sub)}
                    className="cursor-pointer transition hover:bg-emerald-50/40"
                  >
                    <td className="px-5 py-3.5">
                      <p className="font-semibold text-slate-900">{sub.merchant}</p>
                      <p className="text-xs text-slate-500">
                        {sub.category} • {sub.transaction_count} charges
                      </p>
                    </td>
                    <td className="px-5 py-3.5 font-medium text-slate-700">
                      {formatLabel(sub.frequency)}
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${
                          CLASSIFICATION_STYLES[sub.classification] ||
                          CLASSIFICATION_STYLES.insufficient_evidence
                        }`}
                      >
                        {formatLabel(sub.classification)}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${
                          PRICE_STATUS_STYLES[sub.amount_analysis.price_status] ||
                          PRICE_STATUS_STYLES.stable
                        }`}
                      >
                        {formatLabel(sub.amount_analysis.price_status)}
                        {sub.amount_analysis.price_status === 'price_increased'
                          ? ` (+${sub.amount_analysis.percentage_change.toFixed(1)}%)`
                          : ''}
                      </span>
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex items-center gap-2">
                        <div className="h-2 w-16 overflow-hidden rounded-full bg-slate-200">
                          <div
                            className="h-full rounded-full bg-emerald-600"
                            style={{ width: `${Math.min(100, sub.confidence.confidence_score)}%` }}
                          />
                        </div>
                        <span className="text-xs font-semibold text-slate-700 tabular-nums">
                          {sub.confidence.confidence_score.toFixed(0)}
                        </span>
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-slate-600 tabular-nums">
                      {sub.next_expected_date || '—'}
                    </td>
                    <td className="px-5 py-3.5 text-right font-semibold text-slate-900 tabular-nums">
                      {formatMoney(sub.amount_analysis.latest_amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedSub ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-end bg-slate-950/40 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="sub-detail-title"
        >
          <div className="h-full w-full max-w-lg overflow-y-auto bg-white p-6 shadow-2xl space-y-5">
            <div className="flex items-start justify-between border-b border-slate-200 pb-4">
              <div>
                <h3 id="sub-detail-title" className="text-lg font-bold text-slate-900">
                  {selectedSub.merchant}
                </h3>
                <p className="text-xs text-slate-500">
                  {selectedSub.category} • {formatLabel(selectedSub.frequency)} • Score{' '}
                  {selectedSub.confidence.confidence_score.toFixed(1)}/100
                </p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSub(null)}
                aria-label="Close subscription details"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700">
              {selectedSub.explanation}
            </div>

            <div className="grid grid-cols-2 gap-3 text-sm">
              <div className="rounded-xl bg-slate-50 p-3.5">
                <p className="text-xs text-slate-500">Latest Charge</p>
                <p className="mt-1 font-bold text-slate-900 tabular-nums">
                  {formatMoney(selectedSub.amount_analysis.latest_amount)}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3.5">
                <p className="text-xs text-slate-500">Monthly Equivalent</p>
                <p className="mt-1 font-bold text-emerald-700 tabular-nums">
                  {formatMoney(selectedSub.estimated_monthly_equivalent)}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3.5">
                <p className="text-xs text-slate-500">First Charge</p>
                <p className="mt-1 font-semibold text-slate-800 tabular-nums">
                  {formatMoney(selectedSub.amount_analysis.first_amount)}
                </p>
              </div>
              <div className="rounded-xl bg-slate-50 p-3.5">
                <p className="text-xs text-slate-500">Total Historical</p>
                <p className="mt-1 font-semibold text-slate-800 tabular-nums">
                  {formatMoney(selectedSub.amount_analysis.total_historical_amount)}
                </p>
              </div>
            </div>

            {selectedSub.confidence.supporting_evidence?.length ? (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Supporting Evidence
                </h4>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-slate-700">
                  {selectedSub.confidence.supporting_evidence.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {selectedSub.confidence.uncertainty_reasons?.length ? (
              <div>
                <h4 className="text-xs font-semibold uppercase tracking-wider text-amber-700">
                  Uncertainty Notes
                </h4>
                <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-amber-800">
                  {selectedSub.confidence.uncertainty_reasons.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div>
              <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                Payment History ({selectedSub.transactions.length})
              </h4>
              <div className="mt-2 divide-y divide-slate-100 rounded-xl border border-slate-200">
                {selectedSub.transactions.map((tx, idx) => (
                  <div key={idx} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                    <div className="min-w-0">
                      <p className="font-medium text-slate-800 tabular-nums">{tx.transaction_date}</p>
                      <p className="truncate text-slate-500">{tx.description}</p>
                    </div>
                    <span className="shrink-0 font-semibold text-slate-900 tabular-nums">
                      {formatMoney(tx.amount)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
