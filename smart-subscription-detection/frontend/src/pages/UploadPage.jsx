import React, { useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileSpreadsheet,
  Repeat,
  ShieldCheck,
  UploadCloud,
  X,
} from "lucide-react";
import { extractApiError, uploadTransactionsCsv } from "../services/api";
import { ErrorBanner } from "../components/StateViews";

export default function UploadPage({ onUploadSuccess, onDetectAfterUpload }) {
  const inputRef = useRef(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [dragActive, setDragActive] = useState(false);
  const [consent, setConsent] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);

  const handleSelectFile = (file) => {
    setError(null);
    setResult(null);
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setError("Please select a valid CSV (.csv) file.");
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    const file = e.dataTransfer?.files?.[0];
    handleSelectFile(file);
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      setError("Select a CSV file before uploading.");
      return;
    }
    if (!consent) {
      setError("Explicit consent is required by the backend before analyzing financial records.");
      return;
    }

    setUploading(true);
    setProgress(0);
    setError(null);
    setResult(null);

    try {
      const response = await uploadTransactionsCsv(selectedFile, consent, (event) => {
        if (event.total) {
          setProgress(Math.round((event.loaded * 100) / event.total));
        }
      });
      setProgress(100);
      setResult(response);
      onUploadSuccess?.(response);
    } catch (err) {
      setError(extractApiError(err, "Failed to upload CSV file."));
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="fintech-card rounded-2xl p-6">
        <h2 className="text-lg font-semibold text-white">Upload Bank Transaction CSV</h2>
        <p className="mt-1 text-sm text-slate-400">
          Upload a bank statement exported as CSV. Required columns:{" "}
          <code className="rounded bg-slate-800 px-1.5 py-0.5 text-xs text-sky-300">
            transaction_date
          </code>
          ,{" "}
          <code className="rounded bg-slate-800 px-1.5 py-0.5 text-xs text-sky-300">
            transaction_description
          </code>
          ,{" "}
          <code className="rounded bg-slate-800 px-1.5 py-0.5 text-xs text-sky-300">
            transaction_amount
          </code>
          ,{" "}
          <code className="rounded bg-slate-800 px-1.5 py-0.5 text-xs text-sky-300">
            transaction_type
          </code>
          . Common aliases (like <code className="text-xs text-slate-300">date</code>,{" "}
          <code className="text-xs text-slate-300">narration</code>,{" "}
          <code className="text-xs text-slate-300">dr_cr</code>) are automatically mapped.
        </p>

        {/* Drag & drop area */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragActive(true);
          }}
          onDragLeave={() => setDragActive(false)}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          className={`mt-5 flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-12 text-center transition ${
            dragActive
              ? "border-sky-400 bg-sky-500/10"
              : "border-slate-700/80 bg-slate-900/40 hover:border-sky-500/50 hover:bg-slate-900/70"
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".csv,text/csv"
            className="hidden"
            onChange={(e) => handleSelectFile(e.target.files?.[0])}
          />
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-sky-500/20 bg-sky-500/10 text-sky-400">
            <UploadCloud className="h-7 w-7" />
          </div>
          <p className="mt-4 text-sm font-medium text-white">
            Drag and drop your CSV file here, or{" "}
            <span className="text-sky-400 underline underline-offset-2">browse files</span>
          </p>
          <p className="mt-1 text-xs text-slate-500">CSV format only • Max file size 5 MB</p>
        </div>

        {/* Selected file preview */}
        {selectedFile && (
          <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-slate-700/70 bg-slate-900/70 px-4 py-3">
            <div className="flex items-center gap-3 min-w-0">
              <FileSpreadsheet className="h-5 w-5 shrink-0 text-sky-400" />
              <div className="min-w-0">
                <p className="truncate text-sm font-medium text-white">{selectedFile.name}</p>
                <p className="text-xs text-slate-400">
                  {(selectedFile.size / 1024).toFixed(1)} KB
                </p>
              </div>
            </div>
            <button
              onClick={(e) => {
                e.stopPropagation();
                setSelectedFile(null);
                setResult(null);
                if (inputRef.current) inputRef.current.value = "";
              }}
              className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              aria-label="Remove file"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}

        {/* Consent checkbox */}
        <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-xl border border-slate-800 bg-slate-900/40 p-3.5">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-800 text-sky-500 focus:ring-sky-500"
          />
          <div className="text-xs text-slate-300 leading-relaxed">
            <span className="inline-flex items-center gap-1.5 font-semibold text-white">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              Consent-based local processing
            </span>
            <p className="mt-0.5 text-slate-400">
              I consent to processing this CSV locally on the FastAPI backend for subscription
              detection. No data is sent to external services.
            </p>
          </div>
        </label>

        {/* Progress bar */}
        {uploading && (
          <div className="mt-5 space-y-1.5">
            <div className="flex justify-between text-xs text-slate-400">
              <span>Uploading and validating transactions...</span>
              <span className="tabular-nums">{progress}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full rounded-full bg-gradient-to-r from-sky-500 to-indigo-500 transition-all duration-200"
                style={{ width: `${Math.max(progress, 12)}%` }}
              />
            </div>
          </div>
        )}

        {error && (
          <div className="mt-5">
            <ErrorBanner message={error} />
          </div>
        )}

        {/* Actions */}
        <div className="mt-6 flex flex-wrap items-center justify-end gap-3">
          <button
            onClick={() => inputRef.current?.click()}
            disabled={uploading}
            className="rounded-xl border border-slate-700 bg-slate-800/70 px-4 py-2.5 text-sm font-medium text-slate-200 transition hover:bg-slate-700/70 disabled:opacity-50"
          >
            Browse File
          </button>
          <button
            onClick={handleUpload}
            disabled={uploading || !selectedFile}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <UploadCloud className="h-4 w-4" />
            {uploading ? "Uploading..." : "Upload & Process CSV"}
          </button>
        </div>
      </div>

      {/* Upload report */}
      {result && (
        <div className="fintech-card space-y-5 rounded-2xl border-emerald-500/30 p-6">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-emerald-500/25 bg-emerald-500/10 text-emerald-400">
                <CheckCircle2 className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-base font-semibold text-white">{result.message}</h3>
                <p className="text-xs text-slate-400">
                  File: {result.filename} • Consent confirmed:{" "}
                  {result.consent_confirmed ? "Yes" : "No"}
                </p>
              </div>
            </div>
            <button
              onClick={onDetectAfterUpload}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400"
            >
              <Repeat className="h-4 w-4" />
              Run Subscription Detection
            </button>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              { label: "Total Rows", val: result.total_rows, color: "text-white" },
              { label: "Processed", val: result.processed_count, color: "text-emerald-400" },
              { label: "Eligible Debits", val: result.eligible_debit_count, color: "text-sky-400" },
              { label: "Credits", val: result.credit_count, color: "text-indigo-300" },
              { label: "Duplicates", val: result.duplicate_count, color: "text-amber-400" },
              { label: "Invalid Rows", val: result.invalid_count, color: "text-rose-400" },
            ].map((item) => (
              <div
                key={item.label}
                className="rounded-xl border border-slate-800 bg-slate-900/60 p-3 text-center"
              >
                <p className={`text-xl font-bold tabular-nums ${item.color}`}>{item.val}</p>
                <p className="mt-0.5 text-[11px] text-slate-400">{item.label}</p>
              </div>
            ))}
          </div>

          {result.warnings?.length > 0 && (
            <div className="space-y-1.5 rounded-xl border border-amber-500/25 bg-amber-500/10 p-3.5 text-xs text-amber-200">
              {result.warnings.map((w, idx) => (
                <p key={idx} className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" />
                  <span>{w}</span>
                </p>
              ))}
            </div>
          )}

          {result.invalid_records?.length > 0 && (
            <div>
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                Rejected Invalid Records ({result.invalid_records.length})
              </h4>
              <div className="overflow-x-auto rounded-xl border border-slate-800">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-900/90 text-slate-400">
                    <tr>
                      <th className="px-3 py-2 font-medium">Row #</th>
                      <th className="px-3 py-2 font-medium">Errors</th>
                      <th className="px-3 py-2 font-medium">Raw Data</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {result.invalid_records.map((rec) => (
                      <tr key={rec.row_number} className="bg-slate-950/30">
                        <td className="px-3 py-2 font-mono text-rose-300">{rec.row_number}</td>
                        <td className="px-3 py-2 text-rose-200">{rec.errors.join("; ")}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-slate-400">
                          {JSON.stringify(rec.raw_data)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
