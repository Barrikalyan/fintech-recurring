import React, { useMemo, useState } from "react";
import { ChevronRight, Repeat, Search, Sparkles } from "lucide-react";
import ConfidenceMeter from "../components/ConfidenceMeter";
import { EmptyState, LoadingSpinner } from "../components/StateViews";
import {
  ClassificationBadge,
  FrequencyBadge,
  PriceStatusBadge,
} from "../components/StatusBadge";
import { formatCurrency, formatDateTime } from "../utils/format";

export default function SubscriptionsPage({
  loading,
  detecting,
  hasTransactions,
  subscriptionsData,
  onDetect,
  onSelectMerchant,
  onNavigate,
}) {
  const [search, setSearch] = useState("");
  const [classificationFilter, setClassificationFilter] = useState("recurring");
  const [frequencyFilter, setFrequencyFilter] = useState("all");
  const [priceFilter, setPriceFilter] = useState("all");

  const subscriptions = subscriptionsData?.subscriptions || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return subscriptions.filter((sub) => {
      if (classificationFilter === "recurring" && !sub.is_recurring_candidate) return false;
      if (
        classificationFilter !== "all" &&
        classificationFilter !== "recurring" &&
        sub.classification !== classificationFilter
      ) {
        return false;
      }
      if (frequencyFilter !== "all" && sub.frequency !== frequencyFilter) return false;
      if (priceFilter !== "all" && sub.amount_analysis?.price_status !== priceFilter) return false;
      if (q) {
        const hay = `${sub.merchant} ${sub.category} ${(sub.original_descriptions || []).join(
          " "
        )}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [subscriptions, search, classificationFilter, frequencyFilter, priceFilter]);

  if (loading) return <LoadingSpinner label="Loading detected subscriptions..." />;

  return (
    <div className="space-y-5">
      {/* Top action banner */}
      <div className="fintech-card flex flex-col gap-4 rounded-2xl p-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-semibold text-white">Subscription Detection Engine</h2>
          <p className="mt-0.5 text-xs text-slate-400">
            {subscriptionsData?.detected_at
              ? `Last run: ${formatDateTime(subscriptionsData.detected_at)} • ${
                  subscriptionsData.total_candidates
                } merchant groups analyzed`
              : "Trigger the backend detector to group merchants, classify cadences, and detect price changes."}
          </p>
        </div>

        <button
          onClick={onDetect}
          disabled={detecting || !hasTransactions}
          className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Sparkles className={`h-4 w-4 ${detecting ? "animate-spin" : ""}`} />
          {detecting ? "Detecting Subscriptions..." : "Detect Subscriptions"}
        </button>
      </div>

      {!hasTransactions ? (
        <EmptyState
          icon={Repeat}
          title="Upload transactions first"
          description="The detection engine needs processed CSV transactions before it can identify recurring payments."
          actionLabel="Upload CSV Transactions"
          onAction={() => onNavigate("upload")}
        />
      ) : !subscriptionsData ? (
        <EmptyState
          icon={Sparkles}
          title="Detection has not been run yet"
          description="Click the Detect Subscriptions button above to analyze your uploaded transactions."
          actionLabel={detecting ? "Detecting..." : "Detect Subscriptions"}
          onAction={onDetect}
        />
      ) : (
        <>
          {/* Filter controls */}
          <div className="fintech-card flex flex-col gap-3 rounded-2xl p-4 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative flex-1 max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search merchant name or category..."
                className="w-full rounded-xl border border-slate-700/80 bg-slate-900/70 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <select
                value={classificationFilter}
                onChange={(e) => setClassificationFilter(e.target.value)}
                className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
              >
                <option value="recurring">Recurring Candidates</option>
                <option value="strong_recurring_candidate">Strong Candidates</option>
                <option value="possible_recurring">Possible Recurring</option>
                <option value="not_confirmed">Irregular / Not Confirmed</option>
                <option value="insufficient_evidence">One-Time</option>
                <option value="all">All Merchant Groups</option>
              </select>

              <select
                value={frequencyFilter}
                onChange={(e) => setFrequencyFilter(e.target.value)}
                className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
              >
                <option value="all">All Frequencies</option>
                <option value="weekly">Weekly</option>
                <option value="biweekly">Biweekly</option>
                <option value="monthly">Monthly</option>
                <option value="quarterly">Quarterly</option>
                <option value="half_yearly">Half-Yearly</option>
                <option value="yearly">Yearly</option>
                <option value="irregular">Irregular</option>
                <option value="one_time">One-Time</option>
              </select>

              <select
                value={priceFilter}
                onChange={(e) => setPriceFilter(e.target.value)}
                className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
              >
                <option value="all">All Price States</option>
                <option value="price_increased">Price Increased</option>
                <option value="price_decreased">Price Decreased</option>
                <option value="stable">Stable</option>
                <option value="variable">Variable Bill</option>
              </select>
            </div>
          </div>

          {/* Results table */}
          <div className="fintech-card overflow-hidden rounded-2xl">
            <div className="border-b border-slate-800/80 px-4 py-3 text-xs text-slate-400">
              Showing <span className="font-semibold text-white">{filtered.length}</span> of{" "}
              <span className="font-semibold text-white">{subscriptions.length}</span> merchant
              groups — click any row for full details
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
                  <tr>
                    <th className="px-4 py-3 font-medium">Merchant</th>
                    <th className="px-4 py-3 font-medium">Latest Amount</th>
                    <th className="px-4 py-3 font-medium">Frequency</th>
                    <th className="px-4 py-3 font-medium">Classification</th>
                    <th className="px-4 py-3 font-medium">Price Status</th>
                    <th className="px-4 py-3 font-medium">Confidence</th>
                    <th className="px-4 py-3 font-medium text-right">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {filtered.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-12 text-center text-sm text-slate-400">
                        No subscriptions match your current filters.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((sub) => (
                      <tr
                        key={sub.merchant}
                        onClick={() => onSelectMerchant(sub.merchant)}
                        className="cursor-pointer transition hover:bg-sky-500/5"
                      >
                        <td className="px-4 py-3.5">
                          <p className="font-semibold text-white">{sub.merchant}</p>
                          <p className="text-[11px] text-slate-500">
                            {sub.category} • {sub.transaction_count} txn
                            {sub.transaction_count === 1 ? "" : "s"}
                          </p>
                        </td>
                        <td className="px-4 py-3.5 tabular-nums">
                          <p className="font-semibold text-white">
                            {formatCurrency(sub.amount_analysis.latest_amount, sub.currency)}
                          </p>
                          {sub.is_recurring_candidate && sub.frequency !== "monthly" && (
                            <p className="text-[11px] text-slate-400">
                              ~{formatCurrency(sub.estimated_monthly_equivalent, sub.currency)}/mo
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3.5">
                          <FrequencyBadge value={sub.frequency} />
                        </td>
                        <td className="px-4 py-3.5">
                          <ClassificationBadge value={sub.classification} />
                        </td>
                        <td className="px-4 py-3.5">
                          <PriceStatusBadge
                            value={sub.amount_analysis.price_status}
                            pctChange={sub.amount_analysis.percentage_change}
                          />
                        </td>
                        <td className="px-4 py-3.5">
                          <ConfidenceMeter score={sub.confidence.confidence_score} />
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
    </div>
  );
}
