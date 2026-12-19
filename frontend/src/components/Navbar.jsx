import { Link } from 'react-router-dom'
import { Menu, RefreshCw, UploadCloud } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export default function Navbar({ title, onMenuClick }) {
  const { user, backendHealth, refreshHealth } = useAuth()

  const isOnline = backendHealth.status === 'online'
  const badgeColor = isOnline
    ? 'bg-emerald-50 text-emerald-700 ring-emerald-200'
    : backendHealth.status === 'checking'
      ? 'bg-slate-100 text-slate-600 ring-slate-200'
      : 'bg-rose-50 text-rose-700 ring-rose-200'

  const dotColor = isOnline
    ? 'bg-emerald-500'
    : backendHealth.status === 'checking'
      ? 'bg-slate-400'
      : 'bg-rose-500'

  return (
    <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur-md sm:px-6">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onMenuClick}
          aria-label="Open navigation menu"
          className="rounded-xl p-2 text-slate-600 hover:bg-slate-100 lg:hidden"
        >
          <Menu className="h-5 w-5" />
        </button>
        <h1 className="text-lg font-semibold tracking-tight text-slate-900 sm:text-xl">{title}</h1>
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={refreshHealth}
          title={backendHealth.error || `Backend database: ${backendHealth.database}`}
          className={`hidden items-center gap-2 rounded-full px-3 py-1 text-xs font-medium ring-1 transition hover:opacity-85 sm:inline-flex ${badgeColor}`}
        >
          <span className={`h-2 w-2 rounded-full ${dotColor}`} />
          <span>{isOnline ? 'API Connected' : backendHealth.status === 'checking' ? 'Checking API...' : 'API Offline'}</span>
          <RefreshCw className="h-3 w-3 opacity-70" />
        </button>

        <Link
          to="/upload"
          className="hidden items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700 md:inline-flex"
        >
          <UploadCloud className="h-4 w-4" />
          <span>Upload Statement</span>
        </Link>

        <div className="flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-1.5">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#0B1528] text-xs font-bold text-white">
            {(user?.name?.[0] || user?.email?.[0] || 'U').toUpperCase()}
          </div>
          <div className="hidden text-left sm:block">
            <p className="max-w-[140px] truncate text-xs font-semibold text-slate-800">
              {user?.name || 'Authenticated User'}
            </p>
            <p className="max-w-[140px] truncate text-[11px] text-slate-500">{user?.email || ''}</p>
          </div>
        </div>
      </div>
    </header>
  )
}
