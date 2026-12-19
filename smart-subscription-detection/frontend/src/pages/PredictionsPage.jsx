import React, { useMemo, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CalendarClock,
  CalendarDays,
  ChevronRight,
  Clock,
  Search,
  Sparkles,
  TrendingUp,
  X,
} from "lucide-react";
import ConfidenceMeter from "../components/ConfidenceMeter";
import StatCard from "../components/StatCard";
import { EmptyState, ErrorBanner, LoadingSpinner } from "../components/StateViews";
import { FrequencyBadge } from "../components/StatusBadge";
import { formatCurrency, formatDate, formatDateTime } from "../utils/format";

const STATUS_META = {
  due_within_7_days: {
    label: "Due in 7 Days",
    cls: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  },
  due_within_30_days: {
    label: "Due in 30 Days",
    cls: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  },
  due_later: {
    label: "Due Later",
    cls: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  },
  potentially_delayed: {
    label: "Potentially Delayed",
    cls: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  },
  insufficient_evidence: {
    label: "Insufficient Evidence",
    cls: "bg-slate-700/40 text-slate-400 border-slate-600/40",
  },
};

const AMOUNT_TYPE_META = {
  fixed: { label: "Fixed", cls: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25" },
  estimated: { label: "Estimated", cls: "bg-sky-500/10 text-sky-300 border-sky-500/25" },
  variable: { label: "Variable", cls: "bg-amber-500/10 text-amber-300 border-amber-500/25" },
  unavailable: { label: "N/A", cls: "bg-slate-700/40 text-slate-400 border-slate-600/40" },
};

function PredictionStatusBadge({ status }) {
  const meta = STATUS_META[status] || STATUS_META.insufficient_evidence;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap ${meta.cls}`}
    >
      {meta.label}
    </span>
  );
}

function AmountTypeBadge({ type }) {
  const meta = AMOUNT_TYPE_META[type] || AMOUNT_TYPE_META.unavailable;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${meta.cls}`}
    >
      {meta.label}
    </span>
  );
}

function formatDueOffset(daysUntil) {
  if (daysUntil === null || daysUntil === undefined) return "—";
  if (daysUntil === 0) return "Due today";
  if (daysUntil === 1) return "In 1 day";
  if (daysUntil > 1) return `In ${daysUntil} days`;
  const past = Math.abs(daysUntil);
  return `${past} day${past === 1 ? "" : "s"} ago`;
}

