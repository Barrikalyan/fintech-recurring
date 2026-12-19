import { BellRing, CalendarCheck2, TrendingUp } from 'lucide-react'
import EmptyState from '../components/EmptyState'

export default function Alerts() {
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Upcoming Payment Predictions</h2>
              <p className="text-xs text-slate-500">Forecasted e-mandate debits for the next 30 days</p>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 ring-1 ring-emerald-200">
              AI Module Integrating
            </span>
          </div>
          <EmptyState
            icon={CalendarCheck2}
            title="Payment prediction engine integrating"
            description="Predicted upcoming renewal dates and expected debit amounts will appear here once the forecasting module connects."
          />
        </section>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="mb-4 flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Subscription Price Increases</h2>
              <p className="text-xs text-slate-500">Automatic detection of silent plan hikes &amp; fee changes</p>
            </div>
            <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-700 ring-1 ring-amber-200">
              AI Module Integrating
            </span>
          </div>
          <EmptyState
            icon={TrendingUp}
            title="Price-increase monitor integrating"
            description="When a recurring service charges more than its historical baseline, a price-hike alert will be surfaced here."
          />
        </section>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="mb-4">
          <h2 className="text-base font-semibold text-slate-900">Unusual Payment Alerts</h2>
          <p className="text-xs text-slate-500">
            Duplicate charges, unexpected debits, and anomalous merchant activity
          </p>
        </div>
        <EmptyState
          icon={BellRing}
          title="Anomaly detection alerts integrating"
          description="Real-time anomaly alerts will display here once the anomaly detection service consumes the transaction API."
        />
      </section>
    </div>
  )
}
