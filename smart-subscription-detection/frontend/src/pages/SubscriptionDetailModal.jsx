import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  Info,
  X,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { extractApiError, fetchMerchantDetail } from "../services/api";
import { ErrorBanner, LoadingSpinner } from "../components/StateViews";
import {
  ClassificationBadge,
  FrequencyBadge,
  PriceStatusBadge,
} from "../components/StatusBadge";
import ConfidenceMeter from "../components/ConfidenceMeter";
import { formatCurrency, formatDate, titleCase } from "../utils/format";

function AmountTooltip({ active, payload, currency }) {
  if (!active || !payload?.length) return null;
  const pt = payload[0].payload;
  return (
    <div className="rounded-xl border border-slate-700 bg-[#0d172c] px-3 py-2 text-xs shadow-xl">
      <p className="font-medium text-slate-300">{formatDate(pt.date)}</p>
      <p className="mt-0.5 font-semibold text-white tabular-nums">
        {formatCurrency(pt.amount, currency)}
      </p>
      <p className="mt-0.5 text-[11px] text-slate-400 max-w-[200px] truncate">{pt.description}</p>
    </div>
  );
}

export default function SubscriptionDetailModal({ merchant, onClose }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [detail, setDetail] = useState(null);

  const loadDetail = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchMerchantDetail(merchant);
      setDetail(data);
    } catch (err) {
      setError(extractApiError(err, `Failed to load details for ${merchant}.`));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (merchant) loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [merchant]);

  if (!merchant) return null;

  const sub = detail?.subscription;
  const currency = sub?.currency || "INR";
  const amount = sub?.amount_analysis;
  const confidence = sub?.confidence;

  const chartData = (sub?.transactions || []).map((t) => ({
    date: t.transaction_date,
    label: formatDate(t.transaction_date),
    amount: t.amount,
    description: t.description,
  }));

  const scoreRows = confidence?.score_breakdown
    ? [
        {
          label: "Transaction Count",
          val: confidence.score_breakdown.transaction_count,
          max: confidence.score_breakdown.transaction_count_max,
        },
        {
          label: "Merchant Matching",
          val: confidence.score_breakdown.merchant_matching,
          max: confidence.score_breakdown.merchant_matching_max,
        },
        {
          label: "Interval Consistency",
          val: confidence.score_breakdown.interval_consistency,
          max: confidence.score_breakdown.interval_consistency_max,
        },
        {
          label: "Amount Consistency",
          val: confidence.score_breakdown.amount_consistency,
          max: confidence.score_breakdown.amount_consistency_max,
        },
        {
          label: "Historical Pattern",
          val: confidence.score_breakdown.historical_pattern,
          max: confidence.score_breakdown.historical_pattern_max,
        },
      ]
    : [];

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
        onClick={onClose}
      />

      {/* Slide-over panel */}
      <div className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-slate-800 bg-[#081020] shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 px-6 py-5">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-widest text-sky-400">
              Merchant Analysis
            </p>
            <h2 className="mt-1 truncate text-xl font-bold text-white">
              {detail?.resolved_merchant || merchant}
            </h2>
            {sub && (
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <FrequencyBadge value={sub.frequency} />
                <ClassificationBadge value={sub.classification} />
                <PriceStatusBadge
                  value={amount.price_status}
                  pctChange={amount.percentage_change}
                />
              </div>
            )}
          </div>
          <button
            onClick={onClose}
            className="rounded-lg border border-slate-700/70 bg-slate-900 p-2 text-slate-400 transition hover:text-white"
            aria-label="Close detail panel"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-6">
          {loading ? (
            <LoadingSpinner label={`Fetching analysis for ${merchant}...`} />
          ) : error ? (
            <ErrorBanner message={error} onRetry={loadDetail} />
          ) : (
            <>
              {/* Explanation box */}
              <div className="rounded-2xl border border-sky-500/20 bg-sky-500/5 p-4 text-sm leading-relaxed text-slate-200">
                <div className="mb-1.5 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-sky-300">
                  <Info className="h-3.5 w-3.5" />
                  Rule-Based Detection Explanation
                </div>
                {sub.explanation}
              </div>

              {/* Amount metrics grid */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  { label: "Latest", val: formatCurrency(amount.latest_amount, currency) },
                  {
                    label: "Previous",
                    val:
                      amount.previous_amount !== null
                        ? formatCurrency(amount.previous_amount, currency)
                        : "—",
                  },
                  { label: "Average", val: formatCurrency(amount.average_amount, currency) },
                  {
                    label: "Historical Total",
                    val: formatCurrency(amount.total_historical_amount, currency),
                  },
                ].map((m) => (
                  <div
                    key={m.label}
                    className="rounded-xl border border-slate-800 bg-slate-900/60 p-3"
                  >
                    <p className="text-[11px] text-slate-400">{m.label}</p>
                    <p className="mt-1 text-sm font-bold text-white tabular-nums">{m.val}</p>
                  </div>
                ))}
              </div>

              {/* Metadata row */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 text-xs">
                <div className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3">
                  <p className="text-slate-400">Avg Interval</p>
                  <p className="mt-1 font-semibold text-white tabular-nums">
                    {sub.average_interval_days !== null
                      ? `${sub.average_interval_days} days`
                      : "Single payment"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3">
                  <p className="text-slate-400">Next Expected Date</p>
                  <p className="mt-1 inline-flex items-center gap-1.5 font-semibold text-white">
                    <Calendar className="h-3.5 w-3.5 text-sky-400" />
                    {sub.next_expected_date ? formatDate(sub.next_expected_date) : "—"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800/80 bg-slate-900/40 p-3">
                  <p className="text-slate-400">Monthly Equivalent</p>
                  <p className="mt-1 font-semibold text-emerald-300 tabular-nums">
                    {sub.is_recurring_candidate
                      ? formatCurrency(sub.estimated_monthly_equivalent, currency)
                      : "Excluded"}
                  </p>
                </div>
              </div>

              {/* Amount history chart */}
              {chartData.length > 0 && (
                <div className="fintech-card rounded-2xl p-4">
                  <h3 className="mb-3 text-sm font-semibold text-white">
                    Payment Amount History
                  </h3>
                  <div className="h-48 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={chartData} margin={{ top: 6, right: 12, left: 0, bottom: 0 }}>
                        <defs>
                          <linearGradient id="amountGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                            <stop offset="95%" stopColor="#38bdf8" stopOpacity={0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                        <XAxis
                          dataKey="label"
                          tick={{ fill: "#94a3b8", fontSize: 10 }}
                          axisLine={{ stroke: "#1e293b" }}
                          tickLine={false}
                        />
                        <YAxis
                          tick={{ fill: "#94a3b8", fontSize: 10 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip content={<AmountTooltip currency={currency} />} />
                        <Area
                          type="monotone"
                          dataKey="amount"
                          stroke="#38bdf8"
                          strokeWidth={2}
                          fill="url(#amountGrad)"
                          dot={{ r: 4, fill: "#38bdf8", stroke: "#081020", strokeWidth: 2 }}
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              {/* Confidence score breakdown */}
              <div className="fintech-card rounded-2xl p-4 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-semibold text-white">
                      Confidence Score Breakdown
                    </h3>
                    <p className="text-[11px] text-slate-400">
                      Method: {titleCase(confidence.scoring_method)}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <ConfidenceMeter score={confidence.confidence_score} showLabel={false} />
                    <span className="text-base font-bold text-white tabular-nums">
                      {confidence.confidence_score.toFixed(1)}/100
                    </span>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {scoreRows.map((row) => (
                    <div key={row.label} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">{row.label}</span>
                        <span className="text-slate-400 tabular-nums">
                          {row.val} / {row.max}
                        </span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-sky-500 to-indigo-500"
                          style={{ width: `${row.max ? (row.val / row.max) * 100 : 0}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>

                {confidence.supporting_evidence?.length > 0 && (
                  <div className="space-y-1.5 pt-2 border-t border-slate-800/80">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                      Supporting Evidence
                    </p>
                    {confidence.supporting_evidence.map((ev, idx) => (
                      <p key={idx} className="flex items-start gap-2 text-xs text-slate-300">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                        <span>{ev}</span>
                      </p>
                    ))}
                  </div>
                )}

                {confidence.uncertainty_reasons?.length > 0 && (
                  <div className="space-y-1.5 pt-2 border-t border-slate-800/80">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-400">
                      Reasons for Uncertainty
                    </p>
                    {confidence.uncertainty_reasons.map((ur, idx) => (
                      <p key={idx} className="flex items-start gap-2 text-xs text-slate-300">
                        <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                        <span>{ur}</span>
                      </p>
                    ))}
                  </div>
                )}

                <p className="text-[11px] italic text-slate-500">
                  {confidence.scoring_disclaimer}
                </p>
              </div>

              {/* Payment history table */}
              <div>
                <h3 className="mb-2.5 text-sm font-semibold text-white">
                  Matched Transactions ({sub.transactions.length})
                </h3>
                <div className="overflow-x-auto rounded-xl border border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-900/90 text-slate-400">
                      <tr>
                        <th className="px-3 py-2 font-medium">Date</th>
                        <th className="px-3 py-2 font-medium">Original Description</th>
                        <th className="px-3 py-2 font-medium">Reference</th>
                        <th className="px-3 py-2 font-medium text-right">Amount</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {sub.transactions.map((txn, idx) => (
                        <tr key={idx} className="bg-slate-950/30">
                          <td className="px-3 py-2 whitespace-nowrap tabular-nums text-slate-300">
                            {formatDate(txn.transaction_date)}
                          </td>
                          <td className="px-3 py-2 text-slate-200">{txn.description}</td>
                          <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                            {txn.transaction_reference || "—"}
                          </td>
                          <td className="px-3 py-2 text-right font-semibold text-white tabular-nums">
                            {formatCurrency(txn.amount, txn.currency || currency)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              {/* Excluded related transactions */}
              {detail.excluded_related_transactions?.length > 0 && (
                <div>
                  <h3 className="mb-2.5 text-sm font-semibold text-amber-300">
                    Excluded Related Records ({detail.excluded_related_transactions.length})
                  </h3>
                  <div className="overflow-x-auto rounded-xl border border-amber-500/25">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-amber-500/10 text-amber-200">
                        <tr>
                          <th className="px-3 py-2 font-medium">Date</th>
                          <th className="px-3 py-2 font-medium">Description</th>
                          <th className="px-3 py-2 font-medium">Reason</th>
                          <th className="px-3 py-2 font-medium text-right">Amount</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {detail.excluded_related_transactions.map((exc, idx) => (
                          <tr key={idx} className="bg-slate-950/30">
                            <td className="px-3 py-2 whitespace-nowrap tabular-nums text-slate-300">
                              {formatDate(exc.transaction_date)}
                            </td>
                            <td className="px-3 py-2 text-slate-300">{exc.description}</td>
                            <td className="px-3 py-2 text-amber-300">
                              {titleCase(exc.exclusion_reason)}
                            </td>
                            <td className="px-3 py-2 text-right tabular-nums text-slate-300">
                              {formatCurrency(exc.amount, currency)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
