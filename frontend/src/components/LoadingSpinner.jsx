import { Loader2 } from 'lucide-react'

export default function LoadingSpinner({ label = 'Loading...', fullScreen = false }) {
  const content = (
    <div className="flex flex-col items-center justify-center gap-3 text-slate-600" role="status" aria-live="polite">
      <Loader2 className="h-7 w-7 animate-spin text-emerald-600" />
      {label ? <span className="text-sm font-medium">{label}</span> : null}
    </div>
  )

  if (fullScreen) {
    return <div className="flex min-h-screen items-center justify-center bg-slate-50">{content}</div>
  }

  return <div className="flex py-12 items-center justify-center">{content}</div>
}
