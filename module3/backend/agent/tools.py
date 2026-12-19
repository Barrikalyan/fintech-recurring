"""Read-only evidence accessors for the investigation graph."""

import json
import os
import re
from datetime import date
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from database.models import AlertRecord, TransactionRecord

_PUBLIC_PROVIDER_NAMES = {
    "netflix": "Netflix",
    "spotify": "Spotify",
    "youtube": "YouTube",
    "youtubepremium": "YouTube Premium",
    "amazon": "Amazon",
    "amazonprime": "Amazon Prime",
    "amazonprimevideo": "Amazon Prime Video",
    "disneyplus": "Disney+",
    "disneyplushotstar": "Disney+ Hotstar",
    "applemusic": "Apple Music",
    "appletvplus": "Apple TV+",
    "googleone": "Google One",
    "googleplay": "Google Play",
    "microsoft365": "Microsoft 365",
    "adobe": "Adobe",
}


def _transaction_evidence(record: TransactionRecord, role: str) -> Dict[str, Any]:
    return {
        "source": "transaction_database",
        "role": role,
        "transaction_id": record.transaction_id,
        "merchant": record.merchant,
        "amount": round(float(record.amount), 2),
        "currency": record.currency,
        "date": record.date,
        "category": record.category,
        "payment_method": record.payment_method,
    }


def _alert_evidence(record: AlertRecord) -> Dict[str, Any]:
    try:
        related_ids = json.loads(record.related_transaction_ids or "[]")
    except (TypeError, json.JSONDecodeError):
        related_ids = []
    try:
        metadata = json.loads(record.metadata_json or "{}")
    except (TypeError, json.JSONDecodeError):
        metadata = {}
    return {
        "alert_id": record.alert_id,
        "category": record.category,
        "merchant": record.merchant,
        "transaction_date": record.transaction_date,
        "current_amount": record.current_amount,
        "previous_amount": record.previous_amount,
        "increase_amount": record.increase_amount,
        "percentage_change": record.percentage_change,
        "severity": record.severity,
        "reason": record.reason,
        "suggested_action": record.suggested_action,
        "related_transaction_ids": related_ids,
        "anomaly_score": record.anomaly_score,
        "metadata": metadata,
    }


def get_transaction_details(
    db: Session,
    transaction_id: str,
) -> Optional[Dict[str, Any]]:
    record = (
        db.query(TransactionRecord)
        .filter(TransactionRecord.transaction_id == transaction_id)
        .first()
    )
    return _transaction_evidence(record, "flagged") if record else None


