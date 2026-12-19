import React from "react";
import { BarChart3, CalendarRange, TrendingUp, Wallet } from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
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
  formatCompactCurrency,
  formatCurrency,
  formatMonth,
} from "../utils/format";

function MoneyTooltip({ active, payload, label, currency }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-xl border border-slate-700 bg-[#0d172c] px-3 py-2 text-xs shadow-xl">
      <p className="mb-1 font-medium text-slate-300">{label}</p>
      {payload.map((entry, idx) => (
        <p key={idx} className="text-white tabular-nums">
          <span className="text-slate-400">{entry.name}: </span>
          {formatCurrency(entry.value, currency)}
        </p>
      ))}
    </div>
  );
}

export default function AnalyticsPage({
  loading,
  summaryData,
  onNavigate,
  onSelectMerchant,
}) {
  if (loading) return <LoadingSpinner label="Loading expense analytics..." />;

  if (!summaryData) {
    return (
      <EmptyState
        icon={BarChart3}
        title="No expense summary available"
        description="Upload transactions and run subscription detection to view monthly and annual expense analytics."
        actionLabel="Go to Subscriptions"
        onAction={() => onNavigate("subscriptions")}
      />
    );
  }

  const currency = summaryData.currency || "INR";
  const est = summaryData.estimates;
  const act = summaryData.actual_historical_expenditure;

  const merchantBars = (summaryData.merchant_wise_expenditure || []).map((m) => ({
    name: m.merchant.length > 14 ? `${m.merchant.slice(0, 14)}…` : m.merchant,
    merchant: m.merchant,
    monthly: m.estimated_monthly_equivalent,
    annual: m.estimated_annual_equivalent,
  }));

  const monthlyTrend = (summaryData.monthly_subscription_breakdown || []).map((b) => ({
    monthLabel: formatMonth(b.month),
    spend: b.actual_recurring_spend,
    txns: b.transaction_count,
  }));

  return (
    <div className="space-y-6">
      {/* KPI cards separating Estimates vs Actuals */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Est. Monthly Expense"
          value={formatCurrency(est.estimated_monthly_recurring_expense, currency)}
          subtitle={`Confirmed: ${formatCompactCurrency(
            est.confirmed_only_monthly_expense,
            currency
          )} • Possible: ${formatCompactCurrency(est.possible_only_monthly_expense, currency)}`}
          icon={Wallet}
          accent="sky"
        />
        <StatCard
          title="Est. Annual Expense"
          value={formatCurrency(est.estimated_annual_recurring_expense, currency)}
          subtitle="Forward-looking 12-month estimate"
          icon={TrendingUp}
          accent="indigo"
        />
        <StatCard
          title="Actual Recurring Spend"
          value={formatCurrency(act.actual_recurring_spend, currency)}
          subtitle="Observed in uploaded CSV history"
          icon={CalendarRange}
          accent="emerald"
        />
        <StatCard
          title="Non-Recurring Debits"
          value={formatCurrency(act.actual_non_recurring_debit_spend, currency)}
          subtitle="One-time & irregular (excluded from totals)"
          icon={BarChart3}
          accent="amber"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Actual monthly historical recurring spend */}
        <div className="fintech-card rounded-2xl p-5">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-white">
              Actual Monthly Recurring Spend Trend
            </h2>
            <p className="text-xs text-slate-400">
              Historical observed recurring debits grouped by calendar month
            </p>
          </div>
          {monthlyTrend.length === 0 ? (
            <p className="py-16 text-center text-sm text-slate-400">
              No monthly historical breakdown available.
            </p>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={monthlyTrend} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#6366f1" stopOpacity={0.38} />
                      <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
                  <XAxis
                    dataKey="monthLabel"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    axisLine={{ stroke: "#1e293b" }}
                    tickLine={false}
                  />
                  <YAxis
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => formatCompactCurrency(v, currency)}
                  />
                  <Tooltip content={<MoneyTooltip currency={currency} />} />
                  <Area
                    type="monotone"
                    dataKey="spend"
                    name="Actual Spend"
                    stroke="#818cf8"
                    strokeWidth={2.5}
                    fill="url(#trendGrad)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* Merchant-wise estimated annual expenditure */}
        <div className="fintech-card rounded-2xl p-5">
          <div className="mb-4">
            <h2 className="text-sm font-semibold text-white">
              Merchant-Wise Estimated Annual Spend
            </h2>
            <p className="text-xs text-slate-400">
              Annualized run-rate per recurring merchant
            </p>
          </div>
          {merchantBars.length === 0 ? (
            <p className="py-16 text-center text-sm text-slate-400">
              No recurring merchants to chart.
            </p>
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={merchantBars.slice(0, 10)}
                  layout="vertical"
                  margin={{ top: 4, right: 16, left: 10, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                  <XAxis
                    type="number"
                    tick={{ fill: "#94a3b8", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                    tickFormatter={(v) => formatCompactCurrency(v, currency)}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={108}
                    tick={{ fill: "#cbd5e1", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip content={<MoneyTooltip currency={currency} />} />
                  <Bar dataKey="annual" name="Est. Annual" radius={[0, 6, 6, 0]} barSize={16}>
                    {merchantBars.slice(0, 10).map((_, idx) => (
                      <Cell key={idx} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Full merchant breakdown table */}
      <div className="fintech-card overflow-hidden rounded-2xl">
        <div className="border-b border-slate-800/80 px-5 py-4">
          <h2 className="text-sm font-semibold text-white">
            Complete Merchant-Wise Recurring Expenditure
          </h2>
          <p className="text-xs text-slate-400">
            Estimates use latest amount for fixed subscriptions and average amount for variable bills
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3 font-medium">Merchant</th>
                <th className="px-4 py-3 font-medium">Frequency</th>
                <th className="px-4 py-3 font-medium">Price Status</th>
                <th className="px-4 py-3 font-medium text-right">Est. Monthly</th>
                <th className="px-4 py-3 font-medium text-right">Est. Annual</th>
                <th className="px-4 py-3 font-medium text-right">Actual Historical</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {(summaryData.merchant_wise_expenditure || []).map((row) => (
                <tr
                  key={row.merchant}
                  onClick={() => onSelectMerchant(row.merchant)}
                  className="cursor-pointer transition hover:bg-sky-500/5"
                >
                  <td className="px-4 py-3">
                    <p className="font-medium text-white">{row.merchant}</p>
                    <p className="text-[11px] text-slate-500">
                      {row.category} • Basis: {row.normalization_basis.replace("_", " ")}
                    </p>
                  </td>
                  <td className="px-4 py-3">
                    <FrequencyBadge value={row.frequency} />
                  </td>
                  <td className="px-4 py-3">
                    <PriceStatusBadge value={row.price_status} />
                  </td>
                  <td className="px-4 py-3 text-right font-semibold text-white tabular-nums">
                    {formatCurrency(row.estimated_monthly_equivalent, currency)}
                  </td>
                  <td className="px-4 py-3 text-right text-slate-200 tabular-nums">
                    {formatCurrency(row.estimated_annual_equivalent, currency)}
                  </td>
                  <td className="px-4 py-3 text-right text-slate-400 tabular-nums">
                    {formatCurrency(row.actual_historical_spend, currency)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Assumptions */}
      {summaryData.assumptions?.length > 0 && (
        <div className="fintech-card rounded-2xl p-5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Calculation Assumptions (from Backend)
          </h3>
          <ul className="mt-3 grid grid-cols-1 gap-1.5 text-xs text-slate-400 md:grid-cols-2">
            {summaryData.assumptions.map((line, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-sky-400/70" />
                <span>{line}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
