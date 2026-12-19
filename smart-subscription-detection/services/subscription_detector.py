"""Core recurring payment and subscription detection engine.

Groups clean non-duplicate, non-refund debit transactions by normalized merchant,
analyzes payment intervals (including calendar-month awareness), detects price
changes or variability, assigns explainable heuristic confidence scores, and
generates deterministic rule-based explanations without requiring an LLM.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from dateutil.relativedelta import relativedelta

from config.settings import FrequencyRule, settings
from services.amount_analyzer import AmountAnalysis, AmountAnalyzer
from services.confidence_scorer import ConfidenceResult, ConfidenceScorer
from services.expense_calculator import (
    ExpenseCalculator,
    ExpenseSummary,
    normalize_to_monthly_equivalent,
)
from services.transaction_processor import ProcessedTransaction


@dataclass(frozen=True)
class FrequencyMatch:
    """Result of matching a sequence of payment dates against cadence rules."""

    frequency: str  # weekly | biweekly | monthly | quarterly | half_yearly | yearly | irregular | one_time
    consistency_ratio: float
    avg_deviation_days: Optional[float]
    matched_intervals: int
    total_intervals: int
    next_expected_date: Optional[str]


def _last_day_of_month(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def _calendar_month_diff(d1: date, d2: date) -> int:
    return (d2.year - d1.year) * 12 + (d2.month - d1.month)


def _interval_matches_rule(d1: date, d2: date, rule: FrequencyRule) -> Tuple[bool, float]:
    """Check whether consecutive dates (d1 -> d2) match a frequency rule.

    Returns (is_match, deviation_in_days_from_expected).
    Uses calendar-month alignment for monthly/quarterly/half-yearly/yearly
    rules so patterns like Jan 31 -> Feb 28 -> Mar 31 are detected accurately.
    """
    raw_days = (d2 - d1).days
    if raw_days <= 0:
        return False, float(rule.expected_days)

    if rule.expected_months is not None:
        m_diff = _calendar_month_diff(d1, d2)
        if m_diff == rule.expected_months:
            clamped_day = min(d1.day, _last_day_of_month(d2.year, d2.month))
            day_dev = min(abs(d2.day - clamped_day), abs(d2.day - d1.day))
            if day_dev <= rule.day_of_month_tolerance:
                return True, float(day_dev)

        # Fallback raw day window handles month-boundary wraps (e.g. Jan 30 -> Mar 1 = 30 days)
        if rule.min_days <= raw_days <= rule.max_days:
            return True, float(abs(raw_days - rule.expected_days))

        return False, float(abs(raw_days - rule.expected_days))

    # Fixed-day rules: weekly / biweekly
    if rule.min_days <= raw_days <= rule.max_days:
        return True, float(abs(raw_days - rule.expected_days))
    return False, float(abs(raw_days - rule.expected_days))


def _compute_next_expected_date(last_date: date, frequency: str) -> Optional[str]:
    if frequency == "weekly":
        return (last_date + relativedelta(weeks=1)).isoformat()
    if frequency == "biweekly":
        return (last_date + relativedelta(weeks=2)).isoformat()
    if frequency == "monthly":
        return (last_date + relativedelta(months=1)).isoformat()
    if frequency == "quarterly":
        return (last_date + relativedelta(months=3)).isoformat()
    if frequency == "half_yearly":
        return (last_date + relativedelta(months=6)).isoformat()
    if frequency == "yearly":
        return (last_date + relativedelta(years=1)).isoformat()
    return None


def _currency_symbol(currency: str) -> str:
    return {
        "INR": "₹",
        "USD": "$",
        "EUR": "€",
        "GBP": "£",
    }.get(currency.upper(), f"{currency.upper()} ")


class SubscriptionDetector:
    """FastAPI-independent recurring payment detection orchestrator."""

    def __init__(
        self,
        amount_analyzer: Optional[AmountAnalyzer] = None,
        confidence_scorer: Optional[ConfidenceScorer] = None,
        expense_calculator: Optional[ExpenseCalculator] = None,
        frequency_rules: Optional[Dict[str, FrequencyRule]] = None,
        min_consistency_ratio: Optional[float] = None,
    ) -> None:
        self.amount_analyzer = amount_analyzer or AmountAnalyzer()
        self.confidence_scorer = confidence_scorer or ConfidenceScorer()
        self.expense_calculator = expense_calculator or ExpenseCalculator()
        self.frequency_rules = frequency_rules or settings.frequency_rules
        self.min_consistency_ratio = (
            settings.min_interval_consistency_ratio
            if min_consistency_ratio is None
            else float(min_consistency_ratio)
        )

    def match_frequency(self, dates: List[date]) -> FrequencyMatch:
        """Identify the best matching billing frequency for sorted payment dates."""
        if len(dates) <= 1:
            return FrequencyMatch(
                frequency="one_time",
                consistency_ratio=0.0,
                avg_deviation_days=None,
                matched_intervals=0,
                total_intervals=0,
                next_expected_date=None,
            )

        # Deduplicate same-day dates for cadence analysis so two valid separate charges
        # on the same day don't produce a bogus 0-day interval.
        unique_dates = sorted(set(dates))
        if len(unique_dates) <= 1:
            return FrequencyMatch(
                frequency="irregular",
                consistency_ratio=0.0,
                avg_deviation_days=None,
                matched_intervals=0,
                total_intervals=len(dates) - 1,
                next_expected_date=None,
            )

        pairs = [(unique_dates[i - 1], unique_dates[i]) for i in range(1, len(unique_dates))]
        total_intervals = len(pairs)

        best_rule_name: Optional[str] = None
        best_ratio = -1.0
        best_avg_dev = float("inf")
        best_matched = 0

        for rule_name, rule in self.frequency_rules.items():
            matched = 0
            deviations: List[float] = []
            for d1, d2 in pairs:
                is_match, dev = _interval_matches_rule(d1, d2, rule)
                if is_match:
                    matched += 1
                    deviations.append(dev)
            ratio = matched / total_intervals
            avg_dev = float(np.mean(deviations)) if deviations else float("inf")

            if (ratio > best_ratio) or (
                abs(ratio - best_ratio) < 1e-9 and avg_dev < best_avg_dev
            ):
                best_ratio = ratio
                best_avg_dev = avg_dev
                best_rule_name = rule_name
                best_matched = matched

        # Strictly require 100% match when only 1 interval exists; >= threshold otherwise
        required_ratio = 1.0 if total_intervals == 1 else self.min_consistency_ratio

        if best_rule_name is not None and best_ratio >= required_ratio:
            return FrequencyMatch(
                frequency=best_rule_name,
                consistency_ratio=round(best_ratio, 4),
                avg_deviation_days=round(best_avg_dev, 2),
                matched_intervals=best_matched,
                total_intervals=total_intervals,
                next_expected_date=_compute_next_expected_date(unique_dates[-1], best_rule_name),
            )

        return FrequencyMatch(
            frequency="irregular",
            consistency_ratio=round(max(0.0, best_ratio), 4),
            avg_deviation_days=round(best_avg_dev, 2) if best_avg_dev != float("inf") else None,
            matched_intervals=best_matched,
            total_intervals=total_intervals,
            next_expected_date=None,
        )

    def _classify(self, transaction_count: int, frequency: str) -> Tuple[str, bool, bool]:
        """Return (classification, is_recurring_candidate, is_confirmed_recurring)."""
        if transaction_count <= 1:
            return "insufficient_evidence", False, False
        if frequency == "irregular":
            return "not_confirmed", False, False
        if transaction_count == 2:
            return "possible_recurring", True, False
        return "strong_recurring_candidate", True, True

    def _build_explanation(
        self,
        *,
        merchant: str,
        transaction_count: int,
        frequency: str,
        classification: str,
        avg_interval_days: Optional[float],
        intervals_days: List[int],
        amount_analysis: AmountAnalysis,
        confidence: ConfidenceResult,
        is_known_merchant: bool,
        currency_symbol: str,
    ) -> str:
        """Build a crisp, deterministic, human-readable explanation without an LLM."""
        freq_label = frequency.replace("_", "-")

        if classification == "insufficient_evidence":
            return (
                f"{merchant} was not confirmed as recurring because only 1 transaction "
                f"of {currency_symbol}{amount_analysis.latest_amount:.2f} was detected "
                "(insufficient evidence to establish a repeating payment schedule)."
            )

        if classification == "not_confirmed":
            intervals_str = ", ".join(str(d) for d in intervals_days)
            return (
                f"{merchant} was not confirmed as recurring because {transaction_count} "
                f"transactions occurred at irregular intervals ({intervals_str} days) that "
                "do not consistently match a standard billing cycle."
            )

        strength_phrase = (
            "strong recurring candidate"
            if classification == "strong_recurring_candidate"
            else "possible recurring payment"
        )
        avg_str = f"{avg_interval_days:.1f} days" if avg_interval_days is not None else "n/a"

        parts = [
            f"{merchant} was identified as a {freq_label} recurring payment "
            f"({strength_phrase}, heuristic score {confidence.confidence_score:.1f}/100) "
            f"because {transaction_count} transactions were detected across "
            f"consistent {freq_label} periods (average interval {avg_str})."
        ]

        if amount_analysis.price_status == "stable":
            parts.append(
                f"The payment amount remained stable around {currency_symbol}{amount_analysis.average_amount:.2f}."
            )
        elif amount_analysis.price_status in {"price_increased", "price_decreased"}:
            parts.append(amount_analysis.explanation)
        elif amount_analysis.price_status == "variable":
            parts.append(amount_analysis.explanation)

        if not is_known_merchant:
            parts.append(
                "This merchant is not in the built-in catalog and was grouped conservatively by name."
            )

        return " ".join(parts)

    def detect(
        self,
        transactions: List[ProcessedTransaction | Dict[str, Any]],
    ) -> Tuple[List[Dict[str, Any]], ExpenseSummary]:
        """Run full subscription detection and expense calculation on processed transactions.

        Accepts either ProcessedTransaction dataclasses or persisted dictionaries.
        Automatically filters strictly to `eligible_for_detection == True` records
        (clean, non-duplicate, non-refund debit transactions).
        """
        normalized_txns: List[Dict[str, Any]] = [
            t.to_dict() if isinstance(t, ProcessedTransaction) else dict(t)
            for t in transactions
        ]

        # Safety guardrail: NEVER treat credits, refunds, or duplicates as recurring debits
        eligible_txns = [
            t
            for t in normalized_txns
            if t.get("eligible_for_detection", False)
            and t.get("transaction_type") == "debit"
            and not t.get("is_duplicate", False)
            and not t.get("is_refund", False)
        ]

        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for txn in eligible_txns:
            grouped[txn["normalized_merchant"]].append(txn)

        candidates: List[Dict[str, Any]] = []
        default_currency = settings.default_currency

        for merchant, txns in grouped.items():
            # Sort chronologically with stable tie-breaking
            sorted_txns = sorted(
                txns,
                key=lambda t: (t["transaction_date"], t.get("transaction_reference") or "", t.get("row_number", 0)),
            )

            parsed_dates = [date.fromisoformat(t["transaction_date"]) for t in sorted_txns]
            amounts = [float(t["amount"]) for t in sorted_txns]
            currency = sorted_txns[0].get("currency") or default_currency
            symbol = _currency_symbol(currency)

            intervals_days = [
                (parsed_dates[i] - parsed_dates[i - 1]).days
                for i in range(1, len(parsed_dates))
            ]
            avg_interval_days = (
                round(float(np.mean(intervals_days)), 2) if intervals_days else None
            )
            interval_std_days = (
                round(float(np.std(intervals_days, ddof=0)), 2) if intervals_days else 0.0
            )
            history_span_days = (parsed_dates[-1] - parsed_dates[0]).days if len(parsed_dates) >= 2 else 0
            has_same_day_multiple = any(d == 0 for d in intervals_days)

            freq_match = self.match_frequency(parsed_dates)
            classification, is_recurring_candidate, is_confirmed_recurring = self._classify(
                len(sorted_txns), freq_match.frequency
            )

            category = sorted_txns[0].get("merchant_category", "Unknown")
            is_known = any(t.get("is_known_merchant", False) for t in sorted_txns)
            avg_merchant_conf = round(
                float(np.mean([float(t.get("merchant_confidence", 0.0)) for t in sorted_txns])),
                1,
            )
            match_methods = [t.get("merchant_match_method", "unknown_exact") for t in sorted_txns]
            # Pick most conservative match method for scoring clarity
            method_priority = {
                "unknown_clustered": 1,
                "unknown_exact": 2,
                "alias_fuzzy": 3,
                "alias_keyword": 4,
                "alias_exact": 5,
            }
            representative_method = min(match_methods, key=lambda m: method_priority.get(m, 2))

            amount_analysis = self.amount_analyzer.analyze(
                amounts=amounts,
                merchant_category=category,
                currency_symbol=symbol,
            )

            confidence = self.confidence_scorer.score(
                transaction_count=len(sorted_txns),
                frequency=freq_match.frequency,
                classification=classification,
                interval_consistency_ratio=freq_match.consistency_ratio,
                avg_interval_deviation_days=freq_match.avg_deviation_days,
                merchant_confidence=avg_merchant_conf,
                merchant_match_method=representative_method,
                is_known_merchant=is_known,
                price_status=amount_analysis.price_status,
                history_span_days=history_span_days,
                has_same_day_multiple=has_same_day_multiple,
            )

            explanation = self._build_explanation(
                merchant=merchant,
                transaction_count=len(sorted_txns),
                frequency=freq_match.frequency,
                classification=classification,
                avg_interval_days=avg_interval_days,
                intervals_days=intervals_days,
                amount_analysis=amount_analysis,
                confidence=confidence,
                is_known_merchant=is_known,
                currency_symbol=symbol,
            )

            basis_amount = (
                amount_analysis.average_amount
                if amount_analysis.price_status == "variable"
                else amount_analysis.latest_amount
            )
            monthly_equivalent = (
                normalize_to_monthly_equivalent(basis_amount, freq_match.frequency)
                if is_recurring_candidate
                else 0.0
            )
            annual_equivalent = round(monthly_equivalent * 12.0, 2) if is_recurring_candidate else 0.0

            original_descriptions = list(dict.fromkeys(t["description"] for t in sorted_txns))

            candidates.append(
                {
                    "merchant": merchant,
                    "category": category,
                    "currency": currency,
                    "is_known_merchant": is_known,
                    "merchant_confidence": avg_merchant_conf,
                    "merchant_match_method": representative_method,
                    "original_descriptions": original_descriptions,
                    "transaction_count": len(sorted_txns),
                    "payment_dates": [t["transaction_date"] for t in sorted_txns],
                    "intervals_days": intervals_days,
                    "average_interval_days": avg_interval_days,
                    "interval_std_days": interval_std_days,
                    "history_span_days": history_span_days,
                    "interval_consistency_ratio": freq_match.consistency_ratio,
                    "matched_intervals": freq_match.matched_intervals,
                    "total_intervals": freq_match.total_intervals,
                    "frequency": freq_match.frequency,
                    "next_expected_date": freq_match.next_expected_date,
                    "classification": classification,
                    "is_recurring_candidate": is_recurring_candidate,
                    "is_confirmed_recurring": is_confirmed_recurring,
                    "estimated_monthly_equivalent": monthly_equivalent,
                    "estimated_annual_equivalent": annual_equivalent,
                    "amount_analysis": amount_analysis.to_dict(),
                    "confidence": confidence.to_dict(),
                    "explanation": explanation,
                    "transactions": [
                        {
                            "row_number": t.get("row_number"),
                            "transaction_date": t["transaction_date"],
                            "description": t["description"],
                            "amount": t["amount"],
                            "transaction_reference": t.get("transaction_reference"),
                            "currency": currency,
                            "merchant_confidence": t.get("merchant_confidence"),
                            "merchant_match_method": t.get("merchant_match_method"),
                        }
                        for t in sorted_txns
                    ],
                }
            )

        # Sort recurring candidates first, then by confidence score descending, then monthly spend
        candidates.sort(
            key=lambda c: (
                1 if c["is_confirmed_recurring"] else 0,
                1 if c["is_recurring_candidate"] else 0,
                c["confidence"]["confidence_score"],
                c["estimated_monthly_equivalent"],
            ),
            reverse=True,
        )

        summary = self.expense_calculator.calculate(candidates)
        return candidates, summary
