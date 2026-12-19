import React, { useMemo, useState } from "react";
import { AlertTriangle, ListOrdered, Search } from "lucide-react";
import { EmptyState, LoadingSpinner } from "../components/StateViews";
import { TxnTypeBadge } from "../components/StatusBadge";
import { formatCurrency, formatDate } from "../utils/format";

export default function TransactionsPage({ loading, transactionsData, onNavigate }) {
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [showInvalid, setShowInvalid] = useState(false);

  const transactions = transactionsData?.transactions || [];
  const invalidRecords = transactionsData?.invalid_records || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return transactions.filter((t) => {
      if (typeFilter !== "all" && t.transaction_type !== typeFilter) return false;
      if (statusFilter === "eligible" && !t.eligible_for_detection) return false;
      if (statusFilter === "duplicates" && !t.is_duplicate) return false;
      if (statusFilter === "refunds" && !t.is_refund) return false;
      if (statusFilter === "unknown" && t.is_known_merchant) return false;
      if (q) {
        const haystack = `${t.description} ${t.normalized_merchant} ${t.merchant_category} ${
          t.transaction_reference || ""
        }`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }, [transactions, search, typeFilter, statusFilter]);

  if (loading) return <LoadingSpinner label="Fetching transaction history..." />;

  if (!transactions.length && !invalidRecords.length) {
    return (
      <EmptyState
        icon={ListOrdered}
        title="No transactions found"
        description="Upload a CSV file to view cleaned, normalized, and deduplicated transaction records."
        actionLabel="Upload Transactions"
        onAction={() => onNavigate("upload")}
      />
    );
  }

  return (
    <div className="space-y-5">
      {/* Compact metrics strip */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {[
          { label: "Total Stored", value: transactionsData.total_stored, color: "text-white" },
          {
            label: "Eligible Debits",
            value: transactionsData.eligible_debit_count,
            color: "text-sky-400",
          },
          { label: "Credits", value: transactionsData.credit_count, color: "text-emerald-400" },
          {
            label: "Duplicates",
            value: transactionsData.duplicate_count,
            color: "text-amber-400",
          },
          {
            label: "Invalid Rows",
            value: invalidRecords.length,
            color: invalidRecords.length > 0 ? "text-rose-400" : "text-slate-300",
          },
        ].map((stat) => (
          <div key={stat.label} className="fintech-card rounded-xl px-4 py-3">
            <p className="text-[11px] uppercase tracking-wider text-slate-400">{stat.label}</p>
            <p className={`mt-1 text-xl font-bold tabular-nums ${stat.color}`}>{stat.value}</p>
          </div>
        ))}
      </div>

      {/* Controls */}
      <div className="fintech-card flex flex-col gap-3 rounded-2xl p-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search merchant, description, category, or reference..."
            className="w-full rounded-xl border border-slate-700/80 bg-slate-900/70 py-2 pl-9 pr-3 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="all">All Types</option>
            <option value="debit">Debits Only</option>
            <option value="credit">Credits Only</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="all">All Statuses</option>
            <option value="eligible">Eligible for Detection</option>
            <option value="duplicates">Duplicates Only</option>
            <option value="refunds">Refunds / Reversals</option>
            <option value="unknown">Unknown Merchants</option>
          </select>

          {invalidRecords.length > 0 && (
            <button
              onClick={() => setShowInvalid((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                showInvalid
                  ? "border-rose-500/40 bg-rose-500/15 text-rose-200"
                  : "border-slate-700/80 bg-slate-900/70 text-slate-300 hover:border-rose-500/40"
              }`}
            >
              <AlertTriangle className="h-3.5 w-3.5" />
              {showInvalid ? "Hide Invalid" : `Invalid (${invalidRecords.length})`}
            </button>
          )}
        </div>
      </div>

      {/* Invalid rows drawer */}
      {showInvalid && invalidRecords.length > 0 && (
        <div className="fintech-card rounded-2xl border-rose-500/30 p-4">
          <h3 className="mb-3 text-sm font-semibold text-rose-300">
            Rejected Invalid CSV Records ({invalidRecords.length})
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-slate-400">
                <tr>
                  <th className="py-2 pr-4 font-medium">Row</th>
                  <th className="py-2 pr-4 font-medium">Validation Errors</th>
                  <th className="py-2 font-medium">Raw CSV Values</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {invalidRecords.map((rec) => (
                  <tr key={rec.row_number}>
                    <td className="py-2 pr-4 font-mono text-rose-300">#{rec.row_number}</td>
                    <td className="py-2 pr-4 text-rose-200">{rec.errors.join("; ")}</td>
                    <td className="py-2 font-mono text-[11px] text-slate-400">
                      {JSON.stringify(rec.raw_data)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Main table */}
      <div className="fintech-card overflow-hidden rounded-2xl">
        <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-3">
          <p className="text-xs text-slate-400">
            Showing <span className="font-semibold text-white">{filtered.length}</span> of{" "}
            <span className="font-semibold text-white">{transactions.length}</span> transactions
          </p>
          {transactionsData?.upload_metadata?.filename && (
            <p className="text-[11px] text-slate-500">
              Source: {transactionsData.upload_metadata.filename}
            </p>
          )}
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3 font-medium">Date</th>
                <th className="px-4 py-3 font-medium">Merchant (Normalized)</th>
                <th className="px-4 py-3 font-medium">Original Description</th>
                <th className="px-4 py-3 font-medium">Type / Status</th>
                <th className="px-4 py-3 font-medium text-right">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-12 text-center text-sm text-slate-400">
                    No transactions match your current search or filter.
                  </td>
                </tr>
              ) : (
                filtered.map((txn) => (
                  <tr
                    key={`${txn.row_number}-${txn.transaction_reference || ""}`}
                    className="transition hover:bg-slate-800/35"
                  >
                    <td className="px-4 py-3 text-xs text-slate-300 whitespace-nowrap tabular-nums">
                      {formatDate(txn.transaction_date)}
                    </td>
                    <td className="px-4 py-3">
                      <p className="text-sm font-medium text-white">{txn.normalized_merchant}</p>
                      <p className="text-[11px] text-slate-500">
                        {txn.merchant_category}
                        {!txn.is_known_merchant && " • Uncataloged"}
                      </p>
                    </td>
                    <td className="px-4 py-3 max-w-xs">
                      <p className="truncate text-xs text-slate-300" title={txn.description}>
                        {txn.description}
                      </p>
                      {txn.transaction_reference && (
                        <p className="text-[11px] font-mono text-slate-500">
                          Ref: {txn.transaction_reference}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <TxnTypeBadge
                        type={txn.transaction_type}
                        isDuplicate={txn.is_duplicate}
                        isRefund={txn.is_refund}
                      />
                    </td>
                    <td
                      className={`px-4 py-3 text-right text-sm font-semibold whitespace-nowrap tabular-nums ${
                        txn.transaction_type === "credit" ? "text-emerald-400" : "text-slate-100"
                      }`}
                    >
                      {txn.transaction_type === "credit" ? "+" : ""}
                      {formatCurrency(txn.amount, txn.currency)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
