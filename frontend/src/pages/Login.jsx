import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { AlertCircle, ArrowRight, Eye, EyeOff, Lock, Mail, ShieldCheck } from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import { useAuth } from '../context/AuthContext'

export default function Login() {
  const { login, isAuthenticated, backendHealth } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = location.state?.from?.pathname || '/'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [formError, setFormError] = useState('')

  if (isAuthenticated) {
    return <Navigate to={redirectTo} replace />
  }

  const validate = () => {
    const trimmedEmail = email.trim()
    if (!trimmedEmail) return 'Email address is required.'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      return 'Please enter a valid email address.'
    }
    if (!password) return 'Password is required.'
    return ''
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    const validationErr = validate()
    if (validationErr) {
      setFormError(validationErr)
      return
    }

    setFormError('')
    setIsSubmitting(true)
    try {
      await login({ email, password })
      toast.success('Welcome back!')
      navigate(redirectTo, { replace: true })
    } catch (err) {
      const parsed = extractApiError(err, 'Unable to sign in. Please check your credentials.')
      setFormError(parsed.message)
      toast.error(parsed.message)
    } finally {
      setIsSubmitting(false)
    }
  }

  const isApiOnline = backendHealth.status === 'online'

  return (
    <div className="flex min-h-screen bg-slate-50">
      <div className="hidden w-1/2 flex-col justify-between bg-[#0B1528] p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/20 text-emerald-400 ring-1 ring-emerald-400/30">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <div>
            <p className="text-base font-bold tracking-tight">Smart Fintech Agent</p>
            <p className="text-xs text-slate-400">Recurring Payment &amp; E-Mandate Intelligence</p>
          </div>
        </div>

        <div className="max-w-md space-y-5">
          <span className="inline-flex items-center rounded-full bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-300 ring-1 ring-emerald-400/30">
            Automated Mandate Visibility
          </span>
          <h2 className="text-3xl font-bold leading-tight tracking-tight">
            Take control of every recurring debit before it hits your account.
          </h2>
          <p className="text-sm leading-relaxed text-slate-300">
            Ingest bank statements securely, verify deduplicated transaction history, and monitor upcoming recurring commitments in one workspace.
          </p>
        </div>

        <div className="flex items-center justify-between border-t border-white/10 pt-6 text-xs text-slate-400">
          <span>FastAPI + Neon PostgreSQL</span>
          <span className="inline-flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${isApiOnline ? 'bg-emerald-400' : 'bg-rose-400'}`} />
            {isApiOnline ? 'Backend API Online' : 'Backend API Offline'}
          </span>
        </div>
      </div>

      <div className="flex flex-1 items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-md space-y-6 rounded-2xl border border-slate-200 bg-white p-7 shadow-sm sm:p-8">
          <div>
            <div className="mb-4 flex items-center justify-between lg:hidden">
              <div className="flex items-center gap-2 text-slate-900">
                <ShieldCheck className="h-6 w-6 text-emerald-600" />
                <span className="text-sm font-bold">Smart Fintech Agent</span>
              </div>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                  isApiOnline ? 'bg-emerald-50 text-emerald-700' : 'bg-rose-50 text-rose-700'
                }`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${isApiOnline ? 'bg-emerald-500' : 'bg-rose-500'}`} />
                {isApiOnline ? 'API Online' : 'API Offline'}
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">Sign in to your account</h1>
            <p className="mt-1.5 text-sm text-slate-500">
              Enter your credentials to access your financial dashboard.
            </p>
          </div>

          {formError ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-sm text-rose-700"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{formError}</span>
            </div>
          ) : null}

          <form onSubmit={handleSubmit} className="space-y-4" noValidate>
            <div>
              <label htmlFor="login-email" className="block text-sm font-medium text-slate-700">
                Email address
              </label>
              <div className="relative mt-1.5">
                <Mail className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                  className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-4 pl-10 text-sm text-slate-900 placeholder-slate-400 transition focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                />
              </div>
            </div>

            <div>
              <label htmlFor="login-password" className="block text-sm font-medium text-slate-700">
                Password
              </label>
              <div className="relative mt-1.5">
                <Lock className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pr-11 pl-10 text-sm text-slate-900 placeholder-slate-400 transition focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute top-1/2 right-3 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:text-slate-600"
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={isSubmitting}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs transition hover:bg-emerald-700 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <span>{isSubmitting ? 'Signing in...' : 'Sign in'}</span>
              {!isSubmitting ? <ArrowRight className="h-4 w-4" /> : null}
            </button>
          </form>

          <p className="text-center text-sm text-slate-600">
            Don&apos;t have an account?{' '}
            <Link to="/register" className="font-semibold text-emerald-600 hover:text-emerald-700">
              Create account
            </Link>
          </p>
        </div>
      </div>
    </div>
  )
}
