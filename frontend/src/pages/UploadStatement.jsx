import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Eye,
  FileSpreadsheet,
  Info,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import { deleteUploadById, fetchUploads, uploadStatementFile } from '../api/transactions'
import ConfirmDialog from '../components/ConfirmDialog'

const ALLOWED_EXTENSIONS = ['.csv', '.xlsx']
const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024 // Matches backend MAX_UPLOAD_MB=5

function formatBytes(bytes) {
  if (!bytes) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const idx = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1)
  return `${(bytes / 1024 ** idx).toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`
}

export default function UploadStatement() {
  const inputRef = useRef(null)
  const navigate = useNavigate()

  const [selectedFile, setSelectedFile] = useState(null)
  const [consent, setConsent] = useState(false)
  const [isDragging, setIsDragging] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [isUploading, setIsUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [uploadResult, setUploadResult] = useState(null)

  const [uploads, setUploads] = useState([])
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [isDeleting, setIsDeleting] = useState(false)

  const loadUploads = useCallback(async () => {
    try {
      const rows = await fetchUploads()
      setUploads(Array.isArray(rows) ? rows : [])
    } catch {
      setUploads([])
    }
  }, [])

  useEffect(() => {
    loadUploads()
  }, [loadUploads])

  const validateAndSelectFile = (file) => {
    setUploadError('')
    setUploadResult(null)
    setUploadProgress(0)

    if (!file) return
    const lowerName = file.name.toLowerCase()
    const hasValidExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext))
    if (!hasValidExt) {
      const msg = 'Unsupported file type. Please select a .csv or .xlsx statement file.'
      setUploadError(msg)
      toast.error(msg)
      return
    }
    if (file.size === 0) {
      const msg = 'The selected file is empty.'
      setUploadError(msg)
      toast.error(msg)
      return
    }
    if (file.size > MAX_FILE_SIZE_BYTES) {
      const msg = `File exceeds the ${formatBytes(MAX_FILE_SIZE_BYTES)} limit.`
      setUploadError(msg)
      toast.error(msg)
      return
    }
    setSelectedFile(file)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setIsDragging(false)
    const droppedFile = e.dataTransfer?.files?.[0]
    validateAndSelectFile(droppedFile)
  }

  const handleUpload = async () => {
    if (!selectedFile) {
      setUploadError('Please choose a statement file first.')
      return
    }
    if (!consent) {
      const msg = 'Please confirm consent to process your statement before uploading.'
      setUploadError(msg)
      toast.error(msg)
      return
    }

    setIsUploading(true)
    setUploadError('')
    setUploadResult(null)
    setUploadProgress(0)

    try {
      const result = await uploadStatementFile(selectedFile, consent, setUploadProgress)
      setUploadProgress(100)
      setUploadResult(result)
      if (result.duplicate_file) {
        toast('Exact file already uploaded — returning existing summary.', { icon: 'ℹ️' })
      } else {
        toast.success(`Imported ${result.imported_rows} transaction(s).`)
      }
      await loadUploads()
    } catch (err) {
      const parsed = extractApiError(err, 'Statement upload failed.')
      setUploadError(parsed.message)
      toast.error(parsed.message)
    } finally {
      setIsUploading(false)
    }
  }

  const clearSelection = () => {
    setSelectedFile(null)
    setUploadError('')
    setUploadProgress(0)
    if (inputRef.current) inputRef.current.value = ''
  }

  const handleConfirmDeleteUpload = async () => {
    if (!deleteTarget) return
    setIsDeleting(true)
    try {
      await deleteUploadById(deleteTarget.id)
      toast.success('Upload and its imported transactions deleted.')
      if (uploadResult?.upload_id === deleteTarget.id) {
        setUploadResult(null)
      }
      await loadUploads()
    } catch (err) {
      const parsed = extractApiError(err, 'Failed to delete upload.')
      toast.error(parsed.message)
    } finally {
      setIsDeleting(false)
      setDeleteTarget(null)
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs sm:p-8">
        <div className="mb-6">
          <h2 className="text-lg font-semibold text-slate-900">Upload Bank or Card Statement</h2>
          <p className="mt-1 text-sm text-slate-500">
            Supported formats: <span className="font-medium text-slate-700">CSV, XLSX</span> (max 5 MB, up to 20,000 rows). Duplicate rows are automatically detected using deterministic SHA-256 fingerprints.
          </p>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault()
            setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click()
          }}
          className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed p-10 text-center transition ${
            isDragging
              ? 'border-emerald-500 bg-emerald-50/70'
              : 'border-slate-300 bg-slate-50/60 hover:border-emerald-400 hover:bg-slate-50'
          }`}
        >
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-700">
            <UploadCloud className="h-6 w-6" />
          </div>
          <p className="text-sm font-semibold text-slate-800">
            Drag and drop your statement here, or{' '}
            <span className="text-emerald-600 underline">browse files</span>
          </p>
          <p className="mt-1 text-xs text-slate-500">.CSV or .XLSX up to 5 MB</p>

          <input
            ref={inputRef}
            type="file"
            accept=".csv,.xlsx"
            onChange={(e) => validateAndSelectFile(e.target.files?.[0])}
            className="hidden"
            aria-label="Select bank statement file"
          />
        </div>

        {selectedFile ? (
          <div className="mt-5 flex items-center justify-between gap-4 rounded-xl border border-slate-200 bg-slate-50 p-4">
            <div className="flex min-w-0 items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600 ring-1 ring-emerald-200">
                <FileSpreadsheet className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-slate-900">{selectedFile.name}</p>
                <p className="text-xs text-slate-500">{formatBytes(selectedFile.size)}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={clearSelection}
              disabled={isUploading}
              aria-label="Remove selected file"
              className="rounded-lg p-2 text-slate-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
            >
              <Trash2 className="h-4 w-4" />
            </button>
          </div>
        ) : null}

        <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 bg-slate-50/80 p-3.5 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
          />
          <span>
            I consent to Smart Fintech Agent parsing and storing transactions from this statement for recurring payment analysis.
          </span>
        </label>

        {isUploading || uploadProgress > 0 ? (
          <div className="mt-5 space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-slate-600">
              <span>{isUploading ? 'Uploading & processing statement...' : 'Upload transfer complete'}</span>
              <span className="tabular-nums">{uploadProgress}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className="h-full rounded-full bg-emerald-600 transition-all duration-200"
                style={{ width: `${uploadProgress}%` }}
              />
            </div>
          </div>
        ) : null}

        {uploadError ? (
          <div
            role="alert"
            className="mt-5 flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-700"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{uploadError}</span>
          </div>
        ) : null}

        <div className="mt-6 flex flex-wrap justify-end gap-3">
          {selectedFile ? (
            <button
              type="button"
              onClick={clearSelection}
              disabled={isUploading}
              className="rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              Clear
            </button>
          ) : null}
          <button
            type="button"
            onClick={handleUpload}
            disabled={!selectedFile || !consent || isUploading}
            className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <UploadCloud className="h-4 w-4" />
            <span>{isUploading ? 'Uploading...' : 'Upload & Process'}</span>
          </button>
        </div>
      </div>

      {uploadResult ? (
        <div className="rounded-2xl border border-emerald-200 bg-white p-6 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div className="flex items-center gap-2.5">
              {uploadResult.duplicate_file ? (
                <Info className="h-5 w-5 text-amber-600" />
              ) : (
                <CheckCircle2 className="h-5 w-5 text-emerald-600" />
              )}
              <div>
                <h3 className="text-base font-semibold text-slate-900">
                  {uploadResult.duplicate_file ? 'Duplicate File Detected (Already Imported)' : 'Upload Summary'}
                </h3>
                <p className="text-xs text-slate-500">
                  Status: <span className="font-semibold text-emerald-700">{uploadResult.status}</span>
                  {uploadResult.date_from && uploadResult.date_to
                    ? ` • Range: ${uploadResult.date_from} to ${uploadResult.date_to}`
                    : ''}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => navigate(`/transactions?upload_id=${encodeURIComponent(uploadResult.upload_id)}`)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
              >
                <Eye className="h-3.5 w-3.5" />
                <span>View This Slip</span>
              </button>
              <button
                type="button"
                onClick={() => navigate('/transactions')}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B1528] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13223d]"
              >
                <span>View Combined Ledger</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="rounded-xl bg-slate-50 p-3.5">
              <p className="text-xs text-slate-500">Total Rows</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {uploadResult.total_rows ?? 0}
              </p>
            </div>
            <div className="rounded-xl bg-emerald-50 p-3.5">
              <p className="text-xs text-emerald-700">Imported</p>
              <p className="mt-1 text-xl font-bold text-emerald-700 tabular-nums">
                {uploadResult.imported_rows ?? 0}
              </p>
            </div>
            <div className="rounded-xl bg-amber-50 p-3.5">
              <p className="text-xs text-amber-700">Duplicates Skipped</p>
              <p className="mt-1 text-xl font-bold text-amber-700 tabular-nums">
                {uploadResult.duplicate_rows ?? 0}
              </p>
            </div>
            <div className="rounded-xl bg-rose-50 p-3.5">
              <p className="text-xs text-rose-700">Rejected</p>
              <p className="mt-1 text-xl font-bold text-rose-700 tabular-nums">
                {uploadResult.rejected_rows ?? 0}
              </p>
            </div>
          </div>

          {uploadResult.rejected_details?.length ? (
            <div className="rounded-xl border border-rose-200 bg-rose-50/70 p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-rose-800">
                Rejected Row Details
              </p>
              <ul className="mt-2 space-y-1 text-xs text-rose-700">
                {uploadResult.rejected_details.map((item, idx) => (
                  <li key={`${item.row}-${idx}`}>
                    <span className="font-semibold">Row {item.row}</span> ({item.code}): {item.reason}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}

      {uploads.length > 0 ? (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
          <div className="border-b border-slate-200 px-5 py-4">
            <h3 className="text-base font-semibold text-slate-900">Upload History</h3>
            <p className="text-xs text-slate-500">Previously uploaded statements (newest first)</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">File</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3 text-right">Imported</th>
                  <th className="px-5 py-3 text-right">Duplicates</th>
                  <th className="px-5 py-3 text-right">Rejected</th>
                  <th className="px-5 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {uploads.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/80">
                    <td className="px-5 py-3 font-medium text-slate-900">
                      {u.original_filename || 'statement'}
                    </td>
                    <td className="px-5 py-3">
                      <span className="inline-flex rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                        {u.status}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right text-emerald-700 font-semibold tabular-nums">
                      {u.imported_rows}
                    </td>
                    <td className="px-5 py-3 text-right text-amber-700 tabular-nums">
                      {u.duplicate_rows}
                    </td>
                    <td className="px-5 py-3 text-right text-rose-700 tabular-nums">
                      {u.rejected_rows}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => navigate(`/transactions?upload_id=${encodeURIComponent(u.id)}`)}
                          className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-50"
                          aria-label={`View transactions for ${u.original_filename || u.id}`}
                        >
                          <Eye className="h-3.5 w-3.5" />
                          <span>View</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(u)}
                          className="rounded-lg p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                          aria-label={`Delete upload ${u.original_filename || u.id}`}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title="Delete statement upload?"
        description={`This will permanently delete "${deleteTarget?.original_filename || 'this upload'}" and all transactions imported from it.`}
        confirmLabel="Delete Upload"
        isBusy={isDeleting}
        onConfirm={handleConfirmDeleteUpload}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  )
}
