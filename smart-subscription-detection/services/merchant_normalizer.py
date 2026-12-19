"""Intelligent merchant name normalization service.

Combines deterministic text cleaning, a curated merchant alias dictionary,
and RapidFuzz similarity matching. Preserves original transaction descriptions
and strictly avoids forcing unknown merchants into incorrect known brands.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from rapidfuzz import fuzz

from config.settings import settings


@dataclass(frozen=True)
class MerchantAliasEntry:
    """Definition of a canonical merchant and its known aliases/category."""

    canonical_name: str
    category: str
    aliases: Tuple[str, ...]


@dataclass(frozen=True)
class NormalizedMerchant:
    """Result of normalizing a single merchant description."""

    original_description: str
    cleaned_description: str
    normalized_name: str
    category: str
    confidence_score: float  # 0-100 heuristic match quality
    match_method: str  # alias_exact | alias_keyword | alias_fuzzy | unknown_exact | unknown_clustered
    is_known_merchant: bool
    matched_alias: Optional[str] = None


# Curated subscription, telecom, utility, insurance, and recurring merchant dictionary.
# Keep distinct providers separate so utilities/brands are never falsely merged.
DEFAULT_MERCHANT_CATALOG: Tuple[MerchantAliasEntry, ...] = (
    MerchantAliasEntry(
        canonical_name="NETFLIX",
        category="Streaming",
        aliases=(
            "NETFLIX",
            "NETFLIX COM",
            "NETFLIX INDIA",
            "NETFLIX PAYMENT",
            "NETFLIX ENTERTAINMENT",
            "NETFLIX SUBSCRIPTION",
            "NFLX",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="SPOTIFY",
        category="Music",
        aliases=(
            "SPOTIFY",
            "SPOTIFY INDIA",
            "SPOTIFY PREMIUM",
            "SPOTIFY AB",
            "SPOTIFY MUSIC",
            "SPOTIFY FAMILY",
            "SPOTIFY DUO",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="AMAZON PRIME",
        category="Streaming",
        aliases=(
            "AMAZON PRIME",
            "AMAZON PRIME VIDEO",
            "AMAZON PRIME MEMBERSHIP",
            "AMZN PRIME",
            "PRIME VIDEO",
            "PRIME MEMBERSHIP",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="DISNEY+ HOTSTAR",
        category="Streaming",
        aliases=(
            "DISNEY HOTSTAR",
            "DISNEY PLUS HOTSTAR",
            "HOTSTAR",
            "JIOHOTSTAR",
            "JIO HOTSTAR",
            "STAR INDIA HOTSTAR",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="YOUTUBE PREMIUM",
        category="Streaming",
        aliases=(
            "YOUTUBE PREMIUM",
            "GOOGLE YOUTUBE",
            "YOUTUBE MUSIC",
            "YT PREMIUM",
            "YOUTUBE",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="APPLE ICLOUD",
        category="Cloud & Storage",
        aliases=(
            "APPLE ICLOUD",
            "ICLOUD",
            "ICLOUD STORAGE",
            "APPLE COM BILL",
            "APPLE ONE",
            "APPLE MUSIC",
            "APPLE SERVICES",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="GOOGLE ONE",
        category="Cloud & Storage",
        aliases=(
            "GOOGLE ONE",
            "GOOGLE STORAGE",
            "GOOGLE CLOUD STORAGE",
            "GOOGLE WORKSPACE",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="MICROSOFT 365",
        category="Productivity",
        aliases=(
            "MICROSOFT 365",
            "OFFICE 365",
            "MICROSOFT OFFICE",
            "MICROSOFT ONEDRIVE",
            "MSFT 365",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ADOBE CREATIVE CLOUD",
        category="Productivity",
        aliases=(
            "ADOBE CREATIVE CLOUD",
            "ADOBE SYSTEMS",
            "ADOBE ACROBAT",
            "ADOBE",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="CHATGPT PLUS",
        category="AI & Developer Tools",
        aliases=(
            "CHATGPT PLUS",
            "OPENAI CHATGPT",
            "OPENAI",
            "CHATGPT",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="GITHUB",
        category="AI & Developer Tools",
        aliases=(
            "GITHUB",
            "GITHUB PRO",
            "GITHUB COPILOT",
            "GITHUB INC",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="CANVA PRO",
        category="Productivity",
        aliases=(
            "CANVA PRO",
            "CANVA",
            "CANVA PTY",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="NOTION",
        category="Productivity",
        aliases=(
            "NOTION LABS",
            "NOTION",
            "NOTION SO",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="DROPBOX",
        category="Cloud & Storage",
        aliases=(
            "DROPBOX",
            "DROPBOX PLUS",
            "DROPBOX INC",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="LINKEDIN PREMIUM",
        category="Professional",
        aliases=(
            "LINKEDIN PREMIUM",
            "LINKEDIN LEARNING",
            "LINKEDIN",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="SONYLIV",
        category="Streaming",
        aliases=(
            "SONYLIV",
            "SONY LIV",
            "SONY PICTURES NETWORKS",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ZEE5",
        category="Streaming",
        aliases=(
            "ZEE5",
            "ZEE ENTERTAINMENT",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="SWIGGY ONE",
        category="Membership",
        aliases=(
            "SWIGGY ONE",
            "SWIGGY SUPER",
            "SWIGGY BUNDL",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ZOMATO GOLD",
        category="Membership",
        aliases=(
            "ZOMATO GOLD",
            "ZOMATO PRO",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="JIO",
        category="Telecom & Internet",
        aliases=(
            "RELIANCE JIO",
            "JIOFIBER",
            "JIO FIBER",
            "JIO POSTPAID",
            "MYJIO",
            "JIO",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="AIRTEL",
        category="Telecom & Internet",
        aliases=(
            "BHARTI AIRTEL",
            "AIRTEL BROADBAND",
            "AIRTEL XSTREAM",
            "AIRTEL POSTPAID",
            "AIRTEL FIBER",
            "AIRTEL",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ACT FIBERNET",
        category="Telecom & Internet",
        aliases=(
            "ACT FIBERNET",
            "ACT BROADBAND",
            "ATRIA CONVERGENCE",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="BESCOM",
        category="Utilities",
        aliases=(
            "BESCOM",
            "BESCOM ELECTRICITY",
            "BESCOM POWER",
            "BANGALORE ELECTRICITY",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="TATA POWER",
        category="Utilities",
        aliases=(
            "TATA POWER",
            "TATAPOWER",
            "TATA POWER ELECTRICITY",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ADANI ELECTRICITY",
        category="Utilities",
        aliases=(
            "ADANI ELECTRICITY",
            "ADANI POWER",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="CULT.FIT",
        category="Fitness",
        aliases=(
            "CULT FIT",
            "CULTFIT",
            "CUREFIT",
            "CURE FIT",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="GOLD'S GYM",
        category="Fitness",
        aliases=(
            "GOLDS GYM",
            "GOLD GYM",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="ANYTIME FITNESS",
        category="Fitness",
        aliases=(
            "ANYTIME FITNESS",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="LIC INSURANCE",
        category="Insurance",
        aliases=(
            "LIC OF INDIA",
            "LIC INDIA",
            "LIC PREMIUM",
            "LIFE INSURANCE CORP",
            "LIC",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="HDFC ERGO",
        category="Insurance",
        aliases=(
            "HDFC ERGO",
            "HDFC ERGO HEALTH",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="MILKBASKET",
        category="Groceries & Delivery",
        aliases=(
            "MILKBASKET",
            "MILK BASKET",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="BIGBASKET",
        category="Groceries & Delivery",
        aliases=(
            "BBDAILY",
            "BB DAILY",
            "BIGBASKET DAILY",
            "BIGBASKET",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="TIMES PRIME",
        category="Membership",
        aliases=(
            "TIMES PRIME",
        ),
    ),
    MerchantAliasEntry(
        canonical_name="THE HINDU",
        category="News & Media",
        aliases=(
            "THE HINDU",
            "HINDU EPAPER",
        ),
    ),
)

# Payment rail prefixes & noise tokens stripped only from the matching copy
_PREFIX_NOISE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"^(?:UPI|ACH|NACH|ECS|SI|NEFT|IMPS|RTGS|POS|CARD|PG|E-?MANDATE|MANDATE|BILLPAY)\s*[-/:*]+\s*"),
    re.compile(r"^(?:RAZORPAY|PAYU|BILLDESK|PAYTM|CASHFREE|STRIPE|CCAVENUE|IND)\s*[*:/-]+\s*"),
)

_DOMAIN_SUFFIX_PATTERN = re.compile(r"\.(?:COM|IN|CO\.IN|NET|ORG|IO|APP|TV)\b")
_NUMERIC_REF_PATTERN = re.compile(r"\b\d{4,}\b")
_NON_ALNUM_PATTERN = re.compile(r"[^A-Z0-9\s]")
_WHITESPACE_PATTERN = re.compile(r"\s+")

_GENERIC_FILLER_TOKENS = {
    "PAYMENT",
    "PAYMENTS",
    "SUBSCRIPTION",
    "SUBSCRIPTIONS",
    "RECURRING",
    "AUTOPAY",
    "AUTO",
    "DEBIT",
    "MANDATE",
    "EMANDATE",
    "RENEWAL",
    "MONTHLY",
    "ANNUAL",
    "YEARLY",
    "QUARTERLY",
    "WEEKLY",
    "BILL",
    "BILLING",
    "TXN",
    "REF",
    "ONLINE",
    "PVT",
    "LTD",
    "PRIVATE",
    "LIMITED",
    "INDIA",
    "IN",
    "COM",
    "WWW",
    "HTTP",
    "HTTPS",
    "SI",
    "ECS",
    "NACH",
    "ACH",
    "UPI",
}

# Preserve key tokens when a brand name is otherwise ambiguous or short
_DO_NOT_STRIP_WHEN_SHORT = {"INDIA"}


def clean_merchant_text(raw_description: str, remove_filler: bool = False) -> str:
    """Clean a raw transaction description into an uppercase normalized string.

    Args:
        raw_description: Original bank statement narration.
        remove_filler: If True, also remove generic banking/payment words
            such as PAYMENT, SUBSCRIPTION, AUTOPAY, INDIA, PVT, LTD.
    """
    if not raw_description:
        return ""

    text = raw_description.upper().strip()

    # Strip known payment gateway / rail prefixes (iteratively for chained prefixes)
    for _ in range(3):
        updated = text
        for pattern in _PREFIX_NOISE_PATTERNS:
            updated = pattern.sub("", updated).strip()
        if updated == text:
            break
        text = updated

    # Strip common web domain suffixes while keeping brand intact (e.g. NETFLIX.COM -> NETFLIX)
    text = _DOMAIN_SUFFIX_PATTERN.sub(" ", text)

    # Remove apostrophes inside words without splitting ("GOLD'S" -> "GOLDS")
    text = text.replace("'", "")

    # Replace remaining punctuation/special characters with spaces
    text = _NON_ALNUM_PATTERN.sub(" ", text)

    # Remove long numeric IDs / UTR / order numbers
    text = _NUMERIC_REF_PATTERN.sub(" ", text)

    # Normalize whitespace
    text = _WHITESPACE_PATTERN.sub(" ", text).strip()

    if not remove_filler or not text:
        return text

    tokens = text.split()
    filtered = [tok for tok in tokens if tok not in _GENERIC_FILLER_TOKENS]
    if filtered:
        return " ".join(filtered)
    return text


def _has_single_identifier_difference(a: str, b: str) -> bool:
    """Guard against merging distinct unknown merchants like 'STORE A' vs 'STORE B' or 'CAFE 1' vs 'CAFE 2'."""
    tokens_a = a.split()
    tokens_b = b.split()
    if len(tokens_a) != len(tokens_b):
        return False
    diffs = [(ta, tb) for ta, tb in zip(tokens_a, tokens_b) if ta != tb]
    if len(diffs) != 1:
        return False
    ta, tb = diffs[0]
    # Short differing tokens (1-2 chars or digits like A/B, 1/2, 01/02) usually denote distinct outlets/entities
    if (len(ta) <= 2 and len(tb) <= 2) or (ta.isdigit() and tb.isdigit()):
        return True
    return False


class MerchantNormalizer:
    """Reusable, FastAPI-independent merchant name normalizer.

    Uses:
    1. Exact alias lookup against normalized text.
    2. Word-boundary alias keyword detection.
    3. RapidFuzz similarity matching against known aliases.
    4. Safe unknown-merchant handling (never forces unknowns into known brands).
    """

    def __init__(
        self,
        catalog: Tuple[MerchantAliasEntry, ...] = DEFAULT_MERCHANT_CATALOG,
        alias_threshold: float | None = None,
        similarity_threshold: float | None = None,
    ) -> None:
        self.catalog = catalog
        self.alias_threshold = (
            settings.merchant_alias_threshold if alias_threshold is None else float(alias_threshold)
        )
        self.similarity_threshold = (
            settings.merchant_similarity_threshold
            if similarity_threshold is None
            else float(similarity_threshold)
        )

        # Build fast lookup maps: cleaned_alias -> (canonical_name, category, original_alias)
        self._alias_map: Dict[str, Tuple[str, str, str]] = {}
        self._alias_items: List[Tuple[str, str, str, str]] = []
        # Also map canonical_name -> category
        self._category_map: Dict[str, str] = {}

        for entry in self.catalog:
            self._category_map[entry.canonical_name] = entry.category
            for alias in entry.aliases:
                cleaned_alias = clean_merchant_text(alias, remove_filler=False)
                if not cleaned_alias:
                    continue
                self._alias_map[cleaned_alias] = (entry.canonical_name, entry.category, alias)
                self._alias_items.append((cleaned_alias, entry.canonical_name, entry.category, alias))

        # Sort longest alias first so specific brands match before shorter words
        self._alias_items.sort(key=lambda item: len(item[0]), reverse=True)

    def normalize(self, raw_description: str) -> NormalizedMerchant:
        """Normalize a single transaction description against known aliases.

        Unknown descriptions are returned cleaned and flagged `is_known_merchant=False`.
        """
        original = raw_description if raw_description is not None else ""
        cleaned_basic = clean_merchant_text(original, remove_filler=False)
        cleaned_core = clean_merchant_text(original, remove_filler=True)

        if not cleaned_basic:
            return NormalizedMerchant(
                original_description=original,
                cleaned_description="UNKNOWN MERCHANT",
                normalized_name="UNKNOWN MERCHANT",
                category="Unknown",
                confidence_score=0.0,
                match_method="unknown_exact",
                is_known_merchant=False,
                matched_alias=None,
            )

        # 1. Exact alias match (basic or filler-stripped)
        for candidate in (cleaned_basic, cleaned_core):
            if candidate in self._alias_map:
                canonical, category, raw_alias = self._alias_map[candidate]
                return NormalizedMerchant(
                    original_description=original,
                    cleaned_description=cleaned_core or cleaned_basic,
                    normalized_name=canonical,
                    category=category,
                    confidence_score=100.0,
                    match_method="alias_exact",
                    is_known_merchant=True,
                    matched_alias=raw_alias,
                )

        # 2. Strict word-boundary alias containment (avoid short-token false positives)
        best_kw: Optional[Tuple[str, str, str, float]] = None
        for alias_clean, canonical, category, raw_alias in self._alias_items:
            if len(alias_clean) <= 2:
                continue
            # Require short 3-char aliases (e.g. LIC, JIO) to match as standalone words
            pattern = rf"\b{re.escape(alias_clean)}\b"
            if re.search(pattern, cleaned_basic) or re.search(pattern, cleaned_core):
                # Reject ambiguous brand-word collision if alias is 3 chars and description looks unrelated
                # Score reflects coverage while rewarding exact brand token hits
                fuzz_score = float(
                    max(
                        fuzz.token_sort_ratio(cleaned_core or cleaned_basic, alias_clean),
                        fuzz.partial_ratio(alias_clean, cleaned_basic),
                    )
                )
                confidence = round(min(97.0, max(90.0, fuzz_score)), 1)
                candidate_match = (canonical, category, raw_alias, confidence)
                if best_kw is None or len(alias_clean) > len(clean_merchant_text(best_kw[2])):
                    best_kw = candidate_match
                break

        if best_kw is not None:
            canonical, category, raw_alias, confidence = best_kw
            return NormalizedMerchant(
                original_description=original,
                cleaned_description=cleaned_core or cleaned_basic,
                normalized_name=canonical,
                category=category,
                confidence_score=confidence,
                match_method="alias_keyword",
                is_known_merchant=True,
                matched_alias=raw_alias,
            )

        # 3. RapidFuzz similarity match against known aliases with safety guardrails
        best_fuzzy: Optional[Tuple[str, str, str, float]] = None
        query = cleaned_core or cleaned_basic
        query_tokens = query.split()

        for alias_clean, canonical, category, raw_alias in self._alias_items:
            # Skip very short aliases for fuzzy matching to prevent spurious matches
            if len(alias_clean) <= 4:
                continue

            if _has_single_identifier_difference(query, alias_clean):
                continue

            # Compare conservatively to avoid forcing unrelated unknown merchants into a brand
            token_sort = float(fuzz.token_sort_ratio(query, alias_clean))
            ratio = float(fuzz.ratio(query, alias_clean))
            # Check single-token fuzzy similarity for typos like "NETFLX" or "SPOTFY"
            best_token = max(
                (float(fuzz.ratio(tok, alias_clean)) for tok in query_tokens if len(tok) >= 4),
                default=0.0,
            )
            score = max(token_sort, ratio, best_token if len(alias_clean.split()) == 1 else 0.0)

            # Apply length-ratio sanity guard for full-string ratio
            len_ratio = min(len(query), len(alias_clean)) / max(len(query), len(alias_clean))
            if score == token_sort and len_ratio < 0.45:
                continue

            if score >= self.alias_threshold:
                if best_fuzzy is None or score > best_fuzzy[3]:
                    best_fuzzy = (canonical, category, raw_alias, round(score, 1))

        if best_fuzzy is not None:
            canonical, category, raw_alias, score = best_fuzzy
            return NormalizedMerchant(
                original_description=original,
                cleaned_description=query,
                normalized_name=canonical,
                category=category,
                confidence_score=score,
                match_method="alias_fuzzy",
                is_known_merchant=True,
                matched_alias=raw_alias,
            )

        # 4. Safe unknown merchant handling — never force into a wrong brand
        return NormalizedMerchant(
            original_description=original,
            cleaned_description=query,
            normalized_name=query,
            category="Unknown",
            confidence_score=100.0,
            match_method="unknown_exact",
            is_known_merchant=False,
            matched_alias=None,
        )

    def normalize_batch(self, descriptions: List[str]) -> List[NormalizedMerchant]:
        """Normalize a batch of descriptions and safely cluster similar unknown merchants.

        Known merchants are mapped to canonical brand names immediately.
        Unknown merchants are clustered ONLY against other unknown merchants
        using RapidFuzz and `self.similarity_threshold`.
        """
        results = [self.normalize(desc) for desc in descriptions]

        # Collect unknown cluster representatives in deterministic order
        unknown_clusters: List[str] = []
        updated_results: List[NormalizedMerchant] = []

        for item in results:
            if item.is_known_merchant:
                updated_results.append(item)
                continue

            candidate = item.cleaned_description
            best_rep: Optional[str] = None
            best_score: float = 0.0

            for rep in unknown_clusters:
                if candidate == rep:
                    best_rep = rep
                    best_score = 100.0
                    break
                if _has_single_identifier_difference(candidate, rep):
                    continue
                score = float(
                    max(
                        fuzz.token_sort_ratio(candidate, rep),
                        fuzz.ratio(candidate, rep),
                    )
                )
                if score >= self.similarity_threshold and score > best_score:
                    best_rep = rep
                    best_score = score

            if best_rep is None:
                unknown_clusters.append(candidate)
                updated_results.append(
                    NormalizedMerchant(
                        original_description=item.original_description,
                        cleaned_description=candidate,
                        normalized_name=candidate,
                        category="Unknown",
                        confidence_score=100.0,
                        match_method="unknown_exact",
                        is_known_merchant=False,
                        matched_alias=None,
                    )
                )
            else:
                method = "unknown_exact" if best_score == 100.0 else "unknown_clustered"
                updated_results.append(
                    NormalizedMerchant(
                        original_description=item.original_description,
                        cleaned_description=candidate,
                        normalized_name=best_rep,
                        category="Unknown",
                        confidence_score=round(best_score, 1),
                        match_method=method,
                        is_known_merchant=False,
                        matched_alias=best_rep if method == "unknown_clustered" else None,
                    )
                )

        return updated_results

    def resolve_query(self, merchant_query: str) -> str:
        """Resolve a user API lookup (e.g. 'netflix', 'NETFLIX.COM') to its normalized key."""
        normalized = self.normalize(merchant_query)
        return normalized.normalized_name
