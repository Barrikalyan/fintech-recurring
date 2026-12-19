"""Deterministic Module 7 Cost Optimization & Usage Signal Engine (exact Decimal math)."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import re
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.optimization import OptimizationSettings, SubscriptionPreference
from app.schemas.optimization import (
    OptimizationPreferencesUpdate,
    SubscriptionPreferenceInput,
)
from app.services.subscription_service import run_user_subscription_detection
from app.services.transaction_service import get_user_transactions

_ESSENTIAL_CATEGORIES = frozenset({"Utilities", "Insurance", "Telecom & Internet"})
_OVERLAP_EXCLUDED_CATEGORIES = frozenset({"Utilities", "Insurance"})

_CANONICAL_COMPACT_ALIASES: dict[str, str] = {
    "YOUTUBEPREMIUM": "YOUTUBE PREMIUM",
    "GOOGLEYOUTUBEPREMIUM": "YOUTUBE PREMIUM",
    "MICROSOFT365": "MICROSOFT 365",
    "MS365": "MICROSOFT 365",
    "GOOGLEONE": "GOOGLE ONE",
    "APPLEICLOUD": "APPLE ICLOUD",
    "ICLOUD": "APPLE ICLOUD",
}


def _canonical_merchant_key(merchant_key: str) -> str:
    base = merchant_key.split(" (", 1)[0].strip().upper()
    compact = re.sub(r"[^A-Z0-9]", "", base)
    return _CANONICAL_COMPACT_ALIASES.get(compact, base)

# Well-known cross-category bundle overlaps
_CROSS_BUNDLES: list[tuple[str, str, str]] = [
    (
        "YOUTUBE PREMIUM",
        "SPOTIFY",
        "YouTube Premium includes YouTube Music alongside your Spotify subscription.",
    ),
    (
        "MICROSOFT 365",
        "GOOGLE ONE",
        "Microsoft 365 includes OneDrive cloud storage alongside Google One.",
    ),
    (
        "MICROSOFT 365",
        "DROPBOX",
        "Microsoft 365 includes OneDrive cloud storage alongside Dropbox.",
    ),
    (
        "MICROSOFT 365",
        "APPLE ICLOUD",
        "Microsoft 365 includes OneDrive cloud storage alongside Apple iCloud.",
    ),
]

# Ecosystem membership -> activity keyword mapping for passive usage clues
_ECOSYSTEM_KEYWORDS: dict[str, tuple[str, ...]] = {
    "SWIGGY ONE": ("SWIGGY",),
    "ZOMATO GOLD": ("ZOMATO",),
}


def _to_dec(val: Any) -> Decimal:
    return Decimal(str(val or "0")).quantize(Decimal("0.01"))


def get_or_default_preferences(
    db: Session,
    user_id: UUID,
) -> tuple[OptimizationSettings | None, dict[str, SubscriptionPreference]]:
    settings_row = db.scalar(
        select(OptimizationSettings).where(OptimizationSettings.user_id == user_id)
    )
    pref_rows = list(
        db.scalars(
            select(SubscriptionPreference).where(SubscriptionPreference.user_id == user_id)
        ).all()
    )
    pref_map = {row.merchant.upper(): row for row in pref_rows}
    return settings_row, pref_map


def upsert_preferences(
    db: Session,
    user_id: UUID,
    payload: OptimizationPreferencesUpdate,
) -> tuple[OptimizationSettings, list[SubscriptionPreference]]:
    settings_row = db.scalar(
        select(OptimizationSettings).where(OptimizationSettings.user_id == user_id)
    )
    if settings_row is None:
        settings_row = OptimizationSettings(
            user_id=user_id,
            target_monthly_budget=payload.target_monthly_budget,
            goal=payload.goal,
        )
        db.add(settings_row)
    else:
        settings_row.target_monthly_budget = payload.target_monthly_budget
        settings_row.goal = payload.goal

    for item in payload.subscriptions:
        merchant_key = item.merchant.strip().upper()
        existing = db.scalar(
            select(SubscriptionPreference).where(
                SubscriptionPreference.user_id == user_id,
                SubscriptionPreference.merchant == merchant_key,
            )
        )
        if existing is None:
            existing = SubscriptionPreference(
                user_id=user_id,
                merchant=merchant_key,
                usage_level=item.usage_level,
                priority=item.priority,
                keep=item.keep,
            )
            db.add(existing)
        else:
            existing.usage_level = item.usage_level
            existing.priority = item.priority
            existing.keep = item.keep

    db.commit()
    db.refresh(settings_row)

    all_prefs = list(
        db.scalars(
            select(SubscriptionPreference)
            .where(SubscriptionPreference.user_id == user_id)
            .order_by(SubscriptionPreference.merchant.asc())
        ).all()
    )
    return settings_row, all_prefs


def _choose_keep_candidate(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Pick the best subscription to keep within an overlap group."""
    usage_rank = {"frequent": 4, "occasional": 3, "unknown": 2, "rarely": 1, "unused": 0}
    priority_rank = {"essential": 3, "nice_to_have": 2, None: 1, "low_priority": 0}

    return max(
        items,
        key=lambda item: (
            1 if item["keep"] else 0,
            priority_rank.get(item["priority"], 1),
            usage_rank.get(item["usage_level"], 2),
            -float(item["monthly_cost"]),  # Tie-break toward lower cost
        ),
    )


