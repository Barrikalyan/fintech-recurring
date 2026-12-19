import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LogOut, RefreshCw, Server, Shield, Sliders, UserCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import { API_BASE_URL } from '../api/client'
import ConfirmDialog from '../components/ConfirmDialog'
import { useAuth } from '../context/AuthContext'

const PREFS_KEY = 'sfa_ui_preferences'

function loadPreferences() {
  try {
    const raw = localStorage.getItem(PREFS_KEY)
    return raw ? JSON.parse(raw) : { currency: 'INR', compactTables: false }
  } catch {
    return { currency: 'INR', compactTables: false }
  }
}

export default function Settings() {
  const { user, backendHealth, refreshHealth, logout } = useAuth()
  const navigate = useNavigate()

  const [prefs, setPrefs] = useState(loadPreferences)
  const [logoutOpen, setLogoutOpen] = useState(false)
  const [isLoggingOut, setIsLoggingOut] = useState(false)

  const handleSavePreferences = (e) => {
    e.preventDefault()
    localStorage.setItem(PREFS_KEY, JSON.stringify(prefs))
    toast.success('Preferences saved.')
  }

  const handleConfirmLogout = async () => {
    setIsLoggingOut(true)
    try {
      await logout()
      toast.success('Signed out.')
      navigate('/login', { replace: true })
    } finally {
      setIsLoggingOut(false)
      setLogoutOpen(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
            <UserCheck className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">User Profile</h2>
            <p className="text-xs text-slate-500">Account details fetched from the authenticated session</p>
          </div>
        </div>

        <dl className="mt-5 grid grid-cols-1 gap-4 text-sm sm:grid-cols-2">
          <div className="rounded-xl bg-slate-50 p-4">
            <dt className="text-xs font-medium uppercase text-slate-400">Full Name</dt>
            <dd className="mt-1 font-semibold text-slate-900">{user?.name || '—'}</dd>
          </div>
          <div className="rounded-xl bg-slate-50 p-4">
            <dt className="text-xs font-medium uppercase text-slate-400">Email Address</dt>
            <dd className="mt-1 font-semibold text-slate-900">{user?.email || '—'}</dd>
          </div>
          <div className="rounded-xl bg-slate-50 p-4">
            <dt className="text-xs font-medium uppercase text-slate-400">Account Status</dt>
            <dd className="mt-1 font-semibold text-emerald-700">
              {user?.is_active === false ? 'Inactive' : 'Active'}
            </dd>
          </div>
          <div className="rounded-xl bg-slate-50 p-4">
            <dt className="text-xs font-medium uppercase text-slate-400">User ID</dt>
            <dd className="mt-1 break-all font-mono text-xs text-slate-700">{user?.id || '—'}</dd>
          </div>
        </dl>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
              <Server className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-slate-900">Backend Connection</h2>
              <p className="text-xs text-slate-500">Live FastAPI &amp; PostgreSQL health status</p>
            </div>
          </div>
          <button
            type="button"
            onClick={refreshHealth}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Check Health</span>
          </button>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 text-sm sm:grid-cols-3">
          <div className="rounded-xl bg-slate-50 p-4">
            <p className="text-xs font-medium uppercase text-slate-400">API Base URL</p>
            <p className="mt-1 font-mono text-xs text-slate-800">{API_BASE_URL}</p>
          </div>
          <div className="rounded-xl bg-slate-50 p-4">
            <p className="text-xs font-medium uppercase text-slate-400">API Status</p>
            <p className="mt-1 font-semibold capitalize text-slate-900">{backendHealth.status}</p>
          </div>
          <div className="rounded-xl bg-slate-50 p-4">
            <p className="text-xs font-medium uppercase text-slate-400">Database</p>
            <p className="mt-1 font-semibold capitalize text-slate-900">{backendHealth.database}</p>
          </div>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-700">
            <Sliders className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Preferences</h2>
            <p className="text-xs text-slate-500">Customize display settings for your browser</p>
          </div>
        </div>

        <form onSubmit={handleSavePreferences} className="mt-5 space-y-4">
          <div className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-slate-800">Display Currency</p>
              <p className="text-xs text-slate-500">Formatting label for amounts</p>
            </div>
            <select
              value={prefs.currency}
              onChange={(e) => setPrefs((p) => ({ ...p, currency: e.target.value }))}
              className="rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800"
            >
              <option value="INR">INR (₹)</option>
              <option value="USD">USD ($)</option>
            </select>
          </div>

          <label className="flex items-center justify-between gap-4">
            <div>
              <p className="text-sm font-medium text-slate-800">Compact Transaction Rows</p>
              <p className="text-xs text-slate-500">Show tighter vertical spacing in ledger tables</p>
            </div>
            <input
              type="checkbox"
              checked={prefs.compactTables}
              onChange={(e) => setPrefs((p) => ({ ...p, compactTables: e.target.checked }))}
              className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
            />
          </label>

          <div className="flex justify-end">
            <button
              type="submit"
              className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-700"
            >
              Save Preferences
            </button>
          </div>
        </form>
      </section>

      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-rose-200 bg-white p-6 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-rose-50 text-rose-600">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-slate-900">Session Management</h2>
            <p className="text-xs text-slate-500">Sign out of your account on this device</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setLogoutOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-semibold text-white hover:bg-rose-700"
        >
          <LogOut className="h-4 w-4" />
          <span>Logout</span>
        </button>
      </section>

      <ConfirmDialog
        open={logoutOpen}
        title="Sign out of your account?"
        description="This clears your local access and refresh tokens."
        confirmLabel="Sign out"
        isBusy={isLoggingOut}
        onConfirm={handleConfirmLogout}
        onCancel={() => setLogoutOpen(false)}
      />
    </div>
  )
}
