import axios from "axios";

const rawPredictionBaseUrl =
  import.meta.env.VITE_PREDICTION_API_BASE_URL || "http://127.0.0.1:8001";
export const PREDICTION_API_BASE_URL = rawPredictionBaseUrl.replace(/\/+$/, "");

const predictionClient = axios.create({
  baseURL: PREDICTION_API_BASE_URL,
  timeout: 60000, // LangGraph + Gemini explanations may take several seconds
});

export function extractPredictionApiError(
  error,
  fallback = "Something went wrong while contacting the Prediction Agent (Module 4)."
) {
  if (!error) return fallback;

  if (error.code === "ERR_NETWORK" || !error.response) {
    return `Cannot reach Module 4 server at ${PREDICTION_API_BASE_URL}. Make sure FastAPI is running on port 8001.`;
  }

  const detail = error.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
  }

  return error.message || fallback;
}

export async function checkPredictionHealth() {
  const { data } = await predictionClient.get("/health");
  return data;
}

export async function generatePredictions({
  user_id,
  days_ahead = 30,
  reference_date = null,
  include_insufficient = true,
}) {
  const body = { user_id, days_ahead, include_insufficient };
  if (reference_date) body.reference_date = reference_date;

  const { data } = await predictionClient.post("/predictions/generate", body, {
    headers: { "X-User-Id": user_id },
  });
  return data;
}

export async function fetchPredictions(user_id, params = {}) {
  const { data } = await predictionClient.get("/predictions", {
    params: { user_id, ...params },
    headers: { "X-User-Id": user_id },
  });
  return data;
}

export async function fetchUpcomingPredictions(user_id, days_ahead = 30) {
  const { data } = await predictionClient.get("/predictions/upcoming", {
    params: { user_id, days_ahead },
    headers: { "X-User-Id": user_id },
  });
  return data;
}

export async function fetchPredictionSummary(user_id) {
  const { data } = await predictionClient.get("/predictions/summary", {
    params: { user_id },
    headers: { "X-User-Id": user_id },
  });
  return data;
}

export default predictionClient;