def _has_recent_ecosystem_activity(
    merchant: str,
    user_transactions: list[Any],
    cutoff_date: date,
) -> bool | None:
    keywords = _ECOSYSTEM_KEYWORDS.get(merchant.upper())
    if not keywords:
        return None

    for tx in user_transactions:
        if tx.transaction_date < cutoff_date or tx.transaction_type != "DEBIT":
            continue
        desc_upper = tx.description.upper()
        # Look for regular orders (exclude the membership pass itself)
        if any(kw in desc_upper for kw in keywords) and not any(
            pass_kw in desc_upper for pass_kw in ("ONE", "GOLD", "PRO", "SUPER", "MEMBERSHIP")
        ):
            return True
    return False


def analyze_cost_optimization(
    db: Session,
    user_id: UUID,
    *,
    target_monthly_budget_override: Decimal | None = None,
    goal_override: str | None = None,
    subscription_overrides: list[SubscriptionPreferenceInput] | None = None,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    """Compute subscription overlaps, potentially-unused flags, and exact Decimal savings."""
    detection = run_user_subscription_detection(db, user_id=user_id, upload_id=upload_id)
    recurring = [
        sub for sub in detection["subscriptions"] if sub.get("is_recurring_candidate")
    ]
    user_txns = get_user_transactions(db, user_id=user_id)
    if upload_id is not None:
        user_txns = [tx for tx in user_txns if tx.upload_id == upload_id]

    saved_settings, saved_prefs = get_or_default_preferences(db, user_id=user_id)
    override_map: dict[str, SubscriptionPreferenceInput] = {
        item.merchant.strip().upper(): item for item in (subscription_overrides or [])
    }

    target_budget = (
        target_monthly_budget_override
        if target_monthly_budget_override is not None
        else (saved_settings.target_monthly_budget if saved_settings else None)
    )
    goal = goal_override or (saved_settings.goal if saved_settings else "balanced")

    enriched_subs: list[dict[str, Any]] = []
    current_monthly_spend = Decimal("0.00")

    for sub in recurring:
        merchant_key = sub["merchant"].upper()
        base_key = merchant_key.split(" (", 1)[0].strip()
        canonical_key = _canonical_merchant_key(merchant_key)
        ov = override_map.get(merchant_key) or override_map.get(base_key)
        saved = saved_prefs.get(merchant_key) or saved_prefs.get(base_key)

        usage_level = ov.usage_level if ov else (saved.usage_level if saved else "unknown")
        priority = ov.priority if ov else (saved.priority if saved else None)
        keep = ov.keep if ov else (saved.keep if saved else False)

        category = sub.get("category") or "Unknown"
        if category == "Unknown" and canonical_key == "YOUTUBE PREMIUM":
            category = "Streaming"

        monthly_cost = _to_dec(sub["estimated_monthly_equivalent"])
        annual_cost = _to_dec(sub["estimated_annual_equivalent"])
        current_monthly_spend += monthly_cost

        enriched_subs.append(
            {
                "merchant": sub["merchant"],
                "merchant_key": merchant_key,
                "canonical_key": canonical_key,
                "category": category,
                "frequency": sub["frequency"],
                "monthly_cost": monthly_cost,
                "annual_cost": annual_cost,
                "usage_level": usage_level,
                "priority": priority,
                "keep": keep,
                "payment_dates": sub.get("payment_dates", []),
            }
        )

    current_annual_spend = (current_monthly_spend * Decimal("12")).quantize(Decimal("0.01"))
    budget_gap = (
        max(Decimal("0.00"), current_monthly_spend - target_budget).quantize(Decimal("0.01"))
        if target_budget is not None
        else None
    )

    # 1. Detect same-category overlaps (exclude Utilities & Insurance; allow Telecom dual-plan review)
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in enriched_subs:
        cat = item["category"]
        if cat not in _OVERLAP_EXCLUDED_CATEGORIES and cat != "Unknown":
            by_category[cat].append(item)

    overlapping_groups: list[dict[str, Any]] = []
    overlap_savings_by_merchant: dict[str, Decimal] = {}

    for category, items in sorted(by_category.items()):
        if len(items) < 2:
            continue

        keep_candidate = _choose_keep_candidate(items)
        # Only count non-kept items as potential consolidation savings
        non_kept = [
            it
            for it in items
            if it["merchant_key"] != keep_candidate["merchant_key"]
            and not it["keep"]
            and it["priority"] != "essential"
        ]
        group_monthly_savings = sum((it["monthly_cost"] for it in non_kept), Decimal("0.00"))
        group_annual_savings = (group_monthly_savings * Decimal("12")).quantize(Decimal("0.01"))
        total_group_monthly = sum((it["monthly_cost"] for it in items), Decimal("0.00"))

        for it in non_kept:
            overlap_savings_by_merchant[it["merchant_key"]] = it["monthly_cost"]

        names = " and ".join(
            f"{it['merchant']} (₹{it['monthly_cost']:.2f}/mo)" for it in items
        )
        overlapping_groups.append(
            {
                "overlap_type": "same_category",
                "category": category,
                "subscriptions": [
                    {
                        "merchant": it["merchant"],
                        "category": it["category"],
                        "frequency": it["frequency"],
                        "monthly_cost": it["monthly_cost"],
                        "annual_cost": it["annual_cost"],
                        "usage_level": it["usage_level"],
                        "priority": it["priority"],
                        "keep": it["keep"],
                    }
                    for it in items
                ],
                "total_monthly_cost": total_group_monthly.quantize(Decimal("0.01")),
                "recommended_keep_merchant": keep_candidate["merchant"],
                "estimated_monthly_savings": group_monthly_savings.quantize(Decimal("0.01")),
                "estimated_annual_savings": group_annual_savings,
                "explanation": (
                    f"You are paying for {len(items)} {category} services ({names}). "
                    "If they provide similar features for your needs, consider consolidating to one."
                ),
            }
        )

    # 2. Detect well-known cross-category bundle overlaps
    subs_by_key = {it["merchant_key"]: it for it in enriched_subs}
    subs_by_canonical: dict[str, dict[str, Any]] = {}
    for it in enriched_subs:
        ckey = it["canonical_key"]
        if ckey not in subs_by_canonical or it["monthly_cost"] > subs_by_canonical[ckey]["monthly_cost"]:
            subs_by_canonical[ckey] = it
    for m_a, m_b, bundle_msg in _CROSS_BUNDLES:
        if m_a in subs_by_canonical and m_b in subs_by_canonical:
            item_a, item_b = subs_by_canonical[m_a], subs_by_canonical[m_b]
            pair = [item_a, item_b]
            keep_candidate = _choose_keep_candidate(pair)
            other = item_b if keep_candidate["merchant_key"] == item_a["merchant_key"] else item_a
            savings_m = (
                Decimal("0.00")
                if (other["keep"] or other["priority"] == "essential")
                else other["monthly_cost"]
            )
            overlapping_groups.append(
                {
                    "overlap_type": "cross_bundle",
                    "category": f"{item_a['category']} + {item_b['category']}",
                    "subscriptions": [
                        {
                            "merchant": it["merchant"],
                            "category": it["category"],
                            "frequency": it["frequency"],
                            "monthly_cost": it["monthly_cost"],
                            "annual_cost": it["annual_cost"],
                            "usage_level": it["usage_level"],
                            "priority": it["priority"],
                            "keep": it["keep"],
                        }
                        for it in pair
                    ],
                    "total_monthly_cost": (item_a["monthly_cost"] + item_b["monthly_cost"]).quantize(
                        Decimal("0.01")
                    ),
                    "recommended_keep_merchant": keep_candidate["merchant"],
                    "estimated_monthly_savings": savings_m.quantize(Decimal("0.01")),
                    "estimated_annual_savings": (savings_m * Decimal("12")).quantize(
                        Decimal("0.01")
                    ),
                    "explanation": bundle_msg,
                }
            )
            if savings_m > 0 and other["merchant_key"] not in overlap_savings_by_merchant:
                overlap_savings_by_merchant[other["merchant_key"]] = savings_m

    # 3. Identify unused / underutilized / potentially unused subscriptions
    latest_tx_date = max((tx.transaction_date for tx in user_txns), default=date.today())
    cutoff_60d = latest_tx_date - timedelta(days=60)
    potentially_unused: list[dict[str, Any]] = []
    unused_savings_by_merchant: dict[str, Decimal] = {}

    for it in enriched_subs:
        if it["keep"] or it["priority"] == "essential":
            continue

        usage = it["usage_level"]
        if usage == "unused":
            potentially_unused.append(
                {
                    "merchant": it["merchant"],
                    "category": it["category"],
                    "frequency": it["frequency"],
                    "monthly_cost": it["monthly_cost"],
                    "annual_cost": it["annual_cost"],
                    "usage_status": "unused_confirmed",
                    "usage_level": usage,
                    "priority": it["priority"],
                    "reason": "Marked as unused by you — strong candidate to cancel.",
                }
            )
            unused_savings_by_merchant[it["merchant_key"]] = it["monthly_cost"]
        elif usage == "rarely":
            potentially_unused.append(
                {
                    "merchant": it["merchant"],
                    "category": it["category"],
                    "frequency": it["frequency"],
                    "monthly_cost": it["monthly_cost"],
                    "annual_cost": it["annual_cost"],
                    "usage_status": "underutilized",
                    "usage_level": usage,
                    "priority": it["priority"],
                    "reason": "Marked as rarely used — consider pausing or downgrading.",
                }
            )
            unused_savings_by_merchant[it["merchant_key"]] = it["monthly_cost"]
        elif usage == "unknown":
            # Strictly label as potentially_unused when actual usage data is absent
            reasons: list[str] = []
            eco_active = _has_recent_ecosystem_activity(it["merchant"], user_txns, cutoff_60d)
            if eco_active is False:
                reasons.append(
                    "No related order transactions found in the last 60 days."
                )
            if it["merchant_key"] in overlap_savings_by_merchant:
                reasons.append(f"Overlaps with another {it['category']} subscription.")
            if it["frequency"] == "yearly" and it["category"] not in _ESSENTIAL_CATEGORIES:
                reasons.append("Infrequent yearly auto-renewal (easy to overlook).")
            if it["priority"] == "low_priority":
                reasons.append("Marked as low priority.")
            elif goal == "aggressive" and it["category"] not in _ESSENTIAL_CATEGORIES:
                reasons.append("Discretionary subscription unverified under aggressive savings goal.")

            if reasons:
                potentially_unused.append(
                    {
                        "merchant": it["merchant"],
                        "category": it["category"],
                        "frequency": it["frequency"],
                        "monthly_cost": it["monthly_cost"],
                        "annual_cost": it["annual_cost"],
                        "usage_status": "potentially_unused",
                        "usage_level": usage,
                        "priority": it["priority"],
                        "reason": (
                            "No usage data provided — potentially unused. "
                            + " ".join(reasons)
                        ),
                    }
                )
                unused_savings_by_merchant[it["merchant_key"]] = it["monthly_cost"]

    # Deduplicate savings per merchant so overlapping + unused never double-counts
    combined_savings_merchants = set(overlap_savings_by_merchant) | set(unused_savings_by_merchant)
    estimated_monthly_savings = sum(
        (subs_by_key[m]["monthly_cost"] for m in combined_savings_merchants),
        Decimal("0.00"),
    ).quantize(Decimal("0.01"))
    estimated_annual_savings = (estimated_monthly_savings * Decimal("12")).quantize(
        Decimal("0.01")
    )

    return {
        "total_recurring_subscriptions": len(enriched_subs),
        "current_monthly_recurring_spend": current_monthly_spend.quantize(Decimal("0.01")),
        "current_annual_recurring_spend": current_annual_spend,
        "target_monthly_budget": target_budget.quantize(Decimal("0.01")) if target_budget is not None else None,
        "budget_gap_monthly": budget_gap,
        "goal": goal,
        "estimated_monthly_savings": estimated_monthly_savings,
        "estimated_annual_savings": estimated_annual_savings,
        "overlapping_groups": overlapping_groups,
        "potentially_unused": potentially_unused,
        "enriched_subscriptions": enriched_subs,
        "overlap_savings_by_merchant": overlap_savings_by_merchant,
    }
