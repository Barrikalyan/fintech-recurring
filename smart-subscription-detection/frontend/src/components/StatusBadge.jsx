import React from "react";
import { CLASSIFICATION_LABELS, FREQUENCY_LABELS, PRICE_STATUS_LABELS } from "../utils/format";

const CLASSIFICATION_STYLES = {
  strong_recurring_candidate: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  possible_recurring: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  not_confirmed: "bg-slate-500/15 text-slate-300 border-slate-600/40",
  insufficient_evidence: "bg-slate-700/25 text-slate-400 border-slate-700/50",
};

const PRICE_STYLES = {
  stable: "bg-emerald-500/10 text-emerald-300 border-emerald-500/25",
  price_increased: "bg-rose-500/10 text-rose-300 border-rose-500/25",
  price_decreased: "bg-sky-500/10 text-sky-300 border-sky-500/25",
  variable: "bg-amber-500/10 text-amber-300 border-amber-500/25",
  single_payment: "bg-slate-700/25 text-slate-400 border-slate-700/50",
};

export function ClassificationBadge({ value }) {
  const cls = CLASSIFICATION_STYLES[value] || CLASSIFICATION_STYLES.not_confirmed;
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap ${cls}`}>
      {CLASSIFICATION_LABELS[value] || value}
    </span>
  );
}

export function PriceStatusBadge({ value, pctChange }) {
  const cls = PRICE_STYLES[value] || PRICE_STYLES.single_payment;
  let suffix = "";
  if (value === "price_increased" && typeof pctChange === "number") {
    suffix = ` +${Math.abs(pctChange).toFixed(1)}%`;
  } else if (value === "price_decreased" && typeof pctChange === "number") {
    suffix = ` -${Math.abs(pctChange).toFixed(1)}%`;
  }
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-medium whitespace-nowrap tabular-nums ${cls}`}>
      {PRICE_STATUS_LABELS[value] || value}
      {suffix}
    </span>
  );
}

export function FrequencyBadge({ value }) {
  return (
    <span className="inline-flex items-center rounded-full border border-indigo-500/25 bg-indigo-500/10 px-2.5 py-0.5 text-[11px] font-medium text-indigo-300 whitespace-nowrap">
      {FREQUENCY_LABELS[value] || value}
    </span>
  );
}

export function TxnTypeBadge({ type, isDuplicate, isRefund }) {
  if (isDuplicate) {
    return (
      <span className="inline-flex items-center rounded-full border border-amber-500/25 bg-amber-500/10 px-2.5 py-0.5 text-[11px] font-medium text-amber-300 whitespace-nowrap">
        Duplicate
      </span>
    );
  }
  if (isRefund) {
    return (
      <span className="inline-flex items-center rounded-full border border-purple-500/25 bg-purple-500/10 px-2.5 py-0.5 text-[11px] font-medium text-purple-300 whitespace-nowrap">
        Refund
      </span>
    );
  }
  if (type === "credit") {
    return (
      <span className="inline-flex items-center rounded-full border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-medium text-emerald-300 whitespace-nowrap">
        Credit
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full border border-sky-500/25 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-medium text-sky-300 whitespace-nowrap">
      Debit
    </span>
  );
}
