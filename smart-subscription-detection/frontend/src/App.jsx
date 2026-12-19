import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Menu, RefreshCw, Sparkles, X } from "lucide-react";
import Sidebar from "./components/Sidebar";
import { ErrorBanner } from "./components/StateViews";
import OverviewPage from "./pages/OverviewPage";
import UploadPage from "./pages/UploadPage";
import TransactionsPage from "./pages/TransactionsPage";
import SubscriptionsPage from "./pages/SubscriptionsPage";
import PredictionsPage from "./pages/PredictionsPage";
import NotificationsPage from "./pages/NotificationsPage";
import AnalyticsPage from "./pages/AnalyticsPage";
import SubscriptionDetailModal from "./pages/SubscriptionDetailModal";
import {
  API_BASE_URL,
  checkHealth,
  extractApiError,
  fetchSubscriptionSummary,
  fetchSubscriptions,
  fetchTransactions,
  isNotFoundError,
  runSubscriptionDetection,
} from "./services/api";
import {
  PREDICTION_API_BASE_URL,
  checkPredictionHealth,
  extractPredictionApiError,
  generatePredictions,
} from "./services/predictionApi";

const PAGE_TITLES = {
  overview: {
    title: "Overview",
    subtitle: "Live snapshot of recurring payments, frequency distribution, and price movements",
  },
  upload: {
    title: "Upload Transactions",
    subtitle: "Import bank transaction CSV statements for local validation and normalization",
  },
  transactions: {
    title: "Transaction History",
    subtitle: "Inspect cleaned transactions, merchant normalization, duplicates, credits, and refunds",
  },
  subscriptions: {
    title: "Subscription Detection",
    subtitle: "Execute detection, filter recurring candidates, and inspect merchant details",
  },
  predictions: {
    title: "Upcoming Predictions",
    subtitle: "Module 4 • LangGraph payment forecasting with Gemini AI explanations",
  },
  notifications: {
    title: "Notification Center",
    subtitle: "Single-user Twilio SMS & WhatsApp due-date alerts and delivery log",
  },
  analytics: {
    title: "Expense Analytics",
    subtitle: "Compare estimated monthly/annual commitments against actual historical spend",
  },
};