function PredictionDetailModal({ prediction, onClose }) {
  if (!prediction) return null;
  const confDetails = prediction.confidence_details || {};
  const interval = prediction.interval_analysis || {};
  const breakdown = confDetails.score_breakdown || {};
  const range = prediction.estimated_amount_range;
  const isGemini = prediction.explanation_source === "gemini_langchain";

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
        onClick={onClose}
      />
      <aside className="relative z-10 flex h-full w-full max-w-xl flex-col overflow-hidden border-l border-slate-800 bg-[#0b1324] shadow-2xl">
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-800/80 px-6 py-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="truncate text-lg font-bold text-white">{prediction.merchant}</h3>
              <PredictionStatusBadge status={prediction.prediction_status} />
            </div>
            <p className="mt-1 text-xs text-slate-400">
              {prediction.category} • {prediction.transaction_count} historical debit
              {prediction.transaction_count === 1 ? "" : "s"}
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
            aria-label="Close detail"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {/* Forecast summary grid */}
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <p className="text-[11px] uppercase tracking-wider text-slate-500">
                Predicted Next Date
              </p>
              <p className="mt-1 text-base font-semibold text-white">
                {formatDate(prediction.predicted_next_payment_date)}
              </p>
              <p className="mt-0.5 text-xs text-slate-400">
                {formatDueOffset(prediction.days_until_due)}
              </p>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-3.5">
              <div className="flex items-center justify-between gap-2">
                <p className="text-[11px] uppercase tracking-wider text-slate-500">
                  Predicted Amount
                </p>
                <AmountTypeBadge type={prediction.amount_type} />
              </div>
              <p className="mt-1 text-base font-semibold text-white tabular-nums">
                {formatCurrency(prediction.predicted_amount, prediction.currency)}
              </p>
              {range && (
                <p className="mt-0.5 text-[11px] text-slate-400 tabular-nums">
                  Range: {formatCurrency(range.min_amount, prediction.currency)} –{" "}
                  {formatCurrency(range.max_amount, prediction.currency)}
                </p>
              )}
            </div>
          </div>

          {/* AI Explanation */}
          <div className="rounded-xl border border-sky-500/25 bg-gradient-to-br from-sky-500/10 via-indigo-500/5 to-transparent p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-semibold text-sky-300">
                <Bot className="h-4 w-4" />
                <span>Agent Explanation</span>
              </div>
              <span
                className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                  isGemini
                    ? "border-indigo-500/40 bg-indigo-500/15 text-indigo-300"
                    : "border-slate-600/50 bg-slate-800/70 text-slate-300"
                }`}
              >
                {isGemini ? "Gemini AI • LangChain" : "Deterministic Fallback"}
              </span>
            </div>
            <p className="text-sm leading-relaxed text-slate-200">{prediction.explanation}</p>
          </div>

          {/* Confidence breakdown */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <div className="mb-3 flex items-center justify-between">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Heuristic Confidence Score
              </p>
              <span className="text-xs font-semibold capitalize text-white">
                {prediction.confidence_level}
              </span>
            </div>
            <ConfidenceMeter score={prediction.confidence_score} />
            {Object.keys(breakdown).length > 0 && (
              <div className="mt-4 grid grid-cols-2 gap-2 text-xs">
                <div className="flex justify-between rounded-lg bg-slate-950/50 px-2.5 py-1.5">
                  <span className="text-slate-400">Cycle History</span>
                  <span className="font-medium text-white tabular-nums">
                    {breakdown.cycle_history_points ?? 0} / 30
                  </span>
                </div>
                <div className="flex justify-between rounded-lg bg-slate-950/50 px-2.5 py-1.5">
                  <span className="text-slate-400">Intervals</span>
                  <span className="font-medium text-white tabular-nums">
                    {breakdown.interval_consistency_points ?? 0} / 30
                  </span>
                </div>
                <div className="flex justify-between rounded-lg bg-slate-950/50 px-2.5 py-1.5">
                  <span className="text-slate-400">Amount</span>
                  <span className="font-medium text-white tabular-nums">
                    {breakdown.amount_consistency_points ?? 0} / 20
                  </span>
                </div>
                <div className="flex justify-between rounded-lg bg-slate-950/50 px-2.5 py-1.5">
                  <span className="text-slate-400">Module 2</span>
                  <span className="font-medium text-white tabular-nums">
                    {breakdown.module2_confidence_points ?? 0} / 20
                  </span>
                </div>
              </div>
            )}
            {(confDetails.uncertainty_reasons || []).length > 0 && (
              <div className="mt-3 space-y-1">
                {confDetails.uncertainty_reasons.map((r, i) => (
                  <p key={i} className="text-[11px] text-amber-300/90">
                    • {r}
                  </p>
                ))}
              </div>
            )}
          </div>

          {/* Interval stats */}
          {interval && interval.intervals_days?.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Interval Analysis
              </p>
              <div className="grid grid-cols-3 gap-2.5 text-xs">
                <div>
                  <p className="text-slate-500">Avg Interval</p>
                  <p className="mt-0.5 font-semibold text-white tabular-nums">
                    {interval.average_interval_days}d
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Median</p>
                  <p className="mt-0.5 font-semibold text-white tabular-nums">
                    {interval.median_interval_days}d
                  </p>
                </div>
                <div>
                  <p className="text-slate-500">Consistency</p>
                  <p className="mt-0.5 font-semibold text-white tabular-nums">
                    {Math.round((interval.consistency_ratio || 0) * 100)}%
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Historical timeline */}
          {(prediction.historical_dates || []).length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Historical Payments Used
              </p>
              <div className="space-y-1.5">
                {prediction.historical_dates.map((dt, idx) => (
                  <div
                    key={`${dt}-${idx}`}
                    className="flex items-center justify-between rounded-lg bg-slate-950/50 px-3 py-2 text-xs"
                  >
                    <span className="text-slate-300">{formatDate(dt)}</span>
                    <span className="font-semibold text-white tabular-nums">
                      {formatCurrency(prediction.historical_amounts?.[idx], prediction.currency)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

export default function PredictionsPage({
  predictionStatus,
  predictionHealth,
  predictionData,
  predictionError,
  generating,
  userId,
  onChangeUserId,
  daysAhead,
  onChangeDaysAhead,
  onGenerate,
  onRetryHealth,
}) {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("eligible");
  const [confidenceFilter, setConfidenceFilter] = useState("all");
  const [selectedPrediction, setSelectedPrediction] = useState(null);

  const predictions = predictionData?.predictions || [];
  const summary = predictionData?.summary || null;

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return predictions.filter((p) => {
      if (statusFilter === "eligible" && p.prediction_status === "insufficient_evidence") {
        return false;
      }
      if (
        statusFilter !== "all" &&
        statusFilter !== "eligible" &&
        p.prediction_status !== statusFilter
      ) {
        return false;
      }
      if (confidenceFilter !== "all" && p.confidence_level !== confidenceFilter) {
        return false;
      }
      if (q) {
        const hay = `${p.merchant} ${p.category} ${p.frequency}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [predictions, search, statusFilter, confidenceFilter]);

  const isOffline = predictionStatus === "offline";
  const llmActive = Boolean(predictionHealth?.llm_configured);

  return (
    <div className="space-y-5">
      {/* Top control banner */}
      <div className="fintech-card flex flex-col gap-4 rounded-2xl p-5 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              LangGraph Upcoming Payment Predictor
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                isOffline
                  ? "border-rose-500/30 bg-rose-500/15 text-rose-300"
                  : llmActive
                  ? "border-indigo-500/35 bg-indigo-500/15 text-indigo-300"
                  : "border-slate-600/40 bg-slate-800/70 text-slate-300"
              }`}
            >
              <Bot className="h-3 w-3" />
              {isOffline
                ? "Module 4 Offline"
                : llmActive
                ? `${predictionHealth?.llm_model || "Gemini"} Ready`
                : "Deterministic Mode"}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            {predictionData?.generated_at
              ? `Last forecast: ${formatDateTime(predictionData.generated_at)} • Reference date: ${formatDate(
                  predictionData.reference_date
                )} (${predictionData.timezone})`
              : "Runs the 9-node LangGraph workflow over Module 2's detected subscriptions to forecast dates, amounts, and Gemini explanations."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <input
            type="text"
            value={userId}
            onChange={(e) => onChangeUserId(e.target.value)}
            placeholder="User ID"
            aria-label="User ID"
            className="w-32 rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
          <select
            value={daysAhead}
            onChange={(e) => onChangeDaysAhead(Number(e.target.value))}
            aria-label="Prediction horizon"
            className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value={7}>Next 7 Days</option>
            <option value={30}>Next 30 Days</option>
            <option value={90}>Next 90 Days</option>
            <option value={365}>Next 365 Days</option>
          </select>
          <button
            onClick={onGenerate}
            disabled={generating || isOffline || !userId.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Sparkles className={`h-4 w-4 ${generating ? "animate-spin" : ""}`} />
            {generating ? "Running Agent..." : "Generate Predictions"}
          </button>
        </div>
      </div>

      {predictionError && (
        <ErrorBanner message={predictionError} offline={isOffline} onRetry={onRetryHealth} />
      )}

      {generating && !predictionData ? (
        <LoadingSpinner label="Running 9-node LangGraph workflow & Gemini explanations..." />
      ) : !predictionData ? (
        <EmptyState
          icon={CalendarClock}
          title="No predictions generated yet"
          description="Click Generate Predictions to analyze Module 2 subscriptions, forecast upcoming due dates, and generate AI explanations."
          actionLabel={generating ? "Running Agent..." : "Generate Predictions"}
          onAction={onGenerate}
        />
      ) : (
        <>
          {/* KPI Cards */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              title="Due in 7 Days"
              value={formatCurrency(summary?.expected_expense_7_days ?? 0, summary?.currency)}
              subtitle={`${summary?.due_within_7_days_count ?? 0} upcoming payment(s)`}
              icon={Clock}
              accent="amber"
            />
            <StatCard
              title="Due in 30 Days"
              value={formatCurrency(summary?.expected_expense_30_days ?? 0, summary?.currency)}
              subtitle={`${(summary?.due_within_7_days_count ?? 0) + (summary?.due_within_30_days_count ?? 0)} total including 7-day`}
              icon={CalendarDays}
              accent="sky"
            />
            <StatCard
              title="Monthly Estimate"
              value={formatCurrency(
                summary?.normalized_monthly_recurring_estimate ?? 0,
                summary?.currency
              )}
              subtitle={`${summary?.eligible_recurring_count ?? 0} eligible recurring`}
              icon={TrendingUp}
              accent="indigo"
            />
            <StatCard
              title="Potentially Delayed"
              value={formatCurrency(summary?.potentially_delayed_amount ?? 0, summary?.currency)}
              subtitle={`${summary?.potentially_delayed_count ?? 0} pending confirmation`}
              icon={AlertTriangle}
              accent="rose"
            />
          </div>

          {/* Gemini Portfolio Summary */}
          {summary?.summary_explanation && (
            <div className="fintech-card rounded-2xl border border-indigo-500/25 bg-gradient-to-r from-indigo-500/10 via-sky-500/5 to-transparent p-5">
              <div className="flex items-start gap-3">
                <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-indigo-500/30 bg-indigo-500/15 text-indigo-300">
                  <Bot className="h-4 w-4" />
                </div>
                <div className="min-w-0 flex-1">
                  <p className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
                    Upcoming Commitments Summary
                  </p>
                  <p className="mt-1 text-sm leading-relaxed text-slate-200">
                    {summary.summary_explanation}
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Filter bar */}
          <div className="fintech-card flex flex-col gap-3 rounded-2xl p-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search merchant, category, or frequency..."
                className="w-full rounded-xl border border-slate-700/80 bg-slate-900/70 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
              />
            </div>
            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
              >
                <option value="eligible">Eligible Predictions</option>
                <option value="due_within_7_days">Due Within 7 Days</option>
                <option value="due_within_30_days">Due Within 30 Days</option>
                <option value="potentially_delayed">Potentially Delayed</option>
                <option value="due_later">Due Later</option>
                <option value="insufficient_evidence">Insufficient Evidence</option>
                <option value="all">All Evaluated Merchants</option>
              </select>

              <select
                value={confidenceFilter}
                onChange={(e) => setConfidenceFilter(e.target.value)}
                className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
              >
                <option value="all">All Confidence Levels</option>
                <option value="high">High (75–100)</option>
                <option value="medium">Medium (50–74)</option>
                <option value="low">Low (&lt; 50)</option>
              </select>
            </div>
          </div>

          {/* Predictions table */}
          <div className="fintech-card overflow-hidden rounded-2xl">
            <div className="border-b border-slate-800/80 px-4 py-3 text-xs text-slate-400">
              Showing <span className="font-semibold text-white">{filtered.length}</span> of{" "}
              <span className="font-semibold text-white">{predictions.length}</span> merchants —
              click any row to inspect the AI explanation and confidence breakdown
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="px-4 py-3 font-medium">Merchant</th>
                    <th className="px-4 py-3 font-medium">Next Date</th>
                    <th className="px-4 py-3 font-medium">Predicted Amount</th>
                    <th className="px-4 py-3 font-medium">Frequency</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Confidence</th>
                    <th className="px-4 py-3 font-medium text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {filtered.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-12 text-center text-sm text-slate-400">
                        No predictions match your current filters.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((p) => (
                      <tr
                        key={p.merchant}
                        onClick={() => setSelectedPrediction(p)}
                        className="cursor-pointer transition hover:bg-sky-500/5"
                      >
                        <td className="px-4 py-3.5">
                          <div className="flex items-center gap-2">
                            <p className="font-semibold text-white">{p.merchant}</p>
                            {p.explanation_source === "gemini_langchain" && (
                              <span
                                title="Explanation generated by Gemini AI"
                                className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-indigo-500/20 text-indigo-300"
                              >
                                <Sparkles className="h-2.5 w-2.5" />
                              </span>
                            )}
                          </div>
                          <p className="text-[11px] text-slate-500">
                            {p.category} • {p.transaction_count} txn
                            {p.transaction_count === 1 ? "" : "s"}
                          </p>
                        </td>
                        <td className="px-4 py-3.5">
                          <p className="font-medium text-white">
                            {formatDate(p.predicted_next_payment_date)}
                          </p>
                          <p className="text-[11px] text-slate-400">
                            {formatDueOffset(p.days_until_due)}
                          </p>
                        </td>
                        <td className="px-4 py-3.5 tabular-nums">
                          <div className="flex items-center gap-2">
                            <p className="font-semibold text-white">
                              {formatCurrency(p.predicted_amount, p.currency)}
                            </p>
                            <AmountTypeBadge type={p.amount_type} />
                          </div>
                          {p.amount_type === "variable" && p.estimated_amount_range && (
                            <p className="mt-0.5 text-[11px] text-slate-400">
                              {formatCurrency(p.estimated_amount_range.min_amount, p.currency)}–
                              {formatCurrency(p.estimated_amount_range.max_amount, p.currency)}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3.5">
                          <FrequencyBadge value={p.frequency} />
                        </td>
                        <td className="px-4 py-3.5">
                          <PredictionStatusBadge status={p.prediction_status} />
                        </td>
                        <td className="px-4 py-3.5">
                          <ConfidenceMeter score={p.confidence_score} />
                        </td>
                        <td className="px-4 py-3.5 text-right">
                          <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-slate-700/70 bg-slate-800/50 text-slate-400">
                            <ChevronRight className="h-4 w-4" />
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {selectedPrediction && (
        <PredictionDetailModal
          prediction={selectedPrediction}
          onClose={() => setSelectedPrediction(null)}
        />
      )}
    </div>
  );
}
