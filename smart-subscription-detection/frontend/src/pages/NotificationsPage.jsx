import React, { useCallback, useEffect, useState } from "react";
import {
  Bell,
  BellOff,
  CheckCircle2,
  Clock,
  Mail,
  Play,
  RefreshCw,
  Save,
  XCircle,
} from "lucide-react";
import { ErrorBanner, LoadingSpinner } from "../components/StateViews";
import { FrequencyBadge } from "../components/StatusBadge";
import { extractApiError } from "../services/api";
import {
  fetchNotificationHistory,
  fetchNotificationPreferences,
  fetchUpcomingReminders,
  runReminderCheck,
  saveNotificationPreferences,
  sendTestNotification,
} from "../services/notificationApi";
import { formatCurrency, formatDate, formatDateTime } from "../utils/format";

const STATUS_BADGE = {
  scheduled: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  sent: "bg-indigo-500/15 text-indigo-300 border-indigo-500/30",
  delivered: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  skipped: "bg-amber-500/15 text-amber-300 border-amber-500/30",
};

function StatusPill({ status }) {
  const cls = STATUS_BADGE[status] || STATUS_BADGE.skipped;
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium capitalize ${cls}`}
    >
      {status}
    </span>
  );
}

function Toggle({ checked, onChange, label, description, disabled = false }) {
  return (
    <label
      className={`flex items-start justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/50 p-3.5 ${
        disabled ? "opacity-50" : "cursor-pointer hover:border-slate-700"
      }`}
    >
      <div className="min-w-0">
        <p className="text-sm font-medium text-white">{label}</p>
        {description && <p className="mt-0.5 text-xs text-slate-400">{description}</p>}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => !disabled && onChange(!checked)}
        className={`relative mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full border transition-colors ${
          checked
            ? "border-sky-400/50 bg-sky-500"
            : "border-slate-600 bg-slate-800"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </button>
    </label>
  );
}

