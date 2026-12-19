export function formatCurrency(value, currency = "INR", decimals = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  const num = Number(value);
  const locale = currency === "INR" ? "en-IN" : "en-US";
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: currency || "INR",
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(num);
  } catch {
    return `${currency} ${num.toFixed(decimals)}`;
  }
}

export function formatCompactCurrency(value, currency = "INR") {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "—";
  }
  const num = Number(value);
  const symbol = currency === "INR" ? "₹" : currency === "USD" ? "$" : currency === "EUR" ? "€" : `${currency} `;
  if (Math.abs(num) >= 100000) return `${symbol}${(num / 100000).toFixed(2)}L`;
  if (Math.abs(num) >= 1000) return `${symbol}${(num / 1000).toFixed(1)}k`;
  return `${symbol}${num.toFixed(0)}`;
}

export function formatDate(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString.length === 10 ? `${isoString}T00:00:00` : isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTime(isoString) {
  if (!isoString) return "—";
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return isoString;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatMonth(monthKey) {
  if (!monthKey || monthKey.length < 7) return monthKey || "—";
  const [y, m] = monthKey.split("-");
  const d = new Date(Number(y), Number(m) - 1, 1);
  if (Number.isNaN(d.getTime())) return monthKey;
  return d.toLocaleDateString("en-IN", { month: "short", year: "2-digit" });
}

export const FREQUENCY_LABELS = {
  weekly: "Weekly",
  biweekly: "Biweekly",
  monthly: "Monthly",
  quarterly: "Quarterly",
  half_yearly: "Half-Yearly",
  yearly: "Yearly",
  irregular: "Irregular",
  one_time: "One-Time",
};

export const CLASSIFICATION_LABELS = {
  strong_recurring_candidate: "Strong Candidate",
  possible_recurring: "Possible Recurring",
  not_confirmed: "Not Confirmed",
  insufficient_evidence: "One-Time",
};

export const PRICE_STATUS_LABELS = {
  stable: "Stable",
  price_increased: "Price Increased",
  price_decreased: "Price Decreased",
  variable: "Variable Bill",
  single_payment: "Single Payment",
};

export const CHART_COLORS = [
  "#38bdf8", // sky
  "#6366f1", // indigo
  "#10b981", // emerald
  "#f59e0b", // amber
  "#a855f7", // violet
  "#ec4899", // pink
  "#14b8a6", // teal
  "#f97316", // orange
];

export function titleCase(str) {
  if (!str) return "—";
  return str
    .replace(/_/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}
