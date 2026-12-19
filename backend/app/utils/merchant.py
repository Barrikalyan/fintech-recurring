from functools import lru_cache
import json
from pathlib import Path
import re

from rapidfuzz import fuzz, process

_ALIASES_PATH = Path(__file__).resolve().parent.parent / "data" / "merchant_aliases.json"

_MASKED_CARD_RE = re.compile(r"\b\d{4,6}[X*]{4,8}\d{2,4}\b|\b[X*]{4,}\d{2,4}\b")
_UPI_HANDLE_RE = re.compile(r"\b[A-Z0-9._-]+@[A-Z0-9.-]+\b")
_CITY_OR_MERCHANT_SUFFIX_RE = re.compile(r"\*[A-Z]{2,5}\b")
_LONG_DIGITS_RE = re.compile(r"\b\d{4,}\b")
_DOMAIN_SUFFIX_RE = re.compile(r"\.(?:COM|IN|CO\.IN|NET|ORG)\b")
_SEPARATORS_RE = re.compile(r"[/\\|_*,\-:;]+")

_RAIL_AND_BANK_NOISE = frozenset(
    {
        "UPI",
        "DR",
        "CR",
        "NACH",
        "ACH",
        "D",
        "POS",
        "IMPS",
        "NEFT",
        "RTGS",
        "BIL",
        "INB",
        "MMT",
        "ATM",
        "ECOM",
        "SI",
        "AUTOPAY",
        "EMANDATE",
        "MANDATE",
        "HDFC",
        "HDFCBANK",
        "ICICI",
        "ICICIBANK",
        "SBI",
        "SBIN",
        "AXIS",
        "AXISBANK",
        "KOTAK",
        "KOTAKBANK",
        "YES",
        "YESBANK",
        "INDUSIND",
        "IDFC",
        "PNB",
        "BOB",
        "CANARA",
        "PAYTM",
        "PHONEPE",
        "GPAY",
        "YBL",
        "OKICICI",
        "OKHDFCBANK",
        "OKAXIS",
        "OKSBI",
    }
)

_TRAILING_NOISE = frozenset(
    {
        "INDIA",
        "PVT",
        "LTD",
        "LIMITED",
        "PRIVATE",
        "MUM",
        "BLR",
        "DEL",
        "HYD",
        "CHE",
    }
)


@lru_cache
def _load_alias_index() -> tuple[list[tuple[str, str]], list[str]]:
    """Load canonical merchant names and sorted (alias, canonical) pairs longest-first."""
    raw: dict[str, list[str]] = json.loads(_ALIASES_PATH.read_text(encoding="utf-8"))
    pairs: list[tuple[str, str]] = []
    canonicals: list[str] = []

    for canonical, aliases in raw.items():
        canonicals.append(canonical)
        pairs.append((canonical.upper(), canonical))
        for alias in aliases:
            pairs.append((alias.strip().upper(), canonical))

    # Deduplicate and match longer, more specific aliases before shorter ones
    seen: set[tuple[str, str]] = set()
    unique_pairs: list[tuple[str, str]] = []
    for alias_upper, canonical in sorted(pairs, key=lambda item: len(item[0]), reverse=True):
        if alias_upper and (alias_upper, canonical) not in seen:
            seen.add((alias_upper, canonical))
            unique_pairs.append((alias_upper, canonical))

    return unique_pairs, canonicals


def _clean_description(description: str) -> str:
    text = " ".join(description.upper().split())
    text = _UPI_HANDLE_RE.sub(" ", text)
    text = _MASKED_CARD_RE.sub(" ", text)
    text = _CITY_OR_MERCHANT_SUFFIX_RE.sub(" ", text)
    text = _DOMAIN_SUFFIX_RE.sub(" ", text)
    text = _SEPARATORS_RE.sub(" ", text)
    text = _LONG_DIGITS_RE.sub(" ", text)

    tokens = [
        tok
        for tok in text.split()
        if tok not in _RAIL_AND_BANK_NOISE and not tok.isdigit()
    ]
    return " ".join(tokens)


def normalize_merchant(description: str) -> str | None:
    """Normalize a raw bank/card transaction description into a canonical merchant name.

    Pure function with no database access; shared with recurring-detection modules.

    Steps:
        1. Uppercase and collapse whitespace.
        2. Strip payment-rail prefixes (UPI/DR/CR, NACH, ACH D-, POS, IMPS, NEFT),
           bank codes, UPI handles, masked card numbers, domain suffixes, and digit runs.
        3. Match against `app/data/merchant_aliases.json` (longest whole-token match first).
        4. Fallback to RapidFuzz fuzzy matching (score >= 90) against canonical names.
        5. Otherwise return cleaned remaining text in Title Case, or None if empty.
    """
    if not description or not description.strip():
        return None

    cleaned = _clean_description(description)
    if not cleaned:
        return None

    alias_pairs, canonicals = _load_alias_index()

    for alias_upper, canonical in alias_pairs:
        pattern = rf"(?<![A-Z0-9]){re.escape(alias_upper)}(?![A-Z0-9])"
        if re.search(pattern, cleaned):
            return canonical

    # Strip trailing regional/corporate tokens before fuzzy match & title-case fallback
    trimmed_tokens = [tok for tok in cleaned.split() if tok not in _TRAILING_NOISE]
    candidate = " ".join(trimmed_tokens) if trimmed_tokens else cleaned

    if not any(ch.isalpha() for ch in candidate):
        return None

    canonical_upper_map = {name.upper(): name for name in canonicals}
    match = process.extractOne(
        candidate,
        list(canonical_upper_map.keys()),
        scorer=fuzz.WRatio,
        score_cutoff=90,
    )
    if match is not None:
        return canonical_upper_map[match[0]]

    return candidate.title()