export default function NotificationsPage({ onToast }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [prefs, setPrefs] = useState({
    enabled: true,
    email: "",
    email_enabled: true,
    remind_3_days_before: true,
    remind_1_day_before: true,
    remind_on_due_date: true,
    timezone: "Asia/Kolkata",
  });
  const [twilioStatus, setTwilioStatus] = useState({
    credentials_configured: false,
    sms_configured: false,
    whatsapp_configured: false,
    email_configured: false,
  });
  const [schedulerRunning, setSchedulerRunning] = useState(false);
  const [nextCheckAt, setNextCheckAt] = useState(null);

  const [upcoming, setUpcoming] = useState(null);
  const [history, setHistory] = useState([]);

  const [saving, setSaving] = useState(false);
  const [testingChannel, setTestingChannel] = useState(null);
  const [checking, setChecking] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prefResp, upResp, histResp] = await Promise.all([
        fetchNotificationPreferences(),
        fetchUpcomingReminders(),
        fetchNotificationHistory(200),
      ]);
      const p = prefResp.preferences || {};
      setPrefs({
        enabled: Boolean(p.enabled),
        email: p.email || "",
        email_enabled: p.email_enabled !== undefined ? Boolean(p.email_enabled) : true,
        remind_3_days_before: Boolean(p.remind_3_days_before),
        remind_1_day_before: Boolean(p.remind_1_day_before),
        remind_on_due_date: Boolean(p.remind_on_due_date),
        timezone: p.timezone || "Asia/Kolkata",
      });
      setTwilioStatus(prefResp.twilio_status || {});
      setSchedulerRunning(Boolean(prefResp.scheduler_running));
      setNextCheckAt(prefResp.next_check_at || null);
      setUpcoming(upResp);
      setHistory(histResp.records || []);
    } catch (err) {
      setError(extractApiError(err, "Failed to load notification center data."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSave = async (e) => {
    e?.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const payload = {
        ...prefs,
        mobile_number: null,
        whatsapp_number: null,
        sms_enabled: false,
        whatsapp_enabled: false,
        email: prefs.email.trim() || null,
      };
      const resp = await saveNotificationPreferences(payload);
      const saved = resp.preferences || {};
      setPrefs((prev) => ({
        ...prev,
        ...saved,
        email: saved.email || "",
      }));
      setTwilioStatus(resp.twilio_status || {});
      onToast?.("Notification settings saved locally.");
    } catch (err) {
      setError(extractApiError(err, "Failed to save notification settings."));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (channel) => {
    setTestingChannel(channel);
    setError(null);
    try {
      const resp = await sendTestNotification(channel);
      const rec = resp.record;
      setHistory((prev) => [rec, ...prev]);
      if (rec.status === "sent" || rec.status === "delivered") {
        onToast?.(`Test ${channel.toUpperCase()} status: ${rec.status} (${rec.recipient}).`);
      } else {
        setError(
          `Test ${channel.toUpperCase()} ${rec.status}: ${rec.error_message || "Check Twilio configuration."}`
        );
      }
    } catch (err) {
      setError(extractApiError(err, `Failed to send test ${channel.toUpperCase()}.`));
    } finally {
      setTestingChannel(null);
    }
  };

  const handleCheck = async (dryRun = false) => {
    setChecking(true);
    setError(null);
    try {
      const resp = await runReminderCheck(dryRun);
      const histResp = await fetchNotificationHistory(200);
      setHistory(histResp.records || []);
      onToast?.(
        dryRun
          ? `Dry run: ${resp.scheduled_count} reminder(s) scheduled, ${resp.skipped_count} skipped.`
          : `Check complete: ${resp.sent_count} sent, ${resp.delivered_count} delivered, ${resp.failed_count} failed, ${resp.skipped_count} skipped.`
      );
      if (resp.warnings?.length) {
        setError(resp.warnings.join(" "));
      }
    } catch (err) {
      setError(extractApiError(err, "Failed to check upcoming reminders."));
    } finally {
      setChecking(false);
    }
  };

  if (loading) return <LoadingSpinner label="Loading Notification Center..." />;

  const reminders = upcoming?.reminders || [];

  return (
    <div className="space-y-5">
      {/* Header status strip */}
      <div className="fintech-card flex flex-col gap-4 rounded-2xl p-5 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-white">
              Single-User Alerts (Email / SMTP)
            </h2>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                schedulerRunning
                  ? "border-emerald-500/30 bg-emerald-500/15 text-emerald-300"
                  : "border-slate-600/40 bg-slate-800 text-slate-300"
              }`}
            >
              <Clock className="h-3 w-3" />
              {schedulerRunning ? "Scheduler Active • IST" : "Scheduler Paused"}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Expected payment dates only — never treated as guaranteed debit dates.
            {nextCheckAt ? ` Next automatic check: ${formatDateTime(nextCheckAt)}.` : ""}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium ${
              twilioStatus.email_configured
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                : "border-amber-500/30 bg-amber-500/10 text-amber-300"
            }`}
          >
            {twilioStatus.email_configured ? (
              <CheckCircle2 className="h-3.5 w-3.5" />
            ) : (
              <XCircle className="h-3.5 w-3.5" />
            )}
            Email {twilioStatus.email_configured ? "Ready" : "Not Set"}
          </span>
          <button
            type="button"
            onClick={loadAll}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-600 hover:text-white"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={loadAll} />}

      {/* Settings & Test actions */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        <form onSubmit={handleSave} className="fintech-card rounded-2xl p-5 lg:col-span-2 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              {prefs.enabled ? (
                <Bell className="h-4 w-4 text-sky-400" />
              ) : (
                <BellOff className="h-4 w-4 text-slate-500" />
              )}
              <h3 className="text-sm font-semibold text-white">Notification Settings</h3>
            </div>
            <span className="text-[11px] text-slate-500">Timezone: {prefs.timezone}</span>
          </div>

          <Toggle
            checked={prefs.enabled}
            onChange={(val) => setPrefs((p) => ({ ...p, enabled: val }))}
            label="Enable All Notifications"
            description="Master switch for automated email subscription alerts."
          />

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-300">
                <Mail className="h-3.5 w-3.5 text-indigo-400" />
                Email Address (SMTP)
              </label>
              <input
                type="email"
                value={prefs.email}
                onChange={(e) => setPrefs((p) => ({ ...p, email: e.target.value }))}
                placeholder="you@gmail.com"
                className="w-full rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-sm text-white placeholder-slate-500 focus:border-sky-500 focus:outline-none"
              />
            </div>
            <div className="flex items-end">
              <div className="w-full">
                <Toggle
                  checked={prefs.email_enabled}
                  disabled={!prefs.enabled}
                  onChange={(val) => setPrefs((p) => ({ ...p, email_enabled: val }))}
                  label="Email Alerts"
                  description="Send reminders via SMTP email."
                />
              </div>
            </div>
          </div>

          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
              Reminder Timing
            </p>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              {[
                { key: "remind_3_days_before", label: "3 Days Before" },
                { key: "remind_1_day_before", label: "1 Day Before" },
                { key: "remind_on_due_date", label: "On Due Date" },
              ].map((item) => (
                <label
                  key={item.key}
                  className="flex cursor-pointer items-center gap-2.5 rounded-xl border border-slate-800 bg-slate-900/50 px-3.5 py-2.5 text-sm text-slate-200 hover:border-slate-700"
                >
                  <input
                    type="checkbox"
                    checked={prefs[item.key]}
                    disabled={!prefs.enabled}
                    onChange={(e) =>
                      setPrefs((p) => ({ ...p, [item.key]: e.target.checked }))
                    }
                    className="h-4 w-4 rounded border-slate-600 bg-slate-800 text-sky-500 focus:ring-sky-500"
                  />
                  <span>{item.label}</span>
                </label>
              ))}
            </div>
          </div>

          <div className="flex items-center justify-end pt-1">
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              {saving ? "Saving..." : "Save Settings"}
            </button>
          </div>
        </form>

        {/* Test & Manual Check Panel */}
        <div className="fintech-card flex flex-col justify-between gap-4 rounded-2xl p-5">
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-white">Test &amp; Trigger Alerts</h3>
            <p className="text-xs leading-relaxed text-slate-400">
              Test messages are sent strictly to your own saved contact details above.
              Test emails list each reliable forecast with its merchant, category, predicted date and amount,
              frequency, confidence, and source.
              SMS/WhatsApp are marked <span className="text-emerald-300">delivered</span> only
              when Twilio confirms delivery; email is marked sent when SMTP accepts it.
            </p>

            <button
              type="button"
              onClick={() => handleTest("email")}
              disabled={testingChannel !== null}
              className="flex w-full items-center justify-center gap-2 rounded-xl border border-indigo-500/35 bg-indigo-500/10 px-4 py-2.5 text-sm font-medium text-indigo-200 transition hover:bg-indigo-500/20 disabled:opacity-50"
            >
              <Mail className="h-4 w-4" />
              {testingChannel === "email" ? "Sending Test Email..." : "Send Test Email"}
            </button>
          </div>

          <div className="border-t border-slate-800/80 pt-4 space-y-2">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Manual Scheduler Run
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => handleCheck(true)}
                disabled={checking}
                className="flex-1 rounded-xl border border-slate-700 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 hover:border-slate-600 disabled:opacity-50"
              >
                Dry Run
              </button>
              <button
                type="button"
                onClick={() => handleCheck(false)}
                disabled={checking}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                {checking ? "Checking..." : "Check Now"}
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Upcoming payment reminders */}
      <div className="fintech-card overflow-hidden rounded-2xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 px-5 py-3.5">
          <div>
            <h3 className="text-sm font-semibold text-white">Upcoming Payment Reminders</h3>
            <p className="text-[11px] text-slate-400">
              Source: <span className="text-slate-200">{upcoming?.prediction_source || "—"}</span>{" "}
              • {upcoming?.skipped_unreliable_count ?? 0} unreliable / insufficient item(s) skipped
            </p>
          </div>
          <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 text-[11px] text-slate-300">
            {reminders.length} reliable
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3 font-medium">Merchant</th>
                <th className="px-4 py-3 font-medium">Expected Date</th>
                <th className="px-4 py-3 font-medium">Expected Amount</th>
                <th className="px-4 py-3 font-medium">Frequency</th>
                <th className="px-4 py-3 font-medium">Scheduled Alerts</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {reminders.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-10 text-center text-sm text-slate-400">
                    No reliable upcoming payment reminders found yet. Run Subscription Detection or
                    Module 4 predictions first.
                  </td>
                </tr>
              ) : (
                reminders.map((rem) => (
                  <tr key={`${rem.merchant}-${rem.expected_due_date}`} className="hover:bg-sky-500/5">
                    <td className="px-4 py-3">
                      <p className="font-semibold text-white">{rem.merchant}</p>
                      <p className="text-[11px] text-slate-500">{rem.category}</p>
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-medium text-white">{formatDate(rem.expected_due_date)}</p>
                      <p className="text-[11px] text-slate-400">
                        {rem.days_until_due === 0
                          ? "Expected today"
                          : `In ${rem.days_until_due} day${rem.days_until_due === 1 ? "" : "s"}`}
                      </p>
                    </td>
                    <td className="px-4 py-3 font-semibold text-white tabular-nums">
                      {formatCurrency(rem.expected_amount, rem.currency)}
                    </td>
                    <td className="px-4 py-3">
                      <FrequencyBadge value={rem.frequency} />
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1.5">
                        {(rem.scheduled_reminders || []).length === 0 ? (
                          <span className="text-[11px] text-slate-500">None enabled</span>
                        ) : (
                          rem.scheduled_reminders.map((sr) => (
                            <span
                              key={sr.days_before}
                              className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                                sr.due_today
                                  ? "border-amber-500/40 bg-amber-500/15 text-amber-300"
                                  : "border-sky-500/25 bg-sky-500/10 text-sky-300"
                              }`}
                            >
                              {sr.days_before === 0 ? "Due day" : `${sr.days_before}d before`} •{" "}
                              {formatDate(sr.reminder_date)}
                            </span>
                          ))
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Notification History */}
      <div className="fintech-card overflow-hidden rounded-2xl">
        <div className="border-b border-slate-800/80 px-5 py-3.5">
          <h3 className="text-sm font-semibold text-white">Notification History</h3>
          <p className="text-[11px] text-slate-400">
            Persistent log preventing duplicate alerts for the same subscription, channel, and date
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-slate-900/70 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3 font-medium">Time</th>
                <th className="px-4 py-3 font-medium">Merchant</th>
                <th className="px-4 py-3 font-medium">Channel</th>
                <th className="px-4 py-3 font-medium">Recipient</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {history.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-10 text-center text-sm text-slate-400">
                    No notifications recorded yet. Send a test alert or run a reminder check.
                  </td>
                </tr>
              ) : (
                history.map((rec) => (
                  <tr key={rec.id} className="hover:bg-sky-500/5">
                    <td className="px-4 py-3 text-xs text-slate-400 whitespace-nowrap">
                      {formatDateTime(rec.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-medium text-white">{rec.merchant}</p>
                      {rec.expected_due_date && (
                        <p className="text-[11px] text-slate-500">
                          Due {formatDate(rec.expected_due_date)}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 uppercase text-xs font-medium text-slate-300">
                      {rec.channel}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-300 tabular-nums">
                      {rec.recipient || "—"}
                    </td>
                    <td className="px-4 py-3">
                      <StatusPill status={rec.status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-400 max-w-xs">
                      {rec.error_message ? (
                        <span className="text-rose-300/90">{rec.error_message}</span>
                      ) : (
                        <span className="line-clamp-2">{rec.message_body}</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
