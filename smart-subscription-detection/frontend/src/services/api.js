import axios from "axios";

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
});

/**
 * Extract a clear, user-facing error message from an Axios error.
 * Distinguishes unreachable backend vs validation/HTTP errors.
 */
export function extractApiError(error, fallback = "Something went wrong while contacting the backend.") {
  if (!error) return fallback;

  if (error.code === "ERR_NETWORK" || !error.response) {
    return `Cannot reach the backend server at ${API_BASE_URL}. Make sure FastAPI is running on port 8000 and CORS allows this origin.`;
  }

  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }

  return error.message || fallback;
}

/**
 * Return true when FastAPI responded with 404 (e.g., no upload or detection run yet).
 */
export function isNotFoundError(error) {
  return error?.response?.status === 404;
}

/**
 * GET / — Health check
 */
export async function checkHealth() {
  const { data } = await apiClient.get("/");
  return data;
}

/**
 * POST /transactions/upload — Upload CSV with explicit consent flag
 */
export async function uploadTransactionsCsv(file, consent, onUploadProgress) {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("consent", consent ? "true" : "false");

  const { data } = await apiClient.post("/transactions/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress,
  });
  return data;
}

/**
 * GET /transactions — Retrieve stored processed transactions and invalid records
 */
export async function fetchTransactions(params = {}) {
  const { data } = await apiClient.get("/transactions", {
    params: {
      limit: 2000,
      offset: 0,
      include_duplicates: true,
      include_refunds: true,
      include_invalid: true,
      ...params,
    },
  });
  return data;
}

/**
 * POST /subscriptions/detect — Trigger detection engine (optional threshold overrides)
 */
export async function runSubscriptionDetection(options = null) {
  const payload = options && Object.keys(options).length > 0 ? options : {};
  const { data } = await apiClient.post("/subscriptions/detect", payload);
  return data;
}

/**
 * GET /subscriptions — Fetch detected candidates
 */
export async function fetchSubscriptions(params = {}) {
  const { data } = await apiClient.get("/subscriptions", { params });
  return data;
}

/**
 * GET /subscriptions/summary — Fetch recurring expense summary & breakdowns
 */
export async function fetchSubscriptionSummary() {
  const { data } = await apiClient.get("/subscriptions/summary");
  return data;
}

/**
 * GET /subscriptions/{merchant} — Fetch detailed merchant analysis
 */
export async function fetchMerchantDetail(merchant) {
  const encoded = encodeURIComponent(merchant);
  const { data } = await apiClient.get(`/subscriptions/${encoded}`);
  return data;
}

export default apiClient;
