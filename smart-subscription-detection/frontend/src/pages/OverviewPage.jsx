import React from "react";
import {
  ArrowDownRight,
  ArrowUpRight,
  CalendarClock,
  CreditCard,
  Repeat,
  TrendingUp,
  Wallet,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import StatCard from "../components/StatCard";
import { EmptyState, LoadingSpinner } from "../components/StateViews";
import { FrequencyBadge, PriceStatusBadge } from "../components/StatusBadge";
import {
  CHART_COLORS,
  FREQUENCY_LABELS,
  formatCompactCurrency,
  formatCurrency,
} from "../utils/format";

function ChartTooltip({ active, payload, label, currency = "INR" }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-slate-700 bg-[#0d172c] px-3 py-2 shadow-xl">
      {label && <p className="mb-1 text-xs font-medium text-slate-300">{label}</p>}
      {payload.map((entry, idx) => (
        <p key={idx} className="text-xs text-white tabular-nums">
          <span className="text-slate-400">{entry.name}: </span>
          {entry.payload?.isCount
            ? `${entry.value} subscription${entry.value === 1 ? "" : "s"}`
            : formatCurrency(entry.value, currency)}
        </p>
      ))}
    </div>
  );
}

export default function OverviewPage({
  loading,
  transactionsData,
  subscriptionsData,
  summaryData,
  onNavigate,
  onSelectMerchant,
  onDetect,
  detecting,
}) {
  if (loading) return <LoadingSpinner label="Loading overview from backend..." />;

  const totalTransactions = transactionsData?.total_stored ?? 0;
  const currency = summaryData?.currency || "INR";

  if (!totalTransactions) {
    return (
      <EmptyState
        icon={CreditCard}
        title="No transactions uploaded yet"
        description="Upload a bank transaction CSV file to begin detecting recurring payments, price changes, and monthly subscription expenses."
        actionLabel="Upload CSV Transactions"
        onAction={() => onNavigate("upload")}
      />
    );
  }

  const recurringSubs = (subscriptionsData?.subscriptions || []).filter(
    (s) => s.is_recurring_candidate
  );

  const frequencyCounts = recurringSubs.reduce((acc, item) => {
    const key = item.frequency || "irregular";
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});

  const frequencyChartData = Object.entries(frequencyCounts).map(([freq, count]) => ({
    name: FREQUENCY_LABELS[freq] || freq,
    value: count,
    isCount: true,
  }));

  const merchantChartData = (summaryData?.merchant_wise_expenditure || [])
    .slice(0, 8)
    .map((m) => ({
      name: m.merchant.length > 14 ? `${m.merchant.slice(0, 14)}…` : m.merchant,
      fullName: m.merchant,
      monthly: m.estimated_monthly_equivalent,
    }));

  const costChanges = summaryData?.potential_cost_changes || [];

  return (
    <div className="space-y-6">
      {/* KPI cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Transactions"
          value={totalTransactions.toLocaleString("en-IN")}
          subtitle={`${transactionsData?.eligible_debit_count ?? 0} clean debits • ${
            transactionsData?.duplicate_count ?? 0
          } duplicates`}
          icon={CreditCard}
          accent="sky"
        />
        <StatCard
          title="Recurring Subscriptions"
          value={summaryData?.counts?.total_detected_recurring ?? recurringSubs.length}
          subtitle={
            summaryData
              ? `${summaryData.counts.confirmed_recurring_count} confirmed • ${summaryData.counts.possible_recurring_count} possible`
              : "Run detection to analyze"
          }
          icon={Repeat}
          accent="indigo"
        />
        <StatCard
          title="Monthly Recurring"
          value={
            summaryData
              ? formatCurrency(summaryData.estimates.estimated_monthly_recurring_expense, currency)
              : "—"
          }
          subtitle={
            summaryData
              ? `Confirmed: ${formatCompactCurrency(
                  summaryData.estimates.confirmed_only_monthly_expense,
                  currency
                )}/mo`
              : "Pending detection"
          }
          icon={Wallet}
          accent="emerald"
        />
        <StatCard
          title="Estimated Annual"
          value={
            summaryData
              ? formatCurrency(summaryData.estimates.estimated_annual_recurring_expense, currency)
              : "—"
          }
          subtitle={
            summaryData
              ? `Actual observed: ${formatCompactCurrency(
                  summaryData.actual_historical_expenditure.actual_recurring_spend,
                  currency
                )}`
              : "Pending detection"
          }
          icon={TrendingUp}
          accent="amber"
        />
      </div>

      {/* Prompt to run detection if transactions exist without results */}
      {!summaryData && (
        <div className="fintech-card flex flex-col gap-4 rounded-2xl p-6 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h3 className="text-base font-semibold text-white">
              Transactions are ready for analysis
            </h3>
            <p className="mt-1 text-sm text-slate-400">
              {totalTransactions} processed transactions found. Run subscription detection to
              populate charts and expense summaries.
            </p>
          </div>
          <button
            onClick={onDetect}
            disabled={detecting}
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:opacity-60"
          >
            <Repeat className={`h-4 w-4 ${detecting ? "animate-spin" : ""}`} />
            {detecting ? "Detecting..." : "Detect Subscriptions"}
          </button>
        </div>
      )}

      {summaryData && (
        <>
          {/* Charts row */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
            {/* Merchant-wise breakdown */}
            <div className="fintech-card rounded-2xl p-5 xl:col-span-2">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Top Recurring Merchants (Monthly Equivalent)
                  </h2>
                  <p className="text-xs text-slate-400">
                    Normalized from weekly, biweekly, monthly, quarterly, half-yearly & yearly cycles
                  </p>
                </div>
                <button
                  onClick={() => onNavigate("analytics")}
                  className="text-xs font-medium text-sky-400 hover:text-sky-300"
                >
                  Full analytics →
                </button>
              </div>
              {merchantChartData.length === 0 ? (
                <div className="flex h-64 items-center justify-center text-sm text-slate-400">
                  No recurring merchants detected yet.
                </div>
              ) : (
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={merchantChartData} margin={{ top: 8, right: 12, left: 0, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                      <XAxis
                        dataKey="name"
                        tick={{ fill: "#94a3b8", fontSize: 11 }}
                        axisLine={{ stroke: "#1e293b" }}
                        tickLine={false}
                        angle={-20}
                        textAnchor="end"
                        interval={0}
                      />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                        tickFormatter={(v) => formatCompactCurrency(v, currency)}
                      />
                      <Tooltip
                        content={<ChartTooltip currency={currency} />}
                        cursor={{ fill: "rgba(56, 189, 248, 0.06)" }}
                      />
                      <Bar dataKey="monthly" name="Monthly Equivalent" radius={[6, 6, 0, 0]} maxBarSize={44}>
                        {merchantChartData.map((_, idx) => (
                          <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {/* Frequency distribution */}
            <div className="fintech-card rounded-2xl p-5">
              <div className="mb-4">
                <h2 className="text-sm font-semibold text-white">
                  Payment Frequency Distribution
                </h2>
                <p className="text-xs text-slate-400">
                  Count of detected recurring candidates by billing cycle
                </p>
              </div>
              {frequencyChartData.length === 0 ? (
                <div className="flex h-64 items-center justify-center text-sm text-slate-400">
                  No recurring frequencies to display.
                </div>
              ) : (
                <div className="h-72 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={frequencyChartData}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="46%"
                        innerRadius={56}
                        outerRadius={86}
                        paddingAngle={3}
                        stroke="rgba(7, 13, 26, 0.9)"
                        strokeWidth={2}
                      >
                        {frequencyChartData.map((_, idx) => (
                          <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip content={<ChartTooltip currency={currency} />} />
                      <Legend
                        verticalAlign="bottom"
                        iconType="circle"
                        iconSize={8}
                        formatter={(value) => <span className="text-xs text-slate-300">{value}</span>}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>
          </div>

          {/* Bottom row: Recent price changes + Top subscriptions quick list */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            {/* Price changes */}
            <div className="fintech-card rounded-2xl p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-white">Detected Price Changes</h2>
                  <p className="text-xs text-slate-400">
                    Confirmed step increases and decreases (variable utility bills excluded)
                  </p>
                </div>
              </div>
              {costChanges.length === 0 ? (
                <p className="py-8 text-center text-sm text-slate-400">
                  No confirmed subscription price changes detected.
                </p>
              ) : (
                <div className="space-y-3">
                  {costChanges.map((change) => {
                    const isUp = change.price_status === "price_increased";
                    return (
                      <button
                        key={change.merchant}
                        onClick={() => onSelectMerchant(change.merchant)}
                        className="flex w-full items-center justify-between gap-4 rounded-xl border border-slate-800/80 bg-slate-900/50 p-3.5 text-left transition hover:border-sky-500/40 hover:bg-slate-900/80"
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <div
                            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border ${
                              isUp
                                ? "border-rose-500/25 bg-rose-500/10 text-rose-400"
                                : "border-sky-500/25 bg-sky-500/10 text-sky-400"
                            }`}
                          >
                            {isUp ? (
                              <ArrowUpRight className="h-4 w-4" />
                            ) : (
                              <ArrowDownRight className="h-4 w-4" />
                            )}
                          </div>
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-white">
                              {change.merchant}
                            </p>
                            <p className="text-xs text-slate-400 tabular-nums">
                              {formatCurrency(change.previous_amount, currency)} →{" "}
                              {formatCurrency(change.latest_amount, currency)}
                            </p>
                          </div>
                        </div>
                        <div className="text-right shrink-0">
                          <PriceStatusBadge
                            value={change.price_status}
                            pctChange={change.percentage_change}
                          />
                          <p className="mt-1 text-[11px] text-slate-400 tabular-nums">
                            {isUp ? "+" : ""}
                            {formatCurrency(change.estimated_annual_impact, currency)}/yr
                          </p>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Upcoming / Merchant-wise breakdown preview */}
            <div className="fintech-card rounded-2xl p-5">
              <div className="mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold text-white">
                    Merchant-Wise Breakdown
                  </h2>
                  <p className="text-xs text-slate-400">
                    Click any subscription to inspect payment history and evidence
                  </p>
                </div>
                <button
                  onClick={() => onNavigate("subscriptions")}
                  className="text-xs font-medium text-sky-400 hover:text-sky-300"
                >
                  View all →
                </button>
              </div>
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {(summaryData.merchant_wise_expenditure || []).slice(0, 8).map((item) => (
                  <button
                    key={item.merchant}
                    onClick={() => onSelectMerchant(item.merchant)}
                    className="flex w-full items-center justify-between gap-3 rounded-xl border border-slate-800/70 bg-slate-900/40 px-3.5 py-2.5 text-left transition hover:border-sky-500/35 hover:bg-slate-900/80"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">
                        {item.merchant}
                      </p>
                      <div className="mt-1 flex items-center gap-2">
                        <FrequencyBadge value={item.frequency} />
                        <span className="text-[11px] text-slate-500">
                          {item.transaction_count} payments
                        </span>
                      </div>
                    </div>
                    <div className="text-right shrink-0">
                      <p className="text-sm font-semibold text-white tabular-nums">
                        {formatCurrency(item.estimated_monthly_equivalent, currency)}
                        <span className="text-[11px] font-normal text-slate-400">/mo</span>
                      </p>
                      <p className="text-[11px] text-slate-400 tabular-nums flex items-center justify-end gap-1">
                        <CalendarClock className="h-3 w-3" />
                        {formatCompactCurrency(item.estimated_annual_equivalent, currency)}/yr
                      </p>
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
