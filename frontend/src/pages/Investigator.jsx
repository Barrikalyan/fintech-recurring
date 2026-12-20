import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  Bot,
  CheckCircle2,
  Clock,
  ExternalLink,
  Lightbulb,
  Loader2,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import { extractApiError } from '../api/client'
import {
  fetchOrchestratorInsights,
  runOrchestratorInvestigation,
} from '../api/orchestrator'
import { fetchUploads, formatMoney } from '../api/transactions'

const SEVERITY_STYLE = {
  High: 'border-rose-200 bg-rose-50/70 text-rose-900',
  Medium: 'border-amber-200 bg-amber-50/70 text-amber-900',
  Low: 'border-slate-200 bg-slate-50 text-slate-800',
}

const EXAMPLE_QUERIES = [
  'Why was ₹999 deducted?',
  'Why did my Netflix charge increase?',
  'Check Spotify payment and mandate signal',
  'Do I have any recurring subscriptions due soon?',
]

export default function Investigator() {
  const [uploads, setUploads] = useState([])
  const [selectedUploadId, setSelectedUploadId] = useState('')
  const [query, setQuery] = useState('')
  const [enableTavily, setEnableTavily] = useState(true)
  const [isRunning, setIsRunning] = useState(false)
  const [errorMsg, setErrorMsg] = useState('')
  const [result, setResult] = useState(null)
  const [insights, setInsights] = useState(null)
  const [isLoadingInsights, setIsLoadingInsights] = useState(true)

  const loadInsights = useCallback(async () => {
    setIsLoadingInsights(true)
    try {
      const res = await fetchOrchestratorInsights(selectedUploadId || null)
      setInsights(res)
    } catch {
      setInsights(null)
    } finally {
      setIsLoadingInsights(false)
    }
  }, [selectedUploadId])

  useEffect(() => {
    fetchUploads()
      .then((res) => setUploads(Array.isArray(res) ? res : []))
      .catch(() => setUploads([]))
  }, [])

  useEffect(() => {
    loadInsights()
  }, [loadInsights])

  const handleSubmit = async (customQuery) => {
    const q = (customQuery ?? query).trim()
    if (!q) return
    setQuery(q)
    setIsRunning(true)
    setErrorMsg('')
    try {
      const data = await runOrchestratorInvestigation({
        query: q,
        uploadId: selectedUploadId || null,
        enableTavily,
      })
      setResult(data)
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to run multi-agent investigation.')
      setErrorMsg(parsed.message)
    } finally {
      setIsRunning(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <span className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600 ring-1 ring-indigo-200">
                <Bot className="h-4 w-4" />
              </span>
              <h2 className="text-base font-bold text-slate-900">
                Module 9 · Multi-Agent Investigator
              </h2>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Coordinates 5 specialized agents (Transaction, Subscription, Anomaly + Tavily,
              Mandate Rail Signal, and Financial Reporting) in one LangGraph workflow.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedUploadId}
              onChange={(e) => setSelectedUploadId(e.target.value)}
              aria-label="Scope investigation to statement slip"
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-emerald-500 focus:outline-none"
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

            <label className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={enableTavily}
                onChange={(e) => setEnableTavily(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span>Tavily pricing lookup</span>
            </label>
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            handleSubmit()
          }}
          className="flex flex-col gap-2 sm:flex-row"
        >
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask e.g. Why was ₹999 deducted?"
            className="flex-1 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
          />
          <button
            type="submit"
            disabled={isRunning || !query.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isRunning ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            <span>{isRunning ? 'Investigating...' : 'Investigate'}</span>
          </button>
        </form>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Try:
          </span>
          {EXAMPLE_QUERIES.map((example) => (
            <button
              key={example}
              type="button"
              onClick={() => handleSubmit(example)}
              disabled={isRunning}
              className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700 transition hover:bg-indigo-50 hover:text-indigo-700 disabled:opacity-50"
            >
              {example}
            </button>
          ))}
        </div>
      </div>

      {errorMsg ? (
        <div
          role="alert"
          className="flex items-center gap-2.5 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          <AlertCircle className="h-5 w-5 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      ) : null}

      {isRunning ? (
        <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-200 bg-white py-10 text-center shadow-xs">
          <Loader2 className="h-7 w-7 animate-spin text-indigo-600" />
          <p className="text-sm font-semibold text-slate-800">
            Coordinating 5 specialized agents...
          </p>
          <p className="max-w-md text-xs text-slate-500">
            Running Transaction, Subscription, Anomaly, Mandate Rail Signal, and Financial
            Reporting nodes via LangGraph.
          </p>
        </div>
      ) : null}

      {!isRunning && result ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-5 lg:col-span-2">
            <div className="rounded-2xl border border-emerald-200 bg-white p-5 shadow-xs space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${
                    String(result.analysis_source || '').includes('gemini')
                      ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                      : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  {String(result.analysis_source || '').includes('gemini')
                    ? 'LangGraph + Gemini Multi-Agent'
                    : 'Deterministic Fallback'}
                </span>
                <span className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 tabular-nums">
                  <Clock className="h-3.5 w-3.5" />
                  {result.total_duration_ms} ms total
                </span>
              </div>

              <div>
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Final Investigation Answer
                </h3>
                <p className="mt-1.5 text-sm leading-relaxed text-slate-800">{result.answer}</p>
              </div>

              {Array.isArray(result.evidence_points) && result.evidence_points.length > 0 ? (
                <div className="space-y-1.5">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                    Evidence Points
                  </h4>
                  <ul className="space-y-1.5">
                    {result.evidence_points.map((pt, i) => (
                      <li key={i} className="flex items-start gap-2 text-xs text-slate-700">
                        <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                        <span>{pt}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {result.recommended_action ? (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/70 p-3.5">
                  <p className="text-[11px] font-bold uppercase tracking-wider text-indigo-800">
                    Recommended Action
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-indigo-950">
                    {result.recommended_action}
                  </p>
                </div>
              ) : null}

              {result.disclaimer ? (
                <p className="flex items-start gap-1.5 rounded-xl bg-slate-50 px-3 py-2 text-[11px] text-slate-500">
                  <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                  <span>{result.disclaimer}</span>
                </p>
              ) : null}
            </div>

            {Array.isArray(result.matched_transactions) && result.matched_transactions.length > 0 ? (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Matched Transactions ({result.matched_transactions.length})
                </h3>
                <div className="divide-y divide-slate-100">
                  {result.matched_transactions.map((tx) => (
                    <div key={tx.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                      <div>
                        <p className="text-sm font-semibold text-slate-900">{tx.merchant}</p>
                        <p className="text-[11px] text-slate-500 tabular-nums">
                          {tx.transaction_date} · {tx.rail_detected}
                        </p>
                      </div>
                      <p className="text-sm font-bold text-slate-900 tabular-nums">
                        {formatMoney(tx.amount)}
                      </p>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {Array.isArray(result.sources) && result.sources.length > 0 ? (
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-2.5">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
                  Tavily Public Sources ({result.sources.length})
                </h3>
                <div className="space-y-2">
                  {result.sources.map((src, i) => (
                    <a
                      key={`${src.url}-${i}`}
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block rounded-xl border border-slate-200 p-3 transition hover:border-indigo-300 hover:bg-indigo-50/40"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-xs font-semibold text-indigo-700">
                          {src.title || src.url}
                        </p>
                        <ExternalLink className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                      </div>
                      {src.snippet ? (
                        <p className="mt-1 text-[11px] text-slate-600 line-clamp-2">
                          {src.snippet}
                        </p>
                      ) : null}
                    </a>
                  ))}
                </div>
              </div>
            ) : null}
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-3 h-fit">
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500">
              5-Agent Orchestration Trace
            </h3>
            <div className="space-y-2.5">
              {(result.agent_trace || []).map((step, idx) => (
                <div
                  key={`${step.agent}-${idx}`}
                  className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-bold text-slate-900">
                      {idx + 1}. {step.agent}
                    </p>
                    <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-600 ring-1 ring-slate-200 tabular-nums">
                      {step.duration_ms} ms
                    </span>
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-600">{step.summary}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : null}

      <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Lightbulb className="h-4 w-4 text-amber-500" />
            <h3 className="text-xs font-bold uppercase tracking-wider text-slate-600">
              Cross-Agent Executive Insights
            </h3>
            {insights?.analysis_source ? (
              <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 ring-1 ring-indigo-200">
                {String(insights.analysis_source).includes('gemini')
                  ? 'Gemini Summary'
                  : 'Deterministic'}
              </span>
            ) : null}
          </div>
          <button
            type="button"
            onClick={loadInsights}
            disabled={isLoadingInsights}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <RefreshCw className={`h-3 w-3 ${isLoadingInsights ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        {isLoadingInsights ? (
          <div className="flex items-center gap-2 py-4 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            <span>Synthesizing insights across Subscriptions, Predictions, Anomalies &amp; Cost Optimization...</span>
          </div>
        ) : insights ? (
          <div className="space-y-4">
            <p className="rounded-xl bg-slate-50 p-3.5 text-sm leading-relaxed text-slate-800">
              {insights.headline_summary}
            </p>

            {insights.snapshot ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-200 p-3">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Recurring / mo</p>
                  <p className="mt-0.5 text-base font-bold text-slate-900 tabular-nums">
                    {formatMoney(insights.snapshot.monthly_recurring_spend)}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {insights.snapshot.recurring_count} subscriptions
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 p-3">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Due in 7 Days</p>
                  <p className="mt-0.5 text-base font-bold text-slate-900 tabular-nums">
                    {formatMoney(insights.snapshot.due_7_days_total)}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {insights.snapshot.due_7_days_count} renewal(s)
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 p-3">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Est. Savings / mo</p>
                  <p className="mt-0.5 text-base font-bold text-emerald-700 tabular-nums">
                    {formatMoney(insights.snapshot.estimated_monthly_savings)}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {insights.snapshot.overlapping_groups} overlap group(s)
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 p-3">
                  <p className="text-[10px] font-semibold uppercase text-slate-500">Anomaly Alerts</p>
                  <p className="mt-0.5 text-base font-bold text-rose-700 tabular-nums">
                    {insights.snapshot.total_alerts}
                  </p>
                  <p className="text-[10px] text-slate-500">
                    {insights.snapshot.price_increases} price hike(s)
                  </p>
                </div>
              </div>
            ) : null}

            {Array.isArray(insights.insights) && insights.insights.length > 0 ? (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                {insights.insights.map((card) => (
                  <div
                    key={card.id}
                    className={`rounded-xl border p-3.5 space-y-1.5 ${
                      SEVERITY_STYLE[card.severity] || SEVERITY_STYLE.Low
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-xs font-bold">{card.title}</p>
                      <span className="text-[10px] font-semibold opacity-80">
                        {card.severity}
                      </span>
                    </div>
                    <p className="text-[11px] leading-relaxed opacity-90">{card.description}</p>
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {(card.sources || []).map((src) => (
                        <span
                          key={src}
                          className="rounded-full bg-white/80 px-2 py-0.5 text-[10px] font-semibold text-slate-700"
                        >
                          {src}
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {Array.isArray(insights.priority_actions) && insights.priority_actions.length > 0 ? (
              <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-3.5 space-y-1.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-indigo-800">
                  Top Priority Actions
                </p>
                <ol className="list-decimal list-inside space-y-1 text-xs text-indigo-950">
                  {insights.priority_actions.slice(0, 3).map((act, i) => (
                    <li key={i}>{act}</li>
                  ))}
                </ol>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="text-xs text-slate-500">
            Upload a statement to generate cross-agent executive insights.
          </p>
        )}
      </div>
    </div>
  )
}
