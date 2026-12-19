import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertCircle,
  ArrowDownRight,
  ArrowLeftRight,
  ArrowUpRight,
  BarChart3,
  FileSpreadsheet,
  RefreshCw,
  UploadCloud,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { extractApiError } from '../api/client'
import {
  fetchTransactions,
  fetchTransactionSummary,
  fetchUploads,
  formatMoney,
} from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'
import StatCard from '../components/StatCard'

export default function Dashboard() {
  const [summary, setSummary] = useState(null)
  const [recentTransactions, setRecentTransactions] = useState([])
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')

  const loadDashboard = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    const activeUpload = selectedUploadId || undefined
    try {
      const [summaryRes, txRes, uploadsRes] = await Promise.allSettled([
        fetchTransactionSummary({ upload_id: activeUpload }),
        fetchTransactions({ limit: 5, offset: 0, sort_by: 'date', sort_order: 'desc', upload_id: activeUpload }),
        fetchUploads(),
      ])

      if (summaryRes.status === 'fulfilled') {
        setSummary(summaryRes.value)
      } else {
        const parsed = extractApiError(summaryRes.reason, 'Failed to load financial summary.')
        setErrorMsg(parsed.message)
        setSummary(null)
      }

      if (txRes.status === 'fulfilled') {
        setRecentTransactions(Array.isArray(txRes.value?.items) ? txRes.value.items : [])
      } else {
        setRecentTransactions([])
      }

      if (uploadsRes.status === 'fulfilled') {
        setUploads(Array.isArray(uploadsRes.value) ? uploadsRes.value : [])
      } else {
        setUploads([])
      }
    } finally {
      setIsLoading(false)
    }
  }, [selectedUploadId])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  const activeUploads = useMemo(
    () => uploads.filter((u) => u.status === 'PENDING' || u.status === 'PROCESSING').length,
    [uploads]
  )

  const monthlyChartData = useMemo(() => {
    if (!summary?.by_month) return []
    return summary.by_month.map((item) => ({
      month: item.month,
      debit: Number.parseFloat(item.debit || '0'),
      credit: Number.parseFloat(item.credit || '0'),
      count: item.count || 0,
    }))
  }, [summary])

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
          className="flex flex-col justify-between gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900 sm:flex-row sm:items-center"
        >
          <div className="flex items-start gap-2.5">
            <AlertCircle className="mt-0.5 h-4.5 w-4.5 shrink-0 text-amber-600" />
            <div>
              <p className="font-semibold">Could not load dashboard metrics</p>
              <p className="text-xs text-amber-800">{errorMsg}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={loadDashboard}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Retry</span>
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Statement Scope
          </p>
          <p className="text-xs text-slate-500">
            {selectedUploadId
              ? 'Viewing totals and charts for one uploaded statement slip.'
              : 'Viewing deduplicated combined totals across all uploaded statement slips.'}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={selectedUploadId}
            onChange={(e) => setSelectedUploadId(e.target.value)}
            aria-label="Select statement slip or combined view"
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
          title="Total Transactions"
          value={(summary?.total_transactions ?? 0).toLocaleString('en-IN')}
          subtitle={
            summary?.date_from && summary?.date_to
              ? `${summary.date_from} to ${summary.date_to}`
              : 'Verified deduplicated records'
          }
          icon={ArrowLeftRight}
          tone="navy"
        />
        <StatCard
          title="Total Debit Amount"
          value={formatMoney(summary?.total_debit ?? '0.00')}
          subtitle="Outgoing expenses & mandates"
          icon={ArrowUpRight}
          tone="rose"
        />
        <StatCard
          title="Total Credit Amount"
          value={formatMoney(summary?.total_credit ?? '0.00')}
          subtitle={`Net: ${formatMoney(summary?.net ?? '0.00')}`}
          icon={ArrowDownRight}
          tone="emerald"
        />
        <StatCard
          title="Active Uploads"
          value={activeUploads.toLocaleString('en-IN')}
          subtitle={`${uploads.length} total statement uploads`}
          icon={FileSpreadsheet}
          tone="amber"
        />
      </div>

      {monthlyChartData.length === 0 ? (
        <EmptyState
          icon={BarChart3}
          title="No transaction analytics yet"
          description="Upload a CSV or XLSX bank statement to populate your monthly spending, cash-flow comparison, and activity charts."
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
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="mb-4">
              <h2 className="text-base font-semibold text-slate-900">Monthly Spending</h2>
              <p className="text-xs text-slate-500">Total debit outflow grouped by month</p>
            </div>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={monthlyChartData}>
                  <defs>
                    <linearGradient id="spendGradient" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip formatter={(val) => formatMoney(val)} />
                  <Area
                    type="monotone"
                    dataKey="debit"
                    name="Debit Spend"
                    stroke="#059669"
                    strokeWidth={2.5}
                    fill="url(#spendGradient)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
            <div className="mb-4">
              <h2 className="text-base font-semibold text-slate-900">Debit vs Credit</h2>
              <p className="text-xs text-slate-500">Monthly inflow and outflow comparison</p>
            </div>
            <div className="h-72">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlyChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip formatter={(val) => formatMoney(val)} />
                  <Legend />
                  <Bar dataKey="debit" name="Debit" fill="#0f172a" radius={[6, 6, 0, 0]} />
                  <Bar dataKey="credit" name="Credit" fill="#10b981" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs lg:col-span-2">
            <div className="mb-4">
              <h2 className="text-base font-semibold text-slate-900">Transaction Activity</h2>
              <p className="text-xs text-slate-500">Number of transactions processed per month</p>
            </div>
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlyChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 12, fill: '#64748b' }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 12, fill: '#64748b' }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Transactions" fill="#059669" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>
        </div>
      )}

      {summary?.top_merchants?.length ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs">
          <div className="mb-4">
            <h2 className="text-base font-semibold text-slate-900">Top Merchants by Debit Spend</h2>
            <p className="text-xs text-slate-500">Top 5 normalized merchants across your ledger</p>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {summary.top_merchants.map((item) => (
              <Link
                key={item.merchant}
                to={`/transactions?merchant=${encodeURIComponent(item.merchant)}`}
                className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3.5 transition hover:border-emerald-300 hover:bg-emerald-50/40"
              >
                <p className="truncate text-sm font-semibold text-slate-900">{item.merchant}</p>
                <p className="mt-1 text-base font-bold text-emerald-700 tabular-nums">
                  {formatMoney(item.total_debit)}
                </p>
                <p className="mt-0.5 text-xs text-slate-500">{item.count} debits</p>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Recent Transactions</h2>
            <p className="text-xs text-slate-500">Latest entries from your uploaded statements</p>
          </div>
          <Link
            to={selectedUploadId ? `/transactions?upload_id=${encodeURIComponent(selectedUploadId)}` : '/transactions'}
            className="text-sm font-semibold text-emerald-600 transition hover:text-emerald-700"
          >
            View All &rarr;
          </Link>
        </div>

        {recentTransactions.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No recent transactions available yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Merchant</th>
                  <th className="px-5 py-3">Description</th>
                  <th className="px-5 py-3">Date</th>
                  <th className="px-5 py-3">Type</th>
                  <th className="px-5 py-3 text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recentTransactions.map((tx) => {
                  const isCredit = tx.transaction_type === 'CREDIT'
                  return (
                    <tr key={tx.id} className="transition hover:bg-slate-50/80">
                      <td className="px-5 py-3.5 font-medium text-slate-900">
                        {tx.merchant_name || 'Unclassified'}
                      </td>
                      <td className="max-w-xs truncate px-5 py-3.5 text-slate-600">
                        {tx.description}
                      </td>
                      <td className="px-5 py-3.5 text-slate-500 tabular-nums">
                        {tx.transaction_date}
                      </td>
                      <td className="px-5 py-3.5">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                            isCredit
                              ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                              : 'bg-slate-100 text-slate-700 ring-1 ring-slate-200'
                          }`}
                        >
                          {tx.transaction_type}
                        </span>
                      </td>
                      <td
                        className={`px-5 py-3.5 text-right font-semibold tabular-nums ${
                          isCredit ? 'text-emerald-600' : 'text-slate-900'
                        }`}
                      >
                        {isCredit ? '+' : '-'}
                        {formatMoney(tx.amount)}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
