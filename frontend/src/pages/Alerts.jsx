import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  BellRing,
  CalendarCheck2,
  RefreshCw,
  TrendingUp,
  UploadCloud,
} from 'lucide-react'
import { extractApiError } from '../api/client'
import { fetchSubscriptions, fetchSubscriptionSummary } from '../api/subscriptions'
import { formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton } from '../components/SkeletonLoader'

function daysUntil(isoDate) {
  if (!isoDate) return null
  const target = new Date(`${isoDate}T00:00:00`)
  const now = new Date()
  const todayMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((target - todayMidnight) / (1000 * 60 * 60 * 24))
}

export default function Alerts() {
  const [subscriptions, setSubscriptions] = useState([])
  const [summary, setSummary] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')

  const loadAlerts = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const [subRes, summaryRes] = await Promise.all([
        fetchSubscriptions({ include_non_recurring: false }),
        fetchSubscriptionSummary(),
      ])
      setSubscriptions(Array.isArray(subRes?.subscriptions) ? subRes.subscriptions : [])
      setSummary(summaryRes || null)
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to load payment predictions and alerts.')
      setErrorMsg(parsed.message)
      setSubscriptions([])
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAlerts()
  }, [loadAlerts])

  const upcomingRenewals = useMemo(() => {
    return subscriptions
      .filter((s) => s.next_expected_date)
      .map((s) => ({ ...s, daysLeft: daysUntil(s.next_expected_date) }))
      .sort((a, b) => String(a.next_expected_date).localeCompare(String(b.next_expected_date)))
  }, [subscriptions])

  const priceIncreases = useMemo(
    () => subscriptions.filter((s) => s.amount_analysis?.price_status === 'price_increased'),
    [subscriptions]
  )

  const variableOrUncertain = useMemo(
    () =>
      subscriptions.filter(
        (s) =>
          s.amount_analysis?.price_status === 'variable' ||
          (s.confidence?.uncertainty_reasons?.length ?? 0) > 0
      ),
    [subscriptions]
  )

  if (isLoading) {
    return <CardGridSkeleton count={4} />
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
            onClick={loadAlerts}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Retry</span>
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Upcoming Payment Predictions</h2>
              <p className="text-xs text-slate-500">
                Projected renewal dates computed from detected billing cadences
              </p>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
              {upcomingRenewals.length} scheduled
            </span>
          </div>

          {upcomingRenewals.length === 0 ? (
            <EmptyState
              icon={CalendarCheck2}
              title="No upcoming renewals predicted yet"
              description="Upload statements with recurring charges to see expected renewal dates and amounts."
              action={
                <Link
                  to="/upload"
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                >
                  <UploadCloud className="h-4 w-4" />
                  <span>Upload Statement</span>
                </Link>
              }
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {upcomingRenewals.map((item) => {
                const dueSoon = item.daysLeft !== null && item.daysLeft >= 0 && item.daysLeft <= 14
                const overdue = item.daysLeft !== null && item.daysLeft < 0
                return (
                  <div key={item.merchant} className="flex items-center justify-between gap-4 py-3.5">
                    <div className="min-w-0">
                      <p className="font-semibold text-slate-900">{item.merchant}</p>
                      <p className="text-xs text-slate-500">
                        Expected {item.next_expected_date} ({item.frequency.replace('_', '-')})
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="font-bold text-slate-900 tabular-nums">
                        {formatMoney(item.amount_analysis.latest_amount)}
                      </p>
                      <span
                        className={`mt-1 inline-flex rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          dueSoon
                            ? 'bg-amber-50 text-amber-700 ring-1 ring-amber-200'
                            : overdue
                              ? 'bg-slate-100 text-slate-600'
                              : 'bg-emerald-50 text-emerald-700'
                        }`}
                      >
                        {overdue
                          ? `${Math.abs(item.daysLeft)}d past last cycle`
                          : item.daysLeft === 0
                            ? 'Due today'
                            : `In ${item.daysLeft}d`}
                      </span>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Subscription Price Increases</h2>
              <p className="text-xs text-slate-500">
                Detected step-ups comparing latest vs previous billing cycles
              </p>
            </div>
            <span className="rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700 ring-1 ring-rose-200">
              {priceIncreases.length} detected
            </span>
          </div>

          {priceIncreases.length === 0 ? (
            <EmptyState
              icon={TrendingUp}
              title="No price increases detected"
              description="All detected recurring subscriptions currently show stable or variable utility pricing."
            />
          ) : (
            <div className="space-y-3">
              {priceIncreases.map((item) => (
                <div
                  key={item.merchant}
                  className="rounded-xl border border-rose-200 bg-rose-50/50 p-4"
                >
                  <div className="flex items-center justify-between gap-3">
                    <p className="font-semibold text-slate-900">{item.merchant}</p>
                    <span className="rounded-full bg-rose-100 px-2.5 py-0.5 text-xs font-bold text-rose-700 tabular-nums">
                      +{item.amount_analysis.percentage_change.toFixed(1)}%
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-slate-700 tabular-nums">
                    {formatMoney(
                      item.amount_analysis.previous_amount &&
                        item.amount_analysis.previous_amount !== item.amount_analysis.latest_amount
                        ? item.amount_analysis.previous_amount
                        : item.amount_analysis.first_amount
                    )}{' '}
                    &rarr; {formatMoney(item.amount_analysis.latest_amount)}
                  </p>
                  <p className="mt-1.5 text-xs text-slate-600">{item.amount_analysis.explanation}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Variable Bills &amp; Unusual Pattern Notices
            </h2>
            <p className="text-xs text-slate-500">
              Oscillating amounts, uncertainty flags, and cost-change observations ({summary?.potential_cost_changes?.length ?? 0} cost changes tracked)
            </p>
          </div>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
            Module 3/4 anomaly feed extendable
          </span>
        </div>

        {variableOrUncertain.length === 0 ? (
          <EmptyState
            icon={BellRing}
            title="No unusual recurring patterns flagged"
            description="Any variable-amount recurring bills or confidence uncertainty notes will appear here."
          />
        ) : (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {variableOrUncertain.map((item) => (
              <div
                key={item.merchant}
                className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-semibold text-slate-900">{item.merchant}</p>
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 font-semibold text-amber-800">
                    {item.amount_analysis.price_status.replace('_', ' ')}
                  </span>
                </div>
                <p className="mt-1.5 text-slate-600">{item.amount_analysis.explanation}</p>
                {item.confidence.uncertainty_reasons?.length ? (
                  <ul className="mt-2 list-disc pl-4 text-amber-800">
                    {item.confidence.uncertainty_reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
