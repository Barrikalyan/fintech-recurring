import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowDownToLine,
  BarChart3,
  Bell,
  ChevronDown,
  CircleDollarSign,
  CreditCard,
  FileDown,
  LayoutDashboard,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  Users,
  X,
} from 'lucide-react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import {
  analyzeTransactions,
  clearData,
  downloadReport,
  getAlerts,
  getSummary,
  getTransactions,
  investigateAlert,
  uploadTransactions,
} from './services/api'

const COLORS = ['#8b5cf6', '#38bdf8', '#f59e0b', '#10b981', '#ef4444', '#ec4899']

function formatINR(value) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(value || 0)
}

function App() {
  const [summary, setSummary] = useState(null)
  const [transactions, setTransactions] = useState([])
  const [alerts, setAlerts] = useState([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [activeNav, setActiveNav] = useState('Overview')
  const [alertFilters, setAlertFilters] = useState({ category: 'All', severity: 'All', search: '' })
  const [transactionSearch, setTransactionSearch] = useState('')
  const [sortOrder, setSortOrder] = useState('desc')
  const [selectedAlert, setSelectedAlert] = useState(null)
  const [investigation, setInvestigation] = useState(null)
  const [investigating, setInvestigating] = useState(false)
  const [investigationError, setInvestigationError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [selectedFile, setSelectedFile] = useState(null)
  const fileInputRef = useRef(null)
  const dragDepthRef = useRef(0)

  const loadDashboard = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [summaryData, transactionData, alertData] = await Promise.all([
        getSummary(),
        getTransactions({ sort_order: 'desc' }),
        getAlerts(),
      ])
      setSummary(summaryData)
      setTransactions(transactionData)
      setAlerts(alertData)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDashboard()
  }, [loadDashboard])

  useEffect(() => {
    const timer = setTimeout(async () => {
      try {
        setAlerts(await getAlerts({
          category: alertFilters.category,
          severity: alertFilters.severity,
          search: alertFilters.search,
        }))
      } catch (err) {
        setError(err.message)
      }
    }, 250)
    return () => clearTimeout(timer)
  }, [alertFilters])

  const filteredTransactions = useMemo(() => {
    const needle = transactionSearch.trim().toLowerCase()
    return [...transactions]
      .filter((tx) => !needle || `${tx.merchant} ${tx.transaction_id}`.toLowerCase().includes(needle))
      .sort((a, b) => {
        const left = sortOrder === 'asc' ? a : b
        const right = sortOrder === 'asc' ? b : a
        return left.date.localeCompare(right.date) || left.amount - right.amount
      })
  }, [transactions, transactionSearch, sortOrder])

  function validateSelectedFile(file) {
    if (!file) return false
    const fileName = file.name.toLowerCase()
    if (!fileName.endsWith('.csv')) {
      setError('Only CSV (.csv) files are supported.')
      setNotice('')
      return false
    }
    if (file.size === 0) {
      setError('The selected CSV file is empty.')
      setNotice('')
      return false
    }
    if (file.size > 10 * 1024 * 1024) {
      setError('The selected CSV exceeds the 10 MB upload limit.')
      setNotice('')
      return false
    }
    setError('')
    setNotice('')
    return true
  }

  function handleUpload(file) {
    if (!file) return
    if (busy) return
    if (validateSelectedFile(file)) setSelectedFile(file)
  }

  async function submitSelectedFile() {
    if (!selectedFile || busy) return
    if (!validateSelectedFile(selectedFile)) return
    setBusy('upload')
    setError('')
    setNotice('')
    try {
      const result = await uploadTransactions(selectedFile)
      setNotice(
        `${result.imported_count} transaction(s) imported; ` +
        `${result.skipped_existing_count} existing transaction(s) skipped; ` +
        `${result.rejected_count} row(s) rejected.`,
      )
      await loadDashboard()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
      setSelectedFile(null)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  async function handleAnalyze() {
    setBusy('analyze')
    setError('')
    setNotice('')
    try {
      const result = await analyzeTransactions()
      setNotice(result.message)
      await loadDashboard()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  async function handleClear() {
    if (!window.confirm('Clear transactions, alerts, investigations, and analysis history?')) return
    setBusy('clear')
    setError('')
    try {
      await clearData()
      setNotice('All demo data has been cleared.')
      await loadDashboard()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy('')
    }
  }

  function selectAlert(alert) {
    setSelectedAlert(alert)
    setInvestigation(null)
    setInvestigationError('')
  }

  async function handleInvestigate(alert) {
    const detectionTypes = {
      'Potential Anomaly': 'anomaly',
      'Possible Duplicate': 'duplicate',
      'Price Increase': 'price_increase',
    }
    const detectionType = detectionTypes[alert.category]
    if (!detectionType || investigating) return
    setInvestigating(true)
    setInvestigationError('')
    setInvestigation(null)
    try {
      setInvestigation(await investigateAlert(alert.alert_id, detectionType))
    } catch (err) {
      setInvestigationError(err.message)
    } finally {
      setInvestigating(false)
    }
  }

  const counts = summary?.summary
  const navItems = [
    [LayoutDashboard, 'Overview'],
    [Bell, 'Alerts'],
    [CreditCard, 'Transactions'],
    [BarChart3, 'Reports'],
  ]

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><ShieldCheck size={20} /></div>
          <span>SentinelPay</span>
        </div>
        <nav>
          {navItems.map(([Icon, label]) => (
            <button
              key={label}
              className={activeNav === label ? 'nav-item active' : 'nav-item'}
              onClick={() => setActiveNav(label)}
            >
              <Icon size={18} />
              <span>{label}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <button className="nav-item"><Settings size={18} /><span>Settings</span></button>
          <div className="profile">
            <div className="avatar">AK</div>
            <div><strong>Arjun Kumar</strong><small>Security Analyst</small></div>
          </div>
        </div>
      </aside>

      <main className="main">
        <header className="topbar">
          <div>
            <p className="eyebrow">PAYMENT INTELLIGENCE</p>
            <h1>{activeNav}</h1>
          </div>
          <div className="top-actions">
            <button className="icon-button" title="Refresh" onClick={loadDashboard}><RefreshCw size={18} /></button>
            <button className="icon-button" title="Notifications"><Bell size={18} /></button>
            <button className="secondary-button" onClick={() => downloadReport('csv', 'transactions')}>
              <FileDown size={16} /> Export
            </button>
          </div>
        </header>

        {error && <div className="notice error"><AlertTriangle size={18} /><span>{error}</span><button onClick={() => setError('')}><X size={16} /></button></div>}
        {notice && <div className="notice success"><ShieldCheck size={18} /><span>{notice}</span><button onClick={() => setNotice('')}><X size={16} /></button></div>}

        {activeNav === 'Overview' && (
          <div className="content">
            {loading ? <Loading /> : (
              <>
                <section className="stats-grid">
                  <StatCard label="Transactions in dataset" value={counts?.total_stored_transactions || 0} icon={CreditCard} accent="violet" />
                  <StatCard label="Total alerts" value={counts?.total_alerts_detected || 0} icon={Bell} accent="amber" />
                  <StatCard label="Price increases" value={counts?.price_increases_detected || 0} icon={CircleDollarSign} accent="blue" />
                  <StatCard label="Possible duplicates" value={counts?.possible_duplicates_detected || 0} icon={Users} accent="rose" />
                </section>

                <section className="chart-grid">
                  <div className="panel chart-wide">
                    <PanelHead title="Recurring payment trend" subtitle="Monthly debit history" />
                    <div className="chart-area">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={summary?.monthly_trends || []}>
                          <defs>
                            <linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.38}/>
                              <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0}/>
                            </linearGradient>
                          </defs>
                          <CartesianGrid stroke="#25344a" strokeDasharray="3 3" vertical={false}/>
                          <XAxis dataKey="month" stroke="#7f8ba3" fontSize={12}/>
                          <YAxis stroke="#7f8ba3" fontSize={12} tickFormatter={(v) => `₹${v/1000}k`}/>
                          <Tooltip contentStyle={{ background: '#101c2d', border: '1px solid #334155', borderRadius: 10 }} formatter={(v) => formatINR(v)} />
                          <Area type="monotone" dataKey="total_amount" stroke="#a78bfa" strokeWidth={3} fill="url(#trendFill)" />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  </div>

                  <div className="panel chart-side">
                    <PanelHead title="Alert distribution" subtitle="Latest analysis" />
                    <div className="chart-area pie-area">
                      <ResponsiveContainer width="100%" height="100%">
                        <PieChart>
                          <Pie data={summary?.alert_distribution || []} dataKey="count" nameKey="category" innerRadius={58} outerRadius={82} paddingAngle={4}>
                            {(summary?.alert_distribution || []).map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                          </Pie>
                          <Tooltip contentStyle={{ background: '#101c2d', border: '1px solid #334155', borderRadius: 10 }} />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                    <div className="pie-legend">
                      {(summary?.alert_distribution || []).map((item, i) => (
                        <div key={item.category}><span style={{ background: COLORS[i] }}></span>{item.category}<strong>{item.count}</strong></div>
                      ))}
                    </div>
                  </div>
                </section>

                <section className="bottom-grid">
                  <div className="panel">
                    <PanelHead title="Merchant spending" subtitle="Top merchants by total debit" />
                    <div className="merchant-chart">
                      <ResponsiveContainer width="100%" height="100%">
                        <BarChart data={(summary?.merchant_spending || []).slice(0, 6)} layout="vertical" margin={{ left: 18 }}>
                          <CartesianGrid stroke="#25344a" strokeDasharray="3 3" horizontal={false}/>
                          <XAxis type="number" stroke="#7f8ba3" fontSize={11} tickFormatter={(v) => `₹${v}`}/>
                          <YAxis type="category" dataKey="merchant" stroke="#aeb8ca" width={105} fontSize={11}/>
                          <Tooltip contentStyle={{ background: '#101c2d', border: '1px solid #334155', borderRadius: 10 }} formatter={(v) => formatINR(v)} />
                          <Bar dataKey="total_amount" fill="#38bdf8" radius={[0, 5, 5, 0]} barSize={14}/>
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  </div>
                  <UploadCard
                    busy={busy}
                    dragging={dragging}
                    setDragging={setDragging}
                    fileInputRef={fileInputRef}
                    selectedFile={selectedFile}
                    dragDepthRef={dragDepthRef}
                    onUpload={handleUpload}
                    onSubmit={submitSelectedFile}
                    onAnalyze={handleAnalyze}
                    onClear={handleClear}
                  />
                </section>
              </>
            )}
          </div>
        )}

        {activeNav === 'Alerts' && (
          <div className="content"><AlertPage alerts={alerts} filters={alertFilters} setFilters={setAlertFilters} onSelect={selectAlert} /></div>
        )}
        {activeNav === 'Transactions' && (
          <div className="content"><TransactionPage transactions={filteredTransactions} search={transactionSearch} setSearch={setTransactionSearch} sortOrder={sortOrder} setSortOrder={setSortOrder} /></div>
        )}
        {activeNav === 'Reports' && (
          <div className="content"><ReportPage summary={summary} /></div>
        )}
      </main>

      {selectedAlert && (
        <AlertModal
          alert={selectedAlert}
          investigation={investigation}
          investigating={investigating}
          investigationError={investigationError}
          onInvestigate={handleInvestigate}
          onClose={() => setSelectedAlert(null)}
        />
      )}
    </div>
  )
}

function StatCard({ label, value, icon: Icon, accent }) {
  return (
    <div className="stat-card">
      <div className={`stat-icon ${accent}`}><Icon size={20} /></div>
      <div><p>{label}</p><strong>{value}</strong></div>
    </div>
  )
}

function PanelHead({ title, subtitle }) {
  return <div className="panel-head"><div><h2>{title}</h2><p>{subtitle}</p></div><button className="dots">•••</button></div>
}

function formatFileSize(size) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / (1024 * 1024)).toFixed(1)} MB`
}

function UploadCard({ busy, dragging, setDragging, dragDepthRef, fileInputRef, selectedFile, onUpload, onSubmit, onAnalyze, onClear }) {
  return (
    <div className="panel upload-panel">
      <PanelHead title="Data controls" subtitle="A new CSV replaces the current dataset" />
      <div
        className={dragging ? 'dropzone dragging' : 'dropzone'}
        role="button"
        tabIndex={busy ? -1 : 0}
        aria-label="Select or drag and drop a CSV file"
        onKeyDown={(event) => {
          if (!busy && (event.key === 'Enter' || event.key === ' ')) {
            event.preventDefault()
            fileInputRef.current?.click()
          }
        }}
        onDragEnter={(event) => {
          event.preventDefault()
          event.stopPropagation()
          if (busy) return
          dragDepthRef.current += 1
          setDragging(true)
        }}
        onDragOver={(event) => {
          event.preventDefault()
          event.stopPropagation()
          if (!busy) {
            event.dataTransfer.dropEffect = 'copy'
            setDragging(true)
          }
        }}
        onDragLeave={(event) => {
          event.preventDefault()
          event.stopPropagation()
          dragDepthRef.current = Math.max(0, dragDepthRef.current - 1)
          if (dragDepthRef.current === 0) setDragging(false)
        }}
        onDrop={(event) => {
          event.preventDefault()
          event.stopPropagation()
          dragDepthRef.current = 0
          setDragging(false)
          if (busy) return
          const file = event.dataTransfer.files[0]
          if (file) onUpload(file)
        }}
        onClick={() => { if (!busy) fileInputRef.current?.click() }}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv,text/csv"
          hidden
          onChange={(event) => onUpload(event.target.files[0])}
        />
        <Upload size={24}/>
        <strong>{busy === 'upload' ? 'Processing CSV...' : (selectedFile?.name || 'Drag and drop your CSV file here')}</strong>
        {selectedFile
          ? <small>{formatFileSize(selectedFile.size)}</small>
          : <small>or <span className="browse-link">Browse Files</span></small>}
        <small className="dropzone-schema">Required: transaction_id, merchant, amount, date</small>
      </div>
      <div className="control-actions">
        <button className="secondary-button upload-submit" onClick={onSubmit} disabled={busy || !selectedFile}>
          {busy === 'upload' ? 'Uploading...' : 'Upload CSV'}
        </button>
        <button className="primary-button" onClick={onAnalyze} disabled={busy}>
          {busy === 'analyze' ? 'Analyzing...' : 'Analyze transactions'}
        </button>
        <button className="danger-button" onClick={onClear} disabled={busy} title="Clear demo data"><Trash2 size={16}/></button>
      </div>
    </div>
  )
}

function AlertPage({ alerts, filters, setFilters, onSelect }) {
  return (
    <div className="panel table-panel">
      <div className="panel-head table-head">
        <div><h2>Alert center</h2><p>{alerts.length} detected alert(s)</p></div>
        <div className="filter-row">
          <label className="search-box"><Search size={16}/><input value={filters.search} onChange={(e) => setFilters({ ...filters, search: e.target.value })} placeholder="Search merchant"/></label>
          <select value={filters.category} onChange={(e) => setFilters({ ...filters, category: e.target.value })}>
            <option>All</option><option>Price Increase</option><option>Possible Duplicate</option><option>Potential Anomaly</option>
          </select>
          <select value={filters.severity} onChange={(e) => setFilters({ ...filters, severity: e.target.value })}>
            <option>All</option><option>High</option><option>Medium</option><option>Low</option>
          </select>
        </div>
      </div>
      {alerts.length === 0 ? <EmptyState icon={ShieldCheck} title="No alerts found" text="Upload and analyze transactions to check for payment changes." /> : (
        <div className="alert-list">
          {alerts.map((alert) => (
            <button className="alert-card" key={alert.alert_id} onClick={() => onSelect(alert)}>
              <div className={`severity-bar ${alert.severity.toLowerCase()}`}></div>
              <div className="alert-icon"><AlertTriangle size={18}/></div>
              <div className="alert-main">
                <div><strong>{alert.merchant}</strong><span className={`badge ${alert.severity.toLowerCase()}`}>{alert.severity}</span></div>
                <p>{alert.category} • {alert.transaction_date}</p>
                <small>{alert.reason}</small>
              </div>
              <div className="alert-amount">{formatINR(alert.current_amount)}<small>{alert.percentage_change != null ? `${alert.percentage_change}% change` : 'Review payment'}</small></div>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function TransactionPage({ transactions, search, setSearch, sortOrder, setSortOrder }) {
  return (
    <div className="panel table-panel">
      <div className="panel-head table-head">
        <div><h2>Transaction history</h2><p>{transactions.length} stored transaction(s)</p></div>
        <div className="filter-row">
          <label className="search-box"><Search size={16}/><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search merchant or ID"/></label>
          <button className="select-button" onClick={() => setSortOrder(sortOrder === 'desc' ? 'asc' : 'desc')}>Date {sortOrder === 'desc' ? 'newest' : 'oldest'} <ChevronDown size={14}/></button>
        </div>
      </div>
      {transactions.length === 0 ? <EmptyState icon={CreditCard} title="No transactions" text="Upload a CSV file to begin." /> : (
        <div className="table-wrap"><table>
          <thead><tr><th>Transaction</th><th>Merchant</th><th>Category</th><th>Date</th><th>Amount</th><th>Status</th></tr></thead>
          <tbody>
            {transactions.map((tx) => (
              <tr key={tx.id}>
                <td><strong>{tx.transaction_id}</strong></td>
                <td>{tx.merchant}</td>
                <td>{tx.category || '—'}</td>
                <td>{tx.date}</td>
                <td><strong>{formatINR(tx.amount)}</strong></td>
                <td><span className={`status ${tx.status.toLowerCase().replaceAll(' ', '-')}`}>{tx.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </div>
  )
}

function ReportPage({ summary }) {
  const counts = summary?.summary
  return (
    <div className="reports-layout">
      <div className="panel report-summary">
        <PanelHead title="Analysis report" subtitle="Latest stored findings" />
        <div className="report-metrics">
          <div><span>Tracked spend</span><strong>{formatINR(counts?.total_spend)}</strong></div>
          <div><span>Transactions</span><strong>{counts?.total_stored_transactions || 0}</strong></div>
          <div><span>Alerts</span><strong>{counts?.total_alerts_detected || 0}</strong></div>
        </div>
      </div>
      <div className="panel export-panel">
        <PanelHead title="Export data" subtitle="Download a report for review" />
        <button className="export-row" onClick={() => downloadReport('csv', 'alerts')}><span><AlertTriangle size={18}/>Alert report</span><ArrowDownToLine size={18}/></button>
        <button className="export-row" onClick={() => downloadReport('csv', 'transactions')}><span><CreditCard size={18}/>Transaction history</span><ArrowDownToLine size={18}/></button>
        <button className="export-row" onClick={() => downloadReport('pdf', 'alerts')}><span><FileDown size={18}/>PDF summary</span><ArrowDownToLine size={18}/></button>
      </div>
    </div>
  )
}

function formatEvidenceAmount(amount, currency) {
  try {
    return new Intl.NumberFormat('en', {
      style: 'currency',
      currency: currency || 'INR',
      maximumFractionDigits: 2,
    }).format(amount)
  } catch {
    return `${currency || ''} ${amount}`
  }
}

function AlertModal({ alert, investigation, investigating, investigationError, onInvestigate, onClose }) {
  return (
    <div className="modal-backdrop" onMouseDown={onClose}>
      <div className="modal" onMouseDown={(event) => event.stopPropagation()}>
        <div className="modal-head">
          <div><p>{alert.alert_id}</p><h2>{alert.merchant}</h2></div>
          <button onClick={onClose}><X size={18}/></button>
        </div>
        <div className="modal-meta">
          <span className={`badge ${alert.severity.toLowerCase()}`}>{alert.severity} severity</span>
          <span>{alert.category}</span>
          <span>{alert.transaction_date}</span>
        </div>
        <div className="detail-grid">
          <div><small>Current amount</small><strong>{formatINR(alert.current_amount)}</strong></div>
          {alert.previous_amount != null && <div><small>Previous amount</small><strong>{formatINR(alert.previous_amount)}</strong></div>}
          {alert.percentage_change != null && <div><small>Change</small><strong>{alert.percentage_change}%</strong></div>}
        </div>
        <div className="detail-section"><h3>Original detection</h3><p>{alert.reason}</p></div>
        <div className="detail-section"><h3>Suggested action</h3><p>{alert.suggested_action}</p></div>
        <div className="detail-section investigation-action">
          <div>
            <h3>AI Transaction Investigation</h3>
            <p>Investigate the stored alert using transaction history and relevant public pricing evidence.</p>
          </div>
          <button className="primary-button" onClick={() => onInvestigate(alert)} disabled={investigating}>
            <Sparkles size={15} />
            {investigating ? 'Investigating…' : 'Investigate with AI'}
          </button>
        </div>
        {investigating && <div className="investigation-state"><div className="spinner"></div><span>Reviewing available evidence…</span></div>}
        {investigationError && <div className="detail-section investigation-error" role="alert">{investigationError}</div>}
        {investigation && (
          <section className="investigation-result" aria-live="polite">
            <div className="investigation-result-head">
              <h3>Investigation result</h3>
              <span className={`investigation-status ${investigation.investigation_status}`}>
                {investigation.investigation_status.replaceAll('_', ' ')}
              </span>
            </div>
            <p className="investigation-mode">
              {investigation.explanation_mode === 'gemini'
                ? 'Gemini-assisted explanation; source facts are shown separately.'
                : 'Evidence-only result; Gemini was unavailable.'}
            </p>
            <div className="detail-section">
              <h3>Investigation summary</h3>
              <p>{investigation.investigation_summary}</p>
            </div>
            <div className="detail-section">
              <h3>Possible explanation</h3>
              <p>{investigation.possible_explanation}</p>
            </div>
            <div className="detail-section">
              <h3>Historical comparison</h3>
              <dl className="investigation-facts">
                {Object.entries(investigation.historical_comparison || {})
                  .filter(([, value]) => value !== null && typeof value !== 'object')
                  .map(([key, value]) => (
                    <div key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{String(value)}</dd></div>
                  ))}
              </dl>
            </div>
            <div className="detail-section">
              <h3>Evidence examined ({investigation.evidence?.length || 0})</h3>
              {investigation.evidence?.length
                ? <ul className="investigation-evidence">
                    {investigation.evidence.map((item) => (
                      <li key={`${item.transaction_id}-${item.role}`}>
                        <strong>{item.transaction_id}</strong> · {item.merchant} · {formatEvidenceAmount(item.amount, item.currency)} · {item.date}
                        <small>{item.role.replaceAll('_', ' ')}</small>
                      </li>
                    ))}
                  </ul>
                : <p>No transaction records were available for comparison.</p>}
            </div>
            <div className="detail-section">
              <h3>Subscription records</h3>
              <p>{investigation.subscription_findings?.recorded_subscription_available
                ? 'A separate subscription record was available.'
                : `No separate subscription record is available; ${investigation.subscription_findings?.historical_payment_count || 0} transaction-history record(s) were used as a proxy.`}</p>
            </div>
            <div className="detail-section">
              <h3>Mandate information</h3>
              <p>{investigation.mandate_findings?.available
                ? 'Mandate information was available and included in the comparison.'
                : (investigation.mandate_findings?.reason || 'No mandate information is available.')}</p>
            </div>
            {investigation.related_alerts?.length > 0 && (
              <div className="detail-section">
                <h3>Related alerts</h3>
                <ul>{investigation.related_alerts.map((item) => <li key={item.alert_id}>{item.alert_id} · {item.category} · {item.transaction_date}</li>)}</ul>
              </div>
            )}
            {investigation.external_research?.length > 0 && (
              <div className="detail-section">
                <h3>Public pricing research</h3>
                <ul className="investigation-sources">
                  {investigation.external_research.map((source) => (
                    <li key={source.url}>
                      <a href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a>
                      <span>{source.official ? 'Official provider source' : 'Third-party source'} · {source.excerpt}</span>
                    </li>
                  ))}
                </ul>
                <p>Public pricing information does not prove that this account's subscription changed.</p>
              </div>
            )}
            {investigation.missing_information?.length > 0 && (
              <div className="detail-section">
                <h3>Missing information</h3>
                <ul>{investigation.missing_information.map((item) => <li key={item}>{item}</li>)}</ul>
              </div>
            )}
            <div className="detail-section">
              <h3>Recommended actions</h3>
              <ul>{investigation.recommended_actions.map((item) => <li key={item}>{item}</li>)}</ul>
            </div>
            <p className="investigation-footnote">
              Evidence completeness: {Math.round(investigation.evidence_completeness * 100)}%. This is not a fraud probability.
            </p>
          </section>
        )}
      </div>
    </div>
  )
}

function EmptyState({ icon: Icon, title, text }) {
  return <div className="empty-state"><Icon size={30}/><h3>{title}</h3><p>{text}</p></div>
}

function Loading() {
  return <div className="loading"><div className="spinner"></div><span>Loading payment intelligence...</span></div>
}

export default App
