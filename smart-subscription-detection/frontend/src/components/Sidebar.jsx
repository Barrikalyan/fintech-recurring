import React from "react";
import {
  Activity,
  BarChart3,
  FileUp,
  LayoutDashboard,
  ListOrdered,
  Repeat,
  X,
} from "lucide-react";

const NAV_ITEMS = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "upload", label: "Upload Transactions", icon: FileUp },
  { id: "transactions", label: "Transaction History", icon: ListOrdered },
  { id: "subscriptions", label: "Subscriptions", icon: Repeat },
  { id: "analytics", label: "Expense Analytics", icon: BarChart3 },
];

export default function Sidebar({
  activeTab,
  onSelectTab,
  backendStatus,
  apiBaseUrl,
  mobileOpen,
  onCloseMobile,
}) {
  const statusColor =
    backendStatus === "healthy"
      ? "bg-emerald-400"
      : backendStatus === "checking"
      ? "bg-amber-400 animate-pulse"
      : "bg-rose-400";

  const statusText =
    backendStatus === "healthy"
      ? "Backend Connected"
      : backendStatus === "checking"
      ? "Checking Backend..."
      : "Backend Offline";

  const sidebarContent = (
    <div className="flex h-full flex-col bg-[#091122] border-r border-slate-800/80">
      {/* Brand */}
      <div className="flex items-center justify-between px-5 py-5 border-b border-slate-800/60">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sky-500 to-indigo-600 shadow-lg shadow-sky-900/40">
            <Activity className="h-5 w-5 text-white" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">RecurLens</p>
            <p className="text-[11px] text-slate-400">Module 2 • Detection Engine</p>
          </div>
        </div>
        <button
          onClick={onCloseMobile}
          className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white lg:hidden"
          aria-label="Close navigation"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Navigation */}
      <nav className="flex-1 space-y-1 px-3 py-4 overflow-y-auto">
        <p className="px-3 pb-2 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
          Workspace
        </p>
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => {
                onSelectTab(item.id);
                onCloseMobile?.();
              }}
              className={`group flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
                active
                  ? "bg-gradient-to-r from-sky-500/15 to-indigo-500/10 text-sky-300 border border-sky-500/30 shadow-sm"
                  : "text-slate-400 border border-transparent hover:bg-slate-800/60 hover:text-slate-100"
              }`}
            >
              <Icon
                className={`h-4 w-4 transition-colors ${
                  active ? "text-sky-400" : "text-slate-500 group-hover:text-slate-300"
                }`}
              />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      {/* Backend connection card */}
      <div className="p-4 border-t border-slate-800/60">
        <div className="rounded-xl bg-slate-900/80 border border-slate-800/80 p-3.5">
          <div className="flex items-center gap-2">
            <span className={`h-2 w-2 rounded-full ${statusColor}`} />
            <span className="text-xs font-medium text-slate-200">{statusText}</span>
          </div>
          <p className="mt-1.5 truncate text-[11px] text-slate-500" title={apiBaseUrl}>
            {apiBaseUrl}
          </p>
          <a
            href={`${apiBaseUrl}/docs`}
            target="_blank"
            rel="noreferrer"
            className="mt-2.5 inline-flex items-center text-[11px] font-medium text-sky-400 hover:text-sky-300"
          >
            Open Swagger Docs →
          </a>
        </div>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop fixed sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:left-0 lg:z-30 lg:block lg:w-64">
        {sidebarContent}
      </aside>

      {/* Mobile slide-over */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
            onClick={onCloseMobile}
          />
          <aside className="relative z-10 w-64 max-w-[85vw]">{sidebarContent}</aside>
        </div>
      )}
    </>
  );
}
