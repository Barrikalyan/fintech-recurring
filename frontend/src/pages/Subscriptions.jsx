import { CalendarClock, Repeat } from 'lucide-react'
import EmptyState from '../components/EmptyState'

export default function Subscriptions() {
  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">Detected Recurring Subscriptions</h2>
            <p className="mt-1 text-sm text-slate-500">
              Automated recurring charge detection and cadence clustering from your transaction ledger.
            </p>
          </div>
          <span className="inline-flex items-center rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
            AI Detection Module Integrating
          </span>
        </div>

        <div className="mt-6">
          <EmptyState
            icon={Repeat}
            badge="Coming from Teammate AI Module"
            title="Subscription detection is being integrated"
            description="Once the subscription detection service finishes connecting to the read-only transaction feed, your active monthly and annual e-mandates will appear here automatically."
          />
        </div>
      </div>

      <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h3 className="text-base font-semibold text-slate-900">Subscription Payment History</h3>
        <p className="mt-1 text-sm text-slate-500">
          Historical billing cycles and merchant charge timelines across linked mandates.
        </p>

        <div className="mt-5">
          <EmptyState
            icon={CalendarClock}
            title="No subscription cycle history yet"
            description="Billing timelines will populate automatically once recurring merchants are classified by the subscription engine."
          />
        </div>
      </div>
    </div>
  )
}