export default function App() {
  const [activeTab, setActiveTab] = useState("overview");
  const [mobileOpen, setMobileOpen] = useState(false);

  const [backendStatus, setBackendStatus] = useState("checking"); // checking | healthy | offline
  const [globalError, setGlobalError] = useState(null);
  const [toast, setToast] = useState(null);

  const [loading, setLoading] = useState(true);
  const [detecting, setDetecting] = useState(false);

  const [transactionsData, setTransactionsData] = useState(null);
  const [subscriptionsData, setSubscriptionsData] = useState(null);
  const [summaryData, setSummaryData] = useState(null);
  const [selectedMerchant, setSelectedMerchant] = useState(null);

  // Module 4 (LangGraph Payment Prediction Agent) state
  const [predictionStatus, setPredictionStatus] = useState("checking"); // checking | healthy | offline
  const [predictionHealth, setPredictionHealth] = useState(null);
  const [predictionData, setPredictionData] = useState(null);
  const [predictionError, setPredictionError] = useState(null);
  const [generatingPredictions, setGeneratingPredictions] = useState(false);
  const [userId, setUserId] = useState("user_123");
  const [daysAhead, setDaysAhead] = useState(30);

  const showToast = useCallback((message, variant = "success") => {
    setToast({ message, variant });
    window.setTimeout(() => {
      setToast((prev) => (prev?.message === message ? null : prev));
    }, 4500);
  }, []);

  const refreshAll = useCallback(async () => {
    setLoading(true);
    setGlobalError(null);
    setBackendStatus("checking");

    try {
      const health = await checkHealth();
      setBackendStatus(health?.status === "healthy" ? "healthy" : "offline");
    } catch (err) {
      setBackendStatus("offline");
      setGlobalError(extractApiError(err));
      setLoading(false);
      return;
    }

    try {
      const txResp = await fetchTransactions();
      setTransactionsData(txResp);
    } catch (err) {
      if (!isNotFoundError(err)) {
        setGlobalError(extractApiError(err, "Failed to load transactions."));
      } else {
        setTransactionsData(null);
      }
    }

    try {
      const [subsResp, summResp] = await Promise.all([
        fetchSubscriptions({ include_non_recurring: true }),
        fetchSubscriptionSummary(),
      ]);
      setSubscriptionsData(subsResp);
      setSummaryData(summResp);
    } catch (err) {
      if (isNotFoundError(err)) {
        setSubscriptionsData(null);
        setSummaryData(null);
      } else {
        setGlobalError(extractApiError(err, "Failed to load subscription analysis."));
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshPredictionHealth = useCallback(async () => {
    setPredictionStatus("checking");
    setPredictionError(null);
    try {
      const h = await checkPredictionHealth();
      setPredictionHealth(h);
      setPredictionStatus(h?.status === "healthy" ? "healthy" : "offline");
    } catch (err) {
      setPredictionStatus("offline");
      setPredictionHealth(null);
    }
  }, []);

  useEffect(() => {
    refreshAll();
    refreshPredictionHealth();
  }, [refreshAll, refreshPredictionHealth]);

  const handleGeneratePredictions = async () => {
    const cleanUid = userId.trim();
    if (!cleanUid) {
      setPredictionError("Please enter a valid User ID.");
      return;
    }
    setGeneratingPredictions(true);
    setPredictionError(null);
    try {
      const res = await generatePredictions({
        user_id: cleanUid,
        days_ahead: daysAhead,
      });
      setPredictionData(res);
      showToast(
        `Generated ${res.summary?.eligible_recurring_count ?? 0} upcoming payment predictions.`
      );
    } catch (err) {
      setPredictionError(
        extractPredictionApiError(err, "Failed to generate payment predictions.")
      );
    } finally {
      setGeneratingPredictions(false);
    }
  };

  const handleDetect = async () => {
    setDetecting(true);
    setGlobalError(null);
    try {
      const detResp = await runSubscriptionDetection();
      setSubscriptionsData({
        detected_at: detResp.detected_at,
        total_candidates: detResp.total_merchant_groups,
        returned_count: detResp.subscriptions.length,
        subscriptions: detResp.subscriptions,
      });
      setSummaryData(detResp.summary);
      showToast(
        `Detected ${detResp.recurring_candidates_count} recurring candidates (${detResp.confirmed_recurring_count} strong).`
      );
      if (activeTab === "upload") {
        setActiveTab("subscriptions");
      }
    } catch (err) {
      setGlobalError(extractApiError(err, "Failed to execute subscription detection."));
    } finally {
      setDetecting(false);
    }
  };

  const handleUploadSuccess = async (uploadResp) => {
    // Clear stale detection state immediately after a new CSV replaces backend data
    setSubscriptionsData(null);
    setSummaryData(null);
    showToast(`Uploaded ${uploadResp.processed_count} valid transactions from ${uploadResp.filename}.`);
    try {
      const txResp = await fetchTransactions();
      setTransactionsData(txResp);
    } catch {
      // Handled gracefully when user refreshes or navigates
    }
  };

  const pageMeta = PAGE_TITLES[activeTab] || PAGE_TITLES.overview;
  const hasTransactions = (transactionsData?.total_stored ?? 0) > 0;

  return (
    <div className="fintech-bg min-h-screen text-slate-100">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        backendStatus={backendStatus}
        apiBaseUrl={API_BASE_URL}
        predictionStatus={predictionStatus}
        predictionApiBaseUrl={PREDICTION_API_BASE_URL}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="lg:pl-64">
        {/* Top bar */}
        <header className="sticky top-0 z-20 border-b border-slate-800/70 bg-[#070d1a]/85 backdrop-blur-md">
          <div className="flex items-center justify-between gap-4 px-4 py-4 sm:px-6 lg:px-8">
            <div className="flex items-center gap-3 min-w-0">
              <button
                onClick={() => setMobileOpen(true)}
                className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-300 hover:text-white lg:hidden"
                aria-label="Open navigation"
              >
                <Menu className="h-5 w-5" />
              </button>
              <div className="min-w-0">
                <h1 className="truncate text-lg font-bold tracking-tight text-white sm:text-xl">
                  {pageMeta.title}
                </h1>
                <p className="hidden truncate text-xs text-slate-400 sm:block">
                  {pageMeta.subtitle}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2.5 shrink-0">
              <button
                onClick={refreshAll}
                disabled={loading}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700/80 bg-slate-900/70 px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:text-white disabled:opacity-50"
                title="Refresh data from backend"
              >
                <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
                <span className="hidden sm:inline">Refresh</span>
              </button>
              {activeTab !== "subscriptions" && activeTab !== "predictions" && activeTab !== "notifications" && (
                <button
                  onClick={handleDetect}
                  disabled={detecting || !hasTransactions || backendStatus !== "healthy"}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-sky-500 to-indigo-500 px-3.5 py-2 text-xs font-semibold text-white shadow-md shadow-sky-900/30 transition hover:from-sky-400 hover:to-indigo-400 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Sparkles className={`h-3.5 w-3.5 ${detecting ? "animate-spin" : ""}`} />
                  <span className="hidden sm:inline">
                    {detecting ? "Detecting..." : "Detect"}
                  </span>
                </button>
              )}
            </div>
          </div>
        </header>

        {/* Main content */}
        <main className="mx-auto max-w-7xl space-y-5 px-4 py-6 sm:px-6 lg:px-8">
          {globalError && (
            <ErrorBanner
              message={globalError}
              offline={backendStatus === "offline"}
              onRetry={refreshAll}
            />
          )}

          {activeTab === "overview" && (
            <OverviewPage
              loading={loading}
              transactionsData={transactionsData}
              subscriptionsData={subscriptionsData}
              summaryData={summaryData}
              onNavigate={setActiveTab}
              onSelectMerchant={setSelectedMerchant}
              onDetect={handleDetect}
              detecting={detecting}
            />
          )}

          {activeTab === "upload" && (
            <UploadPage
              onUploadSuccess={handleUploadSuccess}
              onDetectAfterUpload={handleDetect}
            />
          )}

          {activeTab === "transactions" && (
            <TransactionsPage
              loading={loading}
              transactionsData={transactionsData}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === "subscriptions" && (
            <SubscriptionsPage
              loading={loading}
              detecting={detecting}
              hasTransactions={hasTransactions}
              subscriptionsData={subscriptionsData}
              onDetect={handleDetect}
              onSelectMerchant={setSelectedMerchant}
              onNavigate={setActiveTab}
            />
          )}

          {activeTab === "predictions" && (
            <PredictionsPage
              predictionStatus={predictionStatus}
              predictionHealth={predictionHealth}
              predictionData={predictionData}
              predictionError={predictionError}
              generating={generatingPredictions}
              userId={userId}
              onChangeUserId={setUserId}
              daysAhead={daysAhead}
              onChangeDaysAhead={setDaysAhead}
              onGenerate={handleGeneratePredictions}
              onRetryHealth={refreshPredictionHealth}
            />
          )}

          {activeTab === "notifications" && (
            <NotificationsPage onToast={showToast} />
          )}

          {activeTab === "analytics" && (
            <AnalyticsPage
              loading={loading}
              summaryData={summaryData}
              onNavigate={setActiveTab}
              onSelectMerchant={setSelectedMerchant}
            />
          )}
        </main>
      </div>

      {/* Merchant detail slide-over */}
      {selectedMerchant && (
        <SubscriptionDetailModal
          merchant={selectedMerchant}
          onClose={() => setSelectedMerchant(null)}
        />
      )}

      {/* Toast notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 flex max-w-sm items-center gap-3 rounded-xl border border-emerald-500/30 bg-[#0d192e] px-4 py-3 text-sm text-emerald-100 shadow-2xl">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span className="flex-1">{toast.message}</span>
          <button
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-white"
            aria-label="Dismiss notification"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  );
}
