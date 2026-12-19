import { useCallback, useEffect, useState } from 'react'
import {
  AlertCircle,
  Bell,
  CheckCheck,
  CheckCircle2,
  Clock,
  Mail,
  Play,
  RefreshCw,
  Save,
  Send,
} from 'lucide-react'
import toast from 'react-hot-toast'
import { extractApiError } from '../api/client'
import {
  fetchNotificationHistory,
  fetchNotificationPreferences,
  fetchUpcomingReminders,
  markAllNotificationsRead,
  markNotificationRead,
  runReminderCheck,
  saveNotificationPreferences,
  sendTestNotification,
} from '../api/notifications'
import { formatMoney } from '../api/transactions'
import EmptyState from '../components/EmptyState'
import { CardGridSkeleton, TableSkeleton } from '../components/SkeletonLoader'

const STATUS_BADGE = {
  delivered: 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200',
  sent: 'bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200',
  scheduled: 'bg-sky-50 text-sky-700 ring-1 ring-sky-200',
  skipped: 'bg-amber-50 text-amber-800 ring-1 ring-amber-200',
  failed: 'bg-rose-50 text-rose-700 ring-1 ring-rose-200',
}

export default function Notifications() {
  const [prefs, setPrefs] = useState({
    enabled: true,
    email: '',
    mobile_number: '',
    whatsapp_number: '',
    in_app_enabled: true,
    email_enabled: true,
    sms_enabled: false,
    whatsapp_enabled: false,
    remind_3_days_before: true,
    remind_1_day_before: true,
    remind_on_due_date: true,
    timezone: 'Asia/Kolkata',
  })
  const [channelStatus, setChannelStatus] = useState({
    in_app_available: true,
    email_configured: false,
    sms_configured: false,
    whatsapp_configured: false,
  })
  const [upcoming, setUpcoming] = useState(null)
  const [history, setHistory] = useState([])
  const [unreadCount, setUnreadCount] = useState(0)

  const [isLoading, setIsLoading] = useState(true)
  const [isSaving, setIsSaving] = useState(false)
  const [isChecking, setIsChecking] = useState(false)
  const [testingChannel, setTestingChannel] = useState('')
  const [errorMsg, setErrorMsg] = useState('')

  const loadAll = useCallback(async () => {
    setIsLoading(true)
    setErrorMsg('')
    try {
      const [prefRes, upcomingRes, historyRes] = await Promise.all([
        fetchNotificationPreferences(),
        fetchUpcomingReminders(),
        fetchNotificationHistory(100),
      ])
      if (prefRes?.preferences) {
        setPrefs({
          enabled: Boolean(prefRes.preferences.enabled),
          email: prefRes.preferences.email || '',
          mobile_number: prefRes.preferences.mobile_number || '',
          whatsapp_number: prefRes.preferences.whatsapp_number || '',
          in_app_enabled: Boolean(prefRes.preferences.in_app_enabled),
          email_enabled: Boolean(prefRes.preferences.email_enabled),
          sms_enabled: Boolean(prefRes.preferences.sms_enabled),
          whatsapp_enabled: Boolean(prefRes.preferences.whatsapp_enabled),
          remind_3_days_before: Boolean(prefRes.preferences.remind_3_days_before),
          remind_1_day_before: Boolean(prefRes.preferences.remind_1_day_before),
          remind_on_due_date: Boolean(prefRes.preferences.remind_on_due_date),
          timezone: prefRes.preferences.timezone || 'Asia/Kolkata',
        })
      }
      setChannelStatus(prefRes?.channel_status || {})
      setUpcoming(upcomingRes || null)
      setHistory(Array.isArray(historyRes?.records) ? historyRes.records : [])
      setUnreadCount(Number(historyRes?.unread_count ?? 0))
    } catch (err) {
      const parsed = extractApiError(err, 'Failed to load Notification Center.')
      setErrorMsg(parsed.message)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const handleSavePrefs = async (e) => {
    e.preventDefault()
    setIsSaving(true)
    try {
      const payload = {
        ...prefs,
        email: prefs.email.trim() || null,
        mobile_number: null,
        whatsapp_number: null,
        sms_enabled: false,
        whatsapp_enabled: false,
      }
      const res = await saveNotificationPreferences(payload)
      setChannelStatus(res?.channel_status || channelStatus)
      toast.success('Notification preferences saved.')
      await loadAll()
    } catch (err) {
      const parsed = extractApiError(err, 'Could not save notification preferences.')
      toast.error(parsed.message)
    } finally {
      setIsSaving(false)
    }
  }

  const handleTest = async (channel) => {
    setTestingChannel(channel)
    try {
      const res = await sendTestNotification(channel)
      const rec = res?.record
      if (rec?.status === 'delivered' || rec?.status === 'sent') {
        toast.success(`Test ${channel.toUpperCase()} notification ${rec.status}.`)
      } else {
        toast(rec?.error_message || `Test ${channel} status: ${rec?.status}`)
      }
      await loadAll()
    } catch (err) {
      const parsed = extractApiError(err, `Test ${channel} failed.`)
      toast.error(parsed.message)
    } finally {
      setTestingChannel('')
    }
  }

  const handleCheckReminders = async (dryRun = false) => {
    setIsChecking(true)
    try {
      const res = await runReminderCheck({ dry_run: dryRun })
      if (res?.warnings?.length) {
        toast(res.warnings[0])
      } else if (dryRun) {
        toast.success(`Dry-run complete: ${res.scheduled_count} reminder(s) due today.`)
      } else {
        toast.success(
          `Checked ${res.checked_subscriptions} subscriptions: ${res.delivered_count + res.sent_count} dispatched, ${res.skipped_count} skipped.`
        )
      }
      await loadAll()
    } catch (err) {
      const parsed = extractApiError(err, 'Reminder check failed.')
      toast.error(parsed.message)
    } finally {
      setIsChecking(false)
    }
  }

  const handleMarkRead = async (id) => {
    try {
      await markNotificationRead(id)
      await loadAll()
    } catch {
      // ignore transient error
    }
  }

  const handleMarkAllRead = async () => {
    try {
      await markAllNotificationsRead()
      toast.success('All alerts marked as read.')
      await loadAll()
    } catch (err) {
      toast.error(extractApiError(err, 'Failed to mark alerts as read.').message)
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardGridSkeleton count={3} />
        <TableSkeleton rows={5} />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      {errorMsg ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800"
        >
          <div className="flex items-center gap-2.5">
            <AlertCircle className="h-5 w-5 shrink-0" />
            <span>{errorMsg}</span>
          </div>
          <button
            type="button"
            onClick={loadAll}
            className="rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 hover:bg-rose-100"
          >
            Retry
          </button>
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Preferences & Test Controls */}
        <form
          onSubmit={handleSavePrefs}
          className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-5 lg:col-span-5"
        >
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Channel &amp; Timing Settings</h2>
              <p className="text-xs text-slate-500">
                Configure 3-day, 1-day, and due-date alerts
              </p>
            </div>
            <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
              <input
                type="checkbox"
                checked={prefs.enabled}
                onChange={(e) => setPrefs((p) => ({ ...p, enabled: e.target.checked }))}
                className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
              />
              <span>Alerts Active</span>
            </label>
          </div>

          <div className="space-y-3">
            <label className="flex items-center justify-between rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
              <div>
                <p className="font-semibold text-slate-900">In-App Notification Center</p>
                <p className="text-slate-500">Always ready without external API keys</p>
              </div>
              <input
                type="checkbox"
                checked={prefs.in_app_enabled}
                onChange={(e) => setPrefs((p) => ({ ...p, in_app_enabled: e.target.checked }))}
                className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
              />
            </label>

            <div className="rounded-xl border border-slate-200 p-3.5 space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Mail className="h-4 w-4 text-slate-600" />
                  <span className="text-xs font-semibold text-slate-900">Email Alerts (SMTP)</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      channelStatus.email_configured
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-slate-100 text-slate-500'
                    }`}
                  >
                    {channelStatus.email_configured ? 'SMTP Configured' : 'SMTP Optional'}
                  </span>
                </div>
                <input
                  type="checkbox"
                  checked={prefs.email_enabled}
                  onChange={(e) => setPrefs((p) => ({ ...p, email_enabled: e.target.checked }))}
                  className="h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                />
              </div>
              <input
                type="email"
                value={prefs.email}
                onChange={(e) => setPrefs((p) => ({ ...p, email: e.target.value }))}
                placeholder="you@example.com"
                className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 space-y-2 text-xs">
              <p className="font-semibold text-slate-800">Reminder Schedule</p>
              <div className="flex flex-wrap gap-4">
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={prefs.remind_3_days_before}
                    onChange={(e) =>
                      setPrefs((p) => ({ ...p, remind_3_days_before: e.target.checked }))
                    }
                    className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600"
                  />
                  <span>3 days before</span>
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={prefs.remind_1_day_before}
                    onChange={(e) =>
                      setPrefs((p) => ({ ...p, remind_1_day_before: e.target.checked }))
                    }
                    className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600"
                  />
                  <span>1 day before</span>
                </label>
                <label className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={prefs.remind_on_due_date}
                    onChange={(e) =>
                      setPrefs((p) => ({ ...p, remind_on_due_date: e.target.checked }))
                    }
                    className="h-3.5 w-3.5 rounded border-slate-300 text-emerald-600"
                  />
                  <span>On due date</span>
                </label>
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
            <button
              type="submit"
              disabled={isSaving}
              className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" />
              <span>{isSaving ? 'Saving...' : 'Save Preferences'}</span>
            </button>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={Boolean(testingChannel)}
                onClick={() => handleTest('in_app')}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Send className="h-3.5 w-3.5" />
                <span>Test In-App</span>
              </button>
              <button
                type="button"
                disabled={Boolean(testingChannel)}
                onClick={() => handleTest('email')}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Mail className="h-3.5 w-3.5" />
                <span>Test Email</span>
              </button>
            </div>
          </div>
        </form>

        {/* Upcoming Reminders Queue */}
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs space-y-4 lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-4">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Upcoming Scheduled Reminders ({upcoming?.total_upcoming ?? 0})
              </h2>
              <p className="text-xs text-slate-500">
                Next 30 days based on your active reminder windows ({upcoming?.reference_date || 'today'})
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={isChecking}
                onClick={() => handleCheckReminders(true)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <Clock className="h-3.5 w-3.5" />
                <span>Dry Run</span>
              </button>
              <button
                type="button"
                disabled={isChecking}
                onClick={() => handleCheckReminders(false)}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#0B1528] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#13223d] disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                <span>{isChecking ? 'Checking...' : 'Run Reminder Check'}</span>
              </button>
            </div>
          </div>

          {!upcoming?.reminders?.length ? (
            <EmptyState
              icon={Bell}
              title="No upcoming reminders in the next 30 days"
              description="Upload a statement with recurring subscriptions or enable reminder windows on the left."
            />
          ) : (
            <div className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
              {upcoming.reminders.map((rem, idx) => (
                <div
                  key={`${rem.merchant}-${rem.reminder_date}-${rem.reminder_days_before}-${idx}`}
                  className="flex items-center justify-between gap-3 rounded-xl border border-slate-200/80 bg-slate-50/70 px-4 py-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-slate-900">{rem.merchant}</span>
                      <span className="rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                        {rem.reminder_days_before === 0
                          ? 'Due Date Alert'
                          : `${rem.reminder_days_before}d Prior`}
                      </span>
                    </div>
                    <p className="mt-1 truncate text-slate-600">{rem.message_preview}</p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="font-semibold text-slate-900 tabular-nums">
                      {formatMoney(rem.expected_amount)}
                    </p>
                    <p className="text-[11px] text-slate-500 tabular-nums">
                      Alert: {rem.reminder_date}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Notification Delivery History */}
      <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Notification Log &amp; In-App Inbox
              {unreadCount > 0 ? (
                <span className="ml-2 rounded-full bg-emerald-100 px-2.5 py-0.5 text-xs font-semibold text-emerald-800">
                  {unreadCount} unread
                </span>
              ) : null}
            </h2>
            <p className="text-xs text-slate-500">
              Recent test alerts and scheduled renewal dispatches stored in Neon PostgreSQL
            </p>
          </div>
          <div className="flex items-center gap-2">
            {unreadCount > 0 ? (
              <button
                type="button"
                onClick={handleMarkAllRead}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <CheckCheck className="h-3.5 w-3.5" />
                <span>Mark All Read</span>
              </button>
            ) : null}
            <button
              type="button"
              onClick={loadAll}
              className="rounded-xl border border-slate-200 bg-white p-2 text-slate-600 hover:bg-slate-50"
              aria-label="Refresh notifications"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>

        {history.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No notifications dispatched yet. Click <strong>Test In-App</strong> or{' '}
            <strong>Run Reminder Check</strong> above to generate your first alert.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-5 py-3">Merchant</th>
                  <th className="px-5 py-3">Channel</th>
                  <th className="px-5 py-3">Message</th>
                  <th className="px-5 py-3">Status</th>
                  <th className="px-5 py-3">Date</th>
                  <th className="px-5 py-3 text-right">Read</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {history.map((rec) => (
                  <tr
                    key={rec.id}
                    className={!rec.is_read && rec.channel === 'in_app' ? 'bg-emerald-50/30' : ''}
                  >
                    <td className="px-5 py-3 font-semibold text-slate-900">{rec.merchant}</td>
                    <td className="px-5 py-3 uppercase text-xs font-semibold text-slate-600">
                      {rec.channel.replace('_', ' ')}
                    </td>
                    <td className="max-w-md px-5 py-3 text-xs text-slate-700">
                      <p>{rec.message_body}</p>
                      {rec.error_message ? (
                        <p className="mt-0.5 text-[11px] text-amber-700">{rec.error_message}</p>
                      ) : null}
                    </td>
                    <td className="px-5 py-3">
                      <span
                        className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                          STATUS_BADGE[rec.status] || STATUS_BADGE.skipped
                        }`}
                      >
                        {rec.status}
                      </span>
                    </td>
                    <td className="whitespace-nowrap px-5 py-3 text-xs text-slate-500 tabular-nums">
                      {rec.reminder_date}
                    </td>
                    <td className="px-5 py-3 text-right">
                      {rec.channel === 'in_app' && !rec.is_read ? (
                        <button
                          type="button"
                          onClick={() => handleMarkRead(rec.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700 hover:bg-emerald-100"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          <span>Mark Read</span>
                        </button>
                      ) : (
                        <span className="text-xs text-slate-400">Read</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
