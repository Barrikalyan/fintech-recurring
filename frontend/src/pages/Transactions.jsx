import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowUpDown,
  ChevronLeft,
  ChevronRight,
  ReceiptText,
  RefreshCw,
  Search,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import {
  deleteTransactionById,
  fetchTransactions,
  fetchUploads,
  formatMoney,
} from '../api/transactions'
import ConfirmDialog from '../components/ConfirmDialog'
import EmptyState from '../components/EmptyState'
import { TableSkeleton } from '../components/SkeletonLoader'

export default function Transactions() {
  const [searchParams, setSearchParams] = useSearchParams()

  const [transactions, setTransactions] = useState([])
  const [uploads, setUploads] = useState([])
  const [total, setTotal] = useState(0)
  const [isLoading, setIsLoading] = useState(true)
  const [errorMsg, setErrorMsg] = useState('')

  const [search, setSearch] = useState(searchParams.get('q') || '')
  const [merchantFilter, setMerchantFilter] = useState(searchParams.get('merchant') || '')
  const [uploadFilter, setUploadFilter] = useState(searchParams.get('upload_id') || '')
  const [txType, setTxType] = useState('ALL')
  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [sortBy, setSortBy] = useState('date')
  const [sortDir, setSortDir] = useState('asc')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)
  const [selectedTx, setSelectedTx] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [isDeleting, setIsDeleting] = useState(false)

  useEffect(() => {
    let active = true
    fetchUploads()
      .then((rows) => {
        if (active) setUploads(Array.isArray(rows) ? rows : [])
      })
      .catch(() => {
        if (active) setUploads([])
      })
    return () => {
      active = false
    }
  }, [])

  const loadTransactions = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const data = await fetchTransactions({
        limit: pageSize,
        offset: (page - 1) * pageSize,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        transaction_type: txType !== 'ALL' ? txType : undefined,
        merchant: merchantFilter.trim() || undefined,
        q: search.trim() || undefined,
        upload_id: uploadFilter || undefined,
        sort_by: sortBy,
        sort_order: sortDir,
      })
      setTransactions(Array.isArray(data?.items) ? data.items : [])
      setTotal(Number(data?.total ?? 0))
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to load transactions.')
      setErrorMsg(parsed.message)
      setTransactions([])
      setTotal(0)
    } finally {
      setIsLoading(false)
    }
  }, [page, pageSize, startDate, endDate, txType, merchantFilter, search, uploadFilter, sortBy, sortDir])

  useEffect(() => {
    loadTransactions()
  }, [loadTransactions])

  const selectedUploadMeta = useMemo(
    () => uploads.find((u) => u.id === uploadFilter) || null,
    [uploads, uploadFilter]
  )

  const totalPages = Math.max(1, Math.ceil(total / pageSize))
  const safePage = Math.min(page, totalPages)

  const toggleSort = (field) => {
    setPage(1)
    if (sortBy === field) {
      setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))
    } else {
      setSortBy(field)
      setSortDir(field === 'date' ? 'asc' : 'desc')
    }
  }

  const clearFilters = () => {
    setSearch('')
    setMerchantFilter('')
    setUploadFilter('')
    setTxType('ALL')
    setStartDate('')
    setEndDate('')
    setSortBy('date')
    setSortDir('asc')
    setPage(1)
    setSearchParams({})
  }

  const handleConfirmDeleteTx = async () => {
    if (!deleteTarget) return
    setIsDeleting(true)
    try {
      await deleteTransactionById(deleteTarget.id)
      toast.success('Transaction deleted.')
      if (selectedTx?.id === deleteTarget.id) setSelectedTx(null)
      await loadTransactions()
    } catch (err) {
      const parsed = extractApiError(err, 'Failed to delete transaction.')
      toast.error(parsed.message)
    } finally {
      setIsDeleting(false)
      setDeleteTarget(null)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs sm:px-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Statement Slip Scope
          </p>
          <p className="text-xs text-slate-500">
            {selectedUploadMeta
              ? `Viewing single slip: ${selectedUploadMeta.original_filename || 'Statement'} (${selectedUploadMeta.imported_rows} imported, ${selectedUploadMeta.duplicate_rows} duplicate skipped)`
              : 'Viewing all uploaded statement slips combined, deduplicated, and arranged chronologically.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={uploadFilter}
            onChange={(e) => {
              const nextVal = e.target.value
              setUploadFilter(nextVal)
              setPage(1)
              const nextParams = new URLSearchParams(searchParams)
              if (nextVal) nextParams.set('upload_id', nextVal)
              else nextParams.delete('upload_id')
              setSearchParams(nextParams)
            }}
            aria-label="Filter by uploaded statement slip"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          >
            <option value="">
              All Slips Combined ({uploads.length} {uploads.length === 1 ? 'file' : 'files'})
            </option>
            {uploads.map((u) => (
              <option key={u.id} value={u.id}>
                {u.original_filename || 'Statement'} ({u.imported_rows} txns)
              </option>
            ))}
          </select>

          <select
            value={`${sortBy}:${sortDir}`}
            onChange={(e) => {
              const [nextBy, nextDir] = e.target.value.split(':')
              setSortBy(nextBy)
              setSortDir(nextDir)
              setPage(1)
            }}
            aria-label="Sort transactions"
            className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          >
            <option value="date:asc">Chronological (Oldest → Newest)</option>
            <option value="date:desc">Newest → Oldest</option>
            <option value="amount:desc">Amount: High → Low</option>
            <option value="amount:asc">Amount: Low → High</option>
          </select>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-12">
          <div className="relative md:col-span-3">
            <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search description..."
              aria-label="Search transaction description"
              className="w-full rounded-xl border border-slate-300 bg-white py-2 pr-4 pl-10 text-sm text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div className="md:col-span-2">
            <input
              type="text"
              value={merchantFilter}
              onChange={(e) => {
                setMerchantFilter(e.target.value)
                setPage(1)
              }}
              placeholder="Exact merchant (e.g. Netflix)"
              aria-label="Filter by exact normalized merchant"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder-slate-400 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div className="md:col-span-2">
            <select
              value={txType}
              onChange={(e) => {
                setTxType(e.target.value)
                setPage(1)
              }}
              aria-label="Filter by transaction type"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            >
              <option value="ALL">All Types</option>
              <option value="DEBIT">Debit Only</option>
              <option value="CREDIT">Credit Only</option>
            </select>
          </div>

          <div className="md:col-span-2">
            <input
              type="date"
              value={startDate}
              onChange={(e) => {
                setStartDate(e.target.value)
                setPage(1)
              }}
              aria-label="Start date"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div className="md:col-span-2">
            <input
              type="date"
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value)
                setPage(1)
              }}
              aria-label="End date"
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
            />
          </div>

          <div className="flex gap-2 md:col-span-1">
            <button
              type="button"
              onClick={clearFilters}
              className="flex-1 rounded-xl border border-slate-200 bg-white px-2.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Reset
            </button>
            <button
              type="button"
              onClick={loadTransactions}
              aria-label="Refresh transactions"
              className="rounded-xl border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-50"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>

      {isLoading ? (
        <TableSkeleton rows={8} />
      ) : errorMsg ? (
        <div
          role="alert"
          className="flex flex-col items-center justify-center rounded-2xl border border-rose-200 bg-white p-10 text-center"
        >
          <AlertCircle className="mb-3 h-8 w-8 text-rose-500" />
          <h3 className="text-base font-semibold text-slate-900">Could not load transactions</h3>
          <p className="mt-1 max-w-md text-sm text-slate-600">{errorMsg}</p>
          <button
            type="button"
            onClick={loadTransactions}
            className="mt-4 inline-flex items-center gap-2 rounded-xl bg-[#0B1528] px-4 py-2 text-sm font-semibold text-white hover:bg-[#13223d]"
          >
            <RefreshCw className="h-4 w-4" />
            <span>Try Again</span>
          </button>
        </div>
      ) : transactions.length === 0 ? (
        <EmptyState
          icon={ReceiptText}
          title="No transactions found"
          description="No transactions matched your current filters, or no bank statements have been uploaded yet."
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
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('date')}
                      className="inline-flex items-center gap-1 hover:text-slate-900"
                    >
                      <span>Date</span>
                      <ArrowUpDown className="h-3.5 w-3.5" />
                    </button>
                  </th>
                  <th className="px-5 py-3.5">Merchant</th>
                  <th className="px-5 py-3.5">Description</th>
                  <th className="px-5 py-3.5">Type</th>
                  <th className="px-5 py-3.5 text-right">
                    <button
                      type="button"
                      onClick={() => toggleSort('amount')}
                      className="inline-flex items-center gap-1 hover:text-slate-900"
                    >
                      <span>Amount</span>
                      <ArrowUpDown className="h-3.5 w-3.5" />
                    </button>
                  </th>
                  <th className="px-5 py-3.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {transactions.map((tx) => {
                  const isCredit = tx.transaction_type === 'CREDIT'
                  return (
                    <tr
                      key={tx.id}
                      onClick={() => setSelectedTx(tx)}
                      className="cursor-pointer transition hover:bg-emerald-50/40"
                    >
                      <td className="whitespace-nowrap px-5 py-3.5 text-slate-600 tabular-nums">
                        {tx.transaction_date}
                      </td>
                      <td className="px-5 py-3.5 font-medium text-slate-900">
                        {tx.merchant_name || 'Unclassified'}
                      </td>
                      <td className="max-w-sm truncate px-5 py-3.5 text-slate-600">
                        {tx.description}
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
                        className={`whitespace-nowrap px-5 py-3.5 text-right font-semibold tabular-nums ${
                          isCredit ? 'text-emerald-600' : 'text-slate-900'
                        }`}
                      >
                        {isCredit ? '+' : '-'}
                        {formatMoney(tx.amount)}
                      </td>
                      <td className="px-5 py-3.5 text-right" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(tx)}
                          aria-label={`Delete transaction ${tx.id}`}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50/60 px-5 py-3">
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <span>
                Showing {(safePage - 1) * pageSize + 1}–{Math.min(safePage * pageSize, total)} of {total}
              </span>
              <select
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value))
                  setPage(1)
                }}
                aria-label="Rows per page"
                className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700"
              >
                <option value={10}>10 / page</option>
                <option value={25}>25 / page</option>
                <option value={50}>50 / page</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                disabled={safePage <= 1}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span>Prev</span>
              </button>
              <span className="text-xs font-medium text-slate-600 tabular-nums">
                Page {safePage} of {totalPages}
              </span>
              <button
                type="button"
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                disabled={safePage >= totalPages}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40"
              >
                <span>Next</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}

      {selectedTx ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-end bg-slate-950/40 backdrop-blur-xs"
          role="dialog"
          aria-modal="true"
          aria-labelledby="tx-detail-title"
        >
          <div className="h-full w-full max-w-md overflow-y-auto bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 pb-4">
              <h3 id="tx-detail-title" className="text-base font-semibold text-slate-900">
                Transaction Details
              </h3>
              <button
                type="button"
                onClick={() => setSelectedTx(null)}
                aria-label="Close transaction details"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <dl className="mt-5 space-y-4 text-sm">
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Amount</dt>
                <dd className="mt-1 text-2xl font-bold text-slate-900 tabular-nums">
                  {formatMoney(selectedTx.amount)}{' '}
                  <span className="text-xs font-semibold text-slate-500">
                    ({selectedTx.transaction_type})
                  </span>
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Merchant</dt>
                <dd className="mt-1 font-medium text-slate-900">
                  {selectedTx.merchant_name || 'Unclassified'}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Original Description</dt>
                <dd className="mt-1 rounded-xl bg-slate-50 p-3 font-mono text-xs text-slate-700">
                  {selectedTx.description}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Transaction Date</dt>
                <dd className="mt-1 text-slate-800 tabular-nums">{selectedTx.transaction_date}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Transaction ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-slate-600">{selectedTx.id}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase text-slate-400">Upload Batch ID</dt>
                <dd className="mt-1 break-all font-mono text-xs text-slate-600">{selectedTx.upload_id}</dd>
              </div>
            </dl>
          </div>
        </div>
      ) : null}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete transaction?"
        description="This permanently removes the transaction. Note: re-uploading the exact same statement later may re-import it."
        confirmLabel="Delete"
        isBusy={isDeleting}
        onConfirm={handleConfirmDeleteTx}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}