def get_transaction_history(
    db: Session,
    merchant: str,
    exclude_ids: Optional[Sequence[str]] = None,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    excluded = set(exclude_ids or ())
    records = (
        db.query(TransactionRecord)
        .filter(TransactionRecord.merchant == merchant)
        .order_by(TransactionRecord.date.desc(), TransactionRecord.id.desc())
        .limit(max(1, min(limit, 500)))
        .all()
    )
    return [
        _transaction_evidence(record, "merchant_history")
        for record in reversed(records)
        if record.transaction_id not in excluded
    ]


def get_subscription_history(db: Session, merchant: str) -> Dict[str, Any]:
    history = get_transaction_history(db, merchant, limit=100)
    dates: List[date] = []
    for item in history:
        try:
            dates.append(date.fromisoformat(str(item["date"])[:10]))
        except ValueError:
            continue
    intervals = [
        (right - left).days
        for left, right in zip(dates, dates[1:])
        if (right - left).days > 0
    ]
    return {
        "source": "transaction_history_proxy",
        "recorded_subscription_available": False,
        "transactions": history,
        "intervals_days": intervals,
    }


def get_duplicate_candidates(
    db: Session,
    transaction_ids: Sequence[str],
) -> List[Dict[str, Any]]:
    records = (
        db.query(TransactionRecord)
        .filter(TransactionRecord.transaction_id.in_(list(transaction_ids)))
        .order_by(TransactionRecord.date.asc(), TransactionRecord.id.asc())
        .all()
    )
    return [_transaction_evidence(record, "possible_duplicate") for record in records]


def get_mandate_details(db: Session, merchant: str) -> Dict[str, Any]:
    del db, merchant
    return {
        "available": False,
        "source": None,
        "reason": "Module 3 has no mandate model or mandate service to query.",
        "limit": None,
    }


def get_related_alerts(
    db: Session,
    merchant: str,
    exclude_alert_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    query = db.query(AlertRecord).filter(AlertRecord.merchant == merchant)
    if exclude_alert_id:
        query = query.filter(AlertRecord.alert_id != exclude_alert_id)
    return [
        _alert_evidence(record)
        for record in query.order_by(AlertRecord.id.desc()).limit(20).all()
    ]


def _official_provider_domain(host: str, merchant: str) -> bool:
    known_domains = {
        "netflix": {"netflix.com"},
        "spotify": {"spotify.com"},
        "youtube": {"youtube.com"},
        "youtubepremium": {"youtube.com"},
        "amazon": {"amazon.com", "amazon.in"},
        "amazonprime": {"amazon.com", "amazon.in"},
        "amazonprimevideo": {"amazon.com", "amazon.in"},
        "disney": {"disneyplus.com"},
        "disneyplus": {"disneyplus.com"},
        "disneyplushotstar": {"hotstar.com", "disneyplus.com"},
        "applemusic": {"apple.com"},
        "appletvplus": {"apple.com"},
        "googleone": {"google.com"},
        "googleplay": {"play.google.com"},
        "microsoft365": {"microsoft.com"},
        "adobe": {"adobe.com"},
        "google": {"google.com"},
    }
    domains = known_domains.get(re.sub(r"[^a-z0-9]", "", merchant.lower()), set())
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def public_provider_name(merchant: str) -> Optional[str]:
    key = re.sub(r"[^a-z0-9]", "", merchant.casefold())
    return _PUBLIC_PROVIDER_NAMES.get(key)


def _invoke_tavily(query: str) -> Any:
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return []
    response = httpx.post(
        "https://api.tavily.com/search",
        json={
            "api_key": api_key,
            "query": query,
            "topic": "general",
            "search_depth": "basic",
            "max_results": 5,
            "include_answer": False,
            "include_raw_content": False,
        },
        timeout=httpx.Timeout(12.0, connect=3.0),
    )
    response.raise_for_status()
    return response.json()


def search_provider_pricing(merchant: str, currency: str) -> List[Dict[str, Any]]:
    """Search public pricing pages using provider/country terms only, never transaction data."""
    provider = public_provider_name(merchant)
    if not os.getenv("TAVILY_API_KEY") or not provider:
        return []

    country = {
        "INR": "India",
        "USD": "United States",
        "EUR": "Europe",
        "GBP": "United Kingdom",
    }.get(currency.upper(), "")
    query = f"official {provider} subscription pricing {country}".strip()
    result = _invoke_tavily(query)
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except json.JSONDecodeError:
            return []
    if isinstance(result, dict):
        results = result.get("results", [])
    elif isinstance(result, list):
        results = result
    else:
        results = []

    relevant: List[Dict[str, Any]] = []
    brand = provider.casefold()
    for item in results:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        url = str(item.get("url") or "").strip()
        content = str(item.get("content") or item.get("snippet") or "").strip()
        parsed_url = urlparse(url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            continue
        host = parsed_url.hostname.lower().removeprefix("www.")
        searchable = f"{title} {content} {host}".casefold()
        if brand not in searchable:
            continue
        relevant.append({
            "title": title[:240],
            "url": url[:1000],
            "excerpt": content[:800],
            "official": _official_provider_domain(host, provider),
            "source": "public_web",
        })
    return relevant
